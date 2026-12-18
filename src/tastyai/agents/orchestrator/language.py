"""Chat language with langdetect (no LLM), limited to the languages we support.

- First message: its language. Below 0.9 confidence it's provisional: replies are in English
  until the next message of 4 or more words sets it.
- After that, switch on a message of 6 or more words in another language, or on the second
  message in a row in the same new language.
"""

import os
import re
from collections.abc import Iterable

from langdetect.detector_factory import PROFILES_DIRECTORY, DetectorFactory
from langdetect.lang_detect_exception import LangDetectException
from pydantic import BaseModel

SUPPORTED = ("en", "es", "pt", "fr", "it", "de")
NAMES = {
    "en": "English", "es": "Spanish", "pt": "Portuguese", "fr": "French", "it": "Italian",
    "de": "German",
}  # fmt: skip
SURE = 0.9  # below this the first message's language is provisional
MIN_WORDS = 4  # shorter messages are never used to detect a language after the first
SWITCH_WORDS = 6  # a message this long switches at once
DEFAULT_LANGUAGE = "en"


class LanguageState(BaseModel):
    code: str
    provisional: bool = False
    pending: str | None = None  # another language seen in the previous message

    @property
    def reply_code(self) -> str:
        """The language replies are written in: English while the language is provisional."""
        return DEFAULT_LANGUAGE if self.provisional else self.code


def _factory() -> DetectorFactory:
    factory = DetectorFactory()
    profiles = []
    for code in SUPPORTED:
        with open(os.path.join(PROFILES_DIRECTORY, code), encoding="utf-8") as f:
            profiles.append(f.read())
    factory.load_json_profile(profiles)
    factory.set_seed(0)  # langdetect is random otherwise
    return factory


_FACTORY = _factory()


def language_name(code: str) -> str:
    return NAMES.get(code, code)


def detect_language(text: str) -> tuple[str | None, float]:
    """The most likely supported language and its probability."""
    detector = _FACTORY.create()
    detector.append(text)
    try:
        best = detector.get_probabilities()[0]
    except (LangDetectException, IndexError):  # no letters
        return None, 0.0
    return best.lang, best.prob


def _without(text: str, titles: Iterable[str]) -> str:
    """Recipe titles are English: leave them out so they don't look like a language switch."""
    for title in sorted(titles, key=len, reverse=True):
        text = re.sub(re.escape(title), " ", text, flags=re.IGNORECASE)
    return text


def _words(text: str) -> int:
    return len(re.findall(r"\w+", text))


def update_language(
    current: LanguageState | None, message: str, ignore: Iterable[str] = ()
) -> LanguageState:
    text = _without(message, ignore)
    if current is None:
        code, probability = detect_language(text if text.strip() else message)
        return LanguageState(code=code or DEFAULT_LANGUAGE, provisional=probability < SURE)

    words = _words(text)
    if words < MIN_WORDS:
        return current
    code, probability = detect_language(text)
    if current.provisional:
        return LanguageState(code=code or current.code)
    if code is None or code == current.code or probability < SURE:
        return current.model_copy(update={"pending": None})
    if words >= SWITCH_WORDS or current.pending == code:
        return LanguageState(code=code)
    return current.model_copy(update={"pending": code})
