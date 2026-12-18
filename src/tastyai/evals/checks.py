"""Deterministic checks on one turn of an eval conversation."""

from dataclasses import dataclass, field
from typing import Any

from tastyai.agents.finalize import FinalRecipe
from tastyai.agents.orchestrator.language import detect_language
from tastyai.agents.search_models import Candidate, Filters, SearchResult
from tastyai.evals.cases import Expect
from tastyai.store.ingredients import split_used, uses
from tastyai.store.recipe_store import carb_levels_up_to

MAX_SECONDS = 20.0
MAX_COST = 0.01  # USD per turn, a new image not counted


@dataclass
class TurnRecord:
    """Everything one turn produced, as the checks and the judge need it."""

    index: int
    say: str
    reply: str
    language: str  # expected
    expect: Expect
    constraints: Filters  # in force after the turn
    search_result: SearchResult | None  # set when the search agent ran this turn
    options: list[Candidate]  # candidates shown this turn
    shown_before: set[int]  # ids shown in earlier turns
    recipes: dict[int, dict[str, Any] | None]  # get_recipe for every id involved; None = missing
    seconds: float
    cost: float  # USD, LLM calls of the turn
    image_cost: float = 0.0  # USD, a new image
    comparison: dict[str, Any] | None = None
    final: FinalRecipe | None = None
    details: FinalRecipe | None = None  # an option's details, shown without choosing it
    facts: dict[str, Any] | None = None  # what the reply call got (the tool results)
    ingredients: list[str] = field(default_factory=list)  # listed by the user, after the turn
    history: list[tuple[str, str]] = field(default_factory=list)  # earlier (user, reply)
    trace_id: str | None = None


@dataclass
class CheckResult:
    name: str
    passed: bool
    detail: str = ""


def _prose(r: TurnRecord) -> str:
    """The reply without the code-rendered table and the (English) recipe titles."""
    lines = [line for line in r.reply.splitlines() if not line.lstrip().startswith("|")]
    text = "\n".join(lines)
    titles = [o.title for o in r.options]
    titles += [row.get("title", "") for row in (r.comparison or {}).get("recipes", [])]
    for title in sorted(filter(None, titles), key=len, reverse=True):
        text = text.replace(title, " ")
    return text


def check_language(r: TurnRecord) -> CheckResult:
    code, confidence = detect_language(_prose(r))
    return CheckResult("language", code == r.language, f"{code} ({confidence:.2f})")


def _breaks(recipe: dict[str, Any], f: Filters) -> list[str]:
    broken = []
    if f.carb_level and recipe["carb_level"] not in carb_levels_up_to(f.carb_level):
        broken.append(f"carbs {recipe['carb_level']}")
    if f.max_time and recipe["total_time_min"] > f.max_time:
        broken.append(f"{recipe['total_time_min']} min")
    if f.diet and f.diet not in recipe["diet_tags"]:
        broken.append(f"not {f.diet}")
    if f.cuisine and recipe["cuisine"] != f.cuisine:
        broken.append(recipe["cuisine"])
    return broken


def check_constraints(r: TurnRecord) -> CheckResult:
    """Candidates respect the filters used; those may differ from the constraints in force
    only where the search agent says it loosened them (never the diet)."""
    result = r.search_result
    used = result.filters_used
    problems = [
        f"{name} changed without loosening"
        for name in ("cuisine", "max_time", "carb_level", "diet")
        if getattr(used, name) != getattr(r.constraints, name)
        and (name == "diet" or name not in result.loosened)
    ]
    for option in r.options:
        recipe = r.recipes.get(option.id)
        if recipe is not None and (broken := _breaks(recipe, used)):
            problems.append(f"{option.title}: {', '.join(broken)}")
    return CheckResult("constraints", not problems, "; ".join(problems))


def check_ids(r: TurnRecord) -> CheckResult:
    missing = [i for i, recipe in r.recipes.items() if recipe is None]
    return CheckResult("ids exist", not missing, f"missing {missing}" if missing else "")


def check_no_repeats(r: TurnRecord) -> CheckResult:
    repeated = [o.title for o in r.options if o.id in r.shown_before]
    return CheckResult("no repeats", not repeated, ", ".join(repeated))


def check_no_search(r: TurnRecord) -> CheckResult:
    ok = r.search_result is None and r.comparison is not None
    detail = "searched" if r.search_result is not None else ("" if ok else "no comparison")
    return CheckResult("no search", ok, detail)


def check_ingredients_used(r: TurnRecord) -> CheckResult:
    """Every new option uses at least one of the listed ingredients."""
    unused = [
        o.title
        for o in r.options
        if (recipe := r.recipes.get(o.id)) is not None
        and not split_used(recipe["ingredients"], r.ingredients)[0]
    ]
    return CheckResult("ingredients used", not unused, ", ".join(unused))


def check_recipe_counts(r: TurnRecord) -> CheckResult:
    original = r.recipes.get(r.final.id)
    if original is None:
        return CheckResult("recipe counts", False, "original not found")
    want = (len(original["ingredients"]), len(original["directions"]))
    got = (len(r.final.ingredients), len(r.final.steps))
    return CheckResult("recipe counts", got == want, f"{got} vs {want} (ingredients, steps)")


def check_expectations(r: TurnRecord) -> list[CheckResult]:
    e, out = r.expect, []
    if e.options == "new":
        out.append(CheckResult("expected options", bool(r.options), f"{len(r.options)} shown"))
    elif e.options == "none":
        out.append(CheckResult("expected options", not r.options, f"{len(r.options)} shown"))
    if e.final:
        out.append(CheckResult("expected final", r.final is not None))
    if e.details:
        ok = r.details is not None and r.final is None
        detail = "chosen" if r.final is not None else ("" if ok else "no details")
        out.append(CheckResult("expected details", ok, detail))
    if e.ingredients is not None:
        missing = [i for i in e.ingredients if not any(uses([have], i) for have in r.ingredients)]
        detail = f"missing {missing}, got {r.ingredients}" if missing else ""
        out.append(CheckResult("expected ingredients", not missing, detail))
    if e.nutrition:
        rows = (r.comparison or {}).get("recipes", [])
        ok = bool(rows) and all((row.get("nutrition") or {}).get("estimated") for row in rows)
        out.append(CheckResult("expected nutrition", ok, f"{len(rows)} compared"))
    wanted = e.constraints.model_dump(exclude_unset=True)
    if wanted:
        wrong = {k: getattr(r.constraints, k) for k, v in wanted.items()
                 if getattr(r.constraints, k) != v}  # fmt: skip
        out.append(CheckResult("expected constraints", not wrong, f"got {wrong}" if wrong else ""))
    return out


def run_checks(r: TurnRecord) -> list[CheckResult]:
    """The checks that apply to this turn."""
    out = [check_language(r)]
    if r.search_result is not None and r.options:
        out.append(check_constraints(r))
    if r.recipes:
        out.append(check_ids(r))
    if r.ingredients and r.options:
        out.append(check_ingredients_used(r))
    if r.expect.refine:
        out.append(check_no_repeats(r))
    if r.expect.compare:
        out.append(check_no_search(r))
    if r.final is not None:
        out.append(check_recipe_counts(r))
    out.append(CheckResult("latency", r.seconds <= MAX_SECONDS, f"{r.seconds:.1f}s"))
    out.append(CheckResult("cost", r.cost <= MAX_COST, f"${r.cost:.4f}"))
    out.extend(check_expectations(r))
    return out
