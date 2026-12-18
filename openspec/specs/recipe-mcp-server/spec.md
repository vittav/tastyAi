# recipe-mcp-server Specification

## Purpose

TBD - created by archiving change add-recipe-mcp-server. Update Purpose after archive.

## Requirements

### Requirement: One door to the recipes
The system SHALL expose recipe data to agents only through a FastMCP server that wraps `RecipeStore`. It SHALL run over stdio with `python -m tastyai.mcp_server`, and the store SHALL be injectable so tests can use an in-memory one.

#### Scenario: Tools are listed
- **WHEN** a client connects and lists the tools
- **THEN** it sees `search_recipes`, `get_recipe` and `compare_recipes`, each with a description that explains its arguments

### Requirement: Search recipes
`search_recipes(query, max_time?, carb_level?, cuisine?, diet?, limit=5)` SHALL return the same summaries as `RecipeStore.search` with the same arguments. Its description SHALL say that `carb_level` is a ceiling and that `max_time` is in minutes. `limit` SHALL be capped at 10.

#### Scenario: Same results as the store
- **WHEN** `search_recipes` is called with `query="chicken"` and `max_time=30`
- **THEN** it returns the same ids, in the same order, as `RecipeStore.search` with those arguments

#### Scenario: Limit is capped
- **WHEN** `limit` is 50
- **THEN** at most 10 results come back

#### Scenario: Bad filter value
- **WHEN** `carb_level` is something other than low, medium or high
- **THEN** the tool returns an error message listing the allowed values instead of failing

#### Scenario: Nothing found
- **WHEN** no recipe fits
- **THEN** the tool returns an empty list

### Requirement: Get a recipe
`get_recipe(id)` SHALL return the full recipe (title, ingredients, directions, time, carb level, carbs per serving, cuisine, diet tags, link).

#### Scenario: Existing id
- **WHEN** `get_recipe` gets a loaded id
- **THEN** it returns the full recipe with ingredients, directions and `carbs_g`

#### Scenario: Unknown id
- **WHEN** `get_recipe` gets an id that doesn't exist
- **THEN** it returns a "not found" message with that id instead of failing

### Requirement: Compare recipes
`compare_recipes(ids, fields?)` SHALL return the chosen fields of each recipe side by side. The allowed fields are `total_time_min`, `carb_level`, `cuisine`, `diet_tags`, `n_ingredients` and `n_steps`, and when no fields are given it SHALL use all of them.

#### Scenario: Default fields
- **WHEN** `compare_recipes` gets two ids and no fields
- **THEN** it returns every allowed field for both recipes, with `n_ingredients` and `n_steps` counted from the recipe

#### Scenario: Chosen fields
- **WHEN** `fields` is `["total_time_min"]`
- **THEN** only the time comes back for each recipe

#### Scenario: One unknown id
- **WHEN** one of the ids doesn't exist
- **THEN** the others are still compared and the missing one is marked "not found"

#### Scenario: Unknown field
- **WHEN** `fields` has a name that isn't allowed
- **THEN** the tool returns an error message listing the allowed fields

### Requirement: Ingredients in search
`search_recipes` SHALL accept an optional `ingredients` list and pass it to the store, and each result SHALL include the used and missing ingredients.

#### Scenario: Ingredients through MCP
- **WHEN** `search_recipes` is called with `ingredients=["chicken", "spinach"]`
- **THEN** it returns the same results as `RecipeStore.search` with those ingredients, each with its used and missing lists
