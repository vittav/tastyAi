## Why
Looking at the product with a design in hand showed what's missing for real use. Two options feel thin, so I want three, and a way to ask for more. People often start from what's in the fridge ("I have chicken, spinach and cream"), and today search can't do that. And comparing should show what actually matters before deciding, with nutrition when the user wants it, not only after choosing.

## What Changes
- The search agent returns 3 options when 3 fit, and "more options" brings the next ones without repeating.
- The user can list ingredients. Search finds recipes that use them, ranks them by how many they use, and each option says which of the listed ingredients it uses and which it doesn't.
- Comparison shows the key facts side by side: time, carb level and grams, number of ingredients and steps, diet tags, and the listed ingredients each one uses.
- Nutrition (calories, protein, fat) is estimated for the compared recipes only when the user asks, cached per recipe, and reused by the final recipe card.

## Out of scope
- The new interface (`redesign-web-app`) and the API (`add-chat-api`)
- Exact ingredient quantities or pantry tracking
- Re-embedding the recipes

## Impact
- Modified capabilities: `recipe-store`, `recipe-mcp-server`, `search-agent`, `orchestrator` (new requirements)
- Qdrant gets a full-text index on ingredients (no reload)
- One small LLM call when the user asks for nutrition in a comparison
