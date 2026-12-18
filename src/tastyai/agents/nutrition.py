"""Nutrition on request: one LLM call for the compared recipes, cached by recipe id.

Calories, protein and fat are the model's estimate per serving; carbs come from the recipe's
label (what the search filtered on), and from the estimate only when a recipe has no label.
The final recipe card reuses the cached values, so the numbers don't change once chosen.
"""

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, Field

from tastyai.agents.finalize import FinalRecipe, Nutrition

PROMPT = (Path(__file__).parent / "prompts" / "nutrition.md").read_text(encoding="utf-8")
CACHE_PATH = Path("data") / "nutrition.json"


class RecipeNutrition(BaseModel):
    id: int
    calories_kcal: int = Field(ge=0, description="Estimate for one serving")
    protein_g: float = Field(ge=0, description="Estimate for one serving")
    fat_g: float = Field(ge=0, description="Estimate for one serving")
    carbs_g: float = Field(ge=0, description="Estimate for one serving")


class NutritionEstimates(BaseModel):
    """What the nutrition call returns: one entry per recipe."""

    recipes: list[RecipeNutrition]


def is_valid(nutrition: Nutrition) -> bool:
    """A usable estimate: gpt-4o-mini sometimes answers 0 kcal and 0 g for everything."""
    return bool(nutrition.calories_kcal)


class NutritionCache:
    """Estimates by recipe id; kept in a JSON file when `path` is given."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path
        self._items: dict[int, Nutrition] = {}
        if path is not None and Path(path).exists():
            raw = json.loads(Path(path).read_text(encoding="utf-8"))
            items = {int(k): Nutrition.model_validate(v) for k, v in raw.items()}
            self._items = {k: n for k, n in items.items() if is_valid(n)}  # old zero entries

    def get(self, recipe_id: int) -> Nutrition | None:
        return self._items.get(recipe_id)

    def put(self, recipe_id: int, nutrition: Nutrition) -> None:
        if not is_valid(nutrition):  # never kept: asked again next time
            return
        self._items[recipe_id] = nutrition
        if self.path is not None:
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
            data = {str(k): v.model_dump() for k, v in self._items.items()}
            Path(self.path).write_text(json.dumps(data, indent=1), encoding="utf-8")


def _messages(recipes: Sequence[dict[str, Any]]) -> list:
    blocks = [
        "\n".join([f"Recipe id {r['id']}: {r['title']}", *(f"- {i}" for i in r["ingredients"])])
        for r in recipes
    ]
    return [SystemMessage(PROMPT), HumanMessage("\n\n".join(blocks))]


async def estimate_nutrition(
    model: Any,
    recipes: Sequence[dict[str, Any]],
    cache: NutritionCache,
    config: dict | None = None,
) -> dict[int, Nutrition]:
    """Nutrition per recipe (`get_recipe` dicts). One call for those not cached (none if all
    are), and one more for any the model skipped or answered with 0 kcal."""
    missing = [r for r in recipes if cache.get(r["id"]) is None]
    for _ in range(2):  # a zero or skipped estimate is asked again once
        if not missing:
            break
        structured = model.with_structured_output(NutritionEstimates, method="function_calling")
        answer = await structured.ainvoke(_messages(missing), config=config)
        if not isinstance(answer, NutritionEstimates):
            answer = NutritionEstimates.model_validate(answer)
        by_id = {e.id: e for e in answer.recipes}
        for recipe in missing:
            estimate = by_id.get(recipe["id"])
            if estimate is None:
                continue  # the model skipped it
            label = recipe.get("carbs_g")
            cache.put(  # a zero estimate isn't kept
                recipe["id"],
                Nutrition(
                    calories_kcal=estimate.calories_kcal,
                    protein_g=estimate.protein_g,
                    fat_g=estimate.fat_g,
                    carbs_g=label if label is not None else estimate.carbs_g,
                ),
            )
        missing = [r for r in missing if cache.get(r["id"]) is None]
    # still none: "not available", with the recipe's own carb label when it has one
    return {r["id"]: cache.get(r["id"]) or Nutrition(carbs_g=r.get("carbs_g")) for r in recipes}


def reuse_cached(final: FinalRecipe, cache: NutritionCache) -> FinalRecipe:
    """The card with the cached calories, protein and fat; a new estimate is cached instead."""
    cached = cache.get(final.id)
    if cached is None:
        if is_valid(final.nutrition):
            cache.put(final.id, final.nutrition)
            return final
        unavailable = final.nutrition.model_copy(  # a zero estimate: "not available"
            update={"calories_kcal": None, "protein_g": None, "fat_g": None}
        )
        return final.model_copy(update={"nutrition": unavailable})
    nutrition = final.nutrition.model_copy(
        update={
            "calories_kcal": cached.calories_kcal,
            "protein_g": cached.protein_g,
            "fat_g": cached.fat_g,
        }  # fmt: skip
    )
    return final.model_copy(update={"nutrition": nutrition})
