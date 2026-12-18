## 1. Tests first
- [ ] 1.1 FastAPI test client with fake orchestrator sessions
- [ ] 1.2 One test per scenario
- [ ] 1.3 One integration test that runs the brief's Spanish conversation through the API with the real models (marked so it can be skipped)
- [ ] 1.4 Run them and see them fail

## 2. Implementation
- [ ] 2.1 Response models (Pydantic)
- [ ] 2.2 Session manager: one orchestrator and MCP connection per thread, idle close, profile save on close
- [ ] 2.3 `POST /api/chat`
- [ ] 2.4 Turn metrics
- [ ] 2.5 `GET /api/images/{id}`, `GET`/`DELETE /api/profile/{user}`, `GET /api/threads/{thread_id}`
- [ ] 2.6 Errors as friendly replies

## 3. Check
- [ ] 3.1 All tests pass
- [ ] 3.2 Run the brief's conversation with curl and check every field
- [ ] 3.3 Log anything weird in the README
