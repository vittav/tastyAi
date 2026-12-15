# TastyAI

A meal recommendation assistant you can talk to in any language

You tell it what you want to eat, it suggests 2-3 recipes, you can keep asking things like "something quicker?" or "which one has less carbs?", and when you pick one you get the full recipe and an image of the dish, all in your language.

## Architecture

```mermaid
flowchart TD
    U[User] --> O

    subgraph Core
        O[Orchestrator agent<br/>keeps the state, routes, compares]
        M[(Memory<br/>per conversation + per user)]
        O <--> M
    end

    O --> L[Detect language<br/>plain function]
    O --> C[Extract constraints<br/>one LLM call]
    O --> S[Recipe search agent<br/>loops up to 3 times]
    O --> F[Finalize recipe<br/>translate, format, nutrition]

    S --> MCP[Recipe DB MCP server<br/>search / get / compare]
    F --> MCP
    F --> I[Image tool]
    MCP --> Q[(Qdrant<br/>~30k recipes)]
    P[Data pipeline<br/>clean, add fields, embed] --> Q

    O -.traces.-> LF[Langfuse]
```

What each piece is and why:

| Piece | What it is | Why |
|---|---|---|
| Orchestrator | Agent | Keeps the conversation state and decides what to do each turn (search, compare or finalize). |
| Recipe search | Agent | The one that really needs to loop: it searches, checks if the results fit, changes the filters and tries again. |
| Recipe DB | MCP server | Only way to reach the data. Search and finalize both use it, and I can test it on its own. |
| Language detection | Function | No need to spend an LLM call on this. |
| Constraint extraction | One LLM call | Just pulls the constraints out of the message, nothing to loop on. |
| Comparison | Part of the orchestrator | It already has the options in its state. The brief also says comparison shouldn't be a separate feature. |
| Finalize | LLM call + tools | Get the recipe, estimate nutrition, translate, format. Always the same steps. |
| Image | Tool | One call for the final recipe. Putting it behind MCP wouldn't add anything. |

**Memory.** Each conversation's state is saved by the LangGraph checkpointer, so nothing is lost between turns. When a session ends, the things worth keeping about the user (like "likes quick meals") are saved per user and loaded next time.

**Data.** RecipeNLG doesn't have cooking time, nutrition or cuisine, so I derive time, carb level, cuisine and diet with simple rules while cleaning. I only embed a cleaned sample of ~30k recipes, using a local multilingual model so a question in Spanish still finds recipes written in English.

**Stack:** Python 3.12, uv, LangGraph, FastMCP, Qdrant, fastembed, OpenRouter, Langfuse, pytest.

## Decisions & issues log

Newest on top. Whenever something doesn't work like planned it goes here, and if it changes a spec, the spec gets fixed in its own commit.

| Date | Type | What happened | What I did |
|---|---|---|---|
| 2026-12-15 | Issue | Carb rule matched any word, so "sugar snap peas" counted as sugar | Match on the last word of each ingredient instead |
| 2026-12-15 | Issue | Sampling rule said "up to" and "at least" two thirds at the same time | Exactly two thirds, and if one group runs short the other fills the gap |
| 2026-12-15 | Decision | NER almost always says just "flour", and things like "peanut butter" look like dairy | Plain "flour" counts as wheat for gluten free; a few exceptions in the diet rules |
| 2026-12-15 | Decision | The dataset has no time, nutrition or cuisine | Derive them with rules in the pipeline. Nutrition is estimated by the LLM only for the final recipe |
| 2026-12-15 | Decision | Embeddings cost money and queries come in any language | Local multilingual model with fastembed, only ~30k recipes |
| 2026-12-15 | Decision | Where MCP makes sense | Recipe DB behind MCP. Image generation is just a tool |

## Repo layout

```
openspec/       specs and changes (how this was built)
src/tastyai/    data, store, mcp_server, agents, memory, evals
tests/          one test per spec scenario
data/           local only, not committed
```
