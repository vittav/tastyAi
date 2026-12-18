# search-agent Specification

## Purpose

TBD - created by archiving change add-search-agent. Update Purpose after archive.

## Requirements

### Requirement: Search agent
The system SHALL have a search agent built as a LangGraph ReAct agent that uses the recipe MCP tools over stdio and the model in `OPENROUTER_MODEL` with temperature 0. Its input is the user's request (any language), optional constraints (`max_time`, `carb_level`, `cuisine`, `diet`) and optional ids to exclude (options already shown). It SHALL be runnable with `python -m tastyai.agents.search_agent "<request>"`.

#### Scenario: Request with constraints
- **WHEN** the agent gets "low-carb Italian dinner" with `carb_level="low"` and `cuisine="italian"`
- **THEN** its first search uses those filters

#### Scenario: Excluded ids
- **WHEN** the agent gets ids to exclude
- **THEN** none of them appear in the candidates

### Requirement: Search in English
The agent SHALL always write the search query in English, even when the request is in another language, because English queries give much better results on this data.

#### Scenario: Spanish request
- **WHEN** the request is "algo rápido con pasta"
- **THEN** the query sent to `search_recipes` is in English, like "quick pasta dish"

### Requirement: Words become filters
The agent SHALL turn words about time into a filter when no `max_time` was given: "quick", "fast", "rápido" and similar mean `max_time=30`.

#### Scenario: Quick
- **WHEN** the request is "quick chicken dinner" with no constraints
- **THEN** the search uses `max_time=30`

#### Scenario: Given constraint wins
- **WHEN** the request says "quick" but `max_time=45` was given
- **THEN** the search uses 45

### Requirement: Judge results and loosen filters
The agent SHALL check each result against the request and skip obvious misfits (like a dessert when the request is a dinner), instead of trusting similarity scores. When fewer than 2 results fit, it SHALL search again after loosening one filter, in this order: cuisine first, then time (50% more), then carb level. It SHALL never loosen `diet`. It SHALL do at most 3 searches, and this limit SHALL be enforced in code, not only in the prompt.

#### Scenario: Good first search
- **WHEN** the first search returns 3 results that fit
- **THEN** the agent stops after 1 search

#### Scenario: Too few results
- **WHEN** a search with `cuisine="italian"` and `max_time=20` returns 1 fitting result
- **THEN** the next search drops `cuisine` and keeps `max_time=20`

#### Scenario: Diet stays
- **WHEN** the request has `diet="vegetarian"`
- **THEN** every search keeps that filter and every candidate is vegetarian

#### Scenario: Search limit
- **WHEN** the agent has already searched 3 times
- **THEN** any further search call is refused and the agent returns what it has

#### Scenario: Misfit skipped
- **WHEN** a search for a dinner returns a cake among the results
- **THEN** the cake isn't a candidate

### Requirement: Structured output
The agent SHALL return 2-3 candidates (id, title, total_time_min, carb_level and a one-line reason in English), the filters it ended up using, the list of filters it loosened, the number of searches, and a short note when nothing fit well. Every candidate id SHALL come from a search result in this run, checked in code.

#### Scenario: Normal result
- **WHEN** the search goes well
- **THEN** the output has 2 or 3 candidates and an empty list of loosened filters

#### Scenario: Loosened
- **WHEN** the agent had to drop `cuisine`
- **THEN** the loosened list says "cuisine"

#### Scenario: Nothing fits
- **WHEN** 3 searches give no fitting result
- **THEN** the output has 0 or 1 candidates and a note saying nothing fit well

#### Scenario: Invented id
- **WHEN** the model returns an id that no search returned
- **THEN** that candidate is dropped from the output

### Requirement: Time filter needs a time word
Code SHALL only accept a `max_time` chosen by the model when the request contains a time word from a fixed list ("quick", "fast", "rápido", "rapido", "minutes", "minutos" and similar). Otherwise the search runs without it.

#### Scenario: No time word
- **WHEN** the request is "cena italiana" with no constraints and the model sets `max_time=30`
- **THEN** the search runs without `max_time`

### Requirement: Obvious high-carb titles are dropped for low carb
When the search uses `carb_level="low"`, code SHALL drop results whose title has an obvious high-carb word (pasta, spaghetti, noodle, macaroni, lasagna, bread, pizza, cake, pie, cookie, brownie and similar) before the model sees them, because the carb tag misses ingredients that are only in the ingredient lines. Titles that also say zucchini, cauliflower, eggplant, "low carb" or keto are kept.

#### Scenario: Pasta in a low-carb search
- **WHEN** a low-carb search returns "Perfect Pasta Supper"
- **THEN** it isn't shown to the model and isn't a candidate

#### Scenario: Low-carb version of a high-carb dish
- **WHEN** a low-carb search returns "Zucchini Lasagna"
- **THEN** it's shown to the model and can be a candidate

### Requirement: Reasons stick to what the results show
The candidates' reasons SHALL only mention what the search results show (title, cuisine, time, carb level, diet). They SHALL NOT claim anything about ingredients the agent hasn't seen.

#### Scenario: No sugar request
- **WHEN** the request is "a vegan dessert with no sugar"
- **THEN** no reason says a recipe "does not contain sugar"

### Requirement: Junk titles are skipped
Code SHALL drop results whose title is made only of generic words (meal, dish, food, recipe, dinner, lunch, supper) and articles, before the model sees them.

#### Scenario: Generic title
- **WHEN** a search returns "A Meal"
- **THEN** it isn't shown to the model and isn't a candidate

#### Scenario: Short real title
- **WHEN** a search returns "Poke Salad"
- **THEN** it's kept

### Requirement: Loosened filters stop mattering
Once a filter has been loosened, the search agent SHALL NOT prefer results that still match it.

#### Scenario: Cuisine dropped
- **WHEN** cuisine "american" was dropped and the results include a better steak from another cuisine
- **THEN** the better steak can be picked over the American one

#### Scenario: One-word real dish
- **WHEN** a search returns "Goulash"
- **THEN** it's kept

### Requirement: Dish name for title matches
When the request names a dish, the search agent SHALL search with the dish name alone, so the title keyword match can find it.

#### Scenario: Filet mignon
- **WHEN** the request includes "filet mignon"
- **THEN** one search uses "filet mignon" as the query

### Requirement: Three options
The search agent SHALL return 3 candidates when 3 results fit the request, and fewer only when fewer fit.

#### Scenario: Enough results
- **WHEN** a search returns 5 results that fit
- **THEN** the agent returns 3 candidates

### Requirement: Ingredient requests
When the request has a list of ingredients, the search agent SHALL pass it to `search_recipes`, and each candidate's reason SHALL say which listed ingredients it uses, taken from the search result.

#### Scenario: Fridge request
- **WHEN** the request has ingredients chicken, spinach and cream
- **THEN** every search sends those ingredients, and each reason names the ones that recipe uses

### Requirement: Not a meal
Code SHALL drop results whose title says they're a seasoning, rub, spice mix, sauce, dressing or drink, before the model sees them, unless the request asks for one.

#### Scenario: Herb mix
- **WHEN** a dinner search returns "Italian Herb Mix With Parmesan"
- **THEN** it isn't a candidate

#### Scenario: Asked for a sauce
- **WHEN** the request is "a sauce for pasta"
- **THEN** sauces are kept
