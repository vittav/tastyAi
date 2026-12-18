"""Tool and argument descriptions. An LLM reads these to decide how to call the tools."""

SERVER_INSTRUCTIONS = (
    "Recipe database (about 30,000 English recipes). Use search_recipes to find candidates, "
    "get_recipe for the full recipe once one is chosen, and compare_recipes to put a few "
    "candidates side by side."
)

SEARCH_RECIPES = (
    "Semantic search over the recipes, with optional filters. The query can be in any "
    "language (recipes are in English). Returns up to `limit` short summaries, best match "
    "first: id, title, cuisine, total_time_min, carb_level, diet_tags and a similarity score. "
    "Returns an empty list when nothing fits the filters; loosen a filter and try again. "
    "Times and carb levels are derived from the recipe text, so they are estimates. "
    "With `ingredients`, only recipes that use at least one listed ingredient come back, "
    "those using the most first, each with used_ingredients and missing_ingredients."
)
QUERY = "What the user wants to eat, in their own words, e.g. 'something light with fish'."
MAX_TIME = "Maximum total cooking time, in minutes (e.g. 30 for 'quick')."
CARB_LEVEL = (
    "Carb ceiling: one of 'low', 'medium', 'high'. 'low' returns only low-carb recipes, "
    "'medium' returns low and medium, 'high' means no carb limit."
)
CUISINE = (
    "One of: italian, mexican, asian, indian, french, mediterranean, american, other. "
    "Leave empty for any cuisine."
)
DIET = "One of: vegetarian, vegan, gluten_free. Leave empty for no diet restriction."
INGREDIENTS = (
    "Ingredients the user has, in English (e.g. ['chicken', 'spinach', 'cream']). "
    "Plurals match singulars. Leave empty to search without them."
)
LIMIT = "How many results to return (1 to 10, default 5). Larger values are capped at 10."

GET_RECIPE = (
    "Full recipe by id: title, ingredients, directions, total_time_min, time_is_estimated, "
    "carb_level, carbs_g (estimated grams of carbs per serving, may be null), cuisine, "
    "diet_tags and link. Use it for the recipe the user picked. "
    "Returns an error message if the id doesn't exist."
)
RECIPE_ID = "Recipe id, as returned by search_recipes."

COMPARE_RECIPES = (
    "Put several recipes side by side, e.g. to answer 'which one is quicker?' or 'which has "
    "fewer carbs?'. Returns one row per id with its title and the chosen fields; an id that "
    "doesn't exist comes back marked 'not found'."
)
COMPARE_IDS = "Recipe ids to compare, as returned by search_recipes."
COMPARE_FIELDS = (
    "Fields to compare. Allowed: total_time_min (minutes), carb_level, cuisine, diet_tags, "
    "n_ingredients (number of ingredients), n_steps (number of direction steps). "
    "Leave empty to get all of them."
)
