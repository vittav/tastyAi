## Why
Checking search results by hand showed cake-mix desserts tagged as low carb. The carb rule only looks at the last word, so "chocolate cake mix" ends in "mix" and isn't counted, and neither is "condensed milk". A low-carb search can return chocolate cakes, which breaks the main demo request.

## What Changes
- Add sweet and processed ingredients to the high-carb list: mix, cake, cookie, cracker, chip, wafer, marshmallow, chocolate, candy, jam, jelly, frosting.
- Count "condensed milk" as high-carb even though its last word is "milk".
- Re-run the pipeline and reload Qdrant.

## Out of scope
- Cuisine mistakes like "Ricotta Cheese Burfi" tagged Italian (logged, left as is)
- Real nutrition numbers

## Impact
- Modified capability: `data-pipeline` (carb level rule)
- Code: `src/tastyai/data/carbs.py`
- Data: `data/recipes_clean.parquet` and the Qdrant collection are rebuilt
