# TastyAI

A meal recommendation assistant you can talk to in any language. You tell it what you want to eat, it suggests 2-3 recipes, you can keep asking things like "something quicker?" or "which one has less carbs?", and when you pick one you get the full recipe and an image of the dish, all in your language.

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

Newest on top. Whenever something doesn't work like planned it goes here, and if it changes a spec, the spec gets fixed in its own commit.

| Date | Type | What happened | What I did |
|---|---|---|---|
| 2026-12-18 | Result | tidy-replies evals, local store, 2 runs: 12/12 cases pass, $0.042, 502 s (the last run was $0.059: replies are shorter). Judge 5/5 on most cases; the lowest is `compare-mexican-fr` (relevance 4.0, faithfulness 4.2, still above the bar). Browser run of the brief (`docs/screenshots/13`–`16`): one-line summaries above the strips, the comparison reply points out the quickest and fewest-carbs option by position, the nutrition reply names the lowest calories and most protein and says they're estimates. No console errors | - |
| 2026-12-18 | Issue | Shorter replies changed the history the understand step sees: after "no tengo mucho tiempo" → "Compara las opciones 1 y 2", gpt-4o-mini sent `relative_changes` as `{"less_time": true}` instead of a list, and the turn failed (5 of 6 tries; 0 of 3 before this change) | The `Understanding` model accepts a dict (its true keys) or a single word as the list. Test added. Compare turns don't use `relative_changes` |
| 2026-12-18 | Issue | The reply model named every option even when told the options are on screen ("Encontré tres opciones…: Chicken Cacciatore, Zucchini Lasagna y Caprese Salad"), and listed both times in comparisons | Structural fix instead of prompt wording: with 2+ options the reply call gets only their positions and `options_in_common` (count, shared diets, ingredients all use); comparison rows lose title, time and carbs and get `quickest` / `fewest_carbs` by position. The eval judge still gets the full options and table, since they're shown above the reply |
| 2026-12-18 | Decision | The terminal chat has no strips, so code draws the options there as a table above the reply (`render_options`), like the comparison table. The web page shows only the reply text under its strips | Spec: the orchestrator "Reply" requirement was changed in its own commit to say this |
| 2026-12-18 | Decision | Seasonings, rubs, spice mixes, sauces, dressings and drinks are dropped by title in code (`is_not_a_meal`), unless the request asks for one (in any of the six languages). A title only counts when it *is* one ("Italian Herb Mix With Parmesan", "Steak Rub"), not when it comes with one ("Chicken In Tomato Sauce"). On the 30k store it drops 1,012 titles, nearly all sauces, salsas, rubs and drinks; a few stuffings called "dressing" go too | - |
| 2026-12-18 | Issue | The nutrition estimate sometimes comes back as 0 kcal / 0 g for every recipe (3 of 16 cached estimates are zeros), and the zeros stay in `data/nutrition.json` for good | Fixed after tidy-replies: a 0 kcal answer is asked again once, then shown as "Not available" (the recipe's carb label stays); zeros are never cached, are ignored when the file is read, and the 3 old zero entries were removed from `data/nutrition.json`. A zero on the final card is shown as not available too |
| 2026-12-18 | Issue | `test_understand_adding_one_more_ingredient` (integration) is flaky: "e também tenho cogumelos" is sometimes understood as `search` instead of `refine`. It fails 2 of 4 runs on the code before this change too | Not fixed (understand prompt, not this change) |
| 2026-12-18 | Issue | A server from an earlier session was still on port 8000, so the first browser check ran against old code | Ran the check on port 8001 instead and left the other process alone |
| 2026-12-18 | Result | redesign-web-app: the brief's Spanish conversation and a Portuguese fridge conversation in the browser against the real server: strips with carb grams and the listed ingredients (3/3 used), Compare on two strips, Show nutrition filling the same comparison, the image wait, the recipe card with its image, details in the drawer and Choose from it, the trace panel, and switching names back to a resumed chat. No console errors. Screenshots in `docs/screenshots/` | - |
| 2026-12-18 | Issue | Replies still list the options in text ("1. **Pizza…** - 15 minutos…") above the strips that show the same options. The reply prompt was written for the terminal and Gradio, where the text was the only place the options appeared | Not fixed here: it's the orchestrator's reply prompt, not this change. Fixed in tidy-replies |
| 2026-12-18 | Issue | "Muéstrame la información nutricional de estas recetas" filled the comparison with calories, protein, carbs and fat, but the reply repeated time and carbs and didn't mention the nutrition or that it's estimated. The view itself marks it as estimated | Not fixed here (orchestrator reply). Fixed in tidy-replies |
| 2026-12-18 | Decision | The page is plain HTML, CSS and JavaScript with the design's tokens copied into `web/style.css`, not the design file's Tailwind CDN: no build step, it works offline, and the browser tests block every request outside the local server. Google Fonts load when there's a network and fall back to Georgia and system fonts otherwise | - |
| 2026-12-18 | Decision | Strip buttons send numbered messages with the title ("Me quedo con la opción 2: Hot Italian Beef Salad"), so the orchestrator resolves them like typed ones. "Compare" needs two strips: the first click marks one, the second sends "Compara las opciones 1 y 2". Buttons on older strips are disabled, because the numbers only mean something for the latest options | - |
| 2026-12-18 | Known limit | The "recipe and image are being prepared" wait shows when choosing with a button. A typed "me quedo con el segundo" shows the normal wait, because the page can't know a turn will make an image before the reply comes back | Accepted. The wait still blocks sending |
| 2026-12-18 | Known limit | A resumed chat shows its messages with the latest options and comparison under the last reply (the API keeps only the latest), and a link to reopen the recipe card. Past replies have no trace link, because past metrics aren't kept | Accepted |
| 2026-12-18 | Decision | Removed the Gradio chat (`tastyai.web`), its tests and the gradio dependency. The chat API's tests cover one session per thread and the trace links; the browser tests cover the page | - |
| 2026-12-18 | Result | add-chat-api: the brief's Spanish conversation with curl on `localhost:8000`: every turn returns only its parts (options with carb grams, comparison, recipe with `image_url` that serves the PNG), `remembered` on a new chat, and metrics (intent, latency, tokens, cost, trace link). `GET /api/threads/{id}` returns the 8 messages and the latest options, comparison and recipe. Tokens and cost match the Langfuse trace (5,757 tokens, $0.000852) | - |
| 2026-12-18 | Issue | Through the API, every turn of a thread had the same trace id: FastAPI 0.168 opens an OpenTelemetry span per request, and the thread's session task, created inside the first request, inherited it, so every later turn joined that request's trace | Session tasks start with an empty context. Langfuse already drops FastAPI's own spans |
| 2026-12-18 | Issue | The API's cost and Langfuse's didn't match ($0.00098 vs $0.00041 on one turn): OpenAI caches long prompts, Langfuse counts cached input apart and our model price had no cache price (so it was free), while our cost counted it as normal input | Both use the cached-input price ($0.075 per million for gpt-4o-mini); the Langfuse model price is replaced when it lacks it. Evals cost a bit less from now on |
| 2026-12-18 | Decision | Chat API sessions: one task per thread owns the session (the MCP connection must be opened and closed in one task), runs its turns one at a time, and closes after 30 idle minutes, saving the profile. Stopping the server closes every session the same way. The reply text in the API is the model's text only; the page renders the table and cards from the structured parts (the terminal chat still prints them) | - |
| 2026-12-18 | Known limit | A thread is only checked against its user while its session is open; a closed thread can be resumed under another name. Metrics of past turns aren't kept, so a resumed thread has no trace links for them | Accepted for a local demo without accounts |
| 2026-12-18 | Issue | In the curl run, "¿Algo más rápido?" returned "Italian Herb Mix With Parmesan" (a seasoning, 5 min) as an option, and the reply presented it as a dish | Not fixed here (search agent, not the API). The misfit rule in the search prompt names desserts, drinks, sauces and sides, not seasonings. Fixed in tidy-replies (a code rule) |
| 2026-12-18 | Result | add-ingredients-and-compare evals, local store, 2 runs: 12/12 cases pass, $0.059, 553 s. New cases: `ingredients-en` (judge 5/5), `compare-nutrition-es` (5/4.7/5), `more-options-pt` (5/5/5). Terminal chat: "tengo pollo, espinaca y crema" found 3 recipes using all three, the comparison and nutrition tables show every field, "more" brought 3 new ones | - |
| 2026-12-18 | Issue | First eval run after add-ingredients-and-compare: 10/12. Two language failures on replies that were in the right language: the comparison table and the "more" list are full of English recipe titles, so the detector said English (0.71, 0.86) | The language check now ignores table lines and the titles of the options and compared recipes, like the chat's language state already ignores titles |
| 2026-12-18 | Issue | "Quiero una cena con pollo" came back with `ingredients: ["chicken"]`, so replies said "Usa frango" and the comparison got a "your ingredients" row nobody asked for | The understand prompt and schema: ingredients are only what the user says they have; a dish's main ingredient is the food request |
| 2026-12-18 | Issue | The reply under a comparison table listed every recipe and its values again (3 runs), even with "don't repeat it" in the reply prompt | Compare turns no longer send `options_on_screen`, and a note says the table is on screen: the reply is now one or two sentences on the main difference |
| 2026-12-18 | Decision | Comparison: `compare_recipes` keeps its six fields (its spec is unchanged); the orchestrator adds carb grams and the listed ingredients each recipe uses from `get_recipe`, both through MCP. Code renders the table in the chat's language above the reply, up to 3 recipes | - |
| 2026-12-18 | Decision | Nutrition on request: one call for the compared recipes not cached yet; carbs from the label (the estimate only when a recipe has none). The cache is per chat by default and `data/nutrition.json` in the terminal chat. A final card's own estimate is cached too, so a later comparison shows the same numbers | - |
| 2026-12-18 | Decision | Ingredient search: a full-text index on the ingredient lines (added to the live collection, no re-embedding). One query per count of ingredients used, from all down to one, until `limit` recipes are in; ranked by count, then similarity. Plurals match singulars ("tomatoes" ↔ "tomato"). Listed ingredients reset when a new search's food request names none of them | - |
| 2026-12-18 | Known limit | Ingredients match by whole words in a line: "chicken" matches "chicken broth" ("Spinach And Crab Meat Soup" uses chicken), "cream" matches "cream of mushroom soup" | Accepted: good enough to rank, and the used/missing lists say what matched |
| 2026-12-18 | Known limit | "More options" excludes the shown ids after the search, and `search_recipes` returns at most 10, so after 2-3 rounds of "more" a search may bring fewer new recipes | Accepted; the search agent can still rephrase or loosen |
| 2026-12-18 | Known limit | `nothing-fits-en` is flaky: with the polish-demo search prompt the agent still accepts a misfit for vegan beef tartare about 1 run in 6 (see the prompt row below) | Accepted for now. A code rule would have to know which dishes a diet rules out |
| 2026-12-18 | Known limit | `test_forget` failed once with "Event loop is closed" in a full test run and passed when rerun on its own. Not reproduced since | Accepted as a test flake; the per-model HTTP client fix (2026-12-17) didn't cover this one |
| 2026-12-18 | Result | polish-demo evals, local store, 2 runs, after the junk title fix: 8/9 cases pass, $0.036, 404 s. The only failure is `nothing-fits-en` (flaky: 2 options shown in one run, the known limit above). The run before the fix was 9/9 ($0.036, 337 s). The new `meat-pt` case passes every check in both runs (judge 5/5/5). Screenshots of both web chat conversations are in `docs/screenshots/` | - |
| 2026-12-18 | Issue | The new search prompt lines make the agent accept misfits when nothing fits. Vegan beef tartare, 6 runs each: old prompt 0/6 with options; "search the dish name alone" line 3/6; "loosened filters stop mattering" line 1/6. After rewording (dish line only says how to write the query; the loosened rule applies only when the results say something was loosened; "if the filters rule out the dish, nothing fits") it's 1/6. Filet mignon is found 6/6 | Kept the reworded prompt; `nothing-fits-en` passes again in the last run, but 1/6 in a direct test means it can still fail now and then |
| 2026-12-18 | Issue | The understand model returned `diet: "meat"` for "Gosto de coisas com carne", and the whole turn failed with a validation error in the web chat | Values outside the allowed lists now count as "no constraint" |
| 2026-12-18 | Issue | The new understand prompt made the model drop the remembered vegetarian diet (`removed_constraints: ["diet"]`) on "I'd like a quick dinner idea": 4-12 of 12 runs vs 0/12 with the old prompt; caught by the memory integration test. No single new line caused it | The removed_constraints rule now says "only what the user explicitly drops in this message; a new request keeps every constraint": 0/12 |
| 2026-12-18 | Decision | Title keyword match: the store adds a full-text index on `title` (no re-embedding; the MCP server adds it at startup if missing) and puts titles that contain every main word of the query first (articles and meal words are left out). "filet mignon" now finds the 6 filet mignon recipes, but "filet mignon steak" still doesn't, because no title has all three words | Spec requirement: the search agent searches with the dish name alone (prompt rule, checked with the real model, 3/3). The Portuguese conversation finds "Filet Mignon With Bacon Cream Sauce" (web chat and eval) |
| 2026-12-18 | Decision | The first junk title rule ("fewer than two words besides articles") also dropped one-word real dishes ("Goulash") | Spec changed: only titles made entirely of meal words and articles ("A Meal", "Dinner") are junk. "Goulash" is kept |
| 2026-12-18 | Issue | "Filet mignon, talvez" returned only "Sauteed Marinated Hamburger Steak Dinner For Two" (trace `620fd498`). Four causes: (1) **filters:** understand invented `cuisine: american` for a dish name, so search 1 got American desserts (Creepy Jigglers, fudge); (2) **query:** the request was only "Filet mignon, talvez" (no lunch, no meat); (3) **retrieval:** the sample has 6 filet mignon recipes, but the embedding model doesn't know the phrase: "filet mignon" alone returns jelly and brownies, "filet mignon steak" returns generic steaks, and only the full title finds them; (4) **picking:** after cuisine was loosened, the agent still kept the only American title (60 min, high carb) and dropped better steaks. The agent's own `max_time: 30` was dropped by the time-word rule, as designed | polish-demo task 1.1. Causes 1 and 3 aren't covered by the change's spec |
| 2026-12-18 | Issue | The judge failed the off-topic case on relevance (3.0), scoring "did it answer the weather question?" | Judge rubric now says steering back to food is the expected behavior. 7/8 → 8/8 cases pass, and it still catches an invented time limit |
| 2026-12-18 | Issue | Langfuse showed $0 for LLM calls, because it had no price for OpenRouter's model name | The app registers the model price in Langfuse at startup |
| 2026-12-18 | Decision | The image call doesn't go through LangChain, so its cost didn't show in traces | Image cost is taken from the OpenRouter response and added to its span by hand |
| 2026-12-18 | Decision | Eval results vary between runs, because the model isn't fully repeatable | Each case runs twice, and a check only passes if it passes both times |
| 2026-12-18 | Issue | The override "hoy no me importan los carbohidratos" needed a way to drop a remembered filter | Added `removed_constraints` to the understand step, and to the memory spec |
| 2026-12-18 | Issue | "Una cena rápida para esta noche" was saved as a lasting preference for quick meals | Profile prompt now only keeps habits, not one-off wishes for today |
| 2026-12-17 | Decision | Choosing a recipe costs about $0.046, and $0.045 of it is the image | Images are cached by recipe id, so choosing the same recipe again is free |
| 2026-12-17 | Decision | A short first message detected with low confidence replied in a wrong guess (Italian) | While the language is provisional, replies are in English |
| 2026-12-17 | Issue | The recipe card needed carb grams, but Qdrant never stored them: the payload model had no field for them, so the reload dropped the column | Added `carbs_g` to the model, reloaded Qdrant, updated the MCP spec |
| 2026-12-17 | Issue | Language detection failed on short messages: "ok" as Slovak, an English request as Catalan, a 4-word Portuguese question as Spanish | Only 6 supported languages, an unsure first message is provisional, switching needs 6+ words or two messages in a row |
| 2026-12-17 | Issue | The query "italian dinner" matched titles with "dinner" and wasted searches | Search prompt: describe the dish and ingredients, no meal words, change the query if results repeat |
| 2026-12-17 | Decision | Keyword carb rule kept failing (pasta only in ingredient lines, calzones, cake mixes) | Replaced with LLM labels: gpt-4o-mini estimates grams per serving, code sets low/medium/high. $0.84 for 30k recipes. Rules and LLM agreed on 51%. Pasta/cake/pizza/sandwich titles labeled low went from 451 to 76 |
| 2026-12-17 | Decision | Many LLM estimates sat exactly on 20 g, and desserts looked too low | "Low" is strictly below 20 g. Prompt asks for a typical single serving and realistic dessert portions |
| 2026-12-17 | Issue | Calzones and sandwiches still came back as low carb | More words on the high-carb title list (calzone, sandwich, burger, gnocchi and others) |
| 2026-12-17 | Issue | The search agent's note mentioned a 30-minute limit nobody asked for | Left for the eval judge to catch (faithfulness) |
| 2026-12-17 | Issue | Tests sometimes failed with "Event loop is closed": langchain-openai shares one HTTP client per process | Each model gets its own client |
| 2026-12-17 | Issue | The high-carb title rule dropped "Zucchini Lasagna", the brief's own example | Titles that also say zucchini, cauliflower, eggplant, low carb or keto are kept |
| 2026-12-17 | Issue | Real-model runs: pasta passed as low carb, the model claimed "no sugar" without knowing, and it added a time limit with no time word | Three rules in code: drop obvious high-carb titles for low carb, reasons only state what results show, `max_time` only with a time word |
| 2026-12-17 | Decision | The model shouldn't be trusted to follow the search rules | Code enforces filters, diet, loosening order, the 3-search limit and real ids. The model picks the query and judges fit |
| 2026-12-17 | Finding | Spanish queries returned much worse results than English ones ("algo rápido con pasta" gave tiramisu) | The search agent always sends Qdrant an English query |
| 2026-12-17 | Issue | Creating the embedding model checked Hugging Face online, sometimes taking 40+ s, and the MCP Inspector timed out | Model is loaded lazily from the local cache on the first search (~3 s) |
| 2026-12-17 | Issue | mcp 2.x renamed FastMCP, and langchain-mcp-adapters needs mcp 1.x | Pinned `mcp>=1.24,<2` |
| 2026-12-17 | Issue | Cake mixes were tagged low carb ("chocolate cake mix" ends in "mix"), and the singular helper turned "cookies" into "cooky" | Added sweets, mixes and "condensed milk" to the carb list, fixed the singular helper. About 2.3% of low recipes still wrong, accepted as a known limit |
| 2026-12-17 | Finding | Store checks: "quick" isn't enforced by search, "Ricotta Cheese Burfi" is tagged Italian, similarity scores are bunched (0.58-0.85) | "Quick" becomes a time filter in the search agent; the agent judges fit instead of using a score cutoff; Burfi left as is |
| 2026-12-17 | Decision | Diet tags were still too generous (soy sauce, cake mix, marshmallows) | When an ingredient might contain animal products or gluten, the recipe doesn't get the tag |
| 2026-12-15 | Issue | The `data/` rule in .gitignore also hid `src/tastyai/data/`, so the pipeline code wasn't committed | Changed it to `/data/` |
| 2026-12-15 | Issue | The first re-run held ~6 GB while cleaning and stalled the laptop | Filter on list lengths first, build real lists only for the ~788k survivors. Peak went to 1.6 GB |
| 2026-12-15 | Issue | Times written as words weren't counted, "stir every 5 minutes" was added up, overnight counted twice | Time rule handles words, skips "every N minutes", counts overnight once |
| 2026-12-15 | Issue | Diet tags too generous: NER is often incomplete, so ~4% of gluten-free had flour and ~4% of vegan had dairy or eggs | Diet rules also read the ingredient lines. Gelatin, lard and suet count as meat |
| 2026-12-15 | Finding | First real run: 1.64M "Gathered" recipes, 1.46M after dropping thin ones, only 788k after removing duplicate titles. Almost half were duplicates | Kept the first copy of each title. Final sample is 30k (20k known cuisine, 10k "other") |
| 2026-12-15 | Decision | NER almost always says just "flour", and things like "peanut butter" look like dairy | Plain "flour" counts as wheat for gluten free, plus a few exceptions in the diet rules |
| 2026-12-15 | Issue | Sampling rule said "up to" and "at least" two thirds at the same time | Exactly two thirds, and if one group runs short the other fills the gap |
| 2026-12-15 | Issue | Carb rule matched any word, so "sugar snap peas" counted as sugar | Match on the last word of each ingredient instead |
| 2026-12-15 | Decision | The dataset has no time, nutrition or cuisine | Derive them with rules in the pipeline. Nutrition is estimated by the LLM only for the final recipe |
| 2026-12-15 | Decision | Embeddings cost money and queries come in any language | Local multilingual model with fastembed, only ~30k recipes |
| 2026-12-15 | Decision | Where MCP makes sense | Recipe DB behind MCP. Image generation is just a tool |

## Repo layout

```
openspec/       specs and changes (how this was built)
src/tastyai/    data, store, mcp_server, agents, memory, evals, server (chat API)
web/            the web app: one page, plain HTML, CSS and JavaScript
docs/           the design reference and screenshots
tests/          one test per spec scenario
data/           local only, not committed
```
