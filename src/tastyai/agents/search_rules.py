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


# ---------------------------------------------------------------- not a meal

# Each kind: the words a title ends on (or that start a "... For Ribs" / "... With Parmesan"
# tail) when the recipe *is* one, and the words in a request that ask for one, in the chat's
# languages. "Chicken In Tomato Sauce" is a dish: the kind word comes after "in"/"with".
NOT_A_MEAL = {
    "sauce": (
        r"sauce|gravy|salsa|pesto|glaze",
        ("sauce", "sauces", "gravy", "salsa", "salsas", "molho", "molhos", "sugo",
         "salse", "sosse", "sossen", "pesto", "glaze", "dip", "condiment"),
    ),
    "dressing": (
        r"dressing|vinaigrette",
        ("dressing", "vinaigrette", "aderezo", "alino", "vinagreta", "molho", "condimento",
         "condiment"),
    ),
    "seasoning": (
        r"seasoning(?: mix)?|(?:herb|herbs|spice|spices|seasoning|taco|chili|cajun|ranch)"
        r" (?:mix|blend)|(?:dry )?rub|marinade",
        ("seasoning", "seasonings", "spice", "spices", "rub", "marinade", "mix", "blend",
         "tempero", "temperos", "condimento", "especias", "especiarias", "marinada", "mezcla",
         "mistura", "epices", "assaisonnement", "melange", "spezie", "marinata", "gewurz",
         "gewurze", "marinade"),
    ),
    "drink": (
        r"drink|beverage|smoothie|juice|lemonade|limeade|iced tea|tea|coffee|cocoa|"
        r"hot chocolate|latte|milkshake|shake|punch|eggnog|cider|sangria|margarita",
        ("drink", "drinks", "beverage", "smoothie", "smoothies", "juice", "lemonade", "tea",
         "coffee", "cocoa", "shake", "punch", "cocktail", "bebida", "bebidas", "beber", "jugo",
         "zumo", "suco", "batido", "vitamina", "cha", "cafe", "boisson", "boire", "jus",
         "bevanda", "bere", "succo", "frullato", "getrank", "trinken", "saft"),
    ),
}  # fmt: skip
_DISH_LINK = r"\b(?:with|in|and|on|over|of|&)\b"
_NOT_A_MEAL_TITLE = {
    kind: re.compile(
        rf"^(?!.*{_DISH_LINK}.*\b(?:{words})\b)"  # no "Chicken In ... Sauce"
        rf"(?:.*\s)?(?:{words})s?"  # ends on the kind word...
        r"(?:\s+(?:for|with)\b.*)?$"  # ...or on a "For Ribs" / "With Parmesan" tail
    )
    for kind, (words, _) in NOT_A_MEAL.items()
}


def _request_words(request: str) -> set[str]:
    return set(re.findall(r"[a-z]+", _plain(request.replace("ß", "ss"))))


def is_not_a_meal(title: str, request: str) -> bool:
    """A seasoning, rub, spice mix, sauce, dressing or drink by its title, when the request
    doesn't ask for one ("Italian Herb Mix With Parmesan" in a dinner search)."""
    plain = _plain(title).strip()
    asked = _request_words(request)
    return any(
        pattern.match(plain) and not asked & set(NOT_A_MEAL[kind][1])
        for kind, pattern in _NOT_A_MEAL_TITLE.items()
    )
