## ADDED Requirements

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
