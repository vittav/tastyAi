"""Requirement: Estimate cooking time."""

import pytest

from tastyai.data.cooking_time import estimate_time


def test_minutes_and_hours_are_added_up() -> None:
    assert estimate_time(["Bake 1 hour.", "Let rest 15 minutes."]) == (75, False)


@pytest.mark.parametrize(
    ("text", "minutes"),
    [
        ("Bake 25 to 30 minutes.", 30),
        ("Simmer 1-2 hours.", 120),
        ("Cook 5 or 6 minutes.", 6),
        ("Bake 20 – 25 min.", 25),
    ],
)
def test_ranges_use_the_upper_bound(text: str, minutes: int) -> None:
    assert estimate_time([text]) == (minutes, False)


@pytest.mark.parametrize(
    ("text", "minutes"),
    [
        ("Bake 1 1/2 hours.", 90),
        ("Chill 1/2 hr.", 30),
        ("Cook 10 mins.", 10),
        ("Bake 1 hr. 15 min.", 75),
    ],
)
def test_fractions_and_abbreviations(text: str, minutes: int) -> None:
    assert estimate_time([text]) == (minutes, False)


def test_overnight_adds_480() -> None:
    assert estimate_time(["Refrigerate overnight.", "Bake 30 minutes."]) == (510, False)


def test_overnight_counts_once_per_recipe() -> None:
    assert estimate_time(["Marinate overnight.", "Chill overnight."]) == (480, False)


def test_no_time_mentioned_uses_default() -> None:
    assert estimate_time(["Preheat oven to 350 degrees.", "Use a 9-inch pan."]) == (30, True)


def test_unrealistic_totals_are_capped() -> None:
    assert estimate_time(["Let stand 20 hours.", "Then chill 8 hours."]) == (1440, False)
