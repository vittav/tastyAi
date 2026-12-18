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


def _in_common(options: list[Option], listed: list[str]) -> dict[str, Any]:
    """What every drawn option shares, so a one-line summary can't overstate it."""
    first = options[0]
    shared: dict[str, Any] = {
        "count": len(options),
        "diet_tags": [t for t in first.diet_tags if all(t in o.diet_tags for o in options)],
    }
    if listed:
        shared["ingredients_used_by_all"] = [
            i for i in first.used_ingredients if all(i in o.used_ingredients for o in options)
        ]
    return shared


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


SHORT_ANSWER_WORDS = 3  # "não", "ok", "sim", "hmm"


def _short_answer_note(message: str) -> str:
    return (
        f'The user gave a short answer ("{message}") about the options on screen: ask what '
        "they'd change about them (time, carbs, an ingredient). Don't ask what they'd like "
        "to eat as if starting over."
    )


TABLE_NOTE = (
    "The comparison table with every value is already on screen above your reply: don't list "
    "the recipes, their times or their carbs. Write one or two sentences, by position "
    '("la opción 1"), with only the main difference (`quickest`, `fewest_carbs`) or the '
    "answer to the question."
)
OPTIONS_NOTE = (
    "The options are drawn right above your reply with their titles, times, carbs and "
    "diets: don't name or list them. Say in one sentence what was found, from "
    "`options_in_common` only (how many, the diets and listed ingredients they all share), "
    "and ask which one sounds good."
)
NUTRITION_NOTE = (
    "The nutrition estimates were just added to the comparison on screen: in one or two "
    "sentences, point out what stands out in the nutrition (`nutrition_highlights`: the "
    "lowest calories, the most protein; when it's empty, nothing stands out), not time or "
    "carbs. A recipe without calories has no estimate: say it isn't available. Say the "
    "values are estimates."
)
ONE_OPTION_NOTE = (
    "Only one option was found: present it as the one found and offer to search "
    "differently. Don't ask which one they prefer."
)


TABLE_VALUES = {"title", "total_time_min", "carb_level", "carbs_g"}


def _stands_out(rows: list[dict[str, Any]], field: str) -> dict[str, Any] | None:
    """The one row with the lowest known value of a field (none on a tie)."""
    known = [(i, r) for i, r in enumerate(rows, 1) if r.get(field) is not None]
    if not known:
        return None
    low = min(r[field] for _, r in known)
    best = [(i, r) for i, r in known if r[field] == low]
    if len(best) != 1 or len(rows) < 2:
        return None
    i, r = best[0]
    return {"position": i, "title": r.get("title")}


def comparison_facts(comparison: dict[str, Any]) -> dict[str, Any]:
    """The comparison for the reply: the table above it shows titles, times and carbs, so the
    rows go by position without them, plus which one is quickest and has the fewest carbs."""
    rows = [r for r in comparison.get("recipes", []) if r.get("status") != "not found"]
    out: dict[str, Any] = {k: v for k, v in comparison.items() if k not in ("recipes", "fields")}
    out["recipes"] = [
        {"position": i, **{k: v for k, v in r.items() if k not in TABLE_VALUES}}
        for i, r in enumerate(rows, 1)
    ]
    for key, field in (("quickest", "total_time_min"), ("fewest_carbs", "carbs_g")):
        if (best := _stands_out(rows, field)) is not None:
            out[key] = best
    return out


def nutrition_highlights(comparison: dict[str, Any]) -> dict[str, Any]:
    """The recipe with the fewest calories and the one with the most protein, from the table
    (none on a tie)."""
    rows = [r for r in comparison.get("recipes", []) if r.get("nutrition")]
    out: dict[str, Any] = {}
    for key, field, sign in (
        ("lowest_calories", "calories_kcal", 1),
        ("most_protein", "protein_g", -1),
    ):
        known = [r for r in rows if r["nutrition"].get(field) is not None]
        if not known:
            continue
        best = min(sign * r["nutrition"][field] for r in known)
        winners = [r for r in known if sign * r["nutrition"][field] == best]
        if len(winners) == 1:
            out[key] = {"title": winners[0].get("title"), field: winners[0]["nutrition"][field]}
    return out


def build_facts(state: ChatState, message: str) -> dict[str, Any]:
    understanding = state.get("understanding")
    facts: dict[str, Any] = {
        "language": language_name(state["language"]),
        "user_message": message,
        "intent": understanding.intent if understanding else "other",
        "constraints": state["constraints"].model_dump(exclude_none=True),
    }
    if state.get("ingredients"):
        facts["ingredients"] = list(state["ingredients"])
    notes = list(state.get("notes") or [])
    result = state.get("search_result")
    shown = state.get("last_options") or []
    chosen_shown = state.get("chosen_id") in {o.id for o in shown}
    short = len(message.split()) <= SHORT_ANSWER_WORDS
    if result is not None:
        if len(shown) == 1:  # named as the one found
            facts["options"] = [_option(1, shown[0])]
        else:  # drawn on screen: only positions, and what they all share
            facts["options"] = [{"position": i} for i in range(1, len(shown) + 1)]
            if shown:
                facts["options_in_common"] = _in_common(shown, list(state.get("ingredients") or []))
        facts["search"] = {
            "filters_used": result.filters_used.model_dump(exclude_none=True),
            "loosened": result.loosened,
            "note": result.note,
        }
        if len(shown) == 1:
            notes.append(ONE_OPTION_NOTE)
        elif shown:
            notes.append(OPTIONS_NOTE)
    elif state.get("comparison") is not None:  # it has every option it's about
        rows = state["comparison"].get("recipes", [])
        if any(r.get("nutrition") for r in rows):
            facts["nutrition_highlights"] = nutrition_highlights(state["comparison"])
            notes.append(NUTRITION_NOTE)
        else:
            notes.append(TABLE_NOTE)
    elif shown and (facts["intent"] != "other" or short):  # off topic: don't relist
        facts["options_on_screen"] = [_option(i, o) for i, o in enumerate(shown, 1)]
        if facts["intent"] == "other" and not chosen_shown:
            notes.append(_short_answer_note(message))
    if state.get("comparison") is not None:
        facts["comparison"] = comparison_facts(state["comparison"])
    if state.get("chosen") is not None:
        facts["chosen"] = state["chosen"].model_dump()
    details = state.get("details")
    if details is not None:
        facts["details"] = details.model_dump(include={"title", "total_time_min"})
    recipe = state.get("final_recipe")
    if recipe is not None:
        facts["final_recipe"] = recipe.model_dump(
            include={"title", "description", "total_time_min", "time_is_estimated", "nutrition"}
        )
    facts["notes"] = notes
    return facts


async def write_reply(model: Any, facts: dict[str, Any], config: dict | None = None) -> str:
    messages = [
        SystemMessage(PROMPT.format(language=facts["language"])),
        HumanMessage("Facts (JSON):\n" + json.dumps(facts, ensure_ascii=False, indent=1)),
    ]
    response = await model.ainvoke(messages, config=config)
    return str(response.content).strip()
