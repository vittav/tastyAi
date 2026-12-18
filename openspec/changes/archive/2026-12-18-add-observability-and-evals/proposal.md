## Why
The brief asks for two things the system doesn't have yet: every interaction should be inspectable as traces (tokens, cost, latency, the agent graph), not ad hoc prints, and there should be an evaluation suite that can run as a regression check in CI, with both deterministic checks and an LLM judge. We've also collected a list of known reply problems (a hidden drink, an invented time limit in a note, a restart after "ok") that need a way to be caught.

## What Changes
- Langfuse tracing on every turn: one trace per turn, grouped by chat (session) and user, with the LLM calls, tool calls, search agent loop, image call and profile update inside it, including tokens, cost and latency.
- The image call's cost is added to the trace by hand, since it doesn't go through LangChain.
- An eval suite of scripted conversations, each run twice because the model isn't fully repeatable.
- Deterministic checks in code: language, constraints respected, real ids, options not repeated on refine, recipe counts, comparison without a new search, cost and latency limits.
- An LLM judge that scores relevance, faithfulness to the tool results, and follow-up handling.
- Results printed, sent to Langfuse as scores, and an exit code for CI.
- A small committed recipe set so the suite can run in CI without the full Qdrant.
- GitHub Actions: unit tests on every push, the eval suite on manual run.

## Out of scope
- Dashboards or alerts beyond what Langfuse shows
- Hosting Langfuse anywhere but locally
- Fixing the reply problems the suite finds (they get logged)

## Impact
- New capabilities: `observability`, `evals`
- New code: `src/tastyai/observability.py`, `src/tastyai/evals/`, `evals/cases/`, `.github/workflows/`
- New fixture: a small recipe file for CI
- Needs `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_HOST` in `.env`
- New dependency: langfuse
