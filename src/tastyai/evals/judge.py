"""LLM judge: relevance, faithfulness and follow-up handling, 1 to 5, per turn."""

import json
import os
import re
from pathlib import Path
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, Field, ValidationError

from tastyai.evals.checks import TurnRecord

PROMPT = (Path(__file__).parents[1] / "agents" / "prompts" / "judge.md").read_text("utf-8")
PASS_AVERAGE = 4.0
DIMENSIONS = ("relevance", "faithfulness", "follow_up")


class JudgeScores(BaseModel):
    relevance: int = Field(ge=1, le=5)
    faithfulness: int = Field(ge=1, le=5)
    follow_up: int | None = Field(default=None, ge=1, le=5)
    reason: str = ""


def make_judge_model() -> Any:
    from tastyai.agents.search_agent import make_model

    model = make_model()
    judge = os.environ.get("JUDGE_MODEL")
    return model.model_copy(update={"model_name": judge}) if judge else model


def _prompt(r: TurnRecord) -> list:
    history = "\n".join(f"user: {u}\nassistant: {a}" for u, a in r.history) or "(first turn)"
    facts = dict(r.facts or {})
    if r.options:  # drawn above the reply: the reply call only got what they share
        facts["options"] = [o.model_dump() for o in r.options]
    if r.comparison:  # the table above the reply; the reply call got it without its values
        facts["comparison"] = r.comparison
    facts = json.dumps(facts, ensure_ascii=False, default=str)
    return [
        SystemMessage(PROMPT),
        HumanMessage(
            f"Earlier turns:\n{history}\n\nUser message: {r.say}\n\nFacts:\n{facts}"
            f"\n\nAssistant reply:\n{r.reply}"
        ),  # fmt: skip
    ]


def _parse(text: str) -> JudgeScores:
    match = re.search(r"\{.*\}", text, re.S)
    if not match:
        raise ValueError("no JSON object")
    return JudgeScores.model_validate(json.loads(match.group(0)))


async def judge_turn(model: Any, r: TurnRecord, config: dict | None = None) -> JudgeScores | None:
    """Scores, retried once if the answer can't be parsed; None = "not judged"."""
    for _ in range(2):
        answer = await model.ainvoke(_prompt(r), config=config)
        try:
            return _parse(str(answer.content))
        except (ValueError, ValidationError):
            continue
    return None


def judge_case(scores: list[JudgeScores | None]) -> tuple[dict[str, float], bool]:
    """Averages per dimension over the judged turns; passes when every average is >= 4."""
    judged = [s for s in scores if s is not None]
    averages = {}
    for name in DIMENSIONS:
        values = [getattr(s, name) for s in judged if getattr(s, name) is not None]
        if values:
            averages[name] = sum(values) / len(values)
    return averages, all(v >= PASS_AVERAGE for v in averages.values())
