## ADDED Requirements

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