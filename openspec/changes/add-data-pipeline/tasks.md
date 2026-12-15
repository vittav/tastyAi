## 1. Project setup
- [ ] 1.1 `uv init` with Python 3.12, src layout under `src/tastyai/`
- [ ] 1.2 Add dependencies: pandas, pyarrow, huggingface_hub, pytest, ruff
- [ ] 1.3 Add `.env.example` (empty for now, just the file)
 
## 2. Tests first
- [ ] 2.1 Tests for cleaning (dedupe, min ingredients/steps, list parsing)
- [ ] 2.2 Tests for cooking time (each scenario in the spec)
- [ ] 2.3 Tests for carb level
- [ ] 2.4 Tests for cuisine
- [ ] 2.5 Tests for diet tags
- [ ] 2.6 Test that the sample is the same on two runs with the same seed
- [ ] 2.7 Run them and see them fail
 
## 3. Implementation
- [ ] 3.1 Download + load only the needed columns, filter `source == "Gathered"` early
- [ ] 3.2 Cleaning and list parsing
- [ ] 3.3 Time rule
- [ ] 3.4 Carb level rule
- [ ] 3.5 Cuisine rule
- [ ] 3.6 Diet tags rule
- [ ] 3.7 Sampling + writing the parquet
- [ ] 3.8 CLI entry point: `python -m tastyai.data.pipeline --sample-size 30000`
 
## 4. Check
- [ ] 4.1 All tests pass
- [ ] 4.2 Run on the real dataset and print a small report: row counts after each step, time distribution, carb level and cuisine counts
- [ ] 4.3 Look at ~20 random rows by hand and note anything weird in the README log
 