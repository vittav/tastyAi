"""Classify carb level by the last word of each NER item."""

from typing import Literal

from tastyai.data.text import normalize

CarbLevel = Literal["low", "medium", "high"]

HIGH_CARB = {
    "pasta",
    "spaghetti",
    "noodle",
    "macaroni",
    "lasagna",
    "linguine",
    "fettuccine",
    "penne",
    "ziti",
    "rotini",
    "vermicelli",
    "couscous",
    "orzo",
    "flour",
    "cornmeal",
    "cornstarch",
    "sugar",
    "rice",
    "potato",
    "bread",
    "breadcrumb",
    "crumb",
    "bun",
    "bagel",
    "tortilla",
    "crust",
    "shell",
    "cracker",
    "biscuit",
    "cereal",
    "syrup",
    "molasses",
    "honey",
    "oat",
    "oatmeal",
    "bisquick",
    # sweet and processed items (fix-carb-rule)
    "mix",
    "cake",
    "cookie",
    "chip",
    "wafer",
    "marshmallow",
    "chocolate",
    "candy",
    "jam",
    "jelly",
    "frosting",
}
# Counted wherever they appear in the item, even though their last word isn't high-carb.
HIGH_CARB_PHRASES = ("condensed milk",)


def singular_forms(word: str) -> set[str]:
    """The word plus its possible singular forms ("cookies" -> "cookie", "candies" -> "candy")."""
    forms = {word}
    if word.endswith("s") and not word.endswith("ss"):
        forms.add(word[:-1])
        if word.endswith("ies"):
            forms.add(word[:-3] + "y")
        if word.endswith(("oes", "ches", "shes", "xes")):
            forms.add(word[:-2])
    return forms


def is_high_carb(item: str) -> bool:
    text = normalize(item)
    if any(phrase in text for phrase in HIGH_CARB_PHRASES):
        return True
    words = text.split()
    return bool(words) and not singular_forms(words[-1]).isdisjoint(HIGH_CARB)


def carb_level(ner: list[str]) -> CarbLevel:
    count = sum(is_high_carb(item) for item in ner)
    if count == 0:
        return "low"
    if count == 1:
        return "medium"
    return "high"
