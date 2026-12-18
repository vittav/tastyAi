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
| 2026-12-18 | Decision | Search prompt: queries describe the dish and main ingredients, no meal words (dinner, lunch, recipe…); if a search returns the same ids, change the query, not only the filters. Re-run "cena italiana baja en carbohidratos" `--carb-level low --cuisine italian` (2 runs, same answer): query "low carb Italian chicken", 1 search, Rapid Chicken (15 min) + Grilled Italian Chicken With Yellow Squash (Atkins), 2,100 tokens (was 4,547), 4.3–5.5 s; no `max_time` sent. Caveat: that exact query is the prompt's example. "almoço leve com peixe" `--carb-level low` (not in the prompt): 1 search, pan-seared fish with pesto + grilled salmon. The repeat-ids rule wasn't exercised (no second search) | No spec change |
| 2026-12-18 | Decision | LLM carb labels on all 30,000 recipes (`openai/gpt-4o-mini`, prompt: a typical single serving, realistic dessert portions; "low" < 20 g, "medium" 20–45 g, "high" > 45 g): 1,546 calls (46 retries), 3.73M input + 0.47M output tokens, 862 s, **$0.84**. All 30,000 got a valid answer, none fell back to the rules. Rules vs LLM (rows = `carb_level_rules`, columns = `carb_level`): low → 3,612 / 3,648 / 1,150; medium → 1,423 / 6,410 / 4,125; high → 205 / 4,140 / 5,287. Agreement 51%. Levels went from 8,410 low / 11,958 medium / 9,632 high to 5,240 / 14,198 / 10,562. Titles with pasta/spaghetti/lasagna/cake/pizza/sandwich/calzone labeled low dropped from 451 to 76 (mostly sauces, spaghetti squash and keto versions). Perfect Pasta Supper and Green Spaghetti are now "high". Qdrant reloaded with `--recreate` (164 s) | Kept the rule label as `carb_level_rules` for comparison. The trial's 200 results (old prompt) were discarded and redone |
| 2026-12-18 | Issue | LLM grams are rounded to 5 g: 1,406 recipes sit exactly on 20 g, so the low/medium line decides a lot (they're "medium" now that "low" is strictly below 20 g). Some estimates look high, e.g. "Fake Lasagne" (zucchini) 50 g, "Tex's Chili" 50 g; a few look low, e.g. "Pasta With Spinach Basil Sauce" 15 g | Logged. Spot checks by hand look much better than the rules overall; an eval could sample a few hundred labels against a nutrition database |
| 2026-12-18 | Issue | Search agent check, "cena italiana baja en carbohidratos" `--carb-level low --cuisine italian` (2 CLI runs, same answer): Dinner Party Nibbles (smoked-salmon appetizer, 10 g) and Low Carb Italian Beef Roll Ups (10 g), 3 searches, 4,547 tokens, 6.2–6.5 s. No pasta any more. But the query "italian dinner" ranks titles containing "dinner" (Sunday Dinner Brisket 612 min, Grilled Italian Steaks 1,440 min with marinating), so the model searched again although 898 Italian low-carb recipes exist; the 2nd search dropped cuisine yet returned the same 5 Italian recipes; the 3rd loosened carbs to "medium" but the model still picked low-carb ones. The model also set `max_time=30` with no time word, which code ignored as intended. "Dinner Party Nibbles" is tagged Italian because of "parmesan oil" | Logged for the evals change: query wording ("dinner" in the query), appetizers judged as dinner, and loosening that doesn't change the results |
| 2026-12-18 | Decision | High-carb title rule dropped low-carb versions such as "Zucchini Lasagna" (the brief's own example) or "Low Carb Supreme Pizza Casserole" | A title that also says zucchini, cauliflower, eggplant, "low carb"/"low-carb" or keto is kept. Not in the spec text yet |
| 2026-12-18 | Decision | Search agent re-run after the three new rules (`openai/gpt-4o-mini`): "cena italiana baja en carbohidratos" → no `max_time` any more, 1 search, Skillet Beef Italiano + Low Carb Chicken Parmesan (no pasta), 5.0 s, 1,874 tokens. "algo rápido com frango" → `max_time=30` kept ("rápido"), 1 search, same two chicken dishes, 4.3 s, 1,857 tokens. "quick vegetarian pasta" → 1 search, Vegan One Pot Pasta + Green Spaghetti, 5.0 s, 1,869 tokens (not a low-carb search, so pasta titles stay). "a vegan dessert with no sugar" (`carb_level=low`) → 3 searches, carb loosened to medium, no candidates, note "Nothing fit well. No suitable vegan dessert recipes with low carbs and no sugar were found.", 7.0 s, 4,587 tokens. The prompt grew ~170 input tokens per run | "No sugar" stays a known limit (the agent can't see ingredients); with the reasons rule it no longer claims it |
| 2026-12-18 | Decision | How the three new rules are enforced (`agents/search_rules.py`, fixed lists, no LLM): time words matched on the accent-stripped request (quick, fast, rápido/rapido, minutes/minutos, rapide, veloce, schnell…); high-carb title words matched as whole words with plural (pasta, spaghetti, noodle, lasagna, bread, pizza, cake, pie, cookie, brownie, muffin…), dropped only while the search's carb level is "low", and the search asks for 5 extra results to make up for them; a reason that talks about ingredients or nutrition ("contain", "without", "no X", "X-free", "sugar", "healthy"…) is replaced by a summary built from the result (title, cuisine, time, carbs, diet). "gluten-free" is allowed when the diet tag says so. The prompt says the same, so replacement should be rare | Lists may need growing; a missed word only means one less filter, not a crash |
| 2026-12-18 | Issue | Integration tests failed intermittently with "Event loop is closed": langchain-openai caches one async HTTP client for the whole process (`lru_cache`), bound to the first event loop; each pytest-anyio test has its own loop. Would also hit the orchestrator if it ever runs the agent on more than one loop | `make_model()` gives each model its own `openai.DefaultAsyncHttpxClient()`. 3 runs in a row: 4 passed |
| 2026-12-18 | Issue | Search agent, "a vegan dessert with no sugar" (`diet=vegan`, `carb_level=low`): expected to loosen or say nothing fits, but it returned Avocado Chocolate Mousse ("1 tablespoon sugar") and Raw Vegan Carrot Cake Bites (Medjool dates), with reasons claiming "does not contain sugar". The model only sees title/cuisine/time/carbs/diet, so it can't check ingredients and the reasons state things it doesn't know. The mousse is "low" carb because NER has "sugar vanilla" (last word "vanilla") | Task 4.2's expectation not met; left for a decision: let the agent call `get_recipe` to check ingredients when the request names an ingredient to avoid, and/or tell the prompt that reasons may only use what the results show |
| 2026-12-18 | Issue | Search agent, low-carb pasta: "cena italiana baja en carbohidratos" returned "Perfect Pasta Supper" and "quick vegetarian pasta" returned "Green Spaghetti", both `carb_level` "low" because the pasta ("12 oz. fettucini", "1 lb. spaghetti") is only in the ingredient lines, not in NER. The model didn't catch "Pasta" in the title of a low-carb pick | Data-pipeline carb limit (NER only), now hitting the main demo request. Candidate for a spec change: carb rule reads the ingredient lines too, or the agent prompt treats pasta/bread/dessert titles as misfits for low-carb requests |
| 2026-12-18 | Issue | gpt-4o-mini via OpenRouter isn't repeatable at temperature 0: "cena italiana baja en carbohidratos" got `max_time=30` added on the CLI run (no time word in the request; "cena" is just "dinner") and picked other recipes; a replay sent no `max_time` and picked "Low Carb Supreme Pizza Casserole" and "Skillet Beef Italiano" | Logged. If it matters, code can accept the model's `max_time` only when the request contains a time word from a fixed multilingual list. Evals should run each case more than once |
| 2026-12-18 | Decision | Search agent cost and speed with `openai/gpt-4o-mini` (4 CLI runs, constraints as the extraction step would give them): 1 search each, ~1,590–1,650 input + 74–86 output tokens (~1,700 total, about $0.0003 per run), 4.7–5.8 s per run including starting the MCP server (~2.7 s of that is server start + Qdrant, measured without the LLM). Queries were always English ("italian low carb dinner", "vegan dessert no sugar"); "algo rápido com frango" got `max_time=30`. Integration tests: 4 passed in 9 s | Most input tokens are the system prompt + tool schemas, sent on each of the 2 model calls (search, submit) |
| 2026-12-18 | Decision | Search agent: which rules live in the prompt and which in code | Code owns everything that must always hold: given filters win, `diet` is never dropped, each extra search loosens exactly one filter (cuisine → time ×1.5 rounded up → carb one level up, each once), excluded ids are removed before the model sees results, max 3 searches (a 4th call is refused; a model that won't stop ends at the graph's recursion limit with what it has), candidates must come from this run's results, and their title/time/carb are copied from the results, not from the model. The model writes the English query, may set `max_time=30` for "quick" on the first search, judges fit and picks. Unit tests use a scripted model; English queries, "quick" and skipping misfits are only checked against the real model (integration tests) |
| 2026-12-18 | Decision | Spec gaps in the loosening rule | Carb level loosens one step (low → medium → high); when nothing is left to loosen, a new search keeps the same filters (the model can still rephrase the query) |
| 2026-12-18 | Decision | The model only gets two tools: a guarded `search_recipes` (query + optional `max_time`; the other filters are applied by code) and `submit_candidates` (ends the run). `get_recipe`/`compare_recipes` aren't needed to search | Fewer tokens per call. The guarded tool calls the MCP `search_recipes` over stdio (langchain-mcp-adapters) |
| 2026-12-18 | Issue | LangGraph 1.x deprecates `langgraph.prebuilt.create_react_agent` in favour of `langchain.agents.create_agent` (removed in LangGraph 2.0) | Kept `create_react_agent` (spec says LangGraph ReAct agent; `langchain` isn't in the planned dependencies) and silenced that one warning in pytest. Revisit before upgrading to LangGraph 2 |
| 2026-12-17 | Issue | Spanish queries do much worse than English ones on the same filters (italian + vegetarian): "algo rápido con pasta" → 5 Minute Tiramisu, Twist On Tiramisu, a pizza crust (scores 0.46–0.52); "something quick with pasta" → Alfredo Sauce With Pasta, Homemade Fettuccine (0.76–0.79). The multilingual model latches onto "rápido" → "5 Minute" | Note for `add-recipe-search-agent`: send Qdrant an English search query (the constraint-extraction LLM call can produce it at no extra cost); keep the user's language only for the answer |
| 2026-12-17 | Issue | MCP Inspector timed out connecting (15 s): the server created the fastembed model at startup, and fastembed's online check of Hugging Face ("Fetching 5 files") sometimes takes 40+ s; the first search through the Inspector took 43 s | The model is now created on the first `embed`, from the local cache (`local_files_only=True`), downloading only if it isn't cached. Inspector connects in ~2.6 s; first search 3.0 s including `npx`/`uv` startup |
| 2026-12-17 | Issue | Inspector check with real data: "5 Minute Tiramisu" is `total_time_min` 30 (default, since its directions have no time; the title says 5 minutes) and `carb_level` "low"; "Twist On Tiramisu" is tagged `gluten_free` although ladyfingers contain wheat | Data-pipeline rules, logged (time ignores the title; "ladyfingers" is on neither list) |
| 2026-12-17 | Decision | The `mcp` package is now 2.x, where `FastMCP` was renamed `MCPServer`; `langchain-mcp-adapters` (needed by the search agent) requires `mcp<2` | Pinned `mcp>=1.24,<2` (1.30.0), which still has `FastMCP` |
| 2026-12-17 | Decision | How the MCP tools report problems | Bad arguments (unknown `carb_level`, `limit` < 1, unknown compare field) and unknown ids in `get_recipe` come back as MCP tool errors (`isError`, readable text listing the allowed values); the server keeps running. `compare_recipes` marks a missing id `{"status": "not found"}` and still compares the rest. Pydantic's validation text is wordy but lists the allowed values |
| 2026-12-17 | Issue | `fix-carb-rule` check: "chocolate dessert" with `carb_level="low"` still returns cake-mix recipes (1 in the top 5, 2 in the top 20) because their `NER` is garbled ("ghirardelli ultimate" for brownie mix, "weight Funfetti" for cake mix). Other "low" hits are sugary items the list doesn't cover: ice cream, pudding, Oreos, whipped topping, candy canes. About 193 of 8,410 "low" recipes (2.3%) still contain one of these, 54 of them a cake/brownie/cookie/muffin mix that only appears in the ingredient lines | Task 3.2 left open. Needs a decision: also read the ingredient lines (the last-word rule doesn't fit lines like "1 c. sugar, divided", so it would need its own matching rule), and/or add ice cream, pudding, topping, cookie brands. Also "jelly beans" doesn't count (last word "beans") |
| 2026-12-17 | Issue | "mix" now counts as high-carb, but 35% of "mix" items are savory (taco seasoning mix 52, onion soup mix 47, stuffing mix 22, chili seasoning mix 14, gravy mix 13) | Logged; done as the spec says. Some savory dishes moved up a level (e.g. "Armadillo Eggs" low → medium) |
| 2026-12-17 | Decision | `fix-carb-rule`: new carb counts on the same 30k ids: low 9,451 → 8,410, medium 12,018 → 11,958, high 8,531 → 9,632. 1,953 recipes moved (only upward): low → medium 852, low → high 189, medium → high 912. Main words: mix 683, chip 619, chocolate 294, marshmallow 235, cake 185, condensed milk 160. "low" recipes with a dessert word in the title: 487 → 189 | Pipeline re-run (~3 min) and Qdrant reloaded with `--recreate` (159 s, 30,000 points; Qdrant counts 8,410 "low") |
| 2026-12-17 | Decision | Plural "cookies" became "cooky" with the old -ies → -y rule | The carb rule now tries every singular form ("cookies" → "cookie", "candies" → "candy") |
| 2026-12-17 | Issue | Hand queries on the real collection: "quick chicken dinner" (no filters) returns "Quick Elegant Chicken" at 60 min and a 555 min casserole. The vector search matches the word "quick" but knows nothing about time | Expected: the search agent has to turn "quick" into `max_time`. Note for `add-recipe-search-agent` |
| 2026-12-17 | Issue | Cake-mix desserts come out `carb_level` "low" ("chocolate cake mix": last word "mix"; "condensed milk" isn't counted; garbled NER like "layer"), so a low-carb filter can return chocolate cakes | Data-pipeline rule, logged. Possible fix in a later change: count "cake mix" / "brownie mix" / "condensed milk" as high-carb |
| 2026-12-17 | Issue | "Ricotta Cheese Burfi" (Indian sweet) is tagged Italian because "ricotta" is an Italian keyword | Cuisine rule works as specified; logged |
| 2026-12-17 | Issue | Similarity scores are bunched together (about 0.58 to 0.85 for good matches) | Don't use a fixed score threshold for "no good match"; rely on filters and the agent's own check |
| 2026-12-17 | Decision | Recipe store loaded: 30,000 points, 384-dim cosine, payload indexes on `total_time_min` (integer), `carb_level`, `cuisine`, `diet_tags` (keyword). `diet_tags` is indexed on 23,717 points (recipes with no tags have nothing to index) | Load took 160 s on CPU (fastembed, batch 256); model download (~220 MB) only on first run |
| 2026-12-17 | Decision | In-memory Qdrant (unit tests) ignores payload indexes | Unit tests use `:memory:` with a fake embedder; one integration test checks the indexes on the real server, another checks "pollo a la cazadora" → "Chicken Cacciatore" with the real model (`pytest -m "not integration"` skips both) |
| 2026-12-15 | Issue | Second run, diet tags now read `NER` + ingredients (same 30k ids as run 1). Tagged share: vegetarian 57.8% → 53.0%, vegan 15.6% → 12.7%, gluten_free 58.4% → 51.7%; a hand check of the recipes that lost a tag found them almost all right. Old check ("flour" / butter-milk-cheese-egg in the ingredients) went from 3.5% / 3.4% to 0.0% / 0.4%, but that's circular now. An independent check with words the rule doesn't look for finds about 5% of `gluten_free` still wrong (cookies, wafers, tortellini, pastry, brownie mix; a rough upper bound, since the check counts tortilla chips) and 0.8% of `vegan` (frosting, caramels) | Logged. Open questions for the spec: soy sauce and cream-of-X soups (another 11.5% of `gluten_free`); margarine, Worcestershire, marshmallows, chocolate/butterscotch chips (another 8.6% of `vegan`) |
| 2026-12-15 | Issue | Second hand check: missing keywords ("gelatine", grouper, duckling, english muffins, dough) and false hits ("meat chopper", "Brer Rabbit" molasses) | Added to the diet keyword lists, with tests |
| 2026-12-15 | Issue | Time rule now reads number words, skips "every N minutes" (294 of 30k recipes have one) and counts "overnight" once: 1,977 times changed (1,547 up, 430 down); default used 5,992 → 5,522; quantiles almost the same (p10 9 → 8 min) | Done in the spec and the code |
| 2026-12-15 | Issue | A re-run got stuck swapping: cleaning held all 1.64M recipes as Python lists (~6 GB) while the laptop had little free RAM | Cleaning now filters on list lengths only and parses the ~788k survivors. Same counts per step; peak RAM 4.5 → 1.6 GB. Runtime on this laptop under memory pressure: ~10 min |
| 2026-12-15 | Issue | Hand check of 20 rows: `NER` is often incomplete or garbled ("All-purpose", "¼", "stack" for Ritz crackers; a pie whose only `NER` item is the crust). Diet tags only look at `NER`, so they're too optimistic: about 4% of `gluten_free` recipes have "flour" in their ingredients, and about 4% of `vegan` ones have butter/milk/cheese/eggs | Logged for now. Possible follow-up spec change: check the `ingredients` text too |
| 2026-12-15 | Issue | Times written as words ("three hours", "an hour") aren't counted, so some times are too low. Repeated mentions ("stir every 5 minutes") are added up as if they were separate steps | Logged; the rule does what the spec says. p50 is 30 min, p90 is 240 min (slow cooker / overnight) |
| 2026-12-15 | Issue | Dedupe by title drops a lot: 1.46M → 788k (e.g. thousands of "Chocolate Chip Cookies") | Expected; we only need 30k |
| 2026-12-15 | Decision | Gelatin, Jell-O, lard and suet: are they meat? | Treated as non-vegetarian |
| 2026-12-15 | Decision | "Overnight" mentioned twice in one recipe | Adds 480 min once per recipe |
| 2026-12-15 | Decision | The HF repo only has a 2.3 GB CSV | Use HF's auto-converted Parquet (`refs/convert/parquet`, 5 files, ~1 GB), read only the needed columns and filter `source == "Gathered"` while scanning. `Unnamed: 0` is the original row index → `id`. Full run: ~5 min first time, ~2 min cached, ~4.5 GB peak RAM |
| 2026-12-15 | Decision | Dedupe vs. thin filter order | Dedupe last, so a valid later copy survives when the first copy is too thin |
| 2026-12-15 | Issue | Carb rule matched any word, so "sugar snap peas" counted as sugar | Match on the last word of each ingredient instead |
| 2026-12-15 | Issue | Sampling rule said "up to" and "at least" two thirds at the same time | Exactly two thirds, and if one group runs short the other fills the gap |
| 2026-12-15 | Decision | NER almost always says just "flour", and things like "peanut butter" look like dairy | Plain "flour" counts as wheat for gluten free; a few exceptions in the diet rules |
| 2026-12-15 | Decision | The dataset has no time, nutrition or cuisine | Derive them with rules in the pipeline. Nutrition is estimated by the LLM only for the final recipe |
| 2026-12-15 | Decision | Embeddings cost money and queries come in any language | Local multilingual model with fastembed, only ~30k recipes |
| 2026-12-15 | Decision | Where MCP makes sense | Recipe DB behind MCP. Image generation is just a tool |
| 2026-12-15 | Finding | First real run: 1.64M "Gathered" recipes, 1.46M after dropping thin ones, only 788k after removing duplicate titles. Almost half were duplicates | Kept the first copy of each title. Final sample is 30k (20k known cuisine, 10k "other") |
| 2026-12-17 | Issue | The high-carb title rule dropped "Zucchini Lasagna", the brief's own example of a low-carb Italian dish | Titles that also say zucchini, cauliflower, eggplant, "low carb" or keto are kept. Spec updated to match |

## Repo layout

```
openspec/       specs and changes (how this was built)
src/tastyai/    data, store, mcp_server, agents, memory, evals
tests/          one test per spec scenario
data/           local only, not committed
```
