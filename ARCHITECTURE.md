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

The orchestrator is the only place that keeps conversation state: the messages, the language, the current constraints, the options shown and the chosen recipe. Every other piece gets what it needs as input and returns a result, so it can be tested on its own and nothing gets out of sync.

Memory has two layers:

- **Per conversation:** the LangGraph SQLite checkpointer saves the state after every turn, keyed by a thread id. A chat survives a restart: I killed the terminal chat mid-conversation, resumed it, and "compare the first with the second" still knew which options it meant.
- **Per user:** a small profile (diet, carb preference, prefers quick meals, liked cuisines, last 10 choices) in a LangGraph SQLite store. It's updated once at the end of a chat, with one cheap LLM call (about $0.000075) that only keeps what the user said or chose, never guesses. Code merges it into the profile, and the chosen recipes come from the state, not the LLM.

At the start of the next chat, the saved diet and carb preference become default filters, and the first reply says what was remembered ("Recuerdo que eres vegetariano"), so the user can change it. The user can also drop a remembered filter for one chat, or type `/forget`.

Why this is efficient: saving the state every turn is cheap (a local SQLite write), and only a few fields carry over between chats instead of whole conversations. One-off wishes ("a quick dinner tonight") are not saved as habits.

## Search: meaning plus title keywords

Search started as pure vector search with filters. Testing the demo showed that wasn't enough: the embedding model doesn't know some dish names. "filet mignon" returned jelly, honey and brownies, even though the sample has 6 filet mignon recipes. So the store now does hybrid search: a full-text index on titles (added to the existing Qdrant collection, no re-embedding) finds recipes whose title has the query's main words, those come first, and the semantic results fill the rest. Both go through the same filters. The search agent searches with the dish name alone when the request names one, so the title match can find it.

## The web app and its API

The first interface was a Gradio chat. It worked, but it looked like nothing and couldn't show what the product does: options you act on, side-by-side comparisons, a recipe card worth looking at. So the orchestrator got a small FastAPI server, and the interface became a single page built from a design I worked on separately ("The Sunlit Test Kitchen", a warm food-magazine look, since TastyAI started as a recipe magazine).

- **The API returns structured data, not just text.** Each turn returns the reply plus whatever it produced: options, a comparison, details, the recipe card with its image, what the profile applied, and the turn's metrics (intent, latency, tokens, cost, trace link). The page never parses text.
- **One session per chat thread on the server,** each with its own MCP connection, closed after 30 idle minutes, saving the profile.
- **The page's buttons send real chat messages** ("Compara las opciones 1 y 2"), so the conversation stays the single source of truth and every click shows up in the traces.
- **Names live in the browser.** The app opens on a name screen; names are saved in local storage, each one resumes its last chat, and the server keeps the profile behind each name.
- **Each reply has a trace link** that shows the turn's intent, latency, tokens and cost, with a link to Langfuse.

The same design phase added three features: 3 options and "show me more", search by the ingredients you have (ranked by how many each recipe uses, showing what's used and what's missing), and comparisons by what matters, with nutrition only when asked.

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

- Python 3.12, uv, pytest, ruff
- LangGraph for the agents
- FastMCP for the recipe server
- Qdrant for vector search with filters
- fastembed with `paraphrase-multilingual-MiniLM-L12-v2` for embeddings
- OpenRouter for every model call:
- `openai/gpt-4o-mini` for the search agent, understanding messages, replies, recipe cards, carb labels, profile updates and the eval judge
- `google/gemini-3.1-flash-lite-image` for dish images
- langdetect for language detection (limited to 6 languages)
- FastAPI and uvicorn for the chat API, and a single-page web app in plain HTML, CSS and JavaScript (`web/`, "The Sunlit Test Kitchen" design)
- Langfuse (self-hosted with Docker) for traces and eval scores
- GitHub Actions for CI

## Observability and evals

Every chat turn is one Langfuse trace, grouped by chat (session) and user and tagged with the language. Inside it are the LLM calls, the search agent's loop and tool calls, the comparison, the recipe card, the image and the profile update, each with tokens, cost and latency. The image call doesn't go through LangChain, so its cost is taken from the OpenRouter response and added to its span by hand. In the web app, a small "trace" link under each reply opens the turn's intent, latency, tokens and cost, with a link to its Langfuse trace.

The eval suite runs 9 scripted conversations (the brief's Spanish one, Portuguese, English, comparison, "less carbs", vegetarian, off-topic, nothing fits, and a Portuguese meat conversation that once went badly), each twice, because the model isn't fully repeatable. A check only passes if it passes on both runs.

- **Deterministic checks in code:** reply language, constraints respected, real recipe ids, no repeated options on refine, comparison without a new search, same number of ingredients and steps in the recipe card, and limits of 20 s and $0.01 per turn.
- **LLM judge:** scores relevance, faithfulness to the tool results and follow-up handling from 1 to 5. A case passes with averages of 4 or more.

The suite prints a table, sends scores to Langfuse and exits with code 1 on any failure, so it works as a CI gate. GitHub Actions runs the unit tests on every push (no keys needed) and the eval suite on demand, against a small committed set of 300 recipes so it doesn't need my local Qdrant. A full local run costs about $0.02 once images are cached.

## Cost

The whole build stayed far inside the budget. Typical costs:

| What | Cost |
|---|---|
| Labeling 30k recipes with carbs, once | $0.84 |
| A search turn | about $0.0003-0.0006 |
| A 5-turn chat without an image | about $0.002 |
| A dish image, first time | about $0.034-0.045 |
| Same image again | $0 (cached by recipe id) |
| Profile update at the end of a chat | about $0.000075 |
| Full eval suite, images cached | about $0.02 |

The image is almost all of the cost of a conversation, which is why images are cached by recipe id.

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

**Language detection on short messages is unreliable.** "ok" was detected as Slovak, "I'd like a quick Mexican dinner" as Catalan, and a 4-word Portuguese question as Spanish at 100%. The fix kept detection as a plain function but added guard rules: only 6 supported languages, an unsure first message is provisional (English until the next longer message), and switching needs 6+ words or two messages in a row.

**A data column silently disappeared.** The same model was used for the Qdrant payload and for what `get_recipe` returns, and it had no field for the new carb grams. Reloading Qdrant dropped the column without any error. It only came up when the recipe card spec needed the grams.

**Relative requests need code, not just the model.** "Something quicker than the Cacciatore" is turned into a real filter by code: a time just under that recipe's, excluding the options already shown. The model only says which option the user meant and that they want less time.

**The first eval failure was the judge, not the system.** The off-topic case failed on relevance, because the judge scored "did it answer the weather question?" while the system is supposed to steer back to food. I fixed the judge's rubric, logged both runs, and checked that the judge still catches an invented time limit, so the fix didn't make it lenient.

**Langfuse showed $0 for LLM calls.** It had no price for OpenRouter's model name, so traces had tokens but no cost. The app now registers the price in Langfuse at startup.

**Shared HTTP clients and event loops.** langchain-openai shares one HTTP client per process, tied to the first event loop it runs on, which made tests fail with "Event loop is closed". Each model now gets its own client. The chat API runs each chat thread in its own background task, because the MCP connection has to be opened and closed in the same task.

**A real conversation before recording went badly.** I chatted with the web app the way a user would, in Portuguese: "I feel like lunch", "I like meat", "filet mignon, maybe", "tell me more about it", "no". It suggested a recipe called "A Meal", asked a question back instead of searching, found only a hamburger steak, repeated the same summary twice and restarted the chat on "no". The eval cases hadn't caught any of it, because they were all written around the brief's conversation. The trace of the filet mignon turn showed four separate causes:

- the understand step guessed `cuisine: american` from "filet mignon" and filtered out every real steak;
- the search only used the latest message, not "lunch" and "meat" from before;
- the embeddings didn't know "filet mignon" at all;
- after cuisine was loosened, the agent still preferred the American result.

Fixes: a running food request in the state that every search uses, a cuisine only when the user names one (checked in code), title keyword search, hiding a loosened filter from the agent, a `details` intent, short answers kept in context, junk titles dropped, and a two-column web layout. The conversation became a new eval case, so it stays fixed.

**Prompt changes caused regressions, and the tests caught them.** Making the understand prompt longer for these fixes made the model drop a remembered vegetarian diet in up to 12 of 12 runs, where the old prompt had 0. The memory integration test failed, and a direct rule ("a constraint is removed only when this message says so") brought it back to 0 of 12. The first fix used the test's own sentence as the example, which would have overfit, so it was swapped for a neutral one. Two other prompt lines made the search agent accept misfits for "vegan beef tartare" in up to 5 of 6 runs. After rewording it's 1 of 6, a known flaky case. Every prompt change gets measured over several runs now, not one.

**Values outside the allowed lists crashed turns.** "Gosto de coisas com carne" sometimes came back as `diet: "meat"`, which failed validation and killed the whole turn. Unknown values now count as no constraint.

**The app's cost and Langfuse's didn't agree.** One turn cost $0.00098 by my count and $0.00041 in Langfuse. The difference was OpenAI's prompt caching: Langfuse charged nothing for cached input, my code charged it at full price. Both now use the cached-input price, and they match to the token.

**Every turn of a chat had the same trace.** Each chat's session task inherited the tracing context of the request that created it, so all its turns landed in one Langfuse trace. Session tasks now start with an empty context.
