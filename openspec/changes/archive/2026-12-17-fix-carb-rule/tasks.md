## 1. Tests first
- [x] 1.1 Tests for the new scenarios
- [x] 1.2 Run them and see them fail

## 2. Implementation
- [x] 2.1 Update the high-carb list and add the "condensed milk" phrase
- [x] 2.2 Re-run the pipeline and compare carb level counts with the last run
- [x] 2.3 Reload Qdrant with `--recreate`

## 3. Check
- [x] 3.1 All tests pass
- [x] 3.2 Search "chocolate dessert" with `carb_level="low"`. Known limit: still 1 cake-mix recipe in the top 5, because NER is garbled for some recipes. About 2.3% of "low" recipes are wrong, logged in the README
- [x] 3.3 Log the new carb counts in the README
