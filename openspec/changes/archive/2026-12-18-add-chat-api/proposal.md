## Why
The new interface needs real data, not text to scrape: the options, the comparison, the details, the recipe card, the image and the trace numbers as structured fields. Gradio can't render the design, so the orchestrator gets a small HTTP API that any page can talk to.

## What Changes
- A FastAPI server, `python -m tastyai.server`, on `localhost:8000`.
- One endpoint per turn that returns the reply plus structured data for whatever the turn produced.
- Endpoints for images, the user's profile (read and forget) and resuming a thread.
- One orchestrator session per thread on the server, with its MCP connection, closed after being idle.
- Each turn returns its own metrics (intent, latency, tokens, cost, trace link), the same numbers as in Langfuse.

## Out of scope
- The page itself (`redesign-web-app`)
- Accounts, logins or deploying the server anywhere but locally
- Streaming replies word by word

## Impact
- New capability: `chat-api`
- New code: `src/tastyai/server/`
- New dependencies: fastapi, uvicorn
