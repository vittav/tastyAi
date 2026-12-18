# memory Specification

## Purpose

TBD - created by archiving change add-memory. Update Purpose after archive.

## Requirements

### Requirement: Chats survive restarts
The orchestrator SHALL save its state after every turn with the LangGraph SQLite checkpointer in `data/checkpoints.sqlite`, keyed by a thread id. Starting a chat with an existing thread id SHALL continue that conversation.

#### Scenario: Resume
- **WHEN** a chat with thread "abc" is stopped after showing options and started again with `--thread abc`
- **THEN** "how does the first compare to the second?" refers to the same options

#### Scenario: New thread
- **WHEN** a chat starts without a thread id
- **THEN** a new thread id is created and shown

### Requirement: User profile
The system SHALL keep one profile per user in a LangGraph SQLite store (`data/profiles.sqlite`) with: `diet`, `carb_preference`, `prefers_quick`, `liked_cuisines` (up to 5) and `recent_choices` (the last 10 chosen recipes, id and title). The user is identified by a name given in the chat (`--user` in the terminal, a name field on the web), "guest" by default.

#### Scenario: Separate users
- **WHEN** "ana" and "bruno" each have a profile
- **THEN** loading one never returns the other's data

### Requirement: Profile update at the end of a chat
When a chat ends ("exit", the tab closes, or a recipe was chosen and the user leaves), the system SHALL make one LLM call over that chat's messages that returns only what the user said or chose: a diet they stated, a carb or time preference they stated, cuisines they asked for, and the recipe they chose. Code SHALL merge it into the profile: new values replace old ones, lists are deduplicated and capped.

#### Scenario: Stated diet
- **WHEN** the user said "soy vegetariano" during the chat
- **THEN** the profile's `diet` becomes "vegetarian"

#### Scenario: Nothing guessed
- **WHEN** the user only looked at chicken recipes but never said anything about diet
- **THEN** the profile's `diet` doesn't change

#### Scenario: Choice saved
- **WHEN** the user chose "Low Carb Chicken Parmesan"
- **THEN** it's added to `recent_choices`, and the oldest one is dropped if there are already 10

#### Scenario: Chat with nothing to keep
- **WHEN** the chat had only small talk
- **THEN** the profile stays the same

### Requirement: Profile used at the start of a chat
At the start of a chat, the system SHALL load the user's profile. A saved `diet` and `carb_preference` SHALL become the chat's default constraints, which the user can override in the chat. The first reply SHALL say in one short sentence what was remembered.

#### Scenario: Remembered diet
- **WHEN** the profile has `diet="vegetarian"` and the user asks "algo con pasta"
- **THEN** the search uses `diet="vegetarian"` and the reply mentions it was remembered

#### Scenario: Override
- **WHEN** the profile has `carb_preference="low"` and the user says "hoy no me importan los carbohidratos"
- **THEN** that chat searches without a carb filter, and the profile isn't changed until the chat ends

#### Scenario: No profile
- **WHEN** a user has no profile yet
- **THEN** the chat starts with no default constraints and nothing is mentioned

### Requirement: Forget
The command `/forget` SHALL delete the user's profile and confirm it in the chat's language.

#### Scenario: Forget
- **WHEN** the user types `/forget`
- **THEN** their profile is deleted and the next chat starts with no defaults

### Requirement: Dropping a constraint
The understand step SHALL also return the constraints the user wants dropped for this chat (`removed_constraints`), and code SHALL remove them from the chat's constraints, even when they came from the profile.

#### Scenario: Drop a remembered filter
- **WHEN** the chat has `carb_level="low"` from the profile and the user says "hoy no me importan los carbohidratos"
- **THEN** `removed_constraints` contains `carb_level` and the next search has no carb filter
