# TastyAI — Architecture

This is the why behind the system. The specs in `openspec/` say what each piece does; this says why it's built that way and what went wrong along the way.

## Overview

A user writes in any language asking for a meal. The assistant answers in the same language with 2-3 options, handles follow-ups ("something quicker?", "how does the first compare to the second?"), and when the user picks one it returns the full recipe plus a generated image.

```mermaid
flowchart TD
    U[User] --> O
    O[Orchestrator agent<br/>keeps the state, routes, compares]
    M[(Memory<br/>per conversation + per user)]
    O <--> M
    O --> L[Detect language<br/>plain function]
    O --> C[Extract constraints<br/>one LLM call]
    O --> S[Recipe search agent<br/>loops up to 3 times]
    O --> F[Finalize recipe<br/>translate, format, nutrition]
    S --> MCP[Recipe DB MCP server<br/>search / get / compare]
    F --> MCP
    F --> I[Image tool]
    MCP --> Q[(Qdrant<br/>30k recipes)]
    P[Data pipeline<br/>clean, add fields, embed] --> Q
    O -.traces.-> LF[Langfuse]
```

## Agents, tools or functions

The brief asks to justify each piece. My rule was: something is an agent only if it needs to look at its own results and decide what to do next. Everything else is a function, a tool or a single LLM call.

| Piece | What it is | Why |
|---|---|---|
| Orchestrator | Agent | It has to decide every turn what the user wants: a new search, a comparison, or the final recipe. It's also the one place the conversation state lives. |
| Recipe search | Agent | The only piece that really loops. It searches, checks if the results fit the request, loosens or tightens filters and tries again, up to 3 times. |
| Recipe DB | MCP server | One door to the data. See below. |
| Language detection | Function | Deterministic and free. An LLM call here would only add cost and latency. |
| Constraint extraction | One LLM call | Turns a message into structured constraints. Nothing to iterate on. |
| Comparison | Inside the orchestrator | The options are already in its state, and the brief says comparison shouldn't be a separate feature. |
| Finalize | LLM call + tools | Get the recipe, estimate nutrition, translate, format. Always the same steps, so no loop. |
| Image | Tool | One call for the final recipe. |

## What the search agent decides, and what code decides

The search agent is the agentic part, but I didn't want its rules to depend on the model following a prompt. So the split is:

- **The model decides:** the English query, whether words like "quick" mean a time limit, which results actually fit the request, and which 2-3 to pick.
- **Code decides:** the filters the user gave always win, diet is never dropped, each extra search loosens exactly one filter in a fixed order (cuisine, then time +50%, then carb one step), at most 3 searches, excluded recipes are removed before the model sees them, and the candidates' title, time and carb come from the search results, not from the model. Any id the model invents is dropped.

This keeps the loop flexible where judgment helps, and predictable where a mistake would break the user's constraints. It also makes the agent testable: with a scripted model, the tests check real rules instead of only checking their own script.

## Where the conversation lives (memory)

TODO after `add-orchestrator` and `add-memory`. Plan: the orchestrator owns the state (language, constraints, current options, chosen recipe), saved per conversation by the LangGraph checkpointer. At the end of a session, lasting preferences are summarized into a per-user store and loaded next time.

## Why MCP for the recipes, and not for the image

The recipe database sits behind an MCP server with three tools: `search_recipes`, `get_recipe` and `compare_recipes`.

- Two parts of the system need recipes (search and finalize). With MCP they share the same tools instead of each talking to Qdrant.
- I can test and poke at the tools on their own, without any agent, using the MCP Inspector.
- The data source could change (another vector DB, an API) without touching the agents.

Image generation is a single call used in one place, so an MCP server would just be extra plumbing.

## Data

RecipeNLG has ~2.2M recipes, but no cooking time, nutrition, cuisine or diet. The assistant needs exactly those to handle "low-carb", "Italian" or "quick", so the pipeline derives them, mostly with simple rules:

- **Time:** adds up the time mentions in the directions ("bake 1 hour, rest 15 minutes" is 75). Handles ranges, fractions, words ("an hour") and "overnight", skips "every 5 minutes". About 18% of recipes have no time mentioned and get a 30-minute default, marked as estimated.
- **Carb level:** started as a keyword rule on ingredient names, and was later replaced by grams of carbs estimated by an LLM (see Challenges). The rule label is kept for comparison.
- **Cuisine:** keyword scoring, title words count double.
- **Diet tags:** vegetarian, vegan and gluten free, reading both the ingredient names and the ingredient lines. When unsure, no tag: wrongly calling something vegan is worse than missing it.

Only a 30k sample is embedded (two thirds with a known cuisine), using a local multilingual model so a question in Spanish finds recipes written in English, at zero API cost.

## Models and technologies

TODO: final model names once the agents are built.

- Python 3.12, uv, pytest, ruff
- LangGraph for the agents
- FastMCP for the recipe server
- Qdrant for vector search with filters
- fastembed with `paraphrase-multilingual-MiniLM-L12-v2` for embeddings
- OpenRouter for LLM and image calls
- Langfuse for traces and evals

## Methodology

Spec-driven with OpenSpec. Every change starts as a proposal and a spec with WHEN/THEN scenarios, committed before any code. Claude Code implements from the spec, writing the tests from the scenarios first and watching them fail. It's not allowed to change the spec: when something doesn't fit, it stops and I decide. When the real data showed a spec was wrong, the spec got fixed in its own commit and the problem went into the README log. The archived changes in `openspec/changes/archive/` plus the git history show the order things were built in.

## Challenges

**The dataset was much dirtier than it looked.** Of 1.64M "Gathered" recipes, 1.46M survived the basic checks, and only 788k were left after removing duplicate titles. Almost half were duplicates.

**NER is unreliable.** The ingredient-name column is often incomplete or garbled ("ghirardelli ultimate" instead of brownie mix). Diet tags read the full ingredient lines as well because of this.

**Simple rules have surprising edges.**
- Matching any word made "sugar snap peas" count as sugar. Switched to matching the last word of each ingredient.
- The singular-form helper turned "cookies" into "cooky", so cookies never counted as high-carb. Only a test on real data caught it.
- "Chocolate cake mix" ends in "mix" and slipped through as low carb until sweets and mixes were added. Side effect: savory mixes like taco seasoning now count too.
- About 2.3% of "low" carb recipes were still wrong (ice-cream desserts, puddings, mixes hidden by garbled NER), and testing the search agent showed more: pasta only in the ingredient lines, calzones and sandwiches tagged low carb.

**So I replaced the carb rule with LLM labels.** I had ruled out LLM calls in the pipeline to save budget, but the numbers said otherwise. gpt-4o-mini estimates grams of carbs per serving for 20 recipes per call, and code turns the grams into low (below 20 g), medium (up to 45 g) or high. A trial on 200 recipes projected the cost first. The full run took 14 minutes and cost $0.84 for all 30k recipes, with results saved as they came and a $3 stop. The rules and the LLM agreed on only 51% of recipes, and recipes with pasta, cake, pizza or sandwich in the title labeled low dropped from 451 to 76 (mostly sauces and spaghetti squash). The rule label is kept next to the new one for comparison. Rules first, then an LLM where rules weren't enough, measured on the same checks.

**Memory.** The first full run held ~6 GB while cleaning and stalled the laptop. Filtering on list lengths first and only building real lists for the ~788k survivors brought the peak down to 1.6 GB.

**Search knows meaning, not time.** "Quick chicken dinner" returned a 555-minute casserole, because "quick" is just a word to the embedding. Turning words like "quick" into a `max_time` filter is the search agent's job.

**Similarity scores are bunched together** (about 0.58-0.85 for good matches), so a fixed cutoff can't tell a good match from a bad one. The agent judges the results instead.

**Multilingual search is weaker than it looks.** The embedding model is multilingual, but "algo rápido con pasta" returned tiramisu and a pizza crust, while "something quick with pasta" returned pasta dishes. So the search agent always sends Qdrant an English query, and only the answers to the user are in their language.

**Library versions moved under me.** mcp 2.x renamed FastMCP, and langchain-mcp-adapters still needs mcp 1.x, so it's pinned to `>=1.24,<2`.

**Slow startup.** Creating the embedding model made fastembed check Hugging Face online, which sometimes took over 40 seconds and made the MCP Inspector time out. The model is now loaded lazily from the local cache on the first search: connecting takes ~2.6 s and a first search ~3 s.

**Spec editing by copy-paste.** Pasting into the middle of spec files broke them a couple of times (lost sentences, leading spaces that hid a scenario). `openspec validate --strict` caught it, and Claude Code refusing to touch the spec meant the mistakes surfaced instead of being silently patched.

TODO: challenges from the agents, memory, observability and evals.
