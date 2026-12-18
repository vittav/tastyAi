## 1. Tests first
- [x] 1.1 Scripted fake models for the understand and reply calls, fake search agent, MCP server on the in-memory store
- [x] 1.2 One test per scenario
- [x] 1.3 One integration test that runs the brief's Spanish conversation with the real model (marked so it can be skipped)
- [x] 1.4 Run them and see them fail

## 2. Implementation
- [x] 2.1 State model
- [x] 2.2 Language detection
- [x] 2.3 Understand step (structured output) and its prompt
- [x] 2.4 Constraint merging and relative requests in code
- [x] 2.5 Routing: search, compare, choose, other
- [x] 2.6 Reply step and its prompt
- [x] 2.7 Shared MCP connection, and the search agent accepting it
- [x] 2.8 Terminal chat

## 3. Check
- [x] 3.1 All tests pass
- [ ] 3.2 Run the brief's conversation in Spanish, then one in Portuguese and one in English, in the terminal chat
- [x] 3.3 Note tokens and time per turn, and log anything weird in the README
