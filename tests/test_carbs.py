"""Requirement: Classify carb level."""

from tastyai.data.carbs import carb_level


def test_no_high_carb_ingredients_is_low() -> None:
    assert carb_level(["chicken", "broccoli", "olive oil"]) == "low"


def test_one_high_carb_ingredient_is_medium() -> None:
    assert carb_level(["chicken", "rice", "olive oil"]) == "medium"


def test_two_or_more_is_high() -> None:
    assert carb_level(["spaghetti", "sugar", "butter"]) == "high"


def test_main_word_decides() -> None:
    ner = ["brown sugar", "flour tortillas", "sugar snap peas", "rice vinegar"]
    assert carb_level(ner) == "high"
    assert carb_level(["sugar snap peas", "rice vinegar"]) == "low"
    assert carb_level(["flour tortillas"]) == "medium"


def test_pie_shell_counts() -> None:
    assert carb_level(["graham cracker pie shells"]) == "medium"


def test_plurals_are_singularized() -> None:
    assert carb_level(["potatoes", "egg noodles"]) == "high"
