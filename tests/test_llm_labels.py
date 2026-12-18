"""Requirements: LLM carb labels, Safe to run, Compare with the rules (fake model, no API calls)."""

import json
import re
from collections.abc import Callable
from pathlib import Path

import pandas as pd
import pytest

from tastyai.data.llm_labels import (
    BATCH_SIZE,
    PROMPT,
    LabelInput,
    Usage,
    apply_labels,
    carb_level_from_grams,
    label_recipes,
    main,
    read_results,
    report,
)

pytestmark = pytest.mark.anyio

IN_TOKENS, OUT_TOKENS = 1_000, 100


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


class FakeClient:
    """Answers each call with `answer(ids)`; ids are read from the prompt. Records every call."""

    model = "fake/model"

    def __init__(
        self,
        answer: Callable[[list[int]], object] | None = None,
        price_in: float = 0.15e-6,
        price_out: float = 0.6e-6,
    ) -> None:
        self.answer = answer or (lambda ids: [{"id": i, "carbs_g": 10} for i in ids])
        self.price_in = price_in
        self.price_out = price_out
        self.calls: list[list[int]] = []

    async def complete(self, prompt: str) -> tuple[str, Usage]:
        ids = [int(i) for i in re.findall(r"^### id (\d+):", prompt, re.MULTILINE)]
        self.calls.append(ids)
        answer = self.answer(ids)
        text = answer if isinstance(answer, str) else json.dumps(answer)
        return text, Usage(IN_TOKENS, OUT_TOKENS)

    @property
    def sent(self) -> list[int]:
        return [i for call in self.calls for i in call]


def recipes(n: int, start: int = 1) -> list[LabelInput]:
    return [
        LabelInput(id=i, title=f"Recipe {i}", ingredients=[f"{i} g flour", "1 egg"])
        for i in range(start, start + n)
    ]


def make_df(ids_levels: dict[int, str]) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "id": list(ids_levels),
            "title": [f"Recipe {i}" for i in ids_levels],
            "ingredients": [["1 cup rice", "2 eggs"] for _ in ids_levels],
            "carb_level": list(ids_levels.values()),
        }
    )


async def label(tmp_path: Path, client: FakeClient, items: list[LabelInput], **kwargs):
    return await label_recipes(items, client, tmp_path / "labels.jsonl", **kwargs)


# ---------------------------------------------------------------- Requirement: LLM carb labels


def test_grams_to_level() -> None:
    levels = [carb_level_from_grams(g) for g in (15, 20, 45, 60)]
    assert levels == ["low", "medium", "medium", "high"]


def test_thresholds() -> None:
    assert carb_level_from_grams(0) == "low"
    assert carb_level_from_grams(19.9) == "low"
    assert carb_level_from_grams(20) == "medium"
    assert carb_level_from_grams(45) == "medium"
    assert carb_level_from_grams(45.1) == "high"


async def test_grams_to_level_through_the_step(tmp_path: Path) -> None:
    grams = {1: 12, 2: 30, 3: 60}
    client = FakeClient(lambda ids: [{"id": i, "carbs_g": grams[i]} for i in ids])
    await label(tmp_path, client, recipes(3))

    df = apply_labels(
        make_df({1: "high", 2: "low", 3: "low"}), read_results(tmp_path / "labels.jsonl")
    )

    assert list(df["carb_level"]) == ["low", "medium", "high"]
    assert list(df["carbs_g"]) == [12, 30, 60]
    assert list(df["carb_source"]) == ["llm"] * 3
    assert list(df["carb_level_rules"]) == ["high", "low", "low"]


async def test_twenty_recipes_per_call(tmp_path: Path) -> None:
    client = FakeClient()
    await label(tmp_path, client, recipes(45))

    assert BATCH_SIZE == 20
    assert sorted(len(c) for c in client.calls) == [5, 20, 20]
    assert sorted(client.sent) == list(range(1, 46))


def test_prompt_asks_for_a_json_list_of_id_and_carbs_g() -> None:
    assert "carbs_g" in PROMPT and "JSON" in PROMPT and "single serving" in PROMPT
    assert "slice" in PROMPT and "bar" in PROMPT  # realistic dessert portions
    assert "{recipes}" in PROMPT


async def test_title_and_ingredient_lines_are_sent(tmp_path: Path) -> None:
    prompts: list[str] = []
    client = FakeClient()
    original = client.complete

    async def spy(prompt: str):
        prompts.append(prompt)
        return await original(prompt)

    client.complete = spy  # type: ignore[method-assign]
    await label(tmp_path, client, recipes(1, start=7))

    assert "Recipe 7" in prompts[0] and "7 g flour" in prompts[0] and "1 egg" in prompts[0]


async def test_batch_answer_is_checked(tmp_path: Path) -> None:
    def answer(ids: list[int]):
        if len(ids) == 3:  # first call: misses 3, adds 99
            return [{"id": 1, "carbs_g": 10}, {"id": 2, "carbs_g": 50}, {"id": 99, "carbs_g": 5}]
        return [{"id": i, "carbs_g": 30} for i in ids]

    client = FakeClient(answer)
    result = await label(tmp_path, client, recipes(3))

    assert client.calls == [[1, 2, 3], [3]]  # the missing recipe is retried once
    assert read_results(tmp_path / "labels.jsonl") == {1: 10, 2: 50, 3: 30}  # 99 ignored
    assert result.labeled == 3 and result.failed == []


@pytest.mark.parametrize(
    "bad",
    [
        "not json at all",
        [{"id": 1}],
        [{"id": 1, "carbs_g": "lots"}],
        [{"id": 1, "carbs_g": -5}],
        [{"id": 1, "carbs_g": True}],
        {"id": 1, "carbs_g": 10},
    ],
)
async def test_invalid_answers_count_as_missing(tmp_path: Path, bad) -> None:
    client = FakeClient(lambda ids: bad)
    result = await label(tmp_path, client, recipes(1))

    assert client.calls == [[1], [1]]
    assert result.failed == [1]


async def test_answer_wrapped_in_a_code_fence_is_read(tmp_path: Path) -> None:
    client = FakeClient(lambda ids: '```json\n[{"id": 1, "carbs_g": 12.5}]\n```')
    await label(tmp_path, client, recipes(1))

    assert read_results(tmp_path / "labels.jsonl") == {1: 12.5}


async def test_fallback(tmp_path: Path) -> None:
    client = FakeClient(lambda ids: [{"id": i, "carbs_g": 30} for i in ids if i != 2])
    result = await label(tmp_path, client, recipes(2))

    assert client.calls == [[1, 2], [2]]
    assert result.failed == [2]
    df = apply_labels(make_df({1: "low", 2: "high"}), read_results(tmp_path / "labels.jsonl"))
    row = df.set_index("id").loc[2]
    assert row["carb_level"] == "high" and row["carb_source"] == "rules" and pd.isna(row["carbs_g"])


async def test_a_failing_call_is_retried_then_falls_back(tmp_path: Path) -> None:
    def answer(ids: list[int]):
        raise RuntimeError("HTTP 502")

    client = FakeClient(answer)
    result = await label(tmp_path, client, recipes(2))

    assert client.calls == [[1, 2], [1, 2]]
    assert result.failed == [1, 2]


def test_rule_label_is_kept_when_applied_twice() -> None:
    df = apply_labels(make_df({1: "high", 2: "low"}), {1: 10.0})
    again = apply_labels(df, {1: 10.0, 2: 60.0})

    assert list(again["carb_level_rules"]) == ["high", "low"]
    assert list(again["carb_level"]) == ["low", "high"]
    assert list(again["carb_source"]) == ["llm", "llm"]


# ---------------------------------------------------------------- Requirement: Safe to run


async def test_results_are_saved_as_they_arrive(tmp_path: Path) -> None:
    path = tmp_path / "labels.jsonl"
    seen_before_second_call: dict[int, float] = {}

    def answer(ids: list[int]):
        if ids[0] == 21:
            seen_before_second_call.update(read_results(path))
        return [{"id": i, "carbs_g": 10} for i in ids]

    await label(tmp_path, FakeClient(answer), recipes(40), concurrency=1)

    assert sorted(seen_before_second_call) == list(range(1, 21))


async def test_resume(tmp_path: Path) -> None:
    path = tmp_path / "labels.jsonl"
    path.write_text("".join(json.dumps({"id": i, "carbs_g": 5}) + "\n" for i in range(1, 11)))
    client = FakeClient()

    result = await label(tmp_path, client, recipes(25))

    assert sorted(client.sent) == list(range(11, 26))
    assert result.skipped == 10
    assert len(read_results(path)) == 25


async def test_resume_ignores_a_half_written_last_line(tmp_path: Path) -> None:
    path = tmp_path / "labels.jsonl"
    path.write_text(json.dumps({"id": 1, "carbs_g": 5}) + '\n{"id": 2, "carb')

    assert read_results(path) == {1: 5}
    client = FakeClient()
    await label(tmp_path, client, recipes(2))
    assert client.sent == [2]
    assert read_results(path) == {1: 5, 2: 10}


async def test_trial_run(tmp_path: Path) -> None:
    client = FakeClient()
    result = await label(tmp_path, client, recipes(1000), limit=200)

    assert len(client.sent) == 200 and sorted(client.sent) == list(range(1, 201))
    assert result.calls == 10
    assert result.input_tokens == 10 * IN_TOKENS and result.output_tokens == 10 * OUT_TOKENS
    cost = 10 * (IN_TOKENS * 0.15e-6 + OUT_TOKENS * 0.6e-6)
    assert result.cost == pytest.approx(cost)
    assert result.projected_cost == pytest.approx(cost / 200 * 1000)

    text = result.summary()
    for word in ("tokens", "cost", "projected", "1000"):
        assert word in text.lower()


async def test_budget_stop(tmp_path: Path) -> None:
    path = tmp_path / "labels.jsonl"
    # each call costs $1.10: the 3rd call passes $3 ($3.30)
    client = FakeClient(price_in=1.1 / IN_TOKENS, price_out=0)

    result = await label(tmp_path, client, recipes(200), concurrency=1, budget=3.0)

    assert len(client.calls) == 3
    assert result.stopped is not None and "$3" in result.stopped
    assert len(read_results(path)) == 60  # what it had is kept
    assert "stopped" in result.summary().lower()


def test_cli_trial_run_writes_columns_and_report(tmp_path: Path, monkeypatch, capsys) -> None:
    parquet = tmp_path / "recipes.parquet"
    make_df({i: "medium" for i in range(1, 31)}).to_parquet(parquet)
    client = FakeClient()
    monkeypatch.setattr("tastyai.data.llm_labels.make_client", lambda: client)

    main(["--limit", "20", "--input", str(parquet), "--results", str(tmp_path / "l.jsonl")])

    assert len(client.sent) == 20
    df = pd.read_parquet(parquet)
    assert {"carbs_g", "carb_source", "carb_level_rules"} <= set(df.columns)
    assert df["carb_source"].value_counts().to_dict() == {"llm": 20, "rules": 10}
    out = capsys.readouterr().out
    assert "projected" in out.lower() and "carb_source" in out


# ---------------------------------------------------------- Requirement: Compare with the rules


def test_report() -> None:
    df = apply_labels(make_df({1: "low", 2: "high", 3: "high", 4: "medium"}), {1: 10, 2: 10, 3: 60})

    text = report(df)

    assert "llm" in text and "rules" in text
    lines = text.splitlines()
    assert any(re.search(r"llm\s+3", line) for line in lines)
    assert any(re.search(r"rules\s+1", line) for line in lines)
    # 3x3 table, rows = rule label, columns = LLM label, all levels present even if empty
    table = text[text.index("carb_level_rules") :]
    for level in ("low", "medium", "high"):
        assert level in table
    # rule "high": recipe 2 -> LLM low, recipe 3 -> LLM high
    assert re.search(r"^high\s+1\s+0\s+1\s*$", table, re.MULTILINE)
