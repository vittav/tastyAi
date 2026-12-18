# observability Specification

## Purpose

TBD - created by archiving change add-observability-and-evals. Update Purpose after archive.

## Requirements

### Requirement: Trace every turn
Every chat turn SHALL produce one Langfuse trace, using the Langfuse LangChain callback on the orchestrator run. The trace SHALL have the chat's thread id as session, the user's name as user, and the chat's language as a tag, and SHALL contain the LLM calls, the search agent's loop and tool calls, with tokens, cost and latency.

#### Scenario: Turn traced
- **WHEN** the user sends a message
- **THEN** one trace is created with the session and user set, and the search agent's tool calls appear inside it

#### Scenario: Whole chat in one session
- **WHEN** a chat has 5 turns
- **THEN** Langfuse shows 5 traces under the same session

### Requirement: Calls outside LangChain
The image call and the profile update SHALL appear as spans in the trace of the turn they belong to. The image span SHALL carry its cost, taken from the OpenRouter response.

#### Scenario: Image cost visible
- **WHEN** a recipe is chosen and an image is made
- **THEN** the turn's trace has an image span with its cost, and the turn's total cost includes it

#### Scenario: Cached image
- **WHEN** a cached image is used
- **THEN** the span shows it was cached and has no cost

### Requirement: Tracing is optional
When the Langfuse variables are missing or Langfuse can't be reached, the chat SHALL still work, without traces and without errors shown to the user.

#### Scenario: No keys
- **WHEN** `LANGFUSE_PUBLIC_KEY` isn't set
- **THEN** the chat works normally and logs one warning at start

### Requirement: Trace id in the chat
The terminal chat SHALL print each turn's trace id, and the web chat SHALL show a link to the trace, so a turn can be looked up quickly.

#### Scenario: Trace link
- **WHEN** a turn finishes in the web chat with tracing on
- **THEN** a link to that turn's trace is shown under the reply
