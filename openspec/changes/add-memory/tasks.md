## 1. Tests first
- [ ] 1.1 Temporary SQLite files and a scripted fake model for the profile call
- [ ] 1.2 One test per scenario
- [ ] 1.3 One integration test: a chat says "I'm vegetarian", ends, and a new chat for the same user searches vegetarian by default (marked so it can be skipped)
- [ ] 1.4 Run them and see them fail

## 2. Implementation
- [ ] 2.1 SQLite checkpointer for the orchestrator, keyed by thread
- [ ] 2.2 Profile model and SQLite store, keyed by user
- [ ] 2.3 Profile update at the end of a chat: prompt, LLM call, merge in code
- [ ] 2.4 Profile loading at the start of a chat and default filters
- [ ] 2.5 `/forget`
- [ ] 2.6 Terminal chat `--user` and `--thread`, web chat name field

## 3. Check
- [ ] 3.1 All tests pass
- [ ] 3.2 Two chats in a row in the web chat for the same name: say a diet in the first, see it applied in the second
- [ ] 3.3 Kill the terminal chat mid-conversation, resume it with `--thread`, and check it continues
- [ ] 3.4 Log the cost of the profile call and anything weird in the README
