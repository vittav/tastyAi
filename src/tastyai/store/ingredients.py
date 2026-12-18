"""Ingredient matching: which of the user's ingredients a recipe's ingredient lines use.

The same word rules as the Qdrant full-text index (lowercase whole words), plus plurals, so
the store's filter and the used/missing lists agree.
"""

import re
import unicodedata
from collections.abc import Sequence

from tastyai.data.carbs import singular_forms

_WORD = re.compile(r"[a-z0-9]+")


def words(text: str) -> list[str]:
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    return _WORD.findall(plain)


def clean_ingredients(names: Sequence[str] | None) -> list[str]:
    """Lowercase, trimmed, without duplicates or empty names, in the given order."""
    cleaned = (" ".join(words(n)) for n in names or [])
    return list(dict.fromkeys(n for n in cleaned if n))


def _plurals(word: str) -> set[str]:
    forms = {word + "s"}
    if word.endswith(("o", "ch", "sh", "x", "s", "z")):
        forms.add(word + "es")
    if len(word) > 1 and word.endswith("y") and word[-2] not in "aeiou":
        forms.add(word[:-1] + "ies")
    return forms


def word_forms(word: str) -> set[str]:
    """The word, its singulars and their plurals: "tomatoes" <-> "tomato"."""
    singulars = singular_forms(word)
    return singulars | {p for s in singulars for p in _plurals(s)}


def ingredient_forms(name: str) -> list[str]:
    """The phrase with every form of its last word ("sour creams", "sour cream")."""
    parts = words(name)
    if not parts:
        return []
    head = " ".join(parts[:-1])
    return sorted(f"{head} {form}".strip() for form in word_forms(parts[-1]))


def uses(lines: Sequence[str], name: str) -> bool:
    """True when one ingredient line has every word of one form of `name`."""
    line_words = [set(words(line)) for line in lines]
    forms = [set(form.split()) for form in ingredient_forms(name)]
    return any(form <= line for form in forms for line in line_words)


def split_used(lines: Sequence[str], names: Sequence[str]) -> tuple[list[str], list[str]]:
    """The listed ingredients a recipe uses and the ones it doesn't, in the listed order."""
    used = [n for n in names if uses(lines, n)]
    return used, [n for n in names if n not in used]
