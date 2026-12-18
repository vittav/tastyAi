## 0. Carbs in the store
- [x] 0.1 Add `carbs_g` to the Recipe model, so it's in the Qdrant payload and in `get_recipe`
- [x] 0.2 Reload Qdrant with `--recreate` and check a point has `carbs_g`

## 1. Setup
- [x] 1.1 Add gradio and `IMAGE_MODEL` to `.env.example`

## 2. Tests first
- [x] 2.1 Scripted fake models for the format call and the image call
- [x] 2.2 One test per scenario
- [x] 2.3 One integration test that chooses a real recipe with the real models (marked so it can be skipped)
- [x] 2.4 Run them and see them fail

## 3. Implementation
- [x] 3.1 Final recipe model (Pydantic) and the format prompt
- [x] 3.2 Finalize step with the count check
- [x] 3.3 Image tool with caching and failure handling
- [x] 3.4 Choose step in the orchestrator calls finalize
- [x] 3.5 Web chat with Gradio
- [x] 3.6 Terminal chat prints the recipe and the image path

## 4. Check
- [x] 4.1 All tests pass
- [x] 4.2 Run the brief's Spanish conversation in the web chat to the end, and once in English
- [x] 4.3 Note the time and cost of the final turn, and log anything weird in the README
