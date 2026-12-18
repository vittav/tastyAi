## ADDED Requirements

### Requirement: LLM carb labels
A pipeline step SHALL estimate the grams of carbs per serving of each recipe with the model in `OPENROUTER_MODEL`, sending the title and ingredient lines of 20 recipes per call, and asking for a JSON list of `id` and `carbs_g`. Code SHALL set `carb_level` from the grams: "low" below 20 g, "medium" from 20 g up to 45 g, "high" above 45 g. The new columns `carbs_g` and `carb_source` ("llm" or "rules") SHALL be added, and the old rule label SHALL be kept as `carb_level_rules`.

#### Scenario: Grams to level
- **WHEN** the model says 15 g, 20 g, 45 g and 60 g for four recipes
- **THEN** their `carb_level` is "low", "medium", "medium" and "high"

#### Scenario: Batch answer is checked
- **WHEN** the model's answer misses an id from the batch, or adds one that wasn't in it
- **THEN** the missing recipe is retried once, the extra id is ignored

#### Scenario: Fallback
- **WHEN** a recipe still has no valid answer after the retry
- **THEN** it keeps the rule-based `carb_level` and `carb_source` is "rules"

### Requirement: Safe to run
The step SHALL save each batch's results to `data/llm_carb_labels.jsonl` as soon as they arrive and skip recipes already there on the next run. It SHALL accept `--limit N` to label only the first N recipes, print the tokens used and an estimated cost at the end, and stop if the estimated cost passes $3.

#### Scenario: Resume
- **WHEN** the step stops halfway and runs again
- **THEN** it only sends the recipes that aren't in the results file yet

#### Scenario: Trial run
- **WHEN** the step runs with `--limit 200`
- **THEN** only 200 recipes are sent, and the report shows tokens, cost and the projected cost for all recipes

#### Scenario: Budget stop
- **WHEN** the estimated cost passes $3
- **THEN** the step stops, keeps what it has saved, and says why

### Requirement: Compare with the rules
At the end, the step SHALL print how many recipes are labeled by the LLM vs by the rules, and a table of rule label vs LLM label (low/medium/high), so the change can be measured.

#### Scenario: Report
- **WHEN** the step finishes
- **THEN** it prints the counts per `carb_source` and the 3x3 table of `carb_level_rules` vs `carb_level`
