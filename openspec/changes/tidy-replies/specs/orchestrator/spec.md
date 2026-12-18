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
