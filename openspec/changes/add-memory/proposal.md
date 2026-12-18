## Why
Right now everything is forgotten when a chat ends, and a restart loses the conversation too. The brief asks for an efficient way to save session information that captures what matters about the user. A vegetarian shouldn't have to say it every time.

## What Changes
- Short-term: the conversation state is saved per chat with the LangGraph SQLite checkpointer, so a chat survives a restart and can be resumed.
- Long-term: a small profile per user (diet, carb preference, likes quick meals, liked cuisines, recent choices), saved in a LangGraph SQLite store.
- The profile is updated once at the end of a chat, with one cheap LLM call that only keeps what the user said or chose. Code merges it into the existing profile.
- At the start of a chat, the profile is loaded: diet and carb preference become default filters, and the first reply says what was remembered so the user can change it.
- A `/forget` command clears the user's profile.
- The terminal chat takes `--user` and `--thread`; the web chat has a name field.

## Out of scope
- Accounts, logins or passwords
- Remembering whole conversations across chats (only the profile carries over)
- Tracing (next change)

## Impact
- New capability: `memory`
- New code: `src/tastyai/memory/`
- Orchestrator: loads the profile at the start, saves it at the end
- Files: `data/checkpoints.sqlite`, `data/profiles.sqlite` (git-ignored)
