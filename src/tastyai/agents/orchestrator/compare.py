"""Comparison by what matters: the facts of up to 3 options side by side, as a table.

`compare_recipes` gives time, carb level, diet tags and the ingredient and step counts; the
recipe itself (`get_recipe`) adds the carb grams and which listed ingredients it uses.
"""

from typing import Any

from tastyai.store.ingredients import split_used

MAX_COMPARED = 3

LABELS = {
    "en": dict(time="Time", carbs="Carbs", ingredients="Ingredients", steps="Steps",
               diet="Diet", yours="Your ingredients", nutrition="Nutrition per serving (estimate)",
               calories="Calories", protein="Protein", fat="Fat", carb_g="Carbs",
               low="low", medium="medium", high="high", vegetarian="vegetarian", vegan="vegan",
               gluten_free="gluten free"),
    "es": dict(time="Tiempo", carbs="Carbohidratos", ingredients="Ingredientes",
               steps="Pasos", diet="Dieta", yours="Tus ingredientes",
               nutrition="Nutrición por porción (estimada)", calories="Calorías",
               protein="Proteínas", fat="Grasas", carb_g="Carbohidratos", low="bajo",
               medium="medio", high="alto", vegetarian="vegetariana", vegan="vegana",
               gluten_free="sin gluten"),
    "pt": dict(time="Tempo", carbs="Carboidratos", ingredients="Ingredientes",
               steps="Passos", diet="Dieta", yours="Seus ingredientes",
               nutrition="Nutrição por porção (estimada)", calories="Calorias",
               protein="Proteínas", fat="Gorduras", carb_g="Carboidratos", low="baixo",
               medium="médio", high="alto", vegetarian="vegetariana", vegan="vegana",
               gluten_free="sem glúten"),
    "fr": dict(time="Temps", carbs="Glucides", ingredients="Ingrédients", steps="Étapes",
               diet="Régime", yours="Vos ingrédients",
               nutrition="Valeurs par portion (estimation)", calories="Calories",
               protein="Protéines", fat="Lipides", carb_g="Glucides", low="faible",
               medium="moyen", high="élevé", vegetarian="végétarien", vegan="végan",
               gluten_free="sans gluten"),
    "it": dict(time="Tempo", carbs="Carboidrati", ingredients="Ingredienti",
               steps="Passaggi", diet="Dieta", yours="I tuoi ingredienti",
               nutrition="Valori per porzione (stima)", calories="Calorie", protein="Proteine",
               fat="Grassi", carb_g="Carboidrati", low="basso", medium="medio", high="alto",
               vegetarian="vegetariana", vegan="vegana", gluten_free="senza glutine"),
    "de": dict(time="Zeit", carbs="Kohlenhydrate", ingredients="Zutaten", steps="Schritte",
               diet="Ernährung", yours="Deine Zutaten",
               nutrition="Nährwerte pro Portion (geschätzt)", calories="Kalorien",
               protein="Eiweiß", fat="Fett", carb_g="Kohlenhydrate", low="niedrig",
               medium="mittel", high="hoch", vegetarian="vegetarisch", vegan="vegan",
               gluten_free="glutenfrei"),
}  # fmt: skip


def add_recipe_facts(
    comparison: dict[str, Any],
    recipes: dict[int, dict[str, Any]],
    ingredients: list[str],
) -> dict[str, Any]:
    """Each row gets `carbs_g` and, when the user listed ingredients, `ingredients_used`."""
    rows = []
    for row in comparison.get("recipes", []):
        recipe = recipes.get(row.get("id"))
        row = dict(row)
        if recipe is not None:
            row["carbs_g"] = recipe.get("carbs_g")
            if ingredients:
                row["ingredients_used"] = split_used(recipe["ingredients"], ingredients)[0]
        rows.append(row)
    out = {**comparison, "recipes": rows}
    if ingredients:
        out["ingredients"] = list(ingredients)
    return out


def _grams(value: Any) -> str:
    return "?" if value is None else f"{value:g} g"


def render_comparison(comparison: dict[str, Any], language: str) -> str:
    """The comparison as a Markdown table: one column per recipe."""
    label = LABELS.get(language, LABELS["en"])
    rows = [r for r in comparison.get("recipes", []) if r.get("status") != "not found"]
    if not rows:
        return ""
    listed = comparison.get("ingredients") or []

    def line(name: str, cells: list[str]) -> str:
        return f"| {name} | " + " | ".join(cells) + " |"

    out = [line("", [f"**{r.get('title', r.get('id'))}**" for r in rows])]
    out.append("|---|" + "---|" * len(rows))
    if any("total_time_min" in r for r in rows):
        out.append(line(label["time"], [f"{r.get('total_time_min', '?')} min" for r in rows]))
    if any("carb_level" in r for r in rows):
        level = [label.get(r.get("carb_level"), r.get("carb_level", "?")) for r in rows]
        grams = [_grams(r.get("carbs_g")) for r in rows]
        out.append(
            line(label["carbs"], [f"{lv} · {g}" for lv, g in zip(level, grams, strict=True)])
        )
    if any("n_ingredients" in r for r in rows):
        out.append(line(label["ingredients"], [str(r.get("n_ingredients", "?")) for r in rows]))
    if any("n_steps" in r for r in rows):
        out.append(line(label["steps"], [str(r.get("n_steps", "?")) for r in rows]))
    if any("diet_tags" in r for r in rows):
        out.append(line(label["diet"], [
            ", ".join(label.get(t, t) for t in r.get("diet_tags") or []) or "-" for r in rows
        ]))  # fmt: skip
    if listed:
        out.append(line(label["yours"], [
            f"{len(r.get('ingredients_used') or [])}/{len(listed)}"
            + (f" ({', '.join(r['ingredients_used'])})" if r.get("ingredients_used") else "")
            for r in rows
        ]))  # fmt: skip
    if any("nutrition" in r for r in rows):
        n = [r.get("nutrition") or {} for r in rows]
        out.append(line(f"**{label['nutrition']}**", [""] * len(rows)))
        cal = [("?" if x.get("calories_kcal") is None else f"{x['calories_kcal']} kcal") for x in n]
        out.append(line(label["calories"], cal))
        out.append(line(label["protein"], [_grams(x.get("protein_g")) for x in n]))
        out.append(line(label["carb_g"], [_grams(x.get("carbs_g")) for x in n]))
        out.append(line(label["fat"], [_grams(x.get("fat_g")) for x in n]))
    return "\n".join(out)


def render_options(options: list[Any], language: str, listed: list[str] | None = None) -> str:
    """The options as a Markdown table for a text chat (the web page draws strips instead)."""
    if not options:
        return ""
    label = LABELS.get(language, LABELS["en"])
    head = ["#", "", label["time"], label["carbs"], label["diet"]]
    if listed:
        head.append(label["yours"])
    out = ["| " + " | ".join(head) + " |", "|---" * len(head) + "|"]
    for i, o in enumerate(options, 1):
        diet = ", ".join(label.get(t, t) for t in o.diet_tags) or "-"
        cells = [str(i), f"**{o.title}**", f"{o.total_time_min} min",
                 label.get(o.carb_level, o.carb_level), diet]  # fmt: skip
        if listed:
            used = o.used_ingredients
            cells.append(f"{len(used)}/{len(listed)}" + (f" ({', '.join(used)})" if used else ""))
        out.append("| " + " | ".join(cells) + " |")
    return "\n".join(out)
