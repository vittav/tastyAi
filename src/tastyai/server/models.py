"""What the chat API takes and returns. Every turn returns only the parts it produced."""

from typing import Any, Literal

from pydantic import BaseModel, Field

from tastyai.agents.finalize import Nutrition
from tastyai.store.models import CarbLevel, DietTag


class ChatRequest(BaseModel):
    user: str = Field(min_length=1, max_length=60, description="The user's name")
    thread_id: str | None = Field(default=None, max_length=64, description="None: a new chat")
    message: str = Field(min_length=1, max_length=2000)


class OptionOut(BaseModel):
    id: int
    title: str
    total_time_min: int
    carb_level: CarbLevel
    carbs_g: float | None  # per serving, from the recipe's label
    diet_tags: list[DietTag]
    used_ingredients: list[str]
    missing_ingredients: list[str]
    reason: str


class ComparedRecipe(BaseModel):
    id: int
    title: str | None = None
    status: str | None = None  # "not found"
    total_time_min: int | None = None
    carb_level: CarbLevel | None = None
    carbs_g: float | None = None
    n_ingredients: int | None = None
    n_steps: int | None = None
    diet_tags: list[str] | None = None
    ingredients_used: list[str] | None = None  # only when the user listed ingredients
    nutrition: Nutrition | None = None  # only when asked for


class ComparisonOut(BaseModel):
    recipes: list[ComparedRecipe]
    ingredients: list[str] | None = None  # what the user listed


class RecipeCard(BaseModel):
    id: int
    language: str
    title: str
    description: str
    total_time_min: int
    time_is_estimated: bool
    carb_level: CarbLevel | None = None
    carbs_g: float | None = None
    diet_tags: list[DietTag] = Field(default_factory=list)
    ingredients: list[str]
    steps: list[str]
    nutrition: Nutrition  # always marked as estimated
    translated: bool
    image_url: str | None = None  # served by this API; None for details or when it failed
    image_error: str | None = None


class Tokens(BaseModel):
    input: int = 0
    output: int = 0
    total: int = 0


class Metrics(BaseModel):
    intent: str | None = None
    latency_ms: int
    tokens: Tokens
    cost_usd: float  # LLM calls of the turn plus a new image
    trace_id: str | None = None
    trace_url: str | None = None
    error: str | None = None


class ChatResponse(BaseModel):
    thread_id: str
    language: str
    reply: str
    options: list[OptionOut] | None = None
    comparison: ComparisonOut | None = None
    details: RecipeCard | None = None
    recipe: RecipeCard | None = None
    remembered: dict[str, Any] | None = None  # the profile's defaults applied this turn
    metrics: Metrics


class MessageOut(BaseModel):
    role: Literal["user", "assistant"]
    text: str


class ThreadOut(BaseModel):
    thread_id: str
    language: str
    messages: list[MessageOut]
    options: list[OptionOut]
    comparison: ComparisonOut | None = None
    recipe: RecipeCard | None = None


class ProfileOut(BaseModel):
    user: str
    profile: dict[str, Any] | None
