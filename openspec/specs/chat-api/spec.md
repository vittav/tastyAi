# chat-api Specification

## Purpose

TBD - created by archiving change add-chat-api. Update Purpose after archive.

## Requirements

### Requirement: Chat endpoint
The system SHALL run a FastAPI server with `python -m tastyai.server` on `localhost:8000`. `POST /api/chat` SHALL take a user name, an optional thread id and a message, run one orchestrator turn, and return: the thread id, the chat's language, the reply text, and only the parts this turn produced: `options`, `comparison`, `details`, `recipe` (with `image_url`), `remembered` (what the profile applied) and `metrics`.

#### Scenario: New chat
- **WHEN** a message is sent without a thread id
- **THEN** a new thread is created and its id is returned

#### Scenario: Options
- **WHEN** a turn searches
- **THEN** the response has `options`, each with id, title, time, carb level and grams, diet tags and used/missing ingredients

#### Scenario: Chosen recipe
- **WHEN** a turn chooses a recipe
- **THEN** the response has `recipe` with the full card and an `image_url` served by this API

### Requirement: Sessions
The server SHALL keep one orchestrator session per thread, with its own MCP connection, and reuse it for every turn of that thread. A session idle for 30 minutes SHALL be closed, saving the user's profile as at the end of a chat.

#### Scenario: Same thread
- **WHEN** two turns use the same thread id
- **THEN** the second one sees the state of the first

#### Scenario: Two users
- **WHEN** two threads run at the same time for different users
- **THEN** their states and profiles don't mix

#### Scenario: Idle
- **WHEN** a session is idle for 30 minutes
- **THEN** it's closed and the profile is saved

### Requirement: Turn metrics
Each response SHALL include `metrics`: intent, latency in ms, tokens, cost in dollars (including a new image), and the Langfuse trace id and link when tracing is on. The numbers SHALL match the turn's trace.

#### Scenario: Metrics
- **WHEN** a search turn finishes with tracing on
- **THEN** the response has its intent, latency, tokens, cost and trace link

### Requirement: Supporting endpoints
The server SHALL serve `GET /api/images/{id}` from the image cache, `GET /api/profile/{user}` and `DELETE /api/profile/{user}` (forget), and `GET /api/threads/{thread_id}` with the thread's messages and its latest options, comparison and recipe, so a page can resume it.

#### Scenario: Resume
- **WHEN** a page reloads and asks for its thread
- **THEN** it gets the messages and the latest options, comparison and recipe

#### Scenario: Forget
- **WHEN** `DELETE /api/profile/ana` is called
- **THEN** Ana's profile is deleted and her next chat has no defaults

### Requirement: Errors are replies
When a turn fails, the endpoint SHALL return a short apology in the chat's language and the error in `metrics`, never an HTML error page.

#### Scenario: Model down
- **WHEN** the model call fails
- **THEN** the response has a friendly reply and status 200, and the error is in `metrics`
