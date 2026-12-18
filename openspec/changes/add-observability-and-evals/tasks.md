## 1. Setup
- [ ] 1.1 Add langfuse and the three Langfuse variables to `.env.example`
- [ ] 1.2 Make a small fixture recipe file (~300 recipes covering the eval cases) for CI

## 2. Tests first
- [ ] 2.1 Tracing tests with a fake Langfuse client: one trace per turn, session and user set, no crash without keys
- [ ] 2.2 Tests for each deterministic check, on hand-made passing and failing turns
- [ ] 2.3 Tests for the judge's parsing and threshold with a scripted fake model
- [ ] 2.4 Run them and see them fail

## 3. Tracing
- [ ] 3.1 Langfuse callback on every graph run, with session, user and tags
- [ ] 3.2 Image call and profile update as spans, image cost added by hand
- [ ] 3.3 Terminal and web chat print or link the trace id

## 4. Eval suite
- [ ] 4.1 Case format and 8 cases in `evals/cases/` (see the spec)
- [ ] 4.2 Runner: runs each case twice, against the fixture store or the local Qdrant
- [ ] 4.3 Deterministic checks
- [ ] 4.4 LLM judge
- [ ] 4.5 Report, Langfuse scores, exit code, cost stop

## 5. CI
- [ ] 5.1 Workflow: unit tests on every push
- [ ] 5.2 Workflow: eval suite on manual run, using repository secrets

## 6. Check
- [ ] 6.1 All tests pass
- [ ] 6.2 Run the brief's conversation and look at the trace in Langfuse: graph, tokens, cost, latency
- [ ] 6.3 Run the eval suite on the local Qdrant and log the results in the README
