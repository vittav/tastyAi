## 1. Setup
- [ ] 1.1 Add qdrant-client and fastembed
- [ ] 1.2 Add `QDRANT_URL` and `QDRANT_COLLECTION` to `.env.example`

## 2. Tests first
- [ ] 2.1 Fixture: ~10 hand-made recipes and an in-memory Qdrant (`QdrantClient(":memory:")`)
- [ ] 2.2 Fake embedder for unit tests so they don't download the model
- [ ] 2.3 Tests for the embedding text
- [ ] 2.4 Tests for loading (count, ids, no duplicates on rerun, recreate)
- [ ] 2.5 Tests for `search` with each filter, and for `get`
- [ ] 2.6 One integration test with the real model: Spanish query finds the English recipe (marked so it can be skipped)
- [ ] 2.7 Run them and see them fail

## 3. Implementation
- [ ] 3.1 Embedding text builder
- [ ] 3.2 Collection setup + payload indexes
- [ ] 3.3 Batch loader with progress
- [ ] 3.4 `RecipeStore.search` and `RecipeStore.get`
- [ ] 3.5 CLI: `python -m tastyai.store.load [--recreate]`

## 4. Check
- [ ] 4.1 All tests pass
- [ ] 4.2 Load the real ~30k recipes and note how long it took
- [ ] 4.3 Check the collection in the Qdrant dashboard
- [ ] 4.4 Try 5 queries by hand (English, Spanish, Portuguese, with and without filters) and log anything weird in the README
