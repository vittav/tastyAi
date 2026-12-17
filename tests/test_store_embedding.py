"""Requirements: Build the embedding text, Embed locally."""

import pytest
from conftest import STORE_RECIPES, store_recipe
from tastyai.store.embedding import EMBEDDING_DIM, MODEL_NAME, FastEmbedder, embedding_text
from tastyai.store.models import Recipe


def _recipe(**overrides) -> Recipe:
    return Recipe(**{**store_recipe(1, "Chicken Cacciatore"), **overrides})


def test_known_cuisine() -> None:
    recipe = _recipe(cuisine="italian", ner=["chicken", "tomatoes", "onion"])
    assert embedding_text(recipe) == "Chicken Cacciatore. Italian. chicken, tomatoes, onion"


def test_other_cuisine_is_left_out() -> None:
    recipe = _recipe(cuisine="other", ner=["chicken", "tomatoes", "onion"])
    assert embedding_text(recipe) == "Chicken Cacciatore. chicken, tomatoes, onion"


def test_long_ingredient_list_uses_first_12() -> None:
    ner = [f"item{i}" for i in range(20)]
    text = embedding_text(_recipe(cuisine="mediterranean", ner=ner))

    assert text == "Chicken Cacciatore. Mediterranean. " + ", ".join(ner[:12])
    assert "item12" not in text


def test_directions_are_not_embedded() -> None:
    recipe = _recipe(directions=["Unmistakable direction text.", "More."])
    assert "Unmistakable" not in embedding_text(recipe)


def test_real_model_settings() -> None:
    assert MODEL_NAME == "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
    assert EMBEDDING_DIM == 384


@pytest.mark.integration
def test_multilingual_match(memory_client) -> None:
    from tastyai.store.recipe_store import RecipeStore, ensure_collection, load_recipes

    embedder = FastEmbedder()
    by_title = {r["title"]: r for r in STORE_RECIPES}
    recipes = [
        Recipe(**by_title["Chicken Cacciatore"]),
        Recipe(**by_title["Chocolate Chip Cookies"]),
    ]
    ensure_collection(memory_client, "recipes", embedder.dim)
    load_recipes(memory_client, embedder, recipes, "recipes")

    results = RecipeStore(memory_client, embedder, "recipes").search("pollo a la cazadora")

    assert [r.title for r in results][0] == "Chicken Cacciatore"
    assert len(embedder.embed(["hola"])[0]) == EMBEDDING_DIM
