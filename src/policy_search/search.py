"""The search engine: filter by country and version first, then rank, then join the rankings."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import date
from functools import cached_property
from pathlib import Path

from .corpus import Document, in_force, load
from .embeddings import Embeddings
from .keyword import Keyword, words
from .splitters import Chunk, Splitter, by_page, by_section, by_size

SETTINGS = Path(__file__).with_name("settings.json")
SPLITTERS = {"page": by_page, "size": by_size, "section": by_section}


@dataclass(frozen=True, eq=False)
class Hit:
    chunk: Chunk
    score: float
    weights: dict[str, float]  # the question's terms and how much each one counts

    @cached_property
    def best(self) -> int:
        """Where the two neighbouring lines that share most with the question start, as a position in the passage."""
        lines = self.chunk.lines

        def value(i: int) -> float:
            near = set().union(*(terms for _, _, terms in lines[i : i + 2]))
            return sum(w for t, w in self.weights.items() if t in near)

        return lines[max(range(len(lines)), key=lambda i: (value(i), -i))][0]

    @property
    def page(self) -> int:
        """The page to cite, which matters when a passage crosses a page break."""
        return self.chunk.document.page_at(self.chunk.start + self.best)

    @cached_property
    def marks(self) -> list[tuple[int, int]]:
        """Words shared with the question, as positions in the passage."""
        return [
            (start + m.start(), start + m.end())
            for start, line, terms in self.chunk.lines
            if terms & self.weights.keys()
            for m in re.finditer(r"\S+", line)
            if self.weights.keys() & set(words(m[0]))
        ]


@dataclass(frozen=True)
class Results:
    hits: list[Hit]
    coverage: float
    weak: bool  # True when even the best passage shares little with the question


def fuse(rankings: list[list[int]], k: int = 60) -> list[tuple[int, float]]:
    """Reciprocal rank fusion: a passage scores 1/(k + rank) in each ranking. Raw scores are never compared."""
    scores: dict[int, float] = {}
    for ranking in rankings:
        for rank, item in enumerate(ranking, 1):
            scores[item] = scores.get(item, 0) + 1 / (k + rank)
    return sorted(scores.items(), key=lambda pair: (-pair[1], pair[0]))


class Search:
    def __init__(
        self,
        documents: list[Document],
        splitter: Splitter,
        k1: float = 1.2,
        b: float = 0.75,
        context: bool = True,
        weak_below: float = 0.0,
        embeddings: Embeddings | None = None,
    ):
        self.documents, self.weak_below, self.embeddings = documents, weak_below, embeddings
        self.chunks = [chunk for document in documents for chunk in splitter(document)]
        texts = [f"{c.document.title}\n{c.heading}\n{c.text}" if context else c.text for c in self.chunks]
        self.keyword = Keyword(texts, k1, b)
        if embeddings:
            embeddings.index(texts)

    def allowed(self, country: str | None = None, on: date | None = None, every_version: bool = False) -> list[int]:
        documents = self.documents if every_version else in_force(self.documents, country, on)
        files = {d.file for d in documents}
        return [i for i, chunk in enumerate(self.chunks) if chunk.document.file in files]

    def search(
        self, question: str, country: str | None = None, on: date | None = None, limit: int = 5, every_version: bool = False
    ) -> Results:
        allowed = self.allowed(country, on, every_version)
        weights = self.keyword.weights(question, allowed)
        ranked = self.keyword.rank(weights, allowed)
        coverage = self.keyword.coverage(weights, ranked[0][0]) if ranked else 0.0
        if self.embeddings:
            ranked = fuse([[i for i, _ in ranked[:50]], [i for i, _ in self.embeddings.rank(question, allowed)[:50]]])
        return Results([Hit(self.chunks[i], score, weights) for i, score in ranked[:limit]], coverage, coverage < self.weak_below)


def read_settings() -> dict:
    return json.loads(SETTINGS.read_text(encoding="utf-8"))


def build(documents: list[Document], name: str, settings: dict, embeddings: Embeddings | None = None) -> Search:
    """A search engine with the settings that were chosen on the development questions."""
    chosen = settings["splitters"][name]
    return Search(
        documents, SPLITTERS[name](**chosen["options"]), chosen["k1"], chosen["b"], chosen["context"], chosen["weak_below"], embeddings
    )


def open_folder(folder: Path, embeddings: Embeddings | None = None) -> Search:
    settings = read_settings()
    return build(load(folder), settings["default"], settings, embeddings)
