"""Estimate total cooking time from time mentions in the directions."""

import re
from fractions import Fraction

DEFAULT_MINUTES = 30
OVERNIGHT_MINUTES = 480
MAX_MINUTES = 1440

WORD_NUMBERS = {
    "a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
    "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12,
    "fifteen": 15, "twenty": 20, "twenty-five": 25, "thirty": 30, "forty": 40,
    "forty-five": 45, "fifty": 50, "sixty": 60, "ninety": 90,
}  # fmt: skip

# Mixed numbers first so "1 1/2" isn't read as "1"; longer words first ("forty-five").
_WORDS = "|".join(sorted(WORD_NUMBERS, key=len, reverse=True))
_NUMBER = rf"(?:\d+\s+\d+/\d+|\d+/\d+|\d+(?:\.\d+)?|\b(?:{_WORDS})\b)"
_AND_A_HALF = r"(?:\s+and\s+a\s+half)"
_UNIT = r"(?:hours?|hrs?|minutes?|mins?)\b"
_TIME = re.compile(
    # "half an hour", "a half hour", "half-hour"
    rf"(?P<half>\b(?:a\s+)?half(?:\s+an?\s+|-|\s+)hours?\b)"
    # "<n> [and a half] [to <m>] <unit> [and a half]"
    rf"|(?P<low>{_NUMBER}){_AND_A_HALF}?"
    rf"(?:\s*(?:-|–|—|to|or)\s*(?P<high>{_NUMBER}){_AND_A_HALF}?)?"
    rf"\s*(?P<unit>{_UNIT})(?P<half_after>{_AND_A_HALF})?",
    re.IGNORECASE,
)
_EVERY = re.compile(r"\bevery\s+$", re.IGNORECASE)
_OVERNIGHT = re.compile(r"\bovernight\b", re.IGNORECASE)


def _to_number(text: str) -> Fraction:
    word = text.lower()
    if word in WORD_NUMBERS:
        return Fraction(WORD_NUMBERS[word])
    return sum((Fraction(p) for p in text.split()), Fraction(0))


def _minutes(match: re.Match[str]) -> Fraction:
    if match["half"]:
        return Fraction(30)
    bound = "high" if match["high"] else "low"
    amount = _to_number(match[bound])
    # "and a half" right after the number used, or after the unit
    if re.search(rf"^{_AND_A_HALF}", match.string[match.end(bound) :], re.IGNORECASE):
        amount += Fraction(1, 2)
    elif match["half_after"]:
        amount += Fraction(1, 2)
    return amount * 60 if match["unit"].lower().startswith("h") else amount


def estimate_time(directions: list[str]) -> tuple[int, bool]:
    """Return (total_time_min, time_is_estimated).

    Every time mention is added up (ranges use the upper bound, numbers may be words);
    "every N minutes" is a repeated action and isn't counted; "overnight" adds 480
    minutes once per recipe. With nothing counted the default is used.
    """
    text = " ".join(" ".join(directions).split())
    total = Fraction(0)
    found = False
    for match in _TIME.finditer(text):
        if _EVERY.search(text[max(0, match.start() - 12) : match.start()]):
            continue
        total += _minutes(match)
        found = True
    if _OVERNIGHT.search(text):
        total += OVERNIGHT_MINUTES
        found = True
    if not found:
        return DEFAULT_MINUTES, True
    return min(round(total), MAX_MINUTES), False
