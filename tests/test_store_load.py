"""Requirement: Load into Qdrant."""

import os
from pathlib import Path

import pandas as pd
import pytest

from tastyai.store.load import main
from tastyai.store.recipe_store import INDEXED_FIELDS, ensure_collection

from conftest import STORE_RECIPES

COLLECTION = "recipes"


def _point_ids(client) -> list[int]:
    points, _ = client.scroll(COLLECTION, limit=1000, with_payload=False)
    return sorted(p.id for p in points)


def _load(path: Path, client, embedder, *extra: str) -> None:
    main(["--parquet", str(path), *extra], client=client, embedder=embedder)


def test_everything_is_loaded(recipes_parquet, memory_client, fake_embedder) -> None:
    _load(recipes_parquet, memory_client, fake_embedder)

    assert memory_client.count(COLLECTION).count == len(STORE_RECIPES)
    assert _point_ids(memory_client) == sorted(r["id"] for r in STORE_RECIPES)


def test_payload_is_the_whole_recipe(recipes_parquet, memory_client, fake_embedder) -> None:
    _load(recipes_parquet, memory_client, fake_embedder)

    [point] = memory_client.retrieve(COLLECTION, [101], with_payload=True)
    assert point.payload == STORE_RECIPES[0]


def test_collection_uses_cosine_and_384_dims(recipes_parquet, memory_client, fake_embedder) -> None:
    _load(recipes_parquet, memory_client, fake_embedder)

    vectors = memory_client.get_collection(COLLECTION).config.params.vectors
    assert vectors.size == 384
    assert vectors.distance.value == "Cosine"


def test_rerun_without_duplicates(recipes_parquet, memory_client, fake_embedder) -> None:
    _load(recipes_parquet, memory_client, fake_embedder)
    _load(recipes_parquet, memory_client, fake_embedder)

    assert memory_client.count(COLLECTION).count == len(STORE_RECIPES)


def test_recreate_drops_and_reloads(
    tmp_path, recipes_parquet, memory_client, fake_embedder
) -> None:
    _load(recipes_parquet, memory_client, fake_embedder)
    smaller = tmp_path / "smaller.parquet"
    pd.DataFrame(STORE_RECIPES[:3]).to_parquet(smaller, index=False)

    _load(smaller, memory_client, fake_embedder)
    assert memory_client.count(COLLECTION).count == len(STORE_RECIPES)  # upsert keeps the rest

    _load(smaller, memory_client, fake_embedder, "--recreate")
    assert _point_ids(memory_client) == [101, 102, 103]


def test_batches_cover_everything(recipes_parquet, memory_client, fake_embedder) -> None:
    _load(recipes_parquet, memory_client, fake_embedder, "--batch-size", "3")

    assert memory_client.count(COLLECTION).count == len(STORE_RECIPES)


def test_missing_parquet(tmp_path, memory_client, fake_embedder) -> None:
    with pytest.raises(SystemExit) as exc:
        _load(tmp_path / "nope.parquet", memory_client, fake_embedder)

    message = str(exc.value)
    assert "nope.parquet" in message
    assert "python -m tastyai.data.pipeline" in message
    assert not memory_client.collection_exists(COLLECTION)


def test_indexed_fields() -> None:
    assert INDEXED_FIELDS == {
        "total_time_min": "integer",
        "carb_level": "keyword",
        "cuisine": "keyword",
        "diet_tags": "keyword",
    }


def _qdrant_url() -> str:
    return os.environ.get("QDRANT_URL", "http://localhost:6333")


@pytest.mark.integration
def test_payload_indexes_on_real_qdrant() -> None:
    """In-memory Qdrant ignores payload indexes, so check them against the real server."""
    from qdrant_client import QdrantClient

    client = QdrantClient(url=_qdrant_url(), timeout=2)
    try:
        client.get_collections()
    except Exception:  # noqa: BLE001 - any connection failure means "no server"
        pytest.skip(f"no Qdrant at {_qdrant_url()}")

    name = "tastyai_test_indexes"
    try:
        ensure_collection(client, name, 384, recreate=True)
        schema = client.get_collection(name).payload_schema
        assert {field: info.data_type.value for field, info in schema.items()} == INDEXED_FIELDS | {
            "title": "text",
            "ingredients": "text",
        }
    finally:
        client.delete_collection(name)
        client.close()


def test_missing_carb_label_is_read_as_none(tmp_path: Path) -> None:
    from tastyai.store.load import read_recipes

    rows = [dict(r) for r in STORE_RECIPES[:2]]
    rows[1]["carbs_g"] = None  # pandas stores it as NaN
    path = tmp_path / "r.parquet"
    pd.DataFrame(rows).to_parquet(path, index=False)

    recipes = read_recipes(path)

    assert recipes[0].carbs_g == 10.0 and recipes[1].carbs_g is None
