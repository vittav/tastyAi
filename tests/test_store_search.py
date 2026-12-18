"""Requirements: Search with filters, Get a full recipe."""

import re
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


# ---------------------------------------------------------------- Requirement: Title keyword match

FILET_BACON = 201  # low carb
FILET_GRILLED = 202  # high carb


class BlindEmbedder:
    """Like the real model with "filet mignon": the phrase means nothing, it reads as sweets."""

    def __init__(self, inner) -> None:
        self.inner, self.dim = inner, inner.dim

    def embed(self, texts: list[str]) -> list[list[float]]:
        swapped = [re.sub(r"(?i)filet mignon", "chocolate chip cookies", t) for t in texts]
        return self.inner.embed(swapped)


@pytest.fixture
def filet_store(loaded_store):
    from tastyai.store.recipe_store import RecipeStore, load_recipes

    from conftest import store_recipe

    filets = [
        store_recipe(FILET_BACON, "Filet Mignon With Bacon Cream Sauce", "other", 40, "low",
                     ner=["beef tenderloin", "bacon", "cream"]),
        store_recipe(FILET_GRILLED, "Grilled Filet Mignon", "american", 30, "high",
                     ner=["beef tenderloin", "potatoes", "bread"]),
    ]  # fmt: skip
    load_recipes(
        loaded_store.client,
        loaded_store.embedder,
        [Recipe(**r) for r in filets],
        loaded_store.collection,
    )
    blind = BlindEmbedder(loaded_store.embedder)
    return RecipeStore(loaded_store.client, blind, collection=loaded_store.collection)


def test_dish_the_embeddings_dont_know(filet_store) -> None:
    semantic = filet_store.client.query_points(
        filet_store.collection, query=filet_store.embedder.embed(["filet mignon"])[0], limit=3
    )
    assert semantic.points[0].id == 108  # the embeddings alone find cookies

    results = filet_store.search("filet mignon", limit=5)

    assert {r.id for r in results[:2]} == {FILET_BACON, FILET_GRILLED}
    assert len(results) == 5  # the semantic results fill the rest
    assert len({r.id for r in results}) == 5  # no recipe twice


def test_title_match_ignores_meal_words_and_articles(filet_store) -> None:
    results = filet_store.search("a filet mignon for lunch", limit=3)
    assert {r.id for r in results[:2]} == {FILET_BACON, FILET_GRILLED}


def test_title_filters_still_apply(filet_store) -> None:
    results = filet_store.search("filet mignon", carb_level="low", limit=5)

    assert results[0].id == FILET_BACON
    assert FILET_GRILLED not in {r.id for r in results}
    assert all(r.carb_level == "low" for r in results)


def test_no_title_match(filet_store) -> None:
    query = "chicken tomatoes basil"
    [vector] = filet_store.embedder.embed([query])
    semantic = filet_store.client.query_points(filet_store.collection, query=vector, limit=5)

    results = filet_store.search(query, limit=5)

    assert [r.id for r in results] == [p.id for p in semantic.points]


def test_title_words() -> None:
    from tastyai.store.recipe_store import title_words

    assert title_words("Filet mignon") == ["filet", "mignon"]
    assert title_words("a filet mignon for lunch") == ["filet", "mignon"]
    assert title_words("dinner") == []


def test_title_index_is_added_to_an_existing_collection() -> None:
    from unittest.mock import MagicMock

    from qdrant_client import models

    from tastyai.store.recipe_store import ensure_title_index

    client = MagicMock()
    client.get_collection.return_value.payload_schema = {"cuisine": object()}
    ensure_title_index(client, "recipes")

    kwargs = client.create_payload_index.call_args.kwargs
    assert kwargs["field_name"] == "title"
    assert isinstance(kwargs["field_schema"], models.TextIndexParams)
    client.upsert.assert_not_called()  # nothing re-embedded

    client.reset_mock()
    client.get_collection.return_value.payload_schema = {"title": object()}
    ensure_title_index(client, "recipes")
    client.create_payload_index.assert_not_called()


def test_new_collections_get_the_title_index() -> None:
    from unittest.mock import MagicMock

    from tastyai.store.recipe_store import ensure_collection

    client = MagicMock()
    client.collection_exists.return_value = False
    client.get_collection.return_value.payload_schema = {}
    ensure_collection(client, "recipes", 384)

    fields = [c.kwargs["field_name"] for c in client.create_payload_index.call_args_list]
    assert "title" in fields
