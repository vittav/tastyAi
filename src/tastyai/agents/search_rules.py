"""Rules the search agent's code enforces on what the model does (fixed lists, no LLM)."""

import re
import unicodedata
from typing import Any


def _plain(text: str) -> str:
    """Lowercase without accents, so "rápido" and "rapido" match the same word."""
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()


# ---------------------------------------------------------------- time words

TIME_WORDS = (
    "quick", "quickly", "fast", "faster", "speedy", "hurry", "express", "minute", "minutes",
    "min", "mins", "rapido", "rapida", "rapidos", "rapidas", "rapidinho", "rapide", "rapides",
    "veloce", "schnell", "minuto", "minutos", "minuti",
)  # fmt: skip
_TIME_WORD = re.compile(rf"\b(?:{'|'.join(TIME_WORDS)})\b(?!-)")


def has_time_word(request: str) -> bool:
    """True when the request talks about time, so a model-chosen `max_time` may be used."""
    return bool(_TIME_WORD.search(_plain(request)))


# ---------------------------------------------------------------- high-carb titles

HIGH_CARB_TITLE_WORDS = (
    "pasta", "spaghetti", "noodle", "macaroni", "lasagna", "lasagne", "linguine", "fettuccine",
    "fettucini", "penne", "ravioli", "tortellini", "gnocchi", "ziti", "rigatoni", "bread",
    "pizza", "cake", "pie", "cookie", "brownie", "muffin", "pancake", "waffle", "biscuit",
    "bun", "roll", "donut", "doughnut", "cupcake", "cobbler", "tart", "fudge", "candy",
    "calzone", "sandwich", "sub", "burger", "crepe", "dumpling", "risotto", "polenta",
)  # fmt: skip
_HIGH_CARB_TITLE = re.compile(rf"\b(?:{'|'.join(HIGH_CARB_TITLE_WORDS)})(?:e?s)?\b")


# A title that says it's a low-carb version ("Zucchini Lasagna", "Keto Brownies") is kept.
LOW_CARB_TITLE_WORDS = ("zucchini", "cauliflower", "eggplant", "low carb", "low-carb", "keto")
_LOW_CARB_TITLE = re.compile(rf"\b(?:{'|'.join(LOW_CARB_TITLE_WORDS)})\b")


def is_high_carb_title(title: str) -> bool:
    """An obvious high-carb dish by its title (the carb tag misses ingredient-line pasta etc.)."""
    plain = _plain(title)
    return bool(_HIGH_CARB_TITLE.search(plain)) and not _LOW_CARB_TITLE.search(plain)


# ---------------------------------------------------------------- reasons

# Claims about ingredients or nutrition: the agent only sees title, cuisine, time, carbs, diet.
_INGREDIENT_CLAIM = re.compile(
    r"\b(?:contain\w*|without|made (?:with|from)|uses?|using|ingredients?|sugar\w*|"
    r"dairy|nuts?|protein|calories?|healthy|nutritious|refined|added)\b|\bno \w+|"
    r"\b\w+-free\b|\bfree (?:of|from)\b"
)
_GLUTEN_FREE = re.compile(r"\bgluten[- ]free\b")


def grounded_reason(reason: str, result: dict[str, Any]) -> str:
    """The model's reason if it only uses what the result shows, else one built from the result."""
    text = _plain(reason)
    if "gluten_free" in result["diet_tags"]:
        text = _GLUTEN_FREE.sub("", text)  # backed by the diet tag
    if not _INGREDIENT_CLAIM.search(text):
        return reason
    parts = [f"{result['total_time_min']} min", f"{result['carb_level']} carb"]
    if result["cuisine"] != "other":
        parts.insert(0, result["cuisine"].capitalize())
    diet = [t.replace("_", " ") for t in result["diet_tags"]]
    if diet:
        parts.append(", ".join(diet))
    return f"{result['title']}: {', '.join(parts)}."


# ---------------------------------------------------------------- junk titles

ARTICLES = ("a", "an", "the")
GENERIC_TITLE_WORDS = (
    "meal", "meals", "dish", "dishes", "food", "foods", "recipe", "recipes", "dinner",
    "dinners", "lunch", "lunches", "supper", "suppers",
)  # fmt: skip


def is_junk_title(title: str) -> bool:
    """Too generic to be a real recipe: only meal words and articles ("A Meal", not "Goulash")."""
    words = [w for w in re.findall(r"[a-z]+", _plain(title)) if w not in ARTICLES]
    return all(w in GENERIC_TITLE_WORDS for w in words)
