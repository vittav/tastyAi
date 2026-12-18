"""Load data/recipes_clean.parquet into Qdrant.

Usage: python -m tastyai.store.load [--recreate]
"""

import argparse
import os
import time
from pathlib import Path

import pandas as pd
from qdrant_client import QdrantClient

from tastyai.data.pipeline import OUTPUT_PATH
from tastyai.store.embedding import Embedder, FastEmbedder
from tastyai.store.models import Recipe
from tastyai.store.recipe_store import (
    DEFAULT_BATCH_SIZE,
    DEFAULT_COLLECTION,
    ensure_collection,
    load_recipes,
)

LIST_COLUMNS = ("ingredients", "directions", "ner", "diet_tags")


def qdrant_url() -> str:
    return os.environ.get("QDRANT_URL", "http://localhost:6333")


def collection_name() -> str:
    return os.environ.get("QDRANT_COLLECTION", DEFAULT_COLLECTION)


def read_recipes(path: Path) -> list[Recipe]:
    if not path.exists():
        raise SystemExit(
            f"{path} not found. Run the data pipeline first: "
            "python -m tastyai.data.pipeline --sample-size 30000"
        )
    df = pd.read_parquet(path)
    for column in LIST_COLUMNS:
        df[column] = df[column].map(list)  # Parquet lists come back as numpy arrays
    if "carbs_g" in df:  # NaN (no LLM label) is not valid JSON: make it None
        df["carbs_g"] = df["carbs_g"].astype(object).where(df["carbs_g"].notna(), None)
    return [Recipe.model_validate(row) for row in df.to_dict(orient="records")]


def _print_progress(done: int, total: int) -> None:
    print(f"\r  {done:,}/{total:,} recipes", end="" if done < total else "\n", flush=True)


def main(
    argv: list[str] | None = None,
    client: QdrantClient | None = None,
    embedder: Embedder | None = None,
) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--recreate", action="store_true", help="drop the collection first")
    parser.add_argument("--parquet", type=Path, default=OUTPUT_PATH)
    parser.add_argument("--batch-size", type=int, default=DEFAULT_BATCH_SIZE)
    args = parser.parse_args(argv)

    recipes = read_recipes(args.parquet)
    collection = collection_name()
    client = client or QdrantClient(url=qdrant_url())
    embedder = embedder or FastEmbedder()

    started = time.perf_counter()
    ensure_collection(client, collection, embedder.dim, recreate=args.recreate)
    print(f"Loading {len(recipes):,} recipes into '{collection}'")
    load_recipes(
        client, embedder, recipes, collection, batch_size=args.batch_size, progress=_print_progress
    )
    count = client.count(collection).count
    print(f"Done in {time.perf_counter() - started:.0f}s. Collection has {count:,} points.")


if __name__ == "__main__":
    main()
