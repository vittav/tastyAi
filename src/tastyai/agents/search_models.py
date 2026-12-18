"""Input and output of the search agent."""

from typing import Literal

from pydantic import BaseModel, Field

from tastyai.store.models import CarbLevel, DietTag

LoosenedFilter = Literal["cuisine", "max_time", "carb_level"]


class Filters(BaseModel):
    """Search filters. None means "no limit"."""

    max_time: int | None = Field(default=None, ge=1, description="Maximum total time, minutes")
    carb_level: CarbLevel | None = Field(default=None, description="Carb ceiling")
    cuisine: str | None = None
    diet: DietTag | None = None


class SearchRequest(BaseModel):
    request: str = Field(description="What the user asked for, in any language")
    constraints: Filters = Field(default_factory=Filters)
    exclude_ids: list[int] = Field(default_factory=list, description="Options already shown")
    ingredients: list[str] = Field(
        default_factory=list, description="Ingredients the user has, in English"
    )


class Candidate(BaseModel):
    id: int
    title: str
    total_time_min: int
    carb_level: CarbLevel
    diet_tags: list[DietTag] = Field(default_factory=list)
    reason: str = Field(description="One line, in English, on why it fits")
    used_ingredients: list[str] = Field(
        default_factory=list, description="The user's listed ingredients this recipe uses"
    )
    missing_ingredients: list[str] = Field(
        default_factory=list, description="The user's listed ingredients it doesn't use"
    )


class SearchResult(BaseModel):
    candidates: list[Candidate] = Field(max_length=3)
    filters_used: Filters
    loosened: list[LoosenedFilter]
    searches: int
    note: str | None = Field(default=None, description="Set when nothing fit well")


class CandidatePick(BaseModel):
    """What the model hands in for each candidate; the rest comes from the search results."""

    id: int = Field(description="Recipe id from a search result")
    reason: str = Field(description="One line, in English, on why it fits the request")
