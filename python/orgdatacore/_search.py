"""Match a topic independently against each searchable label."""

from enum import StrEnum
from unicodedata import category, normalize

_MIN_TYPO_LENGTH = 5


class MatchKind(StrEnum):
    EXACT = "exact"
    WORD = "word"
    SUGGESTION = "suggestion"


def key(text: str) -> str:
    # Reorder combining marks before folding can turn them into letters.
    decomposed = normalize("NFD", text.strip())
    return normalize("NFC", decomposed.casefold())


def _words(text: str) -> set[str]:
    # Preserve technical names such as C++ and C#.
    words: set[str] = set()
    token: list[str] = []
    for char in text:
        if char.isalnum() or char in "+#" or (token and category(char).startswith("M")):
            token.append(char)
        elif token:
            words.add("".join(token))
            token.clear()
    if token:
        words.add("".join(token))
    return words


def _one_typo(a: str, b: str) -> bool:
    """One edit or adjacent transposition, without a quadratic distance matrix."""
    if len(a) > len(b):
        a, b = b, a
    if len(a) < _MIN_TYPO_LENGTH or len(b) - len(a) > 1:
        return False
    i = 0
    while i < len(a) and a[i] == b[i]:
        i += 1
    if len(a) != len(b):
        return a[i:] == b[i + 1 :]
    return i < len(a) and (
        a[i + 1 :] == b[i + 1 :]
        or (a[i : i + 2][::-1] == b[i : i + 2] and a[i + 2 :] == b[i + 2 :])
    )


class SearchQuery:
    def __init__(self, query: str, fuzzy: bool):
        self.text = key(query)
        self.words = _words(self.text)
        self.fuzzy = fuzzy

    def match(self, *labels: str) -> MatchKind | None:
        if not self.text:
            return None
        best = None
        for label in labels:
            text = key(label)
            if text == self.text:
                return MatchKind.EXACT
            if not self.words or best is MatchKind.WORD:
                continue
            words = _words(text)
            missing = self.words - words
            if not missing:
                best = MatchKind.WORD
            elif self.fuzzy and len(missing) == 1:
                typo = next(iter(missing))
                if any(_one_typo(typo, w) for w in words - self.words):
                    best = MatchKind.SUGGESTION
        return best
