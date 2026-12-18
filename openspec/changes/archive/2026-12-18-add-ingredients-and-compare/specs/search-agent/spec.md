## ADDED Requirements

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
