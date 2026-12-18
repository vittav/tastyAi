# finalize Specification

## Purpose

TBD - created by archiving change add-finalize-and-image. Update Purpose after archive.

## Requirements

### Requirement: Final recipe
When the user chooses a recipe, the system SHALL get it with `get_recipe` through the chat's MCP connection and make one LLM call that returns a structured recipe in the chat's language: title, a one-line description, total time, ingredients, steps and nutrition per serving. Ingredients and steps SHALL be translations of the original, never new ones.

#### Scenario: Spanish chat
- **WHEN** the user chooses a recipe in a Spanish chat
- **THEN** the title, description, ingredients and steps come back in Spanish

#### Scenario: Nothing added or lost
- **WHEN** the original has 8 ingredients and 5 steps
- **THEN** the final recipe has 8 ingredients and 5 steps, checked in code

#### Scenario: Count mismatch
- **WHEN** the LLM returns a different number of ingredients or steps
- **THEN** the call is retried once, and if it still doesn't match, the original English ingredients and steps are used

### Requirement: Nutrition is honest
Carbs per serving SHALL come from the recipe's `carbs_g` label, so they match what the search filtered on. Calories, protein and fat SHALL be estimated by the same LLM call. All nutrition SHALL be shown as estimated, and the time SHALL say so when `time_is_estimated` is true.

#### Scenario: Carbs match the label
- **WHEN** the recipe's `carbs_g` is 15
- **THEN** the final recipe shows 15 g of carbs, whatever the LLM estimated

#### Scenario: Estimated labels
- **WHEN** the final recipe is shown
- **THEN** the nutrition is marked as an estimate

### Requirement: Dish image
The system SHALL make one image per chosen recipe with the model in `IMAGE_MODEL`, from a prompt built from the English title and main ingredients, and save it to `data/images/<id>.png`. If that file already exists, it SHALL be reused without calling the model.

#### Scenario: First time
- **WHEN** a recipe is chosen for the first time
- **THEN** one image call is made and the image is saved under its id

#### Scenario: Cached
- **WHEN** the same recipe is chosen again
- **THEN** no image call is made and the saved image is used

#### Scenario: Image fails
- **WHEN** the image call fails
- **THEN** the recipe is still shown, and the reply says the image couldn't be made

### Requirement: Web chat
The system SHALL have a Gradio web chat, `python -m tastyai.web`, on `localhost:7860`, that runs the orchestrator and shows the replies, the final recipe and its image. Each browser tab SHALL be its own chat with its own state and MCP connection.

#### Scenario: Full conversation
- **WHEN** the user runs the brief's conversation in the web chat
- **THEN** every reply shows up, and the last one has the recipe and the image

#### Scenario: Two tabs
- **WHEN** two tabs are open
- **THEN** their conversations don't mix

### Requirement: Demo layout
The web chat SHALL use two columns: the chat on the left, and on the right a panel with the current options as short cards (title, time, carb level, diet) and, once a recipe is chosen, its recipe card and image. The name field SHALL be small, at the top. Example messages from the brief's conversation SHALL be buttons under the chat. The trace link SHALL be a small link under each reply, not part of the reply text.

#### Scenario: Options on the side
- **WHEN** a search shows 3 options
- **THEN** the right panel shows 3 cards with title, time and carb level

#### Scenario: Recipe on the side
- **WHEN** a recipe is chosen
- **THEN** the right panel shows the recipe card and the image, and the chat shows a short confirmation

#### Scenario: Example buttons
- **WHEN** the user clicks the first example button
- **THEN** that message is sent as if typed
