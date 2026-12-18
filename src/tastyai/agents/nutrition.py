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


class NutritionCache:
    """Estimates by recipe id; kept in a JSON file when `path` is given."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path
        self._items: dict[int, Nutrition] = {}
        if path is not None and Path(path).exists():
            raw = json.loads(Path(path).read_text(encoding="utf-8"))
            self._items = {int(k): Nutrition.model_validate(v) for k, v in raw.items()}

    def get(self, recipe_id: int) -> Nutrition | None:
        return self._items.get(recipe_id)

    def put(self, recipe_id: int, nutrition: Nutrition) -> None:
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
    """Nutrition per recipe (`get_recipe` dicts). One call for those not cached, none if all are."""
    missing = [r for r in recipes if cache.get(r["id"]) is None]
    if missing:
        structured = model.with_structured_output(NutritionEstimates, method="function_calling")
        answer = await structured.ainvoke(_messages(missing), config=config)
        if not isinstance(answer, NutritionEstimates):
            answer = NutritionEstimates.model_validate(answer)
        by_id = {e.id: e for e in answer.recipes}
        for recipe in missing:
            estimate = by_id.get(recipe["id"])
            if estimate is None:
                continue  # the model skipped it: shown as unknown, asked again next time
            label = recipe.get("carbs_g")
            cache.put(
                recipe["id"],
                Nutrition(
                    calories_kcal=estimate.calories_kcal,
                    protein_g=estimate.protein_g,
                    fat_g=estimate.fat_g,
                    carbs_g=label if label is not None else estimate.carbs_g,
                ),
            )
    return {r["id"]: cache.get(r["id"]) or Nutrition() for r in recipes}


def reuse_cached(final: FinalRecipe, cache: NutritionCache) -> FinalRecipe:
    """The card with the cached calories, protein and fat; a new estimate is cached instead."""
    cached = cache.get(final.id)
    if cached is None:
        if final.nutrition.calories_kcal is not None:
            cache.put(final.id, final.nutrition)
        return final
    nutrition = final.nutrition.model_copy(
        update={
            "calories_kcal": cached.calories_kcal,
            "protein_g": cached.protein_g,
            "fat_g": cached.fat_g,
        }  # fmt: skip
    )
    return final.model_copy(update={"nutrition": nutrition})
