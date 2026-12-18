## 1. Setup
- [ ] 1.1 Add the dependencies
- [ ] 1.2 Add `OPENROUTER_API_KEY` and `OPENROUTER_MODEL` to `.env.example`

## 2. Tests first
- [ ] 2.1 A scripted fake chat model that returns tool calls, and the MCP server on the in-memory store
- [ ] 2.2 One test per scenario
- [ ] 2.3 One integration test with the real model and real data (marked so it can be skipped)
- [ ] 2.4 Run them and see them fail

## 3. Implementation
- [ ] 3.1 Input and output models (Pydantic)
- [ ] 3.2 Prompt in its own file
- [ ] 3.3 The agent, with the search limit and id check in code
- [ ] 3.4 CLI entry point

## 4. Check
- [ ] 4.1 All tests pass
- [ ] 4.2 Run the CLI on "cena italiana baja en carbohidratos", "algo rápido com frango", "quick vegetarian pasta" and "a vegan dessert with no sugar" (should loosen or say nothing fits)
- [ ] 4.3 Note the tokens and time per run, and log anything weird in the README
