"""Eval runner: every case twice, deterministic checks and the judge on every turn, a table,
Langfuse scores and an exit code.

python -m tastyai.evals [--store fixture|local] [--cases DIR] [--runs 2] [--max-cost 0.5]
"""

import argparse
import asyncio
import os
import sys
import time
import uuid
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from langchain_core.callbacks import UsageMetadataCallbackHandler

from tastyai.evals.cases import CASES_DIR, Case, CaseError, fill_message, load_cases
from tastyai.evals.checks import TurnRecord, run_checks
from tastyai.evals.judge import judge_case, judge_turn
from tastyai.evals.report import CaseResult, combine_runs, exit_code, render
from tastyai.observability import PRICES, NoTracer, Tracer

DEFAULT_PRICE = PRICES["gpt-4o-mini"]

OpenSession = Callable[[Case, int], AbstractAsyncContextManager[Any]]


@dataclass
class SuiteLimits:
    runs: int = 2
    max_cost: float = 0.50  # USD for the whole suite, judge and images included


@dataclass
class SuiteResult:
    cases: list[CaseResult] = field(default_factory=list)
    stopped: str | None = None
    cost: float = 0.0
    seconds: float = 0.0


def turn_cost(usage_metadata: dict[str, dict[str, Any]]) -> float:
    """USD for the LLM calls recorded by a UsageMetadataCallbackHandler."""
    total = 0.0
    for model, usage in usage_metadata.items():
        price = next((p for name, p in PRICES.items() if name in model), DEFAULT_PRICE)
        total += usage.get("input_tokens", 0) * price[0] / 1e6
        total += usage.get("output_tokens", 0) * price[1] / 1e6
    return total


async def _get_recipes(session: Any, ids: list[int]) -> dict[int, dict[str, Any] | None]:
    from tastyai.agents.orchestrator.session import call_tool

    out: dict[int, dict[str, Any] | None] = {}
    for recipe_id in dict.fromkeys(ids):
        recipe = await call_tool(session.tools["get_recipe"], {"id": recipe_id})
        out[recipe_id] = None if not isinstance(recipe, dict) or "error" in recipe else recipe
    return out


class _Run:
    """One run of one case."""

    def __init__(self, suite: SuiteResult, limits: SuiteLimits, tracer: Tracer) -> None:
        self.suite, self.limits, self.tracer = suite, limits, tracer
        self.checks: list[dict[str, Any]] = []
        self.scores: list = []
        self.cost = 0.0
        self.seconds = 0.0

    def spend(self, amount: float) -> bool:
        """Adds the cost; False (and the suite marked stopped) once past the limit."""
        self.cost += amount
        self.suite.cost += amount
        if self.suite.cost > self.limits.max_cost:
            self.suite.stopped = (
                f"cost limit: ${self.suite.cost:.3f} spent, limit ${self.limits.max_cost:.2f}"
            )
            return False
        return True

    async def play(self, case: Case, session: Any, judge_model: Any) -> None:
        history: list[tuple[str, str]] = []
        for index, turn in enumerate(case.turns):
            before = await session.state()
            shown_before = {o.id for o in before.get("options_shown", [])}
            try:
                text = fill_message(turn.say, before.get("last_options", []))
            except CaseError as error:
                self.checks.append({"message": (False, str(error))})
                return
            usage = UsageMetadataCallbackHandler()
            started = time.perf_counter()
            result = await session.send_turn(text, callbacks=[usage])
            seconds = time.perf_counter() - started
            self.seconds += seconds
            state = await session.state()
            search = state.get("search_result")
            options = list(state.get("last_options", [])) if search is not None else []
            final = result.recipe
            ids = [o.id for o in options] + ([final.id] if final is not None else [])
            record = TurnRecord(
                index=index,
                say=text,
                reply=result.reply,
                language=case.language,
                expect=turn.expect,
                constraints=state["constraints"],
                search_result=search,
                options=options,
                shown_before=shown_before,
                recipes=await _get_recipes(session, ids),
                seconds=seconds,
                cost=turn_cost(usage.usage_metadata),
                image_cost=(final.image_cost or 0.0) if final is not None else 0.0,
                comparison=state.get("comparison"),
                final=final,
                details=getattr(result, "details", None),
                facts=state.get("reply_facts"),
                ingredients=list(state.get("ingredients", [])),
                history=list(history),
                trace_id=result.trace_id,
            )
            history.append((text, result.reply))
            checks = run_checks(record)
            self.checks.append({c.name: (c.passed, c.detail) for c in checks})
            for c in checks:
                self.tracer.score(record.trace_id, f"check: {c.name}", float(c.passed), c.detail)
            judge_usage = UsageMetadataCallbackHandler()
            scores = await judge_turn(judge_model, record, config={"callbacks": [judge_usage]})
            self.scores.append(scores)
            if scores is not None:
                for name in ("relevance", "faithfulness", "follow_up"):
                    if (value := getattr(scores, name)) is not None:
                        self.tracer.score(record.trace_id, f"judge: {name}", value, scores.reason)
            if not self.spend(
                record.cost + record.image_cost + turn_cost(judge_usage.usage_metadata)
            ):
                return


async def run_suite(
    cases: list[Case],
    open_session: OpenSession,
    judge_model: Any,
    limits: SuiteLimits | None = None,
    tracer: Tracer | None = None,
    progress: Callable[[str], None] = lambda line: None,
) -> SuiteResult:
    limits, tracer = limits or SuiteLimits(), tracer or NoTracer()
    suite = SuiteResult()
    started = time.perf_counter()
    for case in cases:
        runs: list[_Run] = []
        for number in range(1, limits.runs + 1):
            progress(f"{case.name} run {number}/{limits.runs}")
            run = _Run(suite, limits, tracer)
            runs.append(run)
            async with open_session(case, number) as session:
                await run.play(case, session, judge_model)
            if suite.stopped:
                break
        result = combine_runs(case.name, [r.checks for r in runs])
        result.judge, result.judge_passed = judge_case([s for r in runs for s in r.scores])
        result.cost = sum(r.cost for r in runs)
        result.seconds = sum(r.seconds for r in runs)
        suite.cases.append(result)
        if suite.stopped:
            break
    suite.seconds = time.perf_counter() - started
    tracer.flush()
    return suite


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="TastyAI eval suite.")
    parser.add_argument(
        "--store",
        choices=["fixture", "local"],
        default="fixture",
        help="fixture: committed recipes in memory (CI); local: the Qdrant server",
    )
    parser.add_argument("--cases", type=Path, default=CASES_DIR)
    parser.add_argument("--runs", type=int, default=2)
    parser.add_argument("--max-cost", type=float, default=0.50)
    return parser.parse_args(argv)


async def _main(args: argparse.Namespace) -> int:
    from tastyai.agents.orchestrator.session import open_chat
    from tastyai.agents.search_agent import open_mcp_tools
    from tastyai.evals.fixture import in_memory_opener, open_fixture_store
    from tastyai.evals.judge import make_judge_model
    from tastyai.observability import get_tracer

    try:
        cases = load_cases(args.cases)
    except CaseError as error:
        print(f"case error: {error}", file=sys.stderr)
        return 2
    if not (os.environ.get("OPENROUTER_API_KEY") and os.environ.get("OPENROUTER_MODEL")):
        print("Set OPENROUTER_API_KEY and OPENROUTER_MODEL (see .env.example).", file=sys.stderr)
        return 2
    tracer = get_tracer()
    judge = make_judge_model()

    async def run(opener) -> SuiteResult:
        @asynccontextmanager
        async def open_session(case: Case, number: int):
            thread = f"eval-{case.name}-{number}-{uuid.uuid4().hex[:6]}"
            async with open_chat(opener=opener, user="eval", thread_id=thread,
                                 tracer=tracer) as session:  # fmt: skip
                yield session

        limits = SuiteLimits(runs=args.runs, max_cost=args.max_cost)
        progress = lambda line: print(f"  {line}", file=sys.stderr, flush=True)  # noqa: E731
        return await run_suite(cases, open_session, judge, limits, tracer, progress)

    if args.store == "fixture":
        async with open_fixture_store() as store:
            suite = await run(in_memory_opener(store))
    else:
        suite = await run(open_mcp_tools)

    print(render(suite.cases))
    passed = sum(c.passed for c in suite.cases)
    print(f"\n{passed}/{len(suite.cases)} cases passed, ${suite.cost:.4f}, {suite.seconds:.0f}s"
          f" ({args.store} store, {args.runs} runs)")  # fmt: skip
    if suite.stopped:
        print(f"STOPPED: {suite.stopped}")
    return exit_code(suite)


def main(argv: list[str] | None = None) -> None:
    sys.exit(asyncio.run(_main(parse_args(argv))))
