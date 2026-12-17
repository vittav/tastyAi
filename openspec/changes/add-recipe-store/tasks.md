## 1. Setup
- [x] 1.1 Add qdrant-client and fastembed
- [x] 1.2 Add `QDRANT_URL` and `QDRANT_COLLECTION` to `.env.example`

## 2. Tests first
- [x] 2.1 Fixture: ~10 hand-made recipes and an in-memory Qdrant (`QdrantClient(":memory:")`)
- [x] 2.2 Fake embedder for unit tests so they don't download the model
- [x] 2.3 Tests for the embedding text
- [x] 2.4 Tests for loading (count, ids, no duplicates on rerun, recreate)
- [x] 2.5 Tests for `search` with each filter, and for `get`
- [x] 2.6 One integration test with the real model: Spanish query finds the English recipe (marked so it can be skipped)
- [x] 2.7 Run them and see them fail

## 3. Implementation
- [x] 3.1 Embedding text builder
- [x] 3.2 Collection setup + payload indexes
- [x] 3.3 Batch loader with progress
- [x] 3.4 `RecipeStore.search` and `RecipeStore.get`
- [x] 3.5 CLI: `python -m tastyai.store.load [--recreate]`

## 4. Check
- [x] 4.1 All tests pass
- [x] 4.2 Load the real ~30k recipes and note how long it took
- [x] 4.3 Check the collection in the Qdrant dashboard
- [x] 4.4 Try 5 queries by hand (English, Spanish, Portuguese, with and without filters) and log anything weird in the README
