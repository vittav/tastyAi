# TastyAI

A meal recommendation assistant you can talk to in any language. You tell it what you want to eat, it suggests 2-3 recipes, you can keep asking things like "something quicker?" or "which one has less carbs?", and when you pick one you get the full recipe and an image of the dish, all in your language.

Demo video: https://drive.google.com/drive/folders/1yi5IfT3EjoKZidyjn7s8exRrOk0WASmI?usp=sharing

Architecture: [ARCHITECTURE.md](ARCHITECTURE.md)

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

## Running it

You need Docker, [uv](https://docs.astral.sh/uv/) and an OpenRouter API key.

```bash
uv sync
cp .env.example .env            # add OPENROUTER_API_KEY (and the Langfuse keys for traces)
docker run -d -p 6333:6333 -v "$PWD/qdrant_data:/qdrant/storage" qdrant/qdrant
uv run python -m tastyai.data.pipeline --sample-size 30000   # RecipeNLG -> data/recipes_clean.parquet
uv run python -m tastyai.store.load                          # embed and load into Qdrant
uv run --env-file .env python -m tastyai.server
```

Then open **http://localhost:8000**: pick a name and ask for a meal in any language. The server listens on localhost only (`--host` and `--port` change that). The same port serves the chat API (`POST /api/chat`, `GET /api/threads/{id}`, `GET`/`DELETE /api/profile/{user}`, `GET /api/images/{id}`), with its docs at `/docs`.

Other entry points:

- `uv run --env-file .env python -m tastyai.chat`: the same assistant in the terminal
- `uv run pytest -m "not integration"`: unit and browser tests, no API calls (the browser tests need `uv run playwright install chromium` once)
- `uv run --env-file .env pytest -m integration`: tests against the real models and Qdrant
- `uv run --env-file .env python -m tastyai.evals`: the eval suite, scored in Langfuse

Screenshots of the brief's conversation and a Portuguese one are in `docs/screenshots/`, and the design the page follows is in `docs/design/`.

## Decisions & issues log

The ones that shaped the system, newest on top. The full log, with every small fix, is in [docs/decisions-log.md](docs/decisions-log.md).

| Date | What happened | What I did |
|---|---|---|
| 2026-12-18 | Started using Gradio for speed, but it looked very bad and couldn't show options, comparisons or a recipe card, which, although not mandatory for the project, just felt right to belong in it | I built a small API and a real web page from a design. |
| 2026-12-18 | My cost per turn was about double what Langfuse showed | OpenAI charges less for the part of the prompt it caches, and my code didn't account for it |
| 2026-12-18 | I tested a real conversation before recording and asked for filet mignon. I got a hamburger. The trace showed the embeddings didn't know what filet mignon is, and the model guessed "American" cuisine from the dish name | Search now also matches dish names in recipe titles, and a cuisine is only used when the user names one. That conversation is now part of the spec |
| 2026-12-18 | Making a prompt longer made the model forget a user's remembered diet, almost every time | The memory test caught it. Since then I test prompt changes over several runs, not one |
| 2026-12-17 | Language detection got short messages wrong. "ok" was Slovak | It now only picks between 6 languages, and a short message can't switch the language on its own |
| 2026-12-17 | My keyword rules for carbs kept getting it wrong: pasta, calzones and cake mixes came out as low carb | I asked the model to estimate the carbs of every recipe once. It cost $0.84 for 30k recipes, and "low carb" pasta and cake titles went from 451 to 76 |
| 2026-12-17 | The model didn't always follow the search rules | The rules moved into code. The model chooses what to search and which results fit, and code makes sure it can't break the user's filters |
| 2026-12-17 | Searching in Spanish gave much worse results than in English | The search agent always searches in English and answers in the user's language |
| 2026-12-17 | Search ignored words like "quick", and the match scores couldn't tell good results from bad | "Quick" now becomes a time limit, and the agent checks each result itself |
| 2026-12-15 | Almost half the recipes were duplicates. 1.64M became 788k | I kept the first copy of each title and used a 30k sample |
| 2026-12-15 | The ingredient-name column is often incomplete, so recipes with butter were tagged vegan | Diet tags also read the full ingredient lines. When in doubt, the recipe doesn't get the tag |
| 2026-12-15 | The dataset has no cooking time, nutrition or cuisine | I worked them out from the recipe text while cleaning the data |
| 2026-12-15 | I had to decide where MCP is worth it, and how to search in any language without paying for embeddings | Recipes go through an MCP server because two parts of the system use them. Images are just a tool. Embeddings run locally with a multilingual model |

## Repo layout

```
openspec/       specs and changes (how this was built)
src/tastyai/    data, store, mcp_server, agents, memory, evals, server (chat API)
web/            the web app: one page, plain HTML, CSS and JavaScript
docs/           the design reference and screenshots
tests/          one test per spec scenario
data/           local only, not committed
```
