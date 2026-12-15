# Project Context
 
## Purpose
TastyAI is a meal recommendation assistant you can talk to in any language. You say what you feel like eating, it suggests 2-3 recipes, you can ask follow-ups ("something quicker?", "which one has less carbs?") and when you pick one it gives you the full recipe and an image of the dish. Final exercise of the AI Engineer course.
 
## Tech Stack
- Python 3.12 + uv, ruff
- LangGraph for the agents
- FastMCP for the recipe database server
- Qdrant (Docker) for vector search
- fastembed with `paraphrase-multilingual-MiniLM-L12-v2` for embeddings
- OpenRouter for the LLM and image calls
- Langfuse (self-hosted) for traces and evals
- pytest
 
## Project Conventions
 
### Code Style
- Type hints, Pydantic for anything structured
- Code under `src/tastyai/`, one folder per piece (data, store, mcp_server, agents, memory, evals)
- Config in `.env`, never committed
 
### Architecture Patterns
- The orchestrator owns the conversation state (language, constraints, current options, chosen recipe). Nothing else keeps state.
- Only make something an agent if it needs to loop. Right now that's the orchestrator and the recipe search agent. The rest are functions or single LLM calls.
- All recipe data goes through the MCP server. Agents don't call Qdrant directly.
- Comparing recipes is just part of the conversation, not a separate feature.
 
### Testing Strategy
- Each scenario in a spec becomes a pytest test, written before the code.
- LLM stuff gets tested on structure and constraints, not exact wording.
- Evals (deterministic + LLM-as-judge) come later, in their own change.
 
### Git Workflow
- Commit the spec first, then the implementation.
- If the code shows a spec was wrong, fix the spec in its own commit.
 
## Domain Context
- Dataset is RecipeNLG (`Mahimas/recipenlg`): ~2.2M recipes with title, ingredients, directions, source and NER (ingredient names).
- It has no cooking time, nutrition or cuisine, so we derive them with simple rules: time from the directions text, carb level from the ingredients, cuisine and diet from keywords. Nutrition is estimated by the LLM only for the final recipe and shown as an estimate.
- We only embed a cleaned sample (~30k), not the whole thing.
- Recipes are in English; answers get translated to the user's language.
 
## Important Constraints
- OpenRouter budget is small: cheap models, local embeddings, one image per final recipe.
- 2 days to deliver.
- Everything has to show up in Langfuse traces.
 
## External Dependencies
- Hugging Face (dataset + embedding model download)
- OpenRouter
- Qdrant and Langfuse, both local in Docker
 