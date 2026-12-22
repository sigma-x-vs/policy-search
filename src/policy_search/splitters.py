"""Three ways to cut a document into passages. All return positions in the same text, so they can be compared."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from functools import cached_property

from .corpus import Document
from .keyword import words


@dataclass(frozen=True, eq=False)
class Chunk:
    document: Document
    start: int
    end: int
    heading: str = ""

    @cached_property
    def text(self) -> str:
        return self.document.text[self.start : self.end]

    @cached_property
    def lines(self) -> list[tuple[int, str, frozenset[str]]]:
        """Each line with its position in the passage and its search terms."""
        out, position = [], 0
        for line in self.text.splitlines(keepends=True):
            out.append((position, line, frozenset(words(line))))
            position += len(line)
        return out


Splitter = Callable[[Document], list[Chunk]]


def by_page() -> Splitter:
    def split(document: Document) -> list[Chunk]:
        starts = document.page_starts
        return [Chunk(document, s, s + len(p)) for s, p in zip(starts, document.pages, strict=True) if p.strip()]

    return split


def by_size(size: int = 900, overlap: int = 0) -> Splitter:
    def split(document: Document) -> list[Chunk]:
        return [Chunk(document, s, e) for s, e in cut(document.text, 0, len(document.text), size, overlap)]

    return split


def by_section(size: int = 1400) -> Splitter:
    """One passage per numbered section. A long section is cut by size; without headings the whole text is."""

    def split(document: Document) -> list[Chunk]:
        text, found = document.text, headings(document.text)
        if not found:
            return by_size(size)(document)
        chunks = [Chunk(document, s, e) for s, e in cut(text, 0, found[0][0], size)] if found[0][0] else []
        path: dict[int, str] = {}
        for i, (start, body, number, title) in enumerate(found):
            level = number.count(".")
            path = {k: v for k, v in path.items() if k < level} | {level: f"{number} {title}"}
            end = found[i + 1][0] if i + 1 < len(found) else len(text)
            if text[body:end].strip():
                heading = " > ".join(path[k] for k in sorted(path))
                chunks += [Chunk(document, s, e, heading) for s, e in cut(text, start, end, size)]
        return chunks

    return split


HEADING = re.compile(r"^(\d+(?:\.\d+)*)\.?[ \t]+([A-Z][^\n]{0,80})$", re.MULTILINE)


def headings(text: str) -> list[tuple[int, int, str, str]]:
    """Numbered headings as (start, end, number, title). Numbers must follow on, so '30 Days' is not a heading."""
    found, last = [], [0]
    for match in HEADING.finditer(text):
        number = [int(n) for n in match[1].split(".")]
        depth = len(number)
        follows = number == [*last, 1] or (depth <= len(last) and number == [*last[: depth - 1], last[depth - 1] + 1])
        if follows:
            found.append((match.start(), match.end(), match[1], match[2].strip()))
            last = number
    return found


def cut(text: str, start: int, end: int, size: int, overlap: int = 0) -> list[tuple[int, int]]:
    """Recursive size splitting: cut into small pieces first, then join neighbours for as long as they fit."""
    pieces = small_pieces(text, start, end, size)
    joined, first = [], 0
    for i, (_, stop) in enumerate(pieces):
        if stop - pieces[first][0] > size:
            joined.append((pieces[first][0], pieces[i - 1][1]))
            # Go back over the last pieces that fit in the overlap, so that both passages contain them.
            back = i
            while back - 1 > first and pieces[i - 1][1] - pieces[back - 1][0] <= overlap and stop - pieces[back - 1][0] <= size:
                back -= 1
            first = back
    if pieces:
        joined.append((pieces[first][0], end))
    return [(s, e) for s, e in joined if text[s:e].strip()]


def small_pieces(
    text: str, start: int, end: int, size: int, separators: tuple[str, ...] = ("\n\n", "\n", ". ", " ")
) -> list[tuple[int, int]]:
    """Cut after every separator. A piece that is still too long is cut again with the next, finer separator."""
    if not separators:
        return [(i, min(i + size, end)) for i in range(start, end, size)]
    pieces, position = [], start
    while position < end:
        at = text.find(separators[0], position, end)
        stop = end if at < 0 else at + len(separators[0])
        pieces += [(position, stop)] if stop - position <= size else small_pieces(text, position, stop, size, separators[1:])
        position = stop
    return pieces
