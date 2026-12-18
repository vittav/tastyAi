## 1. Tests first
- [ ] 1.1 Fixture: in-memory Qdrant with the hand-made recipes and the fake embedder, server built on top of it
- [ ] 1.2 Tests that call the tools through an in-process MCP client, one per scenario
- [ ] 1.3 Run them and see them fail

## 2. Implementation
- [ ] 2.1 Server module that takes a `RecipeStore`, so tests can pass their own
- [ ] 2.2 `search_recipes`
- [ ] 2.3 `get_recipe`
- [ ] 2.4 `compare_recipes`
- [ ] 2.5 Entry point `python -m tastyai.mcp_server` using the real store

## 3. Check
- [ ] 3.1 All tests pass
- [ ] 3.2 Open the server in the MCP Inspector (`npx @modelcontextprotocol/inspector`), call each tool once with real data and log anything weird in the README
