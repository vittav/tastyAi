## 1. Tests first
- [x] 1.1 One test per new scenario
- [x] 1.2 New eval cases: `ingredients-en` (list of ingredients), `compare-nutrition-es` (compare 3, then ask for nutrition), `more-options-pt` (ask for more)
- [x] 1.3 Run them and see them fail

## 2. Implementation
- [x] 2.1 Full-text index on ingredients and ingredient search in the store
- [x] 2.2 `ingredients` argument in `search_recipes`
- [x] 2.3 Search agent: 3 options, ingredients passed through, "more"
- [x] 2.4 Understand step: ingredients list and `more` intent
- [x] 2.5 Comparison with the key facts
- [x] 2.6 Nutrition on request, cached, reused by the final card

## 3. Check
- [x] 3.1 All tests pass
- [x] 3.2 In the terminal chat: "tengo pollo, espinaca y crema", compare all three, ask for nutrition, ask for more options
- [x] 3.3 Run the eval suite on the local store and log the results in the README
