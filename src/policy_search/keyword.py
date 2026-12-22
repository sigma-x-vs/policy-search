"""BM25 keyword ranking, written out in full. It needs no model, no key and no network."""

from __future__ import annotations

import math
import re
from collections import Counter

STOP = set(
    """a about after all also an and any are as at be been before being but by can could did do does for from get
had has have how i if in into is it its may me must my need needs no not of on one or our over should so some than that
the their them then there they this those to under up us was we were what when where which while who whom why will with
would you your""".split()
)


def words(text: str) -> list[str]:
    """Lower-case words and numbers without common words. '15,000' stays one term and plurals lose their ending."""
    found = re.findall(r"\d+(?:[.,]\d+)*|[a-z]+(?:-\d+)?", text.lower().replace("\u2019", "'").replace("'s", ""))
    return [stem(w.replace(",", "")) for w in found if (w not in STOP and len(w) > 1) or w.isdigit()]


def stem(word: str) -> str:
    """A few endings only: easy to follow, and it treats a question and a passage in the same way."""
    if word.endswith("ies") and len(word) > 4:
        return word[:-3] + "y"
    for ending in ("ing", "ed", "es", "s"):
        if word.endswith(ending) and len(word) - len(ending) >= 4 and not word.endswith("ss"):
            return word[: -len(ending)].rstrip("e")
    return word.rstrip("e") if len(word) > 4 else word


class Keyword:
    def __init__(self, texts: list[str], k1: float = 1.2, b: float = 0.75):
        self.k1, self.b = k1, b
        self.lengths = []
        self.places: dict[str, dict[int, int]] = {}  # term -> {passage: how often it occurs there}
        for i, text in enumerate(texts):
            counts = Counter(words(text))
            self.lengths.append(sum(counts.values()))
            for term, count in counts.items():
                self.places.setdefault(term, {})[i] = count

    def rank(self, weights: dict[str, float], allowed: list[int]) -> list[tuple[int, float]]:
        """Allowed passages with at least one shared word, best first."""
        inside = set(allowed)
        average = sum(self.lengths[i] for i in allowed) / max(1, len(allowed)) or 1
        scores: dict[int, float] = {}
        for term, weight in weights.items():
            for i, count in self.places.get(term, {}).items():
                if i in inside:
                    norm = self.k1 * (1 - self.b + self.b * self.lengths[i] / average)
                    scores[i] = scores.get(i, 0) + weight * count * (self.k1 + 1) / (count + norm)
        return sorted(scores.items(), key=lambda pair: (-pair[1], pair[0]))

    def weights(self, question: str, allowed: list[int]) -> dict[str, float]:
        """Rare words count for more. How rare a word is depends on the allowed passages only."""
        inside, n = set(allowed), len(allowed)
        seen = {t: len(inside & self.places.get(t, {}).keys()) for t in sorted(set(words(question)))}
        return {t: math.log(1 + (n - df + 0.5) / (df + 0.5)) for t, df in seen.items()}

    def coverage(self, weights: dict[str, float], passage: int) -> float:
        """Share of the question's word weight that the passage contains, from 0 to 1."""
        total = sum(weights.values())
        return sum(w for t, w in weights.items() if passage in self.places.get(t, {})) / total if total else 0.0
