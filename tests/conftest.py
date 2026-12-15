import json

import pandas as pd
import pytest


def raw_row(
    row_index: int,
    title: str = "Some Recipe",
    ingredients: list[str] | str | None = None,
    directions: list[str] | str | None = None,
    ner: list[str] | str | None = None,
    source: str = "Gathered",
    link: str = "www.example.com/recipe",
) -> dict:
    """One row shaped like the raw RecipeNLG data after loading (lists still stringified)."""

    def dump(value: list[str] | str | None, default: list[str]) -> str:
        if value is None:
            value = default
        return value if isinstance(value, str) else json.dumps(value)

    return {
        "row_index": row_index,
        "title": title,
        "ingredients": dump(ingredients, ["1 c. sugar", "2 eggs", "1 c. flour"]),
        "directions": dump(directions, ["Mix everything.", "Bake 30 minutes."]),
        "link": link,
        "source": source,
        "NER": dump(ner, ["sugar", "eggs", "flour"]),
    }


@pytest.fixture
def make_raw():
    def _make(rows: list[dict]) -> pd.DataFrame:
        return pd.DataFrame(rows)

    return _make
