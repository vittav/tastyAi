# recipe-store Specification

## Purpose

TBD - created by archiving change add-recipe-store. Update Purpose after archive.

## Requirements

### Requirement: Build the embedding text
The store SHALL embed a short text per recipe made of the title, the cuisine (when it isn't "other") and the first 12 items of `ner`, like `Chicken Cacciatore. Italian. chicken, tomatoes, onion, ...`. Directions are not embedded.

#### Scenario: Known cuisine
- **WHEN** the recipe is "Chicken Cacciatore", cuisine "italian", ner ["chicken", "tomatoes", "onion"]
- **THEN** the text is `Chicken Cacciatore. Italian. chicken, tomatoes, onion`

#### Scenario: Other cuisine
- **WHEN** the cuisine is "other"
- **THEN** the cuisine part is left out

#### Scenario: Long ingredient list
- **WHEN** `ner` has more than 12 items
- **THEN** only the first 12 are used

### Requirement: Embed locally
The store SHALL use fastembed with `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` (384 dimensions) for both recipes and queries. The embedder SHALL be injectable so unit tests can use a fake one.

#### Scenario: Multilingual match
- **WHEN** the collection has "Chicken Cacciatore" and "Chocolate Chip Cookies" and the query is "pollo a la cazadora"
- **THEN** "Chicken Cacciatore" comes first

### Requirement: Load into Qdrant
The loader SHALL read `data/recipes_clean.parquet` and upsert every recipe into the `recipes` collection (cosine distance) in batches, using the recipe `id` as point id and the whole recipe as payload. It SHALL create payload indexes on `total_time_min` (integer), `carb_level`, `cuisine` and `diet_tags` (keyword).

#### Scenario: Everything is loaded
- **WHEN** the parquet has N recipes
- **THEN** the collection has N points, each with the same id as its recipe

#### Scenario: Rerun without duplicates
- **WHEN** the loader runs twice
- **THEN** the collection still has N points

#### Scenario: Recreate
- **WHEN** the loader runs with `--recreate`
- **THEN** the collection is dropped and loaded from scratch

#### Scenario: Missing parquet
- **WHEN** `data/recipes_clean.parquet` doesn't exist
- **THEN** the loader stops with a message telling you to run the data pipeline first

### Requirement: Search with filters
`RecipeStore.search(query, max_time=None, carb_level=None, cuisine=None, diet=None, limit=5)` SHALL return up to `limit` recipe summaries (id, title, cuisine, total_time_min, carb_level, diet_tags, score), best first. Every filter given SHALL be applied inside Qdrant, not after.

#### Scenario: Time filter
- **WHEN** searching with `max_time=30`
- **THEN** every result has `total_time_min` of 30 or less

#### Scenario: Carb filter
- **WHEN** searching with `carb_level="low"`
- **THEN** every result is "low"

#### Scenario: Carb filter as a ceiling
- **WHEN** searching with `carb_level="medium"`
- **THEN** results can be "low" or "medium", never "high"

#### Scenario: Cuisine and diet filters
- **WHEN** searching with `cuisine="italian"` and `diet="vegetarian"`
- **THEN** every result is Italian and has "vegetarian" in `diet_tags`

#### Scenario: Nothing matches
- **WHEN** no recipe fits the filters
- **THEN** the result is an empty list, not an error

### Requirement: Get a full recipe
`RecipeStore.get(id)` SHALL return the full recipe (all fields from the parquet) or `None` if the id doesn't exist.

#### Scenario: Existing id
- **WHEN** getting an id that was loaded
- **THEN** the full recipe comes back, including ingredients and directions

#### Scenario: Unknown id
- **WHEN** getting an id that doesn't exist
- **THEN** the result is `None`

### Requirement: Title keyword match
The store SHALL add a full-text index on `title` to the existing collection, without re-embedding. `RecipeStore.search` SHALL merge recipes whose title contains the query's main words with the semantic results, applying the same filters to both, and put title matches first.

#### Scenario: Dish the embeddings don't know
- **WHEN** searching "filet mignon"
- **THEN** recipes with "filet mignon" in the title come first

#### Scenario: Filters still apply
- **WHEN** searching "filet mignon" with `carb_level="low"`
- **THEN** only low-carb title matches are returned

#### Scenario: No title match
- **WHEN** no title contains the query's words
- **THEN** the results are the same as before

### Requirement: Ingredient search
The store SHALL add a full-text index on the ingredient lines to the existing collection, without re-embedding. `RecipeStore.search` SHALL accept a list of ingredients (in English). When given, it SHALL return recipes that use at least one of them, ranked first by how many of them they use and then by the semantic score, with the same filters as any search. Each summary SHALL say which listed ingredients the recipe uses and which it doesn't.

#### Scenario: Ranked by coverage
- **WHEN** searching with ingredients chicken, spinach and cream
- **THEN** recipes using all three come before recipes using two, and those before recipes using one

#### Scenario: Matched and missing
- **WHEN** a recipe uses chicken and cream but not spinach
- **THEN** its summary lists chicken and cream as used and spinach as missing

#### Scenario: Plurals
- **WHEN** the listed ingredient is "tomatoes"
- **THEN** recipes with "tomato" in their ingredients match

#### Scenario: Filters still apply
- **WHEN** searching with ingredients and `diet="vegetarian"`
- **THEN** only vegetarian recipes come back
