"""Conversation state owned by the orchestrator, and what the understand step returns."""

from typing import Annotated, Any, Literal, TypedDict

from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages
from pydantic import BaseModel, Field, ValidationError, field_validator

from tastyai.agents.orchestrator.language import LanguageState
from tastyai.agents.search_models import Candidate, Filters, SearchRequest, SearchResult
from tastyai.data.cuisine import CUISINES
from tastyai.store.models import CarbLevel, DietTag

Intent = Literal["search", "refine", "more", "compare", "choose", "details", "other"]
RelativeChange = Literal["less_time", "less_carbs"]
ConstraintName = Literal["max_time", "carb_level", "cuisine", "diet"]
Cuisine = Literal[CUISINES]  # type: ignore[valid-type]


class Option(Candidate):
    """A recipe shown to the user (a search agent candidate)."""


class UnderstoodConstraints(BaseModel):
    max_time: int | None = Field(
        default=None, ge=1, description="Maximum total minutes, only if the user gives a number"
    )
    carb_level: CarbLevel | None = Field(
        default=None, description='"low" for low carb / keto, "medium", "high"'
    )
    cuisine: Cuisine | None = Field(
        default=None,
        description="Only if the user names a cuisine or a country, never from a dish name",
    )
    diet: DietTag | None = Field(default=None, description="Only if the user asks for one")

    @field_validator("carb_level", "cuisine", "diet", mode="wrap")
    @classmethod
    def _unknown_is_none(cls, value, handler):
        """A value outside the list (diet "meat") means no constraint, not a failed turn."""
        try:
            return handler(value)
        except ValidationError:
            return None


class Understanding(BaseModel):
    """What one user message means."""

    intent: Intent = Field(
        description="search: a new request for food. refine: change the current options "
        "(quicker, less carbs, something else like this) or add a food preference. more: "
        "more options for the same request. compare: a question about the options shown, "
        "or their nutrition. choose: the user picks one option. details: the user wants to "
        "know more about one option without choosing it yet. other: anything else."
    )
    food_request: str | None = Field(
        default=None,
        description="What the user wants to eat so far, in short English: the current food "
        "request plus every food word of this message (an ingredient, a dish, a meal), or a "
        "new one when the user changes topic. Null only when nothing about food was said yet.",
    )
    ingredients: list[str] = Field(
        default_factory=list,
        description="Ingredients the user says they have in THIS message, in English "
        '("tengo pollo y espinaca" -> ["chicken", "spinach"]). Not the main ingredient of a '
        'dish they ask for ("una cena con pollo" -> []). Empty if none.',
    )
    removed_ingredients: list[str] = Field(
        default_factory=list,
        description="Ingredients the user says they no longer have or want, in English "
        '("ya no tengo espinaca" -> ["spinach"]). Usually empty.',
    )
    nutrition: bool = Field(
        default=False,
        description="True when the user asks about the nutrition, calories, protein or fat "
        "of the options",
    )
    constraints: UnderstoodConstraints = Field(
        default_factory=UnderstoodConstraints,
        description="Only constraints stated in THIS message; leave the rest empty",
    )
    relative_changes: list[RelativeChange] = Field(
        default_factory=list,
        description='less_time for "quicker", "less time", "faster"; less_carbs for "fewer '
        'carbs", "lighter on carbs"',
    )

    @field_validator("relative_changes", mode="before")
    @classmethod
    def _changes_as_a_list(cls, value: Any) -> Any:
        """The model sometimes sends {"less_time": true} or "less_time" instead of a list."""
        if value is None:
            return []
        if isinstance(value, dict):
            return [k for k, on in value.items() if on]
        if isinstance(value, str):
            return [value]
        return value

    removed_constraints: list[ConstraintName] = Field(
        default_factory=list,
        description="Constraints the user drops in this message, e.g. carb_level for \"I don't "
        'care about carbs today", diet for "I eat meat again"',
    )
    options: list[int] = Field(
        default_factory=list,
        description="Positions (1 = first) of the shown options the user refers to, by "
        "position or by name. Empty if none. Use the number the user said even if there "
        "is no such option.",
    )


class ChatState(TypedDict, total=False):
    # kept for the whole chat
    messages: Annotated[list[AnyMessage], add_messages]
    language: str  # language_state.reply_code: the language replies are written in
    language_state: LanguageState
    constraints: Filters
    request: str  # the running food request, in English ("lunch with meat, filet mignon")
    ingredients: list[str]  # what the user has, in English, until removed or a new topic
    compared_ids: list[int]  # the options compared last (nutrition is asked about them)
    last_search: SearchRequest | None  # what the last search sent ("more" sends it again)
    latest_comparison: dict[str, Any] | None  # the last comparison, until a new search
    latest_recipe: Any  # FinalRecipe | None: the last recipe chosen
    details_id: int | None  # the option whose details were shown last
    options_shown: list[Option]
    last_options: list[Option]
    chosen_id: int | None
    choices: list[dict[str, Any]]  # every recipe chosen in this chat: {"id", "title"}
    remembered_note: str | None  # set by memory for the first reply of a new chat
    memory_upto: int  # messages already read into the user's profile
    choices_saved: int  # choices already saved into the user's profile
    # reset every turn
    understanding: Understanding | None
    search_result: SearchResult | None
    comparison: dict[str, Any] | None
    chosen: Option | None
    details: Any  # FinalRecipe | None: an option's ingredients and steps, not chosen
    final_recipe: Any  # FinalRecipe | None (finalize imports this module's neighbours)
    notes: list[str]
    reply_facts: dict[str, Any] | None
