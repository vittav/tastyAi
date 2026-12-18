## ADDED Requirements

### Requirement: Junk titles are skipped
Code SHALL drop results whose title is too generic to be a real recipe (fewer than two words that aren't articles, or only words like meal, dish, food, recipe, dinner, lunch) before the model sees them.

#### Scenario: Generic title
- **WHEN** a search returns "A Meal"
- **THEN** it isn't shown to the model and isn't a candidate

#### Scenario: Short real title
- **WHEN** a search returns "Poke Salad"
- **THEN** it's kept
