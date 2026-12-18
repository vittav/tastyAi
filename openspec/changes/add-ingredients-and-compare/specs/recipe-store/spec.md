## ADDED Requirements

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
