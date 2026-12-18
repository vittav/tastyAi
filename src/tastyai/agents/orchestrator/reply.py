"""Reply step: one LLM call, in the chat's language, from facts in the state only."""

import json
from pathlib import Path
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage

from tastyai.agents.orchestrator.language import language_name
from tastyai.agents.orchestrator.state import ChatState, Option
from tastyai.agents.search_models import SearchResult

PROMPT = (Path(__file__).parents[1] / "prompts" / "orchestrator_reply.md").read_text(
    encoding="utf-8"
)


def _option(position: int, o: Option) -> dict[str, Any]:
    return {"position": position, **o.model_dump(exclude={"id"})}


def loosened_notes(result: SearchResult, given: Any) -> list[str]:
    """What the reply must say when the search agent loosened filters."""
    used = result.filters_used
    notes = []
    for step in result.loosened:
        if step == "cuisine":
            notes.append(
                f"The cuisine filter ({given.cuisine}) had to be dropped: not all options "
                f"are {given.cuisine}."
            )
        elif step == "max_time":
            notes.append(
                f"The time limit was raised from {given.max_time} to {used.max_time} minutes: "
                "some options take longer than asked."
            )
        elif step == "carb_level":
            notes.append(
                f'The carb level was raised from "{given.carb_level}" to "{used.carb_level}": '
                "some options have more carbs than asked."
            )
    return notes


def build_facts(state: ChatState, message: str) -> dict[str, Any]:
    understanding = state.get("understanding")
    facts: dict[str, Any] = {
        "language": language_name(state["language"]),
        "user_message": message,
        "intent": understanding.intent if understanding else "other",
        "constraints": state["constraints"].model_dump(exclude_none=True),
    }
    result = state.get("search_result")
    if result is not None:
        facts["options"] = [_option(i, o) for i, o in enumerate(state["last_options"], 1)]
        facts["search"] = {
            "filters_used": result.filters_used.model_dump(exclude_none=True),
            "loosened": result.loosened,
            "note": result.note,
        }
    elif state.get("last_options") and facts["intent"] != "other":  # off topic: don't relist
        facts["options_on_screen"] = [_option(i, o) for i, o in enumerate(state["last_options"], 1)]
    if state.get("comparison") is not None:
        facts["comparison"] = state["comparison"]
    if state.get("chosen") is not None:
        facts["chosen"] = state["chosen"].model_dump()
    recipe = state.get("final_recipe")
    if recipe is not None:
        facts["final_recipe"] = recipe.model_dump(
            include={"title", "description", "total_time_min", "time_is_estimated", "nutrition"}
        )
    facts["notes"] = list(state.get("notes") or [])
    return facts


async def write_reply(model: Any, facts: dict[str, Any], config: dict | None = None) -> str:
    messages = [
        SystemMessage(PROMPT.format(language=facts["language"])),
        HumanMessage("Facts (JSON):\n" + json.dumps(facts, ensure_ascii=False, indent=1)),
    ]
    response = await model.ainvoke(messages, config=config)
    return str(response.content).strip()
