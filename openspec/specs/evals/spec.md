# evals Specification

## Purpose

TBD - created by archiving change add-observability-and-evals. Update Purpose after archive.

## Requirements

### Requirement: Eval cases
The suite SHALL read scripted conversations from `evals/cases/` (one YAML file each), with the user messages, the expected language and the expectations to check per turn. It SHALL ship with at least 8 cases: the brief's Spanish conversation, a Portuguese one, an English one, a comparison, a "less carbs" refine, a vegetarian request, an off-topic message, and a request where nothing fits.

#### Scenario: Case loaded
- **WHEN** the suite starts
- **THEN** it loads every case file and fails early with a clear message if one is malformed

### Requirement: Runs and stores
The runner SHALL run each case twice, because the model isn't fully repeatable, and a check passes only if it passes on both runs. It SHALL run against a small committed fixture recipe file loaded into an in-memory store (`--store fixture`, the default, used in CI) or against the local Qdrant (`--store local`). It SHALL stop if the run's estimated cost passes $0.50.

#### Scenario: Flaky check
- **WHEN** a check passes on the first run and fails on the second
- **THEN** it's reported as failed and marked flaky

#### Scenario: CI store
- **WHEN** the suite runs with `--store fixture`
- **THEN** it needs no Qdrant server

### Requirement: Deterministic checks
The suite SHALL check in code, per turn where it applies: the reply is in the expected language; every candidate respects the constraints in force (carb level, time, diet, cuisine unless loosened); every candidate id exists; a refine doesn't repeat options already shown; a comparison doesn't call the search agent; a final recipe has the same number of ingredients and steps as the original; and each turn stays under 20 s and $0.01 (not counting a new image).

#### Scenario: Constraint broken
- **WHEN** a low-carb turn returns a "medium" candidate without having loosened the filter
- **THEN** the constraint check fails for that turn

#### Scenario: Language broken
- **WHEN** a Spanish case gets an Italian reply
- **THEN** the language check fails

### Requirement: LLM judge
The suite SHALL ask a judge model (`JUDGE_MODEL`, default `OPENROUTER_MODEL`) to score each turn from 1 to 5 on: relevance of the options to the request, faithfulness of the reply to the tool results (nothing invented, nothing relevant hidden), and handling of follow-ups. A case passes the judge when every average is 4 or more.

#### Scenario: Invented fact
- **WHEN** a reply mentions a time limit nobody asked for
- **THEN** the faithfulness score for that turn is below 4

#### Scenario: Judge answer broken
- **WHEN** the judge's answer can't be parsed
- **THEN** it's retried once, and then the turn is marked "not judged" instead of failing the suite

### Requirement: Report and exit code
At the end, the suite SHALL print a table per case with each check and judge score, the total cost and time, send the results to Langfuse as scores on the traces, and exit with code 1 if any deterministic check failed or any case's judge average is below 4.

#### Scenario: All good
- **WHEN** every check passes and every judge average is 4 or more
- **THEN** the exit code is 0

#### Scenario: Something failed
- **WHEN** one deterministic check fails
- **THEN** the exit code is 1 and the table shows which

### Requirement: CI
The repository SHALL have GitHub Actions that run the unit tests on every push without any secrets, and run the eval suite with `--store fixture` on manual dispatch, using `OPENROUTER_API_KEY` from repository secrets.

#### Scenario: Push
- **WHEN** a commit is pushed
- **THEN** the unit tests run and no model is called
