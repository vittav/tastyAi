"""Requirement: Tag diets."""

from tastyai.data.diet import diet_tags


def test_vegetarian() -> None:
    tags = diet_tags(["eggs", "cheddar cheese", "spinach", "flour"])
    assert "vegetarian" in tags
    assert "vegan" not in tags


def test_vegan() -> None:
    assert set(diet_tags(["tofu", "broccoli", "soy sauce", "rice"])) >= {"vegetarian", "vegan"}


def test_honey_is_not_vegan() -> None:
    tags = diet_tags(["oats", "honey"])
    assert "vegetarian" in tags
    assert "vegan" not in tags


def test_gluten_free() -> None:
    assert "gluten_free" in diet_tags(["chicken", "rice", "rice flour", "corn tortillas"])


def test_gluten_sources_remove_gluten_free() -> None:
    for item in ["flour", "bread", "spaghetti", "bread crumbs", "saltine crackers", "beer"]:
        assert "gluten_free" not in diet_tags(["salt", item]), item


def test_meat_dish() -> None:
    tags = diet_tags(["chicken", "rice"])
    assert "vegetarian" not in tags
    assert "vegan" not in tags


def test_fish_and_seafood_are_not_vegetarian() -> None:
    for item in ["salmon fillets", "shrimp", "chicken broth", "bacon"]:
        assert "vegetarian" not in diet_tags([item]), item


def test_jello_is_not_vegetarian() -> None:
    assert "vegetarian" not in diet_tags(["jello", "pineapple"])


def test_pie_shell_has_gluten() -> None:
    assert "gluten_free" not in diet_tags(["graham cracker pie shells"])


def test_lookalike_items_do_not_count() -> None:
    tags = diet_tags(["eggplant", "peanut butter", "coconut milk", "tomatoes"])
    assert "vegan" in tags
