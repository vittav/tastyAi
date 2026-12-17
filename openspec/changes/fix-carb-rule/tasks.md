## 1. Tests first
- [ ] 1.1 Tests for the new scenarios
- [ ] 1.2 Run them and see them fail

## 2. Implementation
- [ ] 2.1 Update the high-carb list and add the "condensed milk" phrase
- [ ] 2.2 Re-run the pipeline and compare carb level counts with the last run
- [ ] 2.3 Reload Qdrant with `--recreate`

## 3. Check
- [ ] 3.1 All tests pass
- [ ] 3.2 Search "chocolate dessert" with `carb_level="low"` and check no cake-mix recipes come back
- [ ] 3.3 Log the new carb counts in the README
