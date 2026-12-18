## MODIFIED Requirements

### Requirement: Reply
The orchestrator SHALL write each reply with one LLM call, in the chat's language, using only facts from the state, the search results and the comparison. It SHALL NOT invent details about ingredients or nutrition. When the search agent loosened filters or found nothing that fits, the reply SHALL say so. Options and comparisons are drawn by code (strips on the web page, a table in the terminal chat), so the reply only summarizes them.

#### Scenario: Options listed
- **WHEN** a search returns 3 candidates
- **THEN** code draws the 3 options (strips on the web page, a table above the reply in the terminal chat), and the reply summarizes them in one sentence and asks which one sounds good

#### Scenario: Filters loosened
- **WHEN** the search agent had to drop the cuisine filter
- **THEN** the reply mentions the options aren't all from that cuisine

## ADDED Requirements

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
