from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from policy_search.corpus import Document, load
from policy_search.search import build, read_settings

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session")
def documents() -> list[Document]:
    return load(ROOT / "data" / "pdf")


@pytest.fixture(scope="session")
def engine(documents):
    return build(documents, "section", read_settings())


@pytest.fixture
def make():
    def document(*pages: str, file="A.pdf", number="A", version="1", effective=date(2024, 1, 1), applies=("All countries",)) -> Document:
        return Document(file, number, "Title", version, effective, applies, pages)

    return document
