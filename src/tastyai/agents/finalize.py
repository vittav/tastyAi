"""Finalize: the chosen recipe as a structured card in the chat's language.

One LLM call translates the title, ingredients and steps and estimates calories, protein and
fat. Code checks nothing was added or lost (retry once, then keep the English lines) and takes
the carbs from the recipe's label, so they match what the search filtered on.
"""

import sys
from pathlib import Path
from typing import Any, Literal

from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, Field

from tastyai.agents.orchestrator.language import language_name

PROMPT = (Path(__file__).parent / "prompts" / "finalize.md").read_text(encoding="utf-8")


class FormattedRecipe(BaseModel):
    """What the format call returns."""

    title: str
    description: str = Field(description="One sentence about the dish")
    ingredients: list[str] = Field(description="Every ingredient line translated, same order")
    steps: list[str] = Field(description="Every direction translated, same order")
    calories_kcal: int = Field(ge=0, description="Estimate for one serving")
    protein_g: float = Field(ge=0, description="Estimate for one serving")
    fat_g: float = Field(ge=0, description="Estimate for one serving")
    carbs_g: float = Field(ge=0, description="Estimate for one serving")


class Nutrition(BaseModel):
    calories_kcal: int | None = None
    protein_g: float | None = None
    fat_g: float | None = None
    carbs_g: float | None = None
    estimated: Literal[True] = True  # always an estimate, always shown as one


class FinalRecipe(BaseModel):
    id: int
    language: str  # language code
    title: str
    description: str
    total_time_min: int
    time_is_estimated: bool
    ingredients: list[str]
    steps: list[str]
    nutrition: Nutrition
    translated: bool = Field(description="False when the English lines had to be kept")
    image_path: str | None = None
    image_error: str | None = None
    image_cost: float | None = None  # USD, only when a new image was made
    image_cached: bool = False


def _messages(recipe: dict[str, Any], language: str) -> list:
    system = PROMPT.format(
        language=language_name(language),
        n_ingredients=len(recipe["ingredients"]),
        n_steps=len(recipe["directions"]),
    )
    body = "\n".join(
        [
            f"Title: {recipe['title']}",
            "Ingredients:",
            *(f"- {line}" for line in recipe["ingredients"]),
            "Directions:",
            *(f"{i}. {step}" for i, step in enumerate(recipe["directions"], 1)),
        ]
    )
    return [SystemMessage(system), HumanMessage(body)]


def _counts_match(formatted: FormattedRecipe, recipe: dict[str, Any]) -> bool:
    return len(formatted.ingredients) == len(recipe["ingredients"]) and len(formatted.steps) == len(
        recipe["directions"]
    )


async def finalize_recipe(
    recipe: dict[str, Any], language: str, model: Any, config: dict | None = None
) -> FinalRecipe:
    """`recipe` is what `get_recipe` returns. At most two LLM calls."""
    structured = model.with_structured_output(FormattedRecipe, method="function_calling")
    messages = _messages(recipe, language)
    good: FormattedRecipe | None = None
    last: FormattedRecipe | None = None
    for _ in range(2):  # the call, and one retry
        try:
            result = await structured.ainvoke(messages, config=config)
        except Exception as error:  # noqa: BLE001 - a broken answer counts as a mismatch
            print(f"  format call failed ({type(error).__name__}: {error})", file=sys.stderr)
            continue
        last = result if isinstance(result, FormattedRecipe) else FormattedRecipe(**result)
        if _counts_match(last, recipe):
            good = last
            break

    text = good or last
    label = recipe.get("carbs_g")
    return FinalRecipe(
        id=recipe["id"],
        language=language,
        title=text.title if text else recipe["title"],
        description=text.description if text else "",
        total_time_min=recipe["total_time_min"],
        time_is_estimated=recipe["time_is_estimated"],
        ingredients=good.ingredients if good else list(recipe["ingredients"]),
        steps=good.steps if good else list(recipe["directions"]),
        nutrition=Nutrition(
            calories_kcal=text.calories_kcal if text else None,
            protein_g=text.protein_g if text else None,
            fat_g=text.fat_g if text else None,
            carbs_g=label if label is not None else (text.carbs_g if text else None),
        ),
        translated=good is not None,
    )


# ---------------------------------------------------------------- recipe card

LABELS = {
    "en": dict(time="Time", estimated_time="estimate", ingredients="Ingredients",
               steps="Steps", nutrition="Nutrition per serving (estimate)", calories="Calories",
               protein="Protein", fat="Fat", carbs="Carbs",
               untranslated="Ingredients and steps are shown as in the original recipe."),
    "es": dict(time="Tiempo", estimated_time="estimado", ingredients="Ingredientes",
               steps="Preparación", nutrition="Nutrición por porción (estimada)",
               calories="Calorías", protein="Proteínas", fat="Grasas", carbs="Carbohidratos",
               untranslated="Los ingredientes y pasos se muestran como en la receta original."),
    "pt": dict(time="Tempo", estimated_time="estimado", ingredients="Ingredientes",
               steps="Modo de preparo", nutrition="Nutrição por porção (estimada)",
               calories="Calorias", protein="Proteínas", fat="Gorduras", carbs="Carboidratos",
               untranslated="Ingredientes e passos aparecem como na receita original."),
    "fr": dict(time="Temps", estimated_time="estimé", ingredients="Ingrédients",
               steps="Préparation", nutrition="Valeurs par portion (estimation)",
               calories="Calories", protein="Protéines", fat="Lipides", carbs="Glucides",
               untranslated="Les ingrédients et les étapes sont ceux de la recette originale."),
    "it": dict(time="Tempo", estimated_time="stima", ingredients="Ingredienti",
               steps="Preparazione", nutrition="Valori per porzione (stima)",
               calories="Calorie", protein="Proteine", fat="Grassi", carbs="Carboidrati",
               untranslated="Ingredienti e passaggi sono quelli della ricetta originale."),
    "de": dict(time="Zeit", estimated_time="geschätzt", ingredients="Zutaten",
               steps="Zubereitung", nutrition="Nährwerte pro Portion (geschätzt)",
               calories="Kalorien", protein="Eiweiß", fat="Fett", carbs="Kohlenhydrate",
               untranslated="Zutaten und Schritte stehen wie im Originalrezept."),
}  # fmt: skip


def _amount(value: float | None, unit: str) -> str:
    return "?" if value is None else f"{value:g} {unit}"


def render_recipe(recipe: FinalRecipe) -> str:
    """The recipe card as Markdown, with labels in the recipe's language."""
    label = LABELS.get(recipe.language, LABELS["en"])
    time = f"{recipe.total_time_min} min"
    if recipe.time_is_estimated:
        time += f" ({label['estimated_time']})"
    n = recipe.nutrition
    lines = [f"## {recipe.title}"]
    if recipe.description:
        lines.append(f"_{recipe.description}_")
    lines += ["", f"**{label['time']}:** {time}", "", f"### {label['ingredients']}"]
    lines += [f"- {item}" for item in recipe.ingredients]
    lines += ["", f"### {label['steps']}"]
    lines += [f"{i}. {step}" for i, step in enumerate(recipe.steps, 1)]
    if not recipe.translated:
        lines += ["", f"_{label['untranslated']}_"]
    lines += [
        "",
        f"### {label['nutrition']}",
        f"{label['calories']}: {_amount(n.calories_kcal, 'kcal')} · "
        f"{label['protein']}: {_amount(n.protein_g, 'g')} · {label['fat']}: "
        f"{_amount(n.fat_g, 'g')} · {label['carbs']}: {_amount(n.carbs_g, 'g')}",
    ]
    return "\n".join(lines)
