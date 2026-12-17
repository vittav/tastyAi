## Why
The clean recipes are just a parquet file right now. To find "a low-carb Italian dinner" from a message in Spanish, we need semantic search plus filters on time, carbs, cuisine and diet. Qdrant does both in one query.

## What Changes
- Embed each recipe locally with fastembed (`paraphrase-multilingual-MiniLM-L12-v2`). Free, runs on CPU, and Spanish or Portuguese queries still match English recipes.
- Load everything into a Qdrant collection `recipes`, with the full recipe as payload and indexes on the fields we filter by.
- A small `RecipeStore` class with `search` and `get`. This is what the MCP server will wrap in the next change, so the server stays thin.
- Running the loader again doesn't create duplicates.

## Out of scope
- The MCP server (next change: `add-recipe-mcp-server`)
- Reranking, hybrid search, anything fancier than vector + filters
- Embedding the full dataset

## Impact
- New capability: `recipe-store`
- New code: `src/tastyai/store/`
- Needs Qdrant running locally (Docker, port 6333)
- New dependencies: qdrant-client, fastembed
