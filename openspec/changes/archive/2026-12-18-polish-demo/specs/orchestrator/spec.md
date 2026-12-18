## ADDED Requirements

### Requirement: Food request carries over
The state SHALL keep a short running description of what the user wants to eat, in English. The understand step SHALL update it with every food word the user adds (an ingredient, a dish, a meal), and every search SHALL use it instead of only the latest message. A message that adds a food preference SHALL be treated as a `refine`, not as `other`.

#### Scenario: Preferences add up
- **WHEN** the user says "Estou com vontade de almoçar", then "Gosto de coisas com carne", then "Filet mignon, talvez"
- **THEN** the second and third messages each run a search, and the third search's request includes lunch, meat and filet mignon

#### Scenario: New topic replaces it
- **WHEN** the user had asked for chicken and then says "actually, I want a dessert"
- **THEN** the running request becomes about a dessert

### Requirement: Details without choosing
The understand step SHALL have a `details` intent for requests like "tell me more about it". It SHALL show that recipe's ingredients and steps in the chat's language, without choosing it and without making an image, and then ask if the user wants it.

#### Scenario: Details
- **WHEN** one option is shown and the user says "Quero mais detalhes dele"
- **THEN** the reply shows its ingredients and steps in Portuguese, no image is made, and the recipe isn't chosen

#### Scenario: Details then choose
- **WHEN** the user asked for details and then says "quero essa"
- **THEN** that recipe is chosen and the image is made

### Requirement: Short answers keep the context
When options are on screen, a short answer ("não", "ok", "sim", "hmm") SHALL be answered in the context of those options, never as a new conversation.

#### Scenario: No after details
- **WHEN** options are on screen and the user says "Não"
- **THEN** the reply asks what they'd change about the options (time, carbs, ingredient), and doesn't ask what they'd like to eat as if starting over

### Requirement: Replies fit the number of options
The reply SHALL adapt to the number of options: with one option it SHALL present it as the one found and offer to search differently, not ask "which of them".

#### Scenario: One option
- **WHEN** the search returns one candidate
- **THEN** the reply doesn't ask which of the options the user prefers

### Requirement: No cuisine guessed from a dish
The understand step SHALL only set `cuisine` when the user names a cuisine or a country, never from a dish name.

#### Scenario: Dish name only
- **WHEN** the user says "Filet mignon, talvez"
- **THEN** no cuisine filter is set