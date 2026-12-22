"""Read a folder of policy PDFs into plain text that remembers its pages."""

from __future__ import annotations

import json
import re
from bisect import bisect_right
from collections import Counter
from dataclasses import dataclass
from datetime import date
from functools import cached_property
from pathlib import Path

from pypdf import PdfReader

EVERYWHERE = "All countries"
QUOTES = {"'": "['\u2018\u2019]", "\u2019": "['\u2018\u2019]", '"': '["\u201c\u201d]', "-": "[-\u2010-\u2014]"}


@dataclass(frozen=True, eq=False)
class Document:
    file: str
    number: str
    title: str
    version: str
    effective: date
    applies: tuple[str, ...]
    pages: tuple[str, ...]

    @cached_property
    def text(self) -> str:
        return "\n".join(self.pages)

    @cached_property
    def page_starts(self) -> list[int]:
        starts = [0]
        for page in self.pages[:-1]:
            starts.append(starts[-1] + len(page) + 1)
        return starts

    def page_at(self, offset: int) -> int:
        return bisect_right(self.page_starts, offset)

    def pages_of(self, start: int, end: int) -> range:
        return range(self.page_at(start), self.page_at(max(start, end - 1)) + 1)

    def locate(self, quote: str) -> tuple[int, int]:
        """Position of a quote that must occur exactly once."""
        found = find_quote(self.text, quote)
        if len(found) != 1:
            raise ValueError(f"{self.file}: found {len(found)} times: {quote!r}")
        return found[0]


def find_quote(text: str, quote: str) -> list[tuple[int, int]]:
    """Exact words in the exact order. Only line breaks, letter case and typographic marks may differ."""
    words = quote.split()
    if not words:
        return []
    pattern = r"\s+".join("".join(QUOTES.get(c, re.escape(c)) for c in word) for word in words)
    return [m.span() for m in re.finditer(rf"(?<!\w){pattern}(?!\w)", text, re.IGNORECASE)]


def strip_furniture(pages: list[str]) -> list[str]:
    """Remove headers and footers: lines at a page edge that repeat on most pages, ignoring numbers."""

    def key(line: str) -> str:
        return re.sub(r"\d+", "#", line.strip())

    split = [page.splitlines() for page in pages]
    seen = Counter(k for lines in split for k in {key(line) for line in lines[:2] + lines[-2:]})
    repeated = {k for k, n in seen.items() if n >= 2 and n > len(pages) / 2}
    return [
        "\n".join(line.rstrip() for i, line in enumerate(lines) if not ((i < 2 or i >= len(lines) - 2) and key(line) in repeated))
        for lines in split
    ]


def read_details(file: str, first_page: str, register: dict) -> dict:
    """Policy details come from register.json, else from the control table on page 1, else from the file name."""

    def field(label: str) -> str | None:
        match = re.search(rf"^{label}:?\s+(\S.*)$", first_page, re.MULTILINE | re.IGNORECASE)
        return match and match[1].strip()

    stem = Path(file).stem
    details = {
        "number": field("Policy number") or stem,
        "title": (first_page.splitlines() or [stem])[0].strip() or stem,
        "version": field("Version") or "1",
        "effective": field("Effective date") or "1970-01-01",
        "applies": field("Applies to") or EVERYWHERE,
    } | register.get(file, {})
    try:
        effective = date.fromisoformat(str(details["effective"]))
    except ValueError as error:
        raise ValueError(f"{file}: write the effective date as YYYY-MM-DD, or set it in register.json") from error
    applies = tuple(part.strip() for part in details["applies"].split(",") if part.strip())
    return details | {"effective": effective, "applies": applies}


def load(folder: Path) -> list[Document]:
    folder = Path(folder)
    files = sorted(folder.glob("*.pdf"))
    if not files:
        raise ValueError(f"No PDF files in {folder}")
    register_file = folder / "register.json"
    register = json.loads(register_file.read_text(encoding="utf-8")) if register_file.exists() else {}
    documents = []
    for path in files:
        pages = strip_furniture([page.extract_text() or "" for page in PdfReader(path).pages])
        documents.append(Document(file=path.name, pages=tuple(pages), **read_details(path.name, pages[0], register)))
    return documents


def in_force(documents: list[Document], country: str | None = None, on: date | None = None) -> list[Document]:
    """For each policy number, the latest version that had started on the given day and applies to the country."""
    on = on or date.today()
    latest: dict[str, Document] = {}
    for document in documents:
        known = latest.get(document.number)
        if document.effective <= on and (known is None or document.effective > known.effective):
            latest[document.number] = document
    return [d for d in latest.values() if country is None or EVERYWHERE in d.applies or country in d.applies]
