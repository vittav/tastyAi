## Why
The keyword carb rule keeps failing on real data: cake mixes hidden by garbled NER, pasta that only shows up in the ingredient lines, calzones and sandwiches tagged low carb. Low carb is the main demo request, so this matters. I first ruled out LLM calls in the pipeline to save budget, but the numbers say it's affordable: about 10M tokens with gpt-4o-mini, roughly $1-2, run once.

## What Changes
- A new pipeline step that sends each recipe's title and ingredient lines to the model in batches and gets back an estimated grams of carbs per serving.
- Code turns the grams into `carb_level` with fixed thresholds, so the level is consistent.
- Results are saved as they come, so the step can resume if it stops, and failed recipes keep the rule-based label.
- The rule-based label is kept next to the new one, so the two can be compared.
- Qdrant is reloaded with the new labels (same ids).

## Out of scope
- Removing the high-carb title rule in the search agent (stays as a safety net for now)
- Showing carb grams in search results or comparisons
- LLM labels for cuisine, time or diet

## Impact
- Modified capability: `data-pipeline` (new requirement)
- New code: `src/tastyai/data/llm_labels.py` and its prompt
- Data: `data/recipes_clean.parquet` gets new columns, Qdrant is reloaded
- Costs about $1-2 of OpenRouter budget, once
