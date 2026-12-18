# orchestrator Specification

## Purpose

TBD - created by archiving change add-orchestrator. Update Purpose after archive.

## Requirements

### Requirement: Conversation state
The orchestrator SHALL be a LangGraph graph that owns the conversation state: the messages, the user's language, the current constraints (`max_time`, `carb_level`, `cuisine`, `diet`), the options shown so far and the chosen recipe. No other part of the system keeps conversation state. Within a chat, the state SHALL survive between turns.

#### Scenario: State carries over
- **WHEN** the user asked for low-carb Italian and then says "something quicker?"
- **THEN** the next search still has `carb_level="low"` and `cuisine="italian"`

### Requirement: Language
The orchestrator SHALL detect the language with a plain function (no LLM), choosing only among English, Spanish, Portuguese, French, Italian and German, and reply in that language for the whole chat. English recipe titles SHALL be removed from the message before detecting.

#### Scenario: Spanish chat
- **WHEN** the first message is "Hola, busco una cena italiana que sea baja en carbohidratos"
- **THEN** every reply in the chat is in Spanish

#### Scenario: Unsupported language ruled out
- **WHEN** the first message is "I'd like a quick Mexican dinner" and the detector leans to Catalan
- **THEN** the reply is in English

### Requirement: Language switching
If the first message is detected below 0.9 confidence, the language SHALL be provisional and replies are in English until the next message of 4 or more words sets it. After that, the language SHALL switch only on a message of 6 or more words, or after two messages in a row in the new language.

#### Scenario: Unsure first message
- **WHEN** the first message is detected below 0.9 confidence and the next is "quiero algo con pollo"
- **THEN** the first reply is in English and the chat's language is Spanish from the second reply on

#### Scenario: Short message doesn't switch
- **WHEN** a Portuguese chat gets "Qual delas demora menos?" and it's detected as Spanish
- **THEN** the reply is still in Portuguese

#### Scenario: Real switch
- **WHEN** a Spanish chat gets "Actually, can you answer in English from now on?"
- **THEN** the replies switch to English

### Requirement: Understand each message
For each message, the orchestrator SHALL make one LLM call with structured output that returns: the intent (`search`, `refine`, `compare`, `choose` or `other`), any new constraints, any relative change ("less time", "less carbs"), and which shown option the user means, if any (first, second, by name).

#### Scenario: New search
- **WHEN** the message is "busco una cena italiana baja en carbohidratos"
- **THEN** the intent is `search` with `cuisine="italian"` and `carb_level="low"`

#### Scenario: Refine with a reference
- **WHEN** the options are Chicken Cacciatore and Zucchini Lasagna and the message is "Me gusta el Cacciatore, pero no tengo mucho tiempo. ¿Algo más rápido?"
- **THEN** the intent is `refine`, the relative change is "less time" and the option meant is Chicken Cacciatore

#### Scenario: Compare
- **WHEN** the message is "how does the prep time of the first compare to the second?"
- **THEN** the intent is `compare` with the first two options

#### Scenario: Choose
- **WHEN** the message is "I'll go with the second one"
- **THEN** the intent is `choose` with the second option

### Requirement: Constraints merged in code
Code SHALL merge new constraints into the current ones, with new values replacing old ones. Code SHALL turn relative changes into filters: "less time" sets `max_time` just under the time of the option the user means (or of the fastest option shown, if none), and never below 10; "less carbs" sets `carb_level` one step below that option's level. On a `refine`, options already shown SHALL be excluded from the new search.

#### Scenario: Quicker than an option
- **WHEN** the user means Chicken Cacciatore, which takes 60 minutes, and asks for something quicker
- **THEN** the new search uses `max_time=59` and excludes the options already shown

#### Scenario: Less carbs
- **WHEN** the option meant is "medium" carb and the user asks for less carbs
- **THEN** the new search uses `carb_level="low"`

#### Scenario: Already lowest
- **WHEN** the option meant is already "low" carb and the user asks for less carbs
- **THEN** the filter stays "low" and the reply says these are already the lowest-carb options

### Requirement: Routing
The orchestrator SHALL route each turn by intent: `search` and `refine` call the search agent with the merged constraints; `compare` calls `compare_recipes` on the options meant; `choose` saves the chosen recipe and confirms it; `other` gets a short reply that steers back to finding a meal.

#### Scenario: Compare doesn't search
- **WHEN** the intent is `compare`
- **THEN** the search agent isn't called and the answer uses `compare_recipes`

#### Scenario: Choose
- **WHEN** the intent is `choose` with the second option
- **THEN** the state's chosen recipe is the second option's id and the reply confirms it

#### Scenario: Off topic
- **WHEN** the message is "what's the weather like?"
- **THEN** no search runs and the reply brings the user back to meals, in their language

#### Scenario: Option that doesn't exist
- **WHEN** the user picks "the fourth one" and only 3 options were shown
- **THEN** nothing is chosen and the reply asks which one they mean

### Requirement: Reply
The orchestrator SHALL write each reply with one LLM call, in the chat's language, using only facts from the state, the search results and the comparison. It SHALL NOT invent details about ingredients or nutrition. When the search agent loosened filters or found nothing that fits, the reply SHALL say so. Options and comparisons are drawn by code (strips on the web page, a table in the terminal chat), so the reply only summarizes them.

#### Scenario: Options listed
- **WHEN** a search returns 3 candidates
- **THEN** code draws the 3 options (strips on the web page, a table above the reply in the terminal chat), and the reply summarizes them in one sentence and asks which one sounds good

#### Scenario: Filters loosened
- **WHEN** the search agent had to drop the cuisine filter
- **THEN** the reply mentions the options aren't all from that cuisine

### Requirement: One MCP connection per chat
The orchestrator SHALL open one MCP connection when a chat starts and close it when the chat ends, and the search agent SHALL use that connection instead of starting its own server on every search.

#### Scenario: Several searches, one server
- **WHEN** a chat runs 3 searches
- **THEN** the MCP server is started once

### Requirement: Terminal chat
The system SHALL have a terminal chat, `python -m tastyai.chat`, that runs the orchestrator turn by turn until the user types "exit".

#### Scenario: Chat session
- **WHEN** the user runs the chat and types messages
- **THEN** each message gets a reply, and the state carries over until "exit"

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

### Requirement: Replies don't repeat the page
When a turn returns options or a comparison, the reply SHALL NOT list each option's title, time or carbs. It SHALL give one short sentence about the result and ask the next question.

#### Scenario: Options
- **WHEN** a turn returns 3 options
- **THEN** the reply doesn't list the 3 titles

### Requirement: Nutrition reply
When a turn adds nutrition to a comparison, the reply SHALL point out what stands out in the nutrition (lowest calories, most protein), not time or carbs.

#### Scenario: Nutrition asked
- **WHEN** the user asks for nutrition in a comparison
- **THEN** the reply mentions calories or protein
