## Why
Search works one request at a time, but the assistant has to hold a conversation: answer in the user's language, remember what was already suggested, handle "something quicker?" or "how does the first compare to the second?", and notice when the user picks one. That's the orchestrator's job, and it's the one place the conversation state lives.

## What Changes
- A LangGraph graph that owns the conversation state: language, constraints, options shown, chosen recipe.
- Language detection with a plain function (no LLM).
- One LLM call per turn to understand the message: what the user wants (new search, refine, compare, choose, other), new constraints, and which option they mean.
- Relative requests ("quicker", "less carbs") turned into real filters by code, based on the option the user refers to.
- Comparison answered from the options already in the state, with `compare_recipes` from the MCP server.
- One LLM call to write the reply, in the user's language, using only facts from the state.
- One MCP connection per chat, shared with the search agent.
- A simple terminal chat: `python -m tastyai.chat`.

## Out of scope
- The final recipe, nutrition and image (next change). Choosing an option only confirms it for now.
- Saving conversations or user preferences between runs (memory change). State lives in memory for the chat.
- Tracing (observability change)

## Impact
- New capability: `orchestrator`
- New code: `src/tastyai/agents/orchestrator/`, `src/tastyai/chat.py`
- Search agent: can reuse an MCP connection it's given
- New dependency: langdetect
