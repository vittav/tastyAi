## 1. Tests first
- [x] 1.1 Fixture: in-memory Qdrant with the hand-made recipes and the fake embedder, server built on top of it
- [x] 1.2 Tests that call the tools through an in-process MCP client, one per scenario
- [x] 1.3 Run them and see them fail

## 2. Implementation
- [x] 2.1 Server module that takes a `RecipeStore`, so tests can pass their own
- [x] 2.2 `search_recipes`
- [x] 2.3 `get_recipe`
- [x] 2.4 `compare_recipes`
- [x] 2.5 Entry point `python -m tastyai.mcp_server` using the real store

## 3. Check
- [x] 3.1 All tests pass
- [x] 3.2 Open the server in the MCP Inspector (`npx @modelcontextprotocol/inspector`), call each tool once with real data and log anything weird in the README
