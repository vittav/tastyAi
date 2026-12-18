## 1. Tests first
- [x] 1.1 Fake model client that returns scripted batch answers
- [x] 1.2 One test per scenario
- [x] 1.3 Run them and see them fail

## 2. Implementation
- [x] 2.1 Prompt in its own file
- [x] 2.2 Batching, parallel calls, retries
- [x] 2.3 Saving results as they come and resuming
- [x] 2.4 Grams to level, fallback to the rule label
- [x] 2.5 Writing the new columns to the parquet
- [x] 2.6 CLI `python -m tastyai.data.llm_labels [--limit N]`

## 3. Run
- [x] 3.1 Run on 200 recipes, check the cost estimate and look at 20 results by hand
- [x] 3.2 Run on all 30k
- [x] 3.3 Reload Qdrant with `--recreate`

## 4. Check
- [x] 4.1 All tests pass
- [x] 4.2 Compare rules vs LLM labels and log the numbers in the README
- [x] 4.3 Run the search agent on "cena italiana baja en carbohidratos" with `--carb-level low --cuisine italian` and log what comes back
