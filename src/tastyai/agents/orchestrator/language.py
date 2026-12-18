"""Chat language with langdetect (no LLM)."""

import re
from collections.abc import Iterable

from langdetect import DetectorFactory, LangDetectException, detect_langs

DetectorFactory.seed = 0  # langdetect is random otherwise

MIN_WORDS_TO_SWITCH = 4
MIN_PROBABILITY = 0.9  # "clearly in another language"
DEFAULT_LANGUAGE = "en"

NAMES = {
    "en": "English", "es": "Spanish", "pt": "Portuguese", "fr": "French", "it": "Italian",
    "de": "German", "nl": "Dutch", "ca": "Catalan", "pl": "Polish", "ro": "Romanian",
    "sv": "Swedish", "da": "Danish", "no": "Norwegian", "fi": "Finnish", "tr": "Turkish",
    "ru": "Russian", "uk": "Ukrainian", "el": "Greek", "ar": "Arabic", "he": "Hebrew",
    "hi": "Hindi", "ja": "Japanese", "ko": "Korean", "zh-cn": "Chinese", "zh-tw": "Chinese",
    "vi": "Vietnamese", "id": "Indonesian", "th": "Thai", "cs": "Czech", "hu": "Hungarian",
}  # fmt: skip


def language_name(code: str) -> str:
    return NAMES.get(code, code)


def detect_language(text: str) -> tuple[str | None, float]:
    try:
        best = detect_langs(text)[0]
    except LangDetectException:  # no letters
        return None, 0.0
    return best.lang, best.prob


def _without(text: str, titles: Iterable[str]) -> str:
    """Recipe titles are English: leave them out so they don't look like a language switch."""
    for title in sorted(titles, key=len, reverse=True):
        text = re.sub(re.escape(title), " ", text, flags=re.IGNORECASE)
    return text


def next_language(current: str | None, message: str, ignore: Iterable[str] = ()) -> str:
    """The first message sets the language; later ones switch it only if long and clear."""
    text = _without(message, ignore)
    if current is None:
        code, _ = detect_language(text if text.strip() else message)
        return code or DEFAULT_LANGUAGE
    if len(re.findall(r"\w+", text)) < MIN_WORDS_TO_SWITCH:
        return current
    code, probability = detect_language(text)
    if code and code != current and probability >= MIN_PROBABILITY:
        return code
    return current
