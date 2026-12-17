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


def test_overnight_counts_once() -> None:
    assert estimate_time(["Marinate overnight.", "Chill overnight.", "Overnight is best."]) == (
        480,
        False,
    )


@pytest.mark.parametrize(
    ("text", "minutes"),
    [
        ("Bake for an hour.", 60),
        ("Simmer three hours.", 180),
        ("Let rise half an hour.", 30),
        ("Let rise a half hour.", 30),
        ("Cook a minute more.", 1),
        ("Chill two to three hours.", 180),
        ("Bake forty-five minutes.", 45),
        ("Roast one and a half hours.", 90),
        ("Bake an hour and a half.", 90),
        ("Cook Ten Minutes.", 10),
    ],
)
def test_times_written_as_words(text: str, minutes: int) -> None:
    assert estimate_time([text]) == (minutes, False)


def test_words_and_digits_add_up() -> None:
    assert estimate_time(["Bake an hour.", "Rest ten minutes.", "Chill 1/2 hr."]) == (100, False)


@pytest.mark.parametrize(
    "text",
    [
        "Stir every 5 minutes.",
        "Baste every 10 to 15 minutes.",
        "Turn every two hours.",
        "Stir EVERY   5 minutes.",
    ],
)
def test_repeated_actions_dont_add_up(text: str) -> None:
    assert estimate_time([text]) == (30, True)


def test_every_skips_only_that_mention() -> None:
    assert estimate_time(["Simmer 1 hour, stirring every 10 minutes."]) == (60, False)


def test_words_that_are_not_times_are_ignored() -> None:
    assert estimate_time(["Add one egg.", "Use a 9-inch pan.", "Wait a few minutes."]) == (30, True)


def test_no_time_mentioned_uses_default() -> None:
    assert estimate_time(["Preheat oven to 350 degrees.", "Use a 9-inch pan."]) == (30, True)


def test_unrealistic_totals_are_capped() -> None:
    assert estimate_time(["Let stand 20 hours.", "Then chill 8 hours."]) == (1440, False)
