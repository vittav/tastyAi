"""Understand step: one structured LLM call per user message."""

from collections.abc import Sequence
from pathlib import Path
from typing import Any

from langchain_core.messages import AnyMessage, HumanMessage, SystemMessage

from tastyai.agents.orchestrator.state import Option, Understanding
from tastyai.agents.search_models import Filters

PROMPT = (Path(__file__).parents[1] / "prompts" / "orchestrator_understand.md").read_text(
    encoding="utf-8"
)
HISTORY_MESSAGES = 4  # recent messages shown for context ("that one", "the other")


def _describe(o: Option) -> str:
    diet = f", {', '.join(o.diet_tags)}" if o.diet_tags else ""
    return f"{o.title} — {o.total_time_min} min, carbs {o.carb_level}{diet}"


def build_messages(
    message: str,
    options: Sequence[Option],
    history: Sequence[AnyMessage],
    constraints: Filters | None = None,
    food_request: str | None = None,
    ingredients: Sequence[str] = (),
) -> list[AnyMessage]:
    shown = "\n".join(f"{i}. {_describe(o)}" for i, o in enumerate(options, 1)) or "(none yet)"
    recent = "\n".join(
        f"{'User' if m.type == 'human' else 'Assistant'}: {m.content}"
        for m in history[-HISTORY_MESSAGES:]
    )
    current = constraints.model_dump(exclude_none=True) if constraints else {}
    context = [
        f"Options shown to the user:\n{shown}",
        f"Current constraints: {current or 'none'}",
        f"Current food request: {food_request or 'none yet'}",
        f"Ingredients the user has: {', '.join(ingredients) or 'none listed'}",
    ]
    if recent:
        context.append(f"Recent conversation:\n{recent}")
    context.append(f"Message: {message}")
    return [SystemMessage(PROMPT), HumanMessage("\n\n".join(context))]


async def understand(
    model: Any,
    message: str,
    options: Sequence[Option],
    history: Sequence[AnyMessage],
    constraints: Filters | None = None,
    config: dict | None = None,
    food_request: str | None = None,
    ingredients: Sequence[str] = (),
) -> Understanding:
    structured = model.with_structured_output(Understanding, method="function_calling")
    messages = build_messages(message, options, history, constraints, food_request, ingredients)
    result = await structured.ainvoke(messages, config=config)
    return result if isinstance(result, Understanding) else Understanding.model_validate(result)
