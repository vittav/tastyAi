"""Run the Recipe DB MCP server over stdio: python -m tastyai.mcp_server

Needs Qdrant with the `recipes` collection loaded (python -m tastyai.store.load).
Nothing may be printed to stdout here: stdout is the MCP channel.
"""

from qdrant_client import QdrantClient

from tastyai.mcp_server.server import build_server
from tastyai.store.embedding import FastEmbedder
from tastyai.store.load import collection_name, qdrant_url
from tastyai.store.recipe_store import RecipeStore, ensure_title_index


def main() -> None:
    client, collection = QdrantClient(url=qdrant_url()), collection_name()
    ensure_title_index(client, collection)  # once per collection; the 30k recipes stay as they are
    store = RecipeStore(client, FastEmbedder(), collection)
    build_server(store).run(transport="stdio")


if __name__ == "__main__":
    main()
