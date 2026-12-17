"""Small text helpers shared by the rule modules."""

import re
import unicodedata

_NON_WORD = re.compile(r"[^a-z0-9'\- ]+")


def normalize(text: str) -> str:
    """Lowercase, strip accents and punctuation, collapse spaces."""
    ascii_text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return " ".join(_NON_WORD.sub(" ", ascii_text.lower()).split())


def keyword_pattern(keywords: set[str] | list[str]) -> re.Pattern[str]:
    """Whole-word match for any keyword, allowing a plural "s"/"es" on the end."""
    alternatives = "|".join(re.escape(k) for k in sorted(keywords, key=len, reverse=True))
    return re.compile(rf"\b(?:{alternatives})(?:e?s)?\b")
