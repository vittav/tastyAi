## ADDED Requirements

### Requirement: Ingredients in search
`search_recipes` SHALL accept an optional `ingredients` list and pass it to the store, and each result SHALL include the used and missing ingredients.

#### Scenario: Ingredients through MCP
- **WHEN** `search_recipes` is called with `ingredients=["chicken", "spinach"]`
- **THEN** it returns the same results as `RecipeStore.search` with those ingredients, each with its used and missing lists
