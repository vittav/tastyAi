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
}


def singular(word: str) -> str:
    if word in HIGH_CARB or word.endswith("ss"):
        return word
    if word.endswith("ies"):
        return word[:-3] + "y"
    if word.endswith("oes"):
        return word[:-2]
    if word.endswith(("ches", "shes", "xes")):
        return word[:-2]
    if word.endswith("s"):
        return word[:-1]
    return word


def is_high_carb(item: str) -> bool:
    words = normalize(item).split()
    return bool(words) and singular(words[-1]) in HIGH_CARB


def carb_level(ner: list[str]) -> CarbLevel:
    count = sum(is_high_carb(item) for item in ner)
    if count == 0:
        return "low"
    if count == 1:
        return "medium"
    return "high"
