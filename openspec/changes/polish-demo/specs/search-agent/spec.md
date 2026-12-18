## ADDED Requirements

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