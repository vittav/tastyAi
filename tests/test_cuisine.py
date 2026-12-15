"""Requirement: Tag cuisine."""

from tastyai.data.cuisine import CUISINES, tag_cuisine


def test_clear_italian_recipe() -> None:
    assert tag_cuisine("Chicken Cacciatore", ["parmesan", "basil", "oregano"]) == "italian"


def test_not_enough_signal_is_other() -> None:
    assert tag_cuisine("Weeknight Sauce", ["garlic", "salt"]) == "other"


def test_single_ner_keyword_is_not_enough() -> None:
    assert tag_cuisine("Weeknight Sauce", ["feta", "salt"]) == "other"


def test_one_title_keyword_is_enough() -> None:
    assert tag_cuisine("Beef Tacos", ["ground beef", "salt"]) == "mexican"


def test_tie_goes_to_the_cuisine_in_the_title() -> None:
    # italian: "lasagna" in title = 2; mexican: salsa + jalapeno in NER = 2
    assert tag_cuisine("Lasagna", ["salsa", "jalapeno"]) == "italian"


def test_tie_with_no_title_keyword_is_other() -> None:
    # italian: parmesan + basil = 2; mexican: salsa + jalapeno = 2
    assert tag_cuisine("Mixed Bake", ["parmesan", "basil", "salsa", "jalapeno"]) == "other"


def test_tie_with_both_in_title_is_other() -> None:
    assert tag_cuisine("Lasagna Tacos", []) == "other"


def test_output_is_always_a_known_label() -> None:
    assert set(CUISINES) == {
        "italian",
        "mexican",
        "asian",
        "indian",
        "french",
        "mediterranean",
        "american",
    }
    assert tag_cuisine("Pad Thai", ["rice noodles", "fish sauce"]) in CUISINES
