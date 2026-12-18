"""Search agent rules that code enforces: time words, high-carb titles, grounded reasons."""

import pytest

from tastyai.agents.search_rules import grounded_reason, has_time_word, is_high_carb_title

# ---------------------------------------------------------------- Time filter needs a time word


@pytest.mark.parametrize(
    "request_text",
    [
        "quick chicken dinner",
        "something FAST",
        "algo rápido com frango",
        "algo rapido",
        "una cena rápida",
        "dinner in 20 minutes",
        "en 30 minutos",
        "quelque chose de rapide",
        "a quickly made lunch",
    ],
)
def test_time_words(request_text: str) -> None:
    assert has_time_word(request_text)


@pytest.mark.parametrize(
    "request_text", ["cena italiana", "low-carb Italian dinner", "breakfast", "faster-than-light"]
)
def test_no_time_word(request_text: str) -> None:
    assert not has_time_word(request_text)


# ---------------------------------------------------------------- High-carb titles


@pytest.mark.parametrize(
    "title",
    [
        "Perfect Pasta Supper",
        "Green Spaghetti",
        "Chicken Noodle Soup",
        "Baked Macaroni",
        "Garlic Bread",
        "Supreme Pizza Casserole",
        "Chocolate Cake",
        "Apple Pie",
        "Oatmeal Cookies",
        "Fudge Brownies",
        "Beef Lasagna",
        "Mushroom Ravioli",
    ],
)
def test_high_carb_titles(title: str) -> None:
    assert is_high_carb_title(title)


@pytest.mark.parametrize(
    "title",
    [
        "Chicken Stir Fry",
        "Caprese Salad",
        "Breaded Pork",
        "Piedmont Beef",
        "Rolled Chicken Breasts",
    ],
)
def test_other_titles(title: str) -> None:
    # "Breaded", "Piedmont", "Rolled", "Breasts" don't contain the words as whole words
    assert not is_high_carb_title(title)


@pytest.mark.parametrize(
    "title",
    [
        "Spinach Calzone",
        "Grilled Cheese Sandwiches",
        "Italian Sub",
        "Turkey Burgers",
        "Hot Dog Buns",
        "Buttermilk Biscuits",
        "Blueberry Muffins",
        "Fluffy Pancakes",
        "Belgian Waffles",
        "Crêpes Suzette",
        "Pork Dumplings",
        "Potato Gnocchi",
        "Cheese Ravioli",
        "Tortellini Soup",
        "Mushroom Risotto",
        "Creamy Polenta",
    ],
)
def test_more_high_carb_titles(title: str) -> None:
    assert is_high_carb_title(title)


@pytest.mark.parametrize(
    "title",
    ["Hamburger Soup", "Subtle Spiced Chicken", "Submarine Steak", "Cauliflower Risotto",
     "Keto Pancakes", "Low Carb Burger Bowl", "Zucchini Muffins"],
)  # fmt: skip
def test_more_lookalikes_and_low_carb_versions(title: str) -> None:
    # "Hamburger" is ground beef in these recipes; the exception still wins over new words
    assert not is_high_carb_title(title)


@pytest.mark.parametrize(
    "title",
    [
        "Zucchini Lasagna",
        "Zucchini Noodles With Pesto",
        "Cauliflower Crust Pizza",
        "Cauliflower Bread",
        "Eggplant Lasagna",
        "Low Carb Supreme Pizza Casserole",
        "Low-Carb Spaghetti Squash Bake",
        "Keto Brownies",
        "Easy KETO Pie",
    ],
)
def test_low_carb_versions_are_not_high_carb(title: str) -> None:
    assert not is_high_carb_title(title)


# ---------------------------------------------------------------- Reasons


RESULT = {
    "id": 1,
    "title": "Raw Vegan Carrot Bites",
    "cuisine": "other",
    "total_time_min": 30,
    "carb_level": "low",
    "diet_tags": ["vegetarian", "vegan", "gluten_free"],
}


@pytest.mark.parametrize(
    "reason",
    [
        "A vegan dessert that does not contain sugar.",
        "Vegan and contains no refined sugar",
        "Made with dates instead of sugar",
        "Sugar-free vegan treat",
        "Low carb, without any dairy",
        "A healthy, high-protein snack",
        "No sugar and vegan",
    ],
)
def test_ungrounded_reasons_are_replaced(reason: str) -> None:
    fixed = grounded_reason(reason, RESULT)

    assert fixed != reason
    assert "sugar" not in fixed.lower() and "contain" not in fixed.lower()
    assert "Raw Vegan Carrot Bites" in fixed and "30 min" in fixed and "low carb" in fixed


@pytest.mark.parametrize(
    "reason",
    [
        "A quick vegan option, ready in 30 minutes.",
        "Low-carb and gluten-free, fits the request.",
        "A raw vegan dessert, low in carbs.",
    ],
)
def test_grounded_reasons_are_kept(reason: str) -> None:
    assert grounded_reason(reason, RESULT) == reason


def test_gluten_free_claim_needs_the_tag() -> None:
    not_gf = RESULT | {"diet_tags": ["vegetarian"]}
    assert grounded_reason("Gluten-free and quick", not_gf) != "Gluten-free and quick"
