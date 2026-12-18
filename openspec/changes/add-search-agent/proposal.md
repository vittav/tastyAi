## Why
The store and the MCP tools can search, but someone has to decide how to search. Words like "quick" mean nothing to the embeddings, similarity scores can't tell good from bad matches, and Spanish queries return worse results than English ones. This is the one part of the system that has to look at its own results and try again, so it's the agent.

## What Changes
- A LangGraph ReAct agent that uses the MCP tools through langchain-mcp-adapters, with a cheap OpenRouter model.
- It always searches in English, whatever language the request is in.
- It turns words like "quick" into a time filter.
- It checks the results against the request, skips obvious misfits, and loosens filters in a fixed order if there aren't enough, with at most 3 searches.
- It returns 2-3 candidates as structured output, and only ids that really came from a search.
- CLI: `python -m tastyai.agents.search_agent "<request>"`.

## Out of scope
- Talking to the user, translation of answers, comparisons (orchestrator)
- The final recipe and image
- Memory

## Impact
- New capability: `search-agent`
- New code: `src/tastyai/agents/search_agent.py` and its prompt
- Needs `OPENROUTER_API_KEY` and `OPENROUTER_MODEL`
- New dependencies: langgraph, langchain-openai, langchain-mcp-adapters
