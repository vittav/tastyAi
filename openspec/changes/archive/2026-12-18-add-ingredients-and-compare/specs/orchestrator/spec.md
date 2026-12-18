## ADDED Requirements

### Requirement: Ingredients from the user
The understand step SHALL return any ingredients the user lists, in English, and add them to the running request. They SHALL stay until the user removes them or starts a new topic.

#### Scenario: Listed ingredients
- **WHEN** the user says "tengo pollo, espinaca y crema"
- **THEN** the search uses ingredients chicken, spinach and cream

#### Scenario: Adding one more
- **WHEN** the user then says "e também tenho cogumelos"
- **THEN** the next search uses chicken, spinach, cream and mushrooms

### Requirement: More options
The understand step SHALL have a `more` intent ("show me more", "other options"). It SHALL search again with the same request and filters, excluding every option already shown.

#### Scenario: More
- **WHEN** 3 options were shown and the user says "mostre mais opções"
- **THEN** up to 3 new options are shown and none of them was shown before

### Requirement: Compare by what matters
A comparison SHALL show, for each compared option side by side: total time, carb level and grams, number of ingredients, number of steps, diet tags and, when the user listed ingredients, how many of them it uses. It SHALL compare up to 3 options, all shown options by default.

#### Scenario: Compare all
- **WHEN** 3 options are shown and the user says "compare them"
- **THEN** the comparison has those 3 options with every field above

#### Scenario: Compare two
- **WHEN** the user says "compare the first and the third"
- **THEN** only those 2 are compared

### Requirement: Nutrition on request
When the user asks for nutrition in a comparison, the system SHALL make one LLM call that estimates calories, protein and fat per serving for the compared recipes, use the carbs from each recipe's label, and mark everything as estimated. The estimates SHALL be cached by recipe id and reused by the final recipe card. Without the request, no nutrition call is made.

#### Scenario: Asked
- **WHEN** after a comparison the user asks "and the nutrition?"
- **THEN** one nutrition call is made and the comparison shows calories, protein, carbs and fat for each, marked as estimated

#### Scenario: Not asked
- **WHEN** the user only compares
- **THEN** no nutrition call is made

#### Scenario: Reused
- **WHEN** the user then chooses one of the compared recipes
- **THEN** the final card shows the same calories, protein and fat
