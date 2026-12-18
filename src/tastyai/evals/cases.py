"""Eval cases: scripted conversations in evals/cases/*.yaml, checked when the suite starts."""

import re
from collections.abc import Sequence
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from tastyai.agents.orchestrator.language import SUPPORTED
from tastyai.agents.search_models import Filters

CASES_DIR = Path("evals") / "cases"
PLACEHOLDER = re.compile(r"\{option(\d)\}")


class CaseError(Exception):
    """A case file that can't be used: the suite stops before calling any model."""


class Expect(BaseModel):
    """What to check on a turn, beyond the checks that always apply."""

    model_config = ConfigDict(extra="forbid")

    options: Literal["new", "none"] | None = Field(
        default=None, description="new: new candidates are shown; none: no candidates this turn"
    )
    refine: bool = Field(default=False, description="new options mustn't repeat shown ones")
    compare: bool = Field(default=False, description="a comparison, without a new search")
    final: bool = Field(default=False, description="a final recipe is delivered")
    details: bool = Field(
        default=False, description="a recipe's details are shown, and none is chosen"
    )
    constraints: Filters = Field(
        default_factory=Filters, description="constraints that must be in force after the turn"
    )
    ingredients: list[str] | None = Field(
        default=None, description="ingredients that must be listed after the turn (English)"
    )
    nutrition: bool = Field(
        default=False, description="the comparison has nutrition for every compared recipe"
    )


class CaseTurn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    say: str = Field(min_length=1, description="{option1}, {option2}… = titles shown so far")
    expect: Expect = Field(default_factory=Expect)


class Case(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    description: str = ""
    language: Literal[tuple(SUPPORTED)]  # type: ignore[valid-type]
    turns: list[CaseTurn] = Field(min_length=1)


def load_case(path: Path) -> Case:
    try:
        data: Any = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as error:
        raise CaseError(f"{path.name}: not valid YAML ({error})") from error
    try:
        return Case.model_validate(data)
    except ValidationError as error:
        problems = "; ".join(
            f"{'.'.join(str(p) for p in e['loc']) or 'file'}: {e['msg']}" for e in error.errors()
        )
        raise CaseError(f"{path.name}: {problems}") from error


def load_cases(directory: Path = CASES_DIR) -> list[Case]:
    """Every case file, sorted by name; the first malformed one stops everything."""
    paths = sorted(Path(directory).glob("*.yaml"))
    if not paths:
        raise CaseError(f"no case files in {directory}")
    cases = [load_case(path) for path in paths]
    names = [c.name for c in cases]
    if len(set(names)) != len(names):
        raise CaseError(f"two cases have the same name: {names}")
    return cases


def fill_message(say: str, options: Sequence[Any]) -> str:
    """Puts the titles of the options shown so far into the message."""

    def title(match: re.Match) -> str:
        number = int(match.group(1))
        if number > len(options):
            raise CaseError(f"{{option{number}}} used but only {len(options)} options shown")
        return options[number - 1].title

    return PLACEHOLDER.sub(title, say)
