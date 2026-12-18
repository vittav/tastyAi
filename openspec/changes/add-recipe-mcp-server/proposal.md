## Why
The agents need a way to reach the recipes, and I want it to be one single door. Putting the store behind an MCP server means the search agent and the finalize step use the same tools, I can test the tools on their own (and poke at them with the MCP Inspector), and the data source could change without touching the agents.

## What Changes
- A FastMCP server that wraps `RecipeStore` with three tools: `search_recipes`, `get_recipe` and `compare_recipes`.
- Clear tool descriptions, since an LLM reads them to decide how to call the tools.
- Errors come back as messages the agent can read and react to, not crashes.
- Runs over stdio with `python -m tastyai.mcp_server`.

## Out of scope
- The search agent (next change)
- Running the server over HTTP or deploying it
- Any logic beyond what the store already does

## Impact
- New capability: `recipe-mcp-server`
- New code: `src/tastyai/mcp_server/`
- New dependency: mcp
