"""Requirement: Sample and save."""

import math

import pandas as pd
import pytest

from tastyai.data.pipeline import OUTPUT_COLUMNS, print_report, run_pipeline
from tastyai.data.sample import sample_recipes

from conftest import raw_row


def _pool(n_known: int, n_other: int) -> pd.DataFrame:
    cuisines = ["italian"] * n_known + ["other"] * n_other
    return pd.DataFrame({"id": range(len(cuisines)), "cuisine": cuisines})


def _raw(n: int, make_raw) -> pd.DataFrame:
    rows = []
    for i in range(n):
        if i % 2:
            rows.append(
                raw_row(i, title=f"Spaghetti Number {i}", ner=["spaghetti", "basil", "salt"])
            )
        else:
            rows.append(raw_row(i, title=f"Plain Dish {i}", ner=["salt", "water", "pepper"]))
    return make_raw(rows)


def test_same_result_every_run(make_raw) -> None:
    raw = _raw(200, make_raw)

    first = run_pipeline(raw, sample_size=50, seed=42)
    second = run_pipeline(raw, sample_size=50, seed=42)

    assert first.recipes["id"].tolist() == second.recipes["id"].tolist()


def test_sample_is_reproducible_but_depends_on_seed() -> None:
    pool = _pool(300, 300)

    assert (
        sample_recipes(pool, 60, seed=1).recipes["id"].tolist()
        == sample_recipes(pool, 60, seed=1).recipes["id"].tolist()
    )
    assert (
        sample_recipes(pool, 60, seed=1).recipes["id"].tolist()
        != sample_recipes(pool, 60, seed=2).recipes["id"].tolist()
    )


@pytest.mark.parametrize("n", [30, 31, 32])
def test_two_thirds_known_cuisines(n: int) -> None:
    result = sample_recipes(_pool(100, 100), n, seed=0)

    known = (result.recipes["cuisine"] != "other").sum()
    assert len(result.recipes) == n
    assert known == math.ceil(2 * n / 3)
    assert result.topped_up_other == 0
    assert result.topped_up_known == 0


def test_known_group_runs_short() -> None:
    result = sample_recipes(_pool(5, 100), 30, seed=0)

    assert len(result.recipes) == 30
    assert (result.recipes["cuisine"] != "other").sum() == 5
    assert result.topped_up_other == 15  # wanted 10 other, took 25


def test_other_group_runs_short() -> None:
    result = sample_recipes(_pool(100, 2), 30, seed=0)

    assert len(result.recipes) == 30
    assert (result.recipes["cuisine"] == "other").sum() == 2
    assert result.topped_up_known == 8  # wanted 20 known, took 28


def test_fewer_recipes_than_sample_size() -> None:
    result = sample_recipes(_pool(4, 3), 30, seed=0)

    assert len(result.recipes) == 7
    assert result.short_by == 23


def test_report(make_raw, capsys) -> None:
    result = run_pipeline(_raw(20, make_raw), sample_size=100, seed=0)

    print_report(result)
    out = capsys.readouterr().out

    for step in ["loaded", "parsed", "not_thin", "deduped", "sampled"]:
        assert step in out
    for label in ["carb_level", "cuisine", "time_is_estimated", "low", "italian", "other"]:
        assert label in out
    assert "fewer recipes" in out.lower()


def test_output_columns(make_raw) -> None:
    result = run_pipeline(_raw(20, make_raw), sample_size=10, seed=0)

    assert list(result.recipes.columns) == OUTPUT_COLUMNS
    assert OUTPUT_COLUMNS == [
        "id",
        "title",
        "ingredients",
        "directions",
        "ner",
        "link",
        "total_time_min",
        "time_is_estimated",
        "carb_level",
        "cuisine",
        "diet_tags",
    ]
