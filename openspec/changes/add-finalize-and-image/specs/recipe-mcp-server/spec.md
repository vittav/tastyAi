## MODIFIED Requirements

### Requirement: Get a recipe
`get_recipe(id)` SHALL return the full recipe (title, ingredients, directions, time, carb level, carbs per serving, cuisine, diet tags, link).

#### Scenario: Existing id
- **WHEN** `get_recipe` gets a loaded id
- **THEN** it returns the full recipe with ingredients, directions and `carbs_g`

#### Scenario: Unknown id
- **WHEN** `get_recipe` gets an id that doesn't exist
- **THEN** it returns a "not found" message with that id instead of failing