"""Constraint rules the orchestrator applies in code."""

import re
import unicodedata
from collections.abc import Sequence

from tastyai.agents.orchestrator.state import Option, RelativeChange, UnderstoodConstraints
from tastyai.agents.search_models import Filters
from tastyai.store.recipe_store import CARB_LEVELS

MIN_MAX_TIME = 10
QUICK_MINUTES = 30  # "quicker" with nothing to compare against


def merge_constraints(
    current: Filters, new: UnderstoodConstraints, removed: Sequence[str] = ()
) -> Filters:
    """Removed constraints are dropped, new values replace old ones, the rest stays."""
    update = {name: None for name in removed} | new.model_dump(exclude_none=True)
    return current.model_copy(update=update)


def apply_relative(
    filters: Filters,
    changes: Sequence[RelativeChange],
    reference: Option | None,
    options: Sequence[Option],
) -> tuple[Filters, list[str]]:
    """Turn "less time" / "less carbs" into filters, relative to the option the user means.

    Without a reference: the fastest (or lowest-carb) option shown. Returns notes for the reply.
    """
    notes: list[str] = []
    update: dict = {}
    if "less_time" in changes:
        ref = reference or min(options, key=lambda o: o.total_time_min, default=None)
        if ref is not None:
            limit = ref.total_time_min - 1
        elif filters.max_time is not None:
            limit = filters.max_time - 1
        else:
            limit = QUICK_MINUTES
        update["max_time"] = max(MIN_MAX_TIME, limit)
    if "less_carbs" in changes:
        ref = reference or min(options, key=lambda o: CARB_LEVELS.index(o.carb_level), default=None)
        level = ref.carb_level if ref is not None else filters.carb_level
        if level is None:
            update["carb_level"] = "low"
        elif level == "low":
            update["carb_level"] = "low"
            notes.append(
                "The user asked for fewer carbs, but these are already the lowest-carb "
                'options (carb level "low"): say so. The new options are low carb too.'
            )
        else:
            update["carb_level"] = CARB_LEVELS[CARB_LEVELS.index(level) - 1]
    return filters.model_copy(update=update), notes


def resolve_options(
    positions: Sequence[int], options: Sequence[Option]
) -> tuple[list[Option], list[int]]:
    """Options by 1-based position, and the positions that don't exist."""
    found = [options[p - 1] for p in positions if 1 <= p <= len(options)]
    invalid = [p for p in positions if not 1 <= p <= len(options)]
    return found, invalid


# Cuisine and country words in the supported languages, as word beginnings (accents removed).
_CUISINE_WORDS = re.compile(
    r"\b(?:ital|mexi|mejic|asia|asiat|chin(?:a|e|o)|japa|japo|thai|tailand|core|korea|vietnam"
    r"|indi(?:a|e|s)|fran(?:c|z|k)|french|mediterr|gre(?:ek|g|c)|grieg|griech|spani|espan"
    r"|spagn|americ|estadounid|usa\b)"
)


def names_a_cuisine(message: str) -> bool:
    """True when the message names a cuisine or a country ("italiana", "from Mexico", "Thai").

    The understand step may only set a cuisine then, never from a dish name ("filet mignon").
    """
    plain = unicodedata.normalize("NFKD", message).encode("ascii", "ignore").decode().lower()
    return bool(_CUISINE_WORDS.search(plain))
