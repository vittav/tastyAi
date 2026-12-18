## ADDED Requirements

### Requirement: Junk titles are skipped
Code SHALL drop results whose title is too generic to be a real recipe (fewer than two words that aren't articles, or only words like meal, dish, food, recipe, dinner, lunch) before the model sees them.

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