"""The user profile kept between chats, and how a chat's update is merged into it (in code)."""

from pydantic import BaseModel, Field

from tastyai.agents.orchestrator.state import Cuisine
from tastyai.agents.search_models import Filters
from tastyai.store.models import CarbLevel, DietTag

MAX_CUISINES = 5
MAX_CHOICES = 10


class Choice(BaseModel):
    id: int
    title: str


class Profile(BaseModel):
    diet: DietTag | None = None
    carb_preference: CarbLevel | None = None
    prefers_quick: bool | None = None
    liked_cuisines: list[str] = Field(default_factory=list)  # most recent first
    recent_choices: list[Choice] = Field(default_factory=list)  # oldest first


class ProfileUpdate(BaseModel):
    """What the user SAID in one chat. Empty fields mean: nothing stated."""

    diet: DietTag | None = Field(
        default=None, description="Only if the user said they follow this diet"
    )
    carb_preference: CarbLevel | None = Field(
        default=None, description='"low" only if the user said they eat low carb / keto'
    )
    prefers_quick: bool | None = Field(
        default=None, description="True only if the user said they usually want quick meals"
    )
    cuisines: list[Cuisine] = Field(  # type: ignore[valid-type]
        default_factory=list, description="Cuisines the user asked for in this chat"
    )


def merge_profile(
    profile: Profile | None, update: ProfileUpdate, choices: list[Choice] = ()
) -> Profile:
    """New values replace old ones; lists are deduplicated and capped."""
    old = profile or Profile()
    cuisines = list(dict.fromkeys([*update.cuisines, *old.liked_cuisines]))[:MAX_CUISINES]
    new_ids = {c.id for c in choices}
    recent = [c for c in old.recent_choices if c.id not in new_ids] + list(
        {c.id: c for c in choices}.values()
    )
    return Profile(
        diet=update.diet or old.diet,
        carb_preference=update.carb_preference or old.carb_preference,
        prefers_quick=update.prefers_quick
        if update.prefers_quick is not None
        else old.prefers_quick,
        liked_cuisines=cuisines,
        recent_choices=recent[-MAX_CHOICES:],
    )


def profile_defaults(profile: Profile | None) -> Filters:
    """The chat's default constraints: the saved diet and carb preference."""
    if profile is None:
        return Filters()
    return Filters(diet=profile.diet, carb_level=profile.carb_preference)


def remembered_note(profile: Profile | None) -> str | None:
    """A note for the first reply, or None when there's nothing to apply."""
    if profile is None or (profile.diet is None and profile.carb_preference is None):
        return None
    parts = []
    if profile.diet:
        parts.append(f"diet {profile.diet.replace('_', '-')}")
    if profile.carb_preference:
        parts.append(f"{profile.carb_preference} carb")
    return (
        f"Remembered from earlier chats and applied as filters: {' and '.join(parts)}. "
        "Open the reply with one short sentence saying you remembered this from earlier chats "
        "and that they can change it."
    )
