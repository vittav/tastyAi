"""LLM carb labels: the model estimates grams of carbs per serving, code turns them into levels.

Run once on the clean sample (about $1-2 with gpt-4o-mini). Results go to a JSONL file as they
arrive, so a stopped run resumes where it left off. Recipes the model never answers for keep
the keyword-rule label.

Usage: python -m tastyai.data.llm_labels [--limit N]
"""

import argparse
import asyncio
import json
import os
import re
import sys
import time
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, NamedTuple, Protocol

import pandas as pd
from pydantic import BaseModel

from tastyai.data.pipeline import OUTPUT_PATH
from tastyai.store.models import CarbLevel

BATCH_SIZE = 20
LOW_BELOW_G = 20  # "low" is strictly below 20 g
MEDIUM_MAX_G = 45  # "medium" from 20 g up to and including 45 g
MAX_CARBS_G = 1000  # anything above is a broken answer, not an estimate
BUDGET_USD = 3.0
CONCURRENCY = 8
RESULTS_PATH = Path("data") / "llm_carb_labels.jsonl"
LEVELS: list[CarbLevel] = ["low", "medium", "high"]

OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
PROMPT = (Path(__file__).parent / "prompts" / "llm_carb_labels.md").read_text(encoding="utf-8")


def carb_level_from_grams(grams: float) -> CarbLevel:
    if grams < LOW_BELOW_G:
        return "low"
    if grams <= MEDIUM_MAX_G:
        return "medium"
    return "high"


# ---------------------------------------------------------------- model client


class Usage(NamedTuple):
    input_tokens: int
    output_tokens: int


class ModelClient(Protocol):
    model: str
    price_in: float  # USD per input token
    price_out: float  # USD per output token

    async def complete(self, prompt: str) -> tuple[str, Usage]: ...


class OpenRouterClient:
    def __init__(self, model: str, api_key: str, price_in: float, price_out: float) -> None:
        from openai import AsyncOpenAI

        self.model = model
        self.price_in = price_in
        self.price_out = price_out
        self._client = AsyncOpenAI(api_key=api_key, base_url=OPENROUTER_BASE_URL, max_retries=3)

    async def complete(self, prompt: str) -> tuple[str, Usage]:
        response = await self._client.chat.completions.create(
            model=self.model,
            messages=[{"role": "user", "content": prompt}],
            temperature=0,
        )
        usage = response.usage
        return (
            response.choices[0].message.content or "",
            Usage(usage.prompt_tokens if usage else 0, usage.completion_tokens if usage else 0),
        )


def model_prices(model: str) -> tuple[float, float]:
    """USD per input and output token, from OpenRouter's public model list."""
    import httpx

    response = httpx.get(f"{OPENROUTER_BASE_URL}/models", timeout=30)
    response.raise_for_status()
    for entry in response.json()["data"]:
        if entry["id"] == model:
            return float(entry["pricing"]["prompt"]), float(entry["pricing"]["completion"])
    raise SystemExit(f"Model {model} not found on OpenRouter, can't estimate the cost.")


def make_client() -> ModelClient:
    missing = [v for v in ("OPENROUTER_API_KEY", "OPENROUTER_MODEL") if not os.environ.get(v)]
    if missing:
        raise SystemExit(f"Set {' and '.join(missing)} (see .env.example).")
    model = os.environ["OPENROUTER_MODEL"]
    return OpenRouterClient(model, os.environ["OPENROUTER_API_KEY"], *model_prices(model))


# ---------------------------------------------------------------- batches


class LabelInput(BaseModel):
    id: int
    title: str
    ingredients: list[str]


def build_prompt(batch: Sequence[LabelInput]) -> str:
    blocks = [
        "\n".join([f"### id {r.id}: {r.title}", *(f"- {line}" for line in r.ingredients)])
        for r in batch
    ]
    return PROMPT.format(recipes="\n\n".join(blocks))


def _json_list(text: str) -> Any:
    text = text.strip()
    fenced = re.search(r"```(?:json)?\s*(.*?)```", text, re.DOTALL)
    if fenced:
        text = fenced.group(1).strip()
    if not text.startswith("["):
        start, end = text.find("["), text.rfind("]")
        if start == -1 or end < start:
            return None
        text = text[start : end + 1]
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return None


def parse_answer(text: str, ids: set[int]) -> dict[int, float]:
    """Valid answers for ids in the batch. Extra ids and broken items are ignored."""
    items = _json_list(text)
    if not isinstance(items, list):
        return {}
    found: dict[int, float] = {}
    for item in items:
        if not isinstance(item, dict):
            continue
        recipe_id, grams = item.get("id"), item.get("carbs_g")
        if isinstance(recipe_id, str) and recipe_id.isdigit():
            recipe_id = int(recipe_id)
        if not isinstance(recipe_id, int) or isinstance(recipe_id, bool) or recipe_id not in ids:
            continue
        if isinstance(grams, bool) or not isinstance(grams, int | float):
            continue
        if 0 <= grams <= MAX_CARBS_G and recipe_id not in found:
            found[recipe_id] = grams
    return found


# ---------------------------------------------------------------- results file


def read_results(path: Path) -> dict[int, float]:
    """Saved labels by id. A half-written last line (run killed mid-write) is skipped."""
    if not path.exists():
        return {}
    results: dict[int, float] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            row = json.loads(line)
            results[int(row["id"])] = row["carbs_g"]
        except (json.JSONDecodeError, KeyError, TypeError, ValueError):
            continue
    return results


def _append_results(path: Path, found: dict[int, float], model: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        if f.tell() > 0:  # finish a half-written line from a killed run
            with path.open("rb") as check:
                check.seek(-1, os.SEEK_END)
                if check.read(1) != b"\n":
                    f.write("\n")
        for recipe_id, grams in found.items():
            f.write(json.dumps({"id": recipe_id, "carbs_g": grams, "model": model}) + "\n")
        f.flush()


# ---------------------------------------------------------------- the step


@dataclass
class RunResult:
    total: int  # recipes in the input, for the projection
    sent: int = 0  # recipes sent at least once in this run
    skipped: int = 0  # already in the results file
    labeled: int = 0
    failed: list[int] = field(default_factory=list)
    calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cost: float = 0.0
    stopped: str | None = None
    seconds: float = 0.0

    @property
    def projected_cost(self) -> float:
        return self.cost / self.sent * self.total if self.sent else 0.0

    def summary(self) -> str:
        lines = [
            f"Recipes: {self.sent} sent, {self.labeled} labeled, {len(self.failed)} kept the "
            f"rule label, {self.skipped} already done (of {self.total} in the input)",
            f"Calls: {self.calls}, tokens: {self.input_tokens:,} input + "
            f"{self.output_tokens:,} output, {self.seconds:.0f}s",
            f"Cost: ${self.cost:.4f} (estimated from OpenRouter prices)",
            f"Projected cost for all {self.total} recipes: ${self.projected_cost:.2f}",
        ]
        if self.stopped:
            lines.append(f"STOPPED: {self.stopped}")
        return "\n".join(lines)


async def label_recipes(
    recipes: Sequence[LabelInput],
    client: ModelClient,
    results_path: Path = RESULTS_PATH,
    *,
    limit: int | None = None,
    concurrency: int = CONCURRENCY,
    budget: float = BUDGET_USD,
) -> RunResult:
    """Label the first `limit` recipes that aren't in the results file yet."""
    started = time.perf_counter()
    result = RunResult(total=len(recipes))
    chosen = list(recipes[:limit] if limit is not None else recipes)
    done = read_results(results_path)
    todo = [r for r in chosen if r.id not in done]
    result.skipped = len(chosen) - len(todo)
    batches = [todo[i : i + BATCH_SIZE] for i in range(0, len(todo), BATCH_SIZE)]
    semaphore = asyncio.Semaphore(concurrency)
    write_lock = asyncio.Lock()

    async def call(batch: list[LabelInput]) -> dict[int, float]:
        result.calls += 1
        try:
            text, usage = await client.complete(build_prompt(batch))
        except Exception as error:  # noqa: BLE001 - a failed call means every id is missing
            print(f"  call failed ({type(error).__name__}: {error})", file=sys.stderr)
            return {}
        result.input_tokens += usage.input_tokens
        result.output_tokens += usage.output_tokens
        result.cost += usage.input_tokens * client.price_in + usage.output_tokens * client.price_out
        if result.cost > budget and result.stopped is None:
            result.stopped = (
                f"estimated cost ${result.cost:.2f} passed the ${budget:g} budget. Results so "
                "far are saved; run again to continue."
            )
        return parse_answer(text, {r.id for r in batch})

    async def run_batch(batch: list[LabelInput]) -> None:
        async with semaphore:
            if result.stopped:
                return
            result.sent += len(batch)
            found = await call(batch)
            missing = [r for r in batch if r.id not in found]
            if missing and not result.stopped:
                found |= await call(missing)  # retry the missing ones once
            async with write_lock:
                _append_results(results_path, found, client.model)
            result.labeled += len(found)
            result.failed += [r.id for r in batch if r.id not in found]
            if result.calls % 50 == 0:
                print(
                    f"  {result.sent}/{len(todo)} sent, ${result.cost:.3f} so far", file=sys.stderr
                )

    await asyncio.gather(*(run_batch(b) for b in batches))
    result.failed.sort()
    result.seconds = time.perf_counter() - started
    return result


# ---------------------------------------------------------------- parquet and report


def apply_labels(df: pd.DataFrame, labels: dict[int, float]) -> pd.DataFrame:
    """Add carbs_g, carb_source, carb_level_rules; set carb_level from grams where there are any.

    The rule label is read from carb_level_rules when it exists, so running twice is safe.
    """
    df = df.copy()
    rules = df["carb_level_rules"] if "carb_level_rules" in df else df["carb_level"]
    df["carb_level_rules"] = rules
    grams = df["id"].map(labels).astype("float64")
    df["carbs_g"] = grams
    df["carb_source"] = grams.notna().map({True: "llm", False: "rules"})
    df["carb_level"] = [
        carb_level_from_grams(g) if pd.notna(g) else rule
        for g, rule in zip(grams, rules, strict=True)
    ]
    return df


def report(df: pd.DataFrame) -> str:
    counts = df["carb_source"].value_counts().reindex(["llm", "rules"], fill_value=0)
    table = pd.crosstab(df["carb_level_rules"], df["carb_level"]).reindex(
        index=LEVELS, columns=LEVELS, fill_value=0
    )
    table.index.name, table.columns.name = "carb_level_rules", "carb_level"
    lines = ["carb_source", *(f"{source:<6} {n}" for source, n in counts.items())]
    lines += ["", "carb_level_rules (rows) vs carb_level (columns)"]
    lines.append(f"{'':<8}" + "".join(f"{level:>8}" for level in LEVELS))
    for level in LEVELS:
        lines.append(f"{level:<8}" + "".join(f"{table.loc[level, c]:>8}" for c in LEVELS))
    return "\n".join(lines)


def read_inputs(df: pd.DataFrame) -> list[LabelInput]:
    return [
        LabelInput(id=row.id, title=row.title, ingredients=list(row.ingredients))
        for row in df.itertuples()
    ]


def _write_parquet(df: pd.DataFrame, path: Path) -> None:
    tmp = path.with_suffix(".tmp.parquet")
    df.to_parquet(tmp, index=False)
    tmp.replace(path)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Label carb levels with the LLM.")
    parser.add_argument("--limit", type=int, help="label only the first N recipes")
    parser.add_argument("--input", type=Path, default=OUTPUT_PATH)
    parser.add_argument("--results", type=Path, default=RESULTS_PATH)
    parser.add_argument("--concurrency", type=int, default=CONCURRENCY)
    args = parser.parse_args(argv)

    if not args.input.exists():
        raise SystemExit(f"{args.input} not found. Run the data pipeline first.")
    df = pd.read_parquet(args.input)
    client = make_client()
    print(f"Labeling with {client.model}, {BATCH_SIZE} recipes per call, budget ${BUDGET_USD:g}")
    result = asyncio.run(
        label_recipes(
            read_inputs(df), client, args.results, limit=args.limit, concurrency=args.concurrency
        )
    )
    df = apply_labels(df, read_results(args.results))
    _write_parquet(df, args.input)
    print(result.summary())
    print()
    print(report(df))
    print(f"\nWrote {args.input} ({len(df)} recipes)")


if __name__ == "__main__":
    main()
