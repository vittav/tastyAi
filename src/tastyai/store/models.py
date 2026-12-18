"""Recipe shapes stored in and returned by the recipe store."""

from typing import Literal

from pydantic import BaseModel

CarbLevel = Literal["low", "medium", "high"]
DietTag = Literal["vegetarian", "vegan", "gluten_free"]


class Recipe(BaseModel):
    """A full recipe: one row of data/recipes_clean.parquet, stored as the Qdrant payload."""

    id: int
    title: str
    ingredients: list[str]
    directions: list[str]
    ner: list[str]
    link: str
    total_time_min: int
    time_is_estimated: bool
    carb_level: CarbLevel
    cuisine: str
    diet_tags: list[DietTag]
    carbs_g: float | None = None  # LLM estimate per serving; None when labeled by the rules


class RecipeSummary(BaseModel):
    """What a search returns: enough to pick from, without ingredients or directions."""

    id: int
    title: str
    cuisine: str
    total_time_min: int
    carb_level: CarbLevel
    diet_tags: list[DietTag]
    score: float
    # Only when the search listed ingredients: which of them the recipe uses, which it doesn't.
    used_ingredients: list[str] | None = None
    missing_ingredients: list[str] | None = None
