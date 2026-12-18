"""Requirements: Build the embedding text, Embed locally."""

import pytest

from tastyai.store.embedding import EMBEDDING_DIM, MODEL_NAME, FastEmbedder, embedding_text
from tastyai.store.models import Recipe

from conftest import STORE_RECIPES, store_recipe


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


class _FakeTextEmbedding:
    """Stands in for fastembed.TextEmbedding; records how it was created."""

    calls: list[dict] = []
    cached = True

    def __init__(self, model_name: str, **kwargs) -> None:
        type(self).calls.append(kwargs)
        if kwargs.get("local_files_only") and not type(self).cached:
            raise ValueError("model not in cache")

    def embed(self, texts, batch_size=256):
        import numpy as np

        return [np.zeros(EMBEDDING_DIM) for _ in texts]


@pytest.fixture
def fake_fastembed(monkeypatch):
    import fastembed

    _FakeTextEmbedding.calls = []
    monkeypatch.setattr(fastembed, "TextEmbedding", _FakeTextEmbedding)
    return _FakeTextEmbedding


def test_model_is_created_on_first_embed_only(fake_fastembed) -> None:
    embedder = FastEmbedder()
    assert fake_fastembed.calls == []

    embedder.embed(["a"])
    embedder.embed(["b"])
    assert len(fake_fastembed.calls) == 1


def test_cached_model_is_loaded_without_network(fake_fastembed) -> None:
    fake_fastembed.cached = True
    FastEmbedder().embed(["a"])

    assert fake_fastembed.calls == [{"local_files_only": True}]


def test_missing_model_is_downloaded(fake_fastembed) -> None:
    fake_fastembed.cached = False
    vectors = FastEmbedder().embed(["a"])

    assert fake_fastembed.calls == [{"local_files_only": True}, {}]
    assert len(vectors[0]) == EMBEDDING_DIM
