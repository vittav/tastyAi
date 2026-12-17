## 1. Project setup
- [x] 1.1 `uv init` with Python 3.12, src layout under `src/tastyai/`
- [x] 1.2 Add dependencies: pandas, pyarrow, huggingface_hub, pytest, ruff
- [x] 1.3 Add `.env.example` (empty for now, just the file)
 
## 2. Tests first
- [x] 2.1 Tests for cleaning (dedupe, min ingredients/steps, list parsing)
- [x] 2.2 Tests for cooking time (each scenario in the spec)
- [x] 2.3 Tests for carb level
- [x] 2.4 Tests for cuisine
- [x] 2.5 Tests for diet tags
- [x] 2.6 Test that the sample is the same on two runs with the same seed
- [x] 2.7 Run them and see them fail
 
## 3. Implementation
- [x] 3.1 Download + load only the needed columns, filter `source == "Gathered"` early
- [x] 3.2 Cleaning and list parsing
- [x] 3.3 Time rule
- [x] 3.4 Carb level rule
- [x] 3.5 Cuisine rule
- [x] 3.6 Diet tags rule
- [x] 3.7 Sampling + writing the parquet
- [x] 3.8 CLI entry point: `python -m tastyai.data.pipeline --sample-size 30000`
 
## 4. Check
- [x] 4.1 All tests pass
- [x] 4.2 Run on the real dataset and print a small report: row counts after each step, time distribution, carb level and cuisine counts
- [x] 4.3 Look at ~20 random rows by hand and note anything weird in the README log
 
## 5. Fixes after the first real run
- [x] 5.1 Tests for the new scenarios: times as words, "every N minutes", overnight once, diet tags from the ingredients text
- [x] 5.2 Update the time rule
- [x] 5.3 Update the diet rules to read the ingredients text too
- [x] 5.4 Re-run the pipeline and compare the report with the first run
- [x] 5.5 Check the gluten-free and vegan error rates again and log the result in the README
 