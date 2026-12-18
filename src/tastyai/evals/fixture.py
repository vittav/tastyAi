"""The small recipe set the eval suite runs on in CI: ~300 recipes picked from the cleaned
sample so every eval case has something (and the "nothing fits" case has nothing).

Make it again with: python -m tastyai.evals.fixture
"""

import sys
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from pathlib import Path
from typing import Any

import pandas as pd

SOURCE = Path("data") / "recipes_clean.parquet"
FIXTURE = Path("evals") / "fixtures" / "recipes.parquet"
SEED = 7


def _has(df: pd.DataFrame, *words: str) -> pd.Series:
    text = df.title.str.lower() + " " + df.ner.map(lambda items: " ".join(items).lower())
    return text.str.contains("|".join(words), regex=True)


def _diet(df: pd.DataFrame, tag: str) -> pd.Series:
    return df.diet_tags.map(lambda tags: tag in tags)


def pick(df: pd.DataFrame) -> pd.DataFrame:
    """Groups of recipes, one or more per eval case, plus a random rest."""
    groups = [
        (df.cuisine.eq("italian") & df.carb_level.eq("low"), 45),  # brief, comparison
        (
            df.cuisine.eq("italian")
            & _has(df, "pasta", "spaghetti", "penne")
            & _diet(df, "vegetarian"),
            30,
        ),  # noqa: E501
        (_has(df, "chicken"), 45),  # Portuguese, less-carbs refine
        (_has(df, "chicken") & df.carb_level.eq("low"), 20),
        (_has(df, "salmon", "shrimp", "fish"), 25),  # English
        (_has(df, "mushroom") & _diet(df, "vegetarian"), 25),  # vegetarian (German)
        (df.cuisine.eq("mexican"), 25),
        (_has(df, "beef"), 20),
    ]
    picked = []
    for mask, count in groups:
        rows = df[mask & ~df.id.isin([i for p in picked for i in p.id])]
        picked.append(rows.sample(min(count, len(rows)), random_state=SEED))
    rest = df[~df.id.isin(pd.concat(picked).id)]
    picked.append(rest.sample(300 - sum(len(p) for p in picked), random_state=SEED))
    out = pd.concat(picked)
    # "nothing fits": no raw fish dish that is vegan
    out = out[~(_has(out, "tartare", "tartar", "carpaccio") & _diet(out, "vegan"))]
    return out.sort_values("id").reset_index(drop=True)


def in_memory_opener(store: Any) -> Callable[[], AbstractAsyncContextManager[dict[str, Any]]]:
    """Opens the Recipe DB MCP server in this process, over `store`: the same tools a chat gets
    from the real server, with no subprocess and no Qdrant server."""
    from langchain_mcp_adapters.tools import load_mcp_tools
    from mcp.shared.memory import create_connected_server_and_client_session

    from tastyai.mcp_server.server import build_server

    @asynccontextmanager
    async def open_tools() -> AsyncIterator[dict[str, Any]]:
        async with create_connected_server_and_client_session(build_server(store)) as session:
            yield {tool.name: tool for tool in await load_mcp_tools(session)}

    return open_tools


@asynccontextmanager
async def open_fixture_store(path: Path = FIXTURE, embedder: Any = None) -> AsyncIterator[Any]:
    """The fixture recipes embedded into an in-memory Qdrant (no server needed)."""
    from qdrant_client import QdrantClient

    from tastyai.store.embedding import FastEmbedder
    from tastyai.store.load import collection_name
    from tastyai.store.load import main as load
    from tastyai.store.recipe_store import RecipeStore

    if not Path(path).exists():
        raise FileNotFoundError(f"{path} not found: run python -m tastyai.evals.fixture")
    client = QdrantClient(":memory:")
    embedder = embedder or FastEmbedder()
    collection = collection_name()
    load(["--parquet", str(path)], client=client, embedder=embedder)
    try:
        yield RecipeStore(client, embedder, collection=collection)
    finally:
        client.close()


def main(argv: list[str] | None = None) -> None:
    if not SOURCE.exists():
        sys.exit(f"{SOURCE} not found: run the data pipeline first")
    out = pick(pd.read_parquet(SOURCE))
    FIXTURE.parent.mkdir(parents=True, exist_ok=True)
    out.to_parquet(FIXTURE, index=False)
    print(f"{len(out)} recipes -> {FIXTURE} ({FIXTURE.stat().st_size / 1024:.0f} KB)")
    print(out.cuisine.value_counts().to_dict(), out.carb_level.value_counts().to_dict())


if __name__ == "__main__":
    main()
