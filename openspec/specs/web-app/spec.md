# web-app Specification

## Purpose

The web interface: a name screen saved in the browser, recipe options as cards, conversational recipe comparison, a side drawer for details and the final recipe with its AI-generated image, and a trace panel with each turn's metrics.

## Requirements

### Requirement: Design
The web app SHALL be a single page in `web/`, served by the chat API at `/`, following the design in `docs/design/` ("The Sunlit Test Kitchen"): its colors, fonts (Lora, Instrument Sans, JetBrains Mono), the masthead, the chat column, the recipe strips with a carb-colored edge, and the right drawer. It SHALL NOT have suggested-message buttons.

#### Scenario: Look
- **WHEN** the app opens
- **THEN** it uses the design's colors, fonts and masthead, and there are no suggested-message buttons

### Requirement: Names in the browser
The app SHALL open on a name screen. Names SHALL be saved in the browser's local storage, most recent first. The user can pick a saved name, add a new one, or remove one from the list. A button in the masthead SHALL go back to the name screen to switch. Each name SHALL remember its last thread id in local storage and resume it.

#### Scenario: First visit
- **WHEN** the app opens with no saved names
- **THEN** it asks for a name, and after starting, that name is saved

#### Scenario: Pick a saved name
- **WHEN** "Ana" and "Vitor" are saved and the user picks "Vitor"
- **THEN** Vitor's last chat is resumed, with his messages and options

#### Scenario: Switch
- **WHEN** the user clicks the switch button and picks "Ana"
- **THEN** Ana's chat opens and nothing from Vitor's chat shows

#### Scenario: Remove a name
- **WHEN** the user removes "Ana" from the list
- **THEN** she's gone from the list in this browser

### Requirement: Recipe options
Options SHALL show as strips with title, total time, a carb badge with grams, diet tags and, when the user listed ingredients, which of them the recipe uses. Each strip SHALL have "View details", "Compare" and "Choose this" buttons that send the matching message through the chat, in the chat's language.

#### Scenario: Strips
- **WHEN** a turn returns 3 options
- **THEN** 3 strips show with all their fields

#### Scenario: Buttons are messages
- **WHEN** the user clicks "Choose this" on the second strip in a Spanish chat
- **THEN** a Spanish message choosing it is sent and appears in the chat

### Requirement: Comparison view
A comparison SHALL show as columns side by side with the fields the API returns, and a "Show nutrition" button that asks for nutrition through the chat. When nutrition arrives, it SHALL appear in the same view, marked as estimated.

#### Scenario: Compare
- **WHEN** a turn returns a comparison of 3 options
- **THEN** 3 columns show time, carbs, ingredients, steps and diet tags

#### Scenario: Add nutrition
- **WHEN** the user clicks "Show nutrition"
- **THEN** calories, protein, carbs and fat appear for each, marked as estimated

### Requirement: Recipe drawer
Details SHALL open in the right drawer without an image, with a button to choose the recipe. The final recipe SHALL open in the drawer as a card with the image, description, tags, ingredients, numbered steps and nutrition marked as estimated. The chat SHALL keep only a short confirmation.

#### Scenario: Details
- **WHEN** a turn returns details
- **THEN** the drawer shows ingredients and steps and no image

#### Scenario: Final card
- **WHEN** a turn returns a chosen recipe
- **THEN** the drawer shows the card with the image

### Requirement: Remembered pill and trace panel
The masthead SHALL show a pill with the name and what the profile applied (for example diet and carb preference). Under each reply, a small "trace" link SHALL open a panel with the turn's intent, latency, tokens and cost, and a link to the Langfuse trace when there is one.

#### Scenario: Remembered
- **WHEN** Vitor's profile applied vegetarian
- **THEN** the pill says Vitor and vegetarian

#### Scenario: Trace panel
- **WHEN** the user clicks "trace" under a reply
- **THEN** the panel shows that turn's intent, latency, tokens and cost and links to Langfuse

### Requirement: Waiting
While a turn runs, the app SHALL show that it's working and block sending another message. A turn that makes an image SHALL say the image is being made.

#### Scenario: Image wait
- **WHEN** the user chooses a recipe that has no cached image
- **THEN** the app shows that the recipe and image are being prepared until the turn ends
