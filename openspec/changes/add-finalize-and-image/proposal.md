## Why
Right now choosing a recipe only confirms it. The last step of the brief's conversation is the payoff: the full recipe, structured and in the user's language, with an image of the dish. And the demo needs something better to look at than a terminal.

## What Changes
- When the user chooses, the orchestrator gets the full recipe through the MCP server and one LLM call turns it into a structured recipe in the user's language: time, ingredients, steps and an estimated nutrition per serving.
- Ingredients and steps are translated, never invented. Code checks the counts match the original.
- Carbs come from the recipe's LLM label, so they match what the search filtered on.
- One image per chosen recipe, from an OpenRouter image model, cached by recipe id.
- A Gradio web chat that shows the conversation, the recipe and the image. The terminal chat stays.

## Out of scope
- Saving chats or user preferences (memory change)
- Tracing (observability change)
- Editing or regenerating the image

## Impact
- New capability: `finalize`
- New code: `src/tastyai/agents/finalize.py`, `src/tastyai/tools/image.py`, `src/tastyai/web.py`
- Orchestrator: the choose step now finalizes
- Needs `IMAGE_MODEL` in `.env`
- New dependency: gradio
