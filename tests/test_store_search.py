"""Requirements: Search with filters, Get a full recipe."""

from unittest.mock import patch

import pytest

from tastyai.store.models import Recipe, RecipeSummary

from conftest import STORE_RECIPES


def test_returns_summaries_best_first(loaded_store) -> None:
    results = loaded_store.search("chicken tomatoes basil", limit=5)

    assert 0 < len(results) <= 5
    assert all(isinstance(r, RecipeSummary) for r in results)
    assert results[0].title == "Chicken Cacciatore"
    scores = [r.score for r in results]
    assert scores == sorted(scores, reverse=True)
    assert set(RecipeSummary.model_fields) == {
        "id", "title", "cuisine", "total_time_min", "carb_level", "diet_tags", "score",
    }  # fmt: skip


def test_limit(loaded_store) -> None:
    assert len(loaded_store.search("food", limit=3)) == 3
    assert len(loaded_store.search("food", limit=50)) == len(STORE_RECIPES)


def test_time_filter(loaded_store) -> None:
    results = loaded_store.search("dinner", max_time=30, limit=50)

    assert results
    assert all(r.total_time_min <= 30 for r in results)
    assert {r.id for r in results} == {r["id"] for r in STORE_RECIPES if r["total_time_min"] <= 30}


def test_carb_filter(loaded_store) -> None:
    results = loaded_store.search("dinner", carb_level="low", limit=50)

    assert results
    assert all(r.carb_level == "low" for r in results)


def test_carb_filter_as_a_ceiling(loaded_store) -> None:
    results = loaded_store.search("dinner", carb_level="medium", limit=50)

    assert {r.carb_level for r in results} == {"low", "medium"}
    assert len(results) == sum(r["carb_level"] != "high" for r in STORE_RECIPES)


def test_high_carb_means_no_limit(loaded_store) -> None:
    assert len(loaded_store.search("dinner", carb_level="high", limit=50)) == len(STORE_RECIPES)


def test_unknown_carb_level_is_rejected(loaded_store) -> None:
    with pytest.raises(ValueError):
        loaded_store.search("dinner", carb_level="very low")


def test_cuisine_and_diet_filters(loaded_store) -> None:
    results = loaded_store.search("dinner", cuisine="italian", diet="vegetarian", limit=50)

    assert {r.title for r in results} == {
        "Spaghetti Marinara",
        "Caprese Salad",
        "Eggplant Parmigiana",
    }
    assert all(r.cuisine == "italian" and "vegetarian" in r.diet_tags for r in results)


def test_all_filters_together(loaded_store) -> None:
    results = loaded_store.search(
        "dinner", max_time=30, carb_level="low", cuisine="italian", diet="gluten_free", limit=50
    )
    assert [r.title for r in results] == ["Caprese Salad"]


def test_nothing_matches(loaded_store) -> None:
    assert loaded_store.search("dinner", cuisine="french") == []
    assert loaded_store.search("dinner", max_time=5) == []


def test_filters_are_applied_inside_qdrant(loaded_store) -> None:
    client = loaded_store.client
    with patch.object(client, "query_points", wraps=client.query_points) as spy:
        loaded_store.search(
            "dinner", max_time=30, carb_level="medium", cuisine="italian", diet="vegan", limit=2
        )

    kwargs = spy.call_args.kwargs
    assert kwargs["limit"] == 2
    keys = {condition.key for condition in kwargs["query_filter"].must}
    assert keys == {"total_time_min", "carb_level", "cuisine", "diet_tags"}


def test_no_filters_sends_no_filter(loaded_store) -> None:
    client = loaded_store.client
    with patch.object(client, "query_points", wraps=client.query_points) as spy:
        loaded_store.search("dinner")

    assert spy.call_args.kwargs["query_filter"] is None


def test_get_existing_id(loaded_store) -> None:
    recipe = loaded_store.get(101)

    assert isinstance(recipe, Recipe)
    assert recipe.model_dump() == STORE_RECIPES[0]
    assert recipe.ingredients and recipe.directions


def test_get_unknown_id(loaded_store) -> None:
    assert loaded_store.get(999_999) is None
