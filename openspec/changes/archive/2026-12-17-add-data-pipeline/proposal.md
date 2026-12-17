## Why
Everything else depends on having clean recipes with the fields we need for search. RecipeNLG is huge (~2.2M rows), dirty, and has no cooking time, carb info, cuisine or diet. Without those, the assistant can't handle "low-carb", "Italian" or "something quicker".
 
## What Changes
- Set up the Python project (uv, src layout, pytest).
- New pipeline that downloads RecipeNLG from Hugging Face, keeps only the "Gathered" source, cleans it and parses the list columns.
- Add derived fields with simple rules (no LLM): `total_time_min`, `time_is_estimated`, `carb_level`, `cuisine`, `diet_tags`.
- Take a sample of ~30k recipes, favoring ones with a known cuisine, and save it to `data/recipes_clean.parquet`.
- Same input always gives the same output (fixed seed).
 
## Out of scope
- Embeddings and Qdrant (next change: `add-recipe-store`)
- Nutrition. That's estimated later, only for the final recipe.
- Translating recipes. They stay in English.
 
## Impact
- New capability: `data-pipeline`
- New code: `src/tastyai/data/`
- New output: `data/recipes_clean.parquet` (local only, git-ignored)
 