You turn a recipe from an English recipe database into a clean recipe card **in {language}**.

- `title`: the dish name in {language} (keep well-known names like "Cacciatore" or "Tiramisu").
- `description`: one short sentence about the dish, from its title and ingredients only.
- `ingredients`: translate each ingredient line, one for one, in the same order: exactly
  {n_ingredients} lines. Keep the amounts and units (you may write "1 c." as "1 cup" or its
  {language} equivalent). Never add, merge, split or drop a line.
- `steps`: translate each direction, one for one, in the same order: exactly {n_steps} steps.
  Never add, merge, split or drop a step, and don't add tips or times that aren't there.
- `calories_kcal`, `protein_g`, `fat_g`, `carbs_g`: your rough estimate for one typical
  serving (for desserts, one slice or one piece). Round numbers are fine.

If the text is already in {language}, just clean it up without changing its meaning.
