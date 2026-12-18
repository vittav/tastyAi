"""Combining the runs of a case, the printed table and the exit code."""

from dataclasses import dataclass, field
from typing import Any


@dataclass
class CheckStatus:
    passed: bool
    flaky: bool = False
    detail: str = ""


@dataclass
class CaseResult:
    name: str
    runs: int
    checks: dict[tuple[int, str], CheckStatus]
    judge: dict[str, float] = field(default_factory=dict)
    judge_passed: bool = True
    cost: float = 0.0
    seconds: float = 0.0

    @property
    def passed(self) -> bool:
        return self.judge_passed and all(s.passed for s in self.checks.values())


def combine_runs(name: str, runs: list[list[dict[str, Any]]]) -> CaseResult:
    """runs[run][turn] = {check: passed or (passed, detail)}. A check passes only if it passed
    on every run where it applied; passing on some and failing on others = flaky."""
    seen: dict[tuple[int, str], list[tuple[bool, str]]] = {}
    for run in runs:
        for index, turn in enumerate(run):
            for check, value in turn.items():
                passed, detail = value if isinstance(value, tuple) else (value, "")
                seen.setdefault((index, check), []).append((passed, detail))
    checks = {}
    for key, values in seen.items():
        results = [p for p, _ in values]
        detail = next((d for p, d in values if not p and d), "")
        checks[key] = CheckStatus(all(results), flaky=any(results) and not all(results),
                                  detail=detail)  # fmt: skip
    return CaseResult(name, len(runs), checks)


def render(cases: list[CaseResult]) -> str:
    lines = []
    for case in cases:
        lines.append(f"\n== {case.name}: {'PASS' if case.passed else 'FAIL'} "
                     f"({case.runs} runs, ${case.cost:.4f}, {case.seconds:.0f}s)")  # fmt: skip
        for (index, check), s in sorted(case.checks.items()):
            mark = "ok" if s.passed else ("FAIL (flaky)" if s.flaky else "FAIL")
            detail = f"  {s.detail}" if s.detail and not s.passed else ""
            lines.append(f"  turn {index + 1:<2} {check:<22} {mark}{detail}")
        if case.judge:
            scores = "  ".join(f"{k} {v:.1f}" for k, v in case.judge.items())
            lines.append(f"  judge   {scores}  {'ok' if case.judge_passed else 'FAIL'}")
        else:
            lines.append("  judge   not judged")
    return "\n".join(lines)


def exit_code(suite: Any) -> int:
    """1 if any deterministic check failed, a judge average is below 4, or the run stopped."""
    if getattr(suite, "stopped", None):
        return 1
    return 0 if all(c.passed for c in suite.cases) else 1
