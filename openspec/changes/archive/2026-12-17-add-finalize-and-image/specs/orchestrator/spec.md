## MODIFIED Requirements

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