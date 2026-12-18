"""Requirement: Classify carb level."""

import pytest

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


def test_cake_mix_desserts() -> None:
    assert carb_level(["chocolate cake mix", "sweetened condensed milk"]) == "high"


def test_condensed_milk_counts_although_last_word_is_milk() -> None:
    assert carb_level(["condensed milk"]) == "medium"
    assert carb_level(["Eagle Brand sweetened condensed milk"]) == "medium"
    assert carb_level(["evaporated milk", "milk"]) == "low"


@pytest.mark.parametrize(
    "item",
    [
        "brownie mix",
        "yellow cake mix",
        "angel food cake",
        "chocolate cookies",
        "graham crackers",
        "chocolate chips",
        "tortilla chips",
        "vanilla wafers",
        "miniature marshmallows",
        "semisweet chocolate",
        "candies",
        "strawberry jam",
        "grape jelly",
        "pepper jellies",
        "vanilla frosting",
    ],
)
def test_sweet_and_processed_items_count(item: str) -> None:
    assert carb_level([item]) == "medium", item


def test_new_words_still_match_on_the_last_word_only() -> None:
    assert carb_level(["chocolate syrup"]) == "medium"  # "syrup" counts, once
    assert carb_level(["cake flour"]) == "medium"  # "flour" counts, once
    assert carb_level(["chipotle peppers", "cookie cutter"]) == "low"
