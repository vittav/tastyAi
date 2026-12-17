import hashlib
import json
import math
import re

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


# ---------------------------------------------------------------- recipe store


def store_recipe(
    id: int,
    title: str,
    cuisine: str = "other",
    total_time_min: int = 30,
    carb_level: str = "medium",
    diet_tags: list[str] | None = None,
    ner: list[str] | None = None,
) -> dict:
    """One row shaped like data/recipes_clean.parquet."""
    ner = ner or ["salt", "pepper", "water"]
    return {
        "id": id,
        "title": title,
        "ingredients": [f"1 c. {item}" for item in ner],
        "directions": [f"Prepare the {title.lower()}.", "Serve."],
        "ner": ner,
        "link": f"www.example.com/{id}",
        "total_time_min": total_time_min,
        "time_is_estimated": False,
        "carb_level": carb_level,
        "cuisine": cuisine,
        "diet_tags": diet_tags if diet_tags is not None else [],
    }


STORE_RECIPES = [
    store_recipe(101, "Chicken Cacciatore", "italian", 75, "low", ["gluten_free"],
                 ["chicken", "tomatoes", "onion", "oregano", "basil"]),
    store_recipe(102, "Spaghetti Marinara", "italian", 25, "high", ["vegetarian", "vegan"],
                 ["spaghetti", "tomatoes", "garlic", "basil", "sugar"]),
    store_recipe(103, "Caprese Salad", "italian", 10, "low",
                 ["vegetarian", "gluten_free"], ["mozzarella", "tomatoes", "basil", "olive oil"]),
    store_recipe(104, "Eggplant Parmigiana", "italian", 90, "medium", ["vegetarian"],
                 ["eggplant", "parmesan", "mozzarella", "bread crumbs"]),
    store_recipe(105, "Beef Tacos", "mexican", 20, "medium", ["gluten_free"],
                 ["ground beef", "corn tortillas", "salsa", "cilantro"]),
    store_recipe(106, "Black Bean Enchiladas", "mexican", 45, "high", ["vegetarian"],
                 ["black beans", "flour tortillas", "cheddar cheese", "rice"]),
    store_recipe(107, "Chicken Stir Fry", "asian", 15, "low", ["gluten_free"],
                 ["chicken", "broccoli", "ginger", "garlic"]),
    store_recipe(108, "Chocolate Chip Cookies", "american", 25, "high", ["vegetarian"],
                 ["flour", "sugar", "brown sugar", "butter", "eggs", "chocolate chips"]),
    store_recipe(109, "Lentil Curry", "indian", 40, "low", ["vegetarian", "vegan", "gluten_free"],
                 ["lentils", "coconut milk", "curry powder", "onion"]),
    store_recipe(110, "Grilled Salmon", "other", 20, "low", ["gluten_free"],
                 ["salmon", "lemon", "dill", "olive oil"]),
]  # fmt: skip


class FakeEmbedder:
    """Deterministic bag-of-words embedder: no model download, same words -> close vectors."""

    dim = 384

    def embed(self, texts: list[str]) -> list[list[float]]:
        vectors = []
        for text in texts:
            vector = [0.0] * self.dim
            for word in re.findall(r"[a-z]+", text.lower()):
                bucket = int(hashlib.md5(word.encode()).hexdigest(), 16) % self.dim
                vector[bucket] += 1.0
            norm = math.sqrt(sum(v * v for v in vector)) or 1.0
            vectors.append([v / norm for v in vector])
        return vectors


@pytest.fixture
def fake_embedder() -> FakeEmbedder:
    return FakeEmbedder()


@pytest.fixture
def memory_client():
    from qdrant_client import QdrantClient

    client = QdrantClient(":memory:")
    yield client
    client.close()


@pytest.fixture
def recipes_parquet(tmp_path):
    path = tmp_path / "recipes_clean.parquet"
    pd.DataFrame(STORE_RECIPES).to_parquet(path, index=False)
    return path


@pytest.fixture
def loaded_store(memory_client, fake_embedder, recipes_parquet):
    """A RecipeStore over an in-memory Qdrant with the 10 fixture recipes loaded."""
    from tastyai.store.load import main
    from tastyai.store.recipe_store import RecipeStore

    main(["--parquet", str(recipes_parquet)], client=memory_client, embedder=fake_embedder)
    return RecipeStore(memory_client, fake_embedder, collection="recipes")
