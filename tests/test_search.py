from datetime import date
from itertools import pairwise

import pytest

from policy_search.keyword import Keyword, words
from policy_search.search import Search, fuse
from policy_search.splitters import by_page, by_section, by_size, cut, headings

ON = date(2025, 12, 31)


@pytest.mark.parametrize("splitter", [by_page(), by_size(500, 100), by_section(900)])
def test_no_splitter_loses_text(documents, splitter):
    """Only whitespace and the headings of empty parent sections may be left out."""
    for document in documents:
        covered = set()
        for chunk in splitter(document):
            covered.update(range(chunk.start, chunk.end))
        titles = {i for start, end, _, _ in headings(document.text) for i in range(start, end)}
        assert not "".join(c for i, c in enumerate(document.text) if i not in covered and i not in titles).strip()


def test_cut_respects_size_and_overlap():
    text = "\n".join(f"line number {i:03}" for i in range(100))
    spans = cut(text, 0, len(text), 200, 40)
    assert all(end - start <= 200 for start, end in spans)
    assert all(0 < previous[1] - following[0] <= 40 for previous, following in pairwise(spans))
    assert cut("x" * 25, 0, 25, 10) == [(0, 10), (10, 20), (20, 25)]


def test_headings_must_follow_on():
    text = "1 Purpose\ntext\n30 Days is long\n2 Rules\n2.1 First\ntext\n2.2 Second\ntext\n3 End\ntext"
    assert [number for _, _, number, _ in headings(text)] == ["1", "2", "2.1", "2.2", "3"]


def test_sections_know_their_parents(make):
    chunks = by_section()(make("1 Rules\n1.1 First\nsome text\n1.2 Second\nmore text"))
    assert [c.heading for c in chunks] == ["1 Rules > 1.1 First", "1 Rules > 1.2 Second"]


def test_documents_without_numbered_headings_are_cut_by_size(make):
    assert len(by_section(100)(make("plain words here\n" * 30))) > 1


def test_words_treat_forms_alike():
    assert words("Approvers approved policies") == words("approver approve policy")
    assert words("EUR 15,000") == ["eur", "15000"]


def test_rare_words_decide():
    index = Keyword(["order order order", "order quarantine", "order"])
    weights = index.weights("quarantine order", [0, 1, 2])
    assert index.rank(weights, [0, 1, 2])[0][0] == 1
    assert 1 not in dict(index.rank(weights, [0, 2]))
    assert index.coverage(weights, 1) == 1.0


def test_fusion_rewards_agreement():
    assert fuse([[1, 2, 3], [2, 3, 1]])[0][0] == 2


def test_outdated_versions_and_other_countries_never_appear(engine):
    for country in (None, "India", "Germany"):
        files = {h.chunk.document.file for h in engine.search("approval limit travel allowance hotel", country, ON, 200).hits}
        assert "PUR-01_v3.pdf" not in files
        assert country is None or ("TRV-02_v2.pdf" in files) == (country == "India")
    old = engine.search("team lead limit per order", None, date(2024, 12, 1), 200).hits
    assert "PUR-01_v3.pdf" in {h.chunk.document.file for h in old}


def test_hit_gives_page_and_marks(engine):
    hit = engine.search("How long are invoices and payment files kept?", None, ON).hits[0]
    assert hit.chunk.document.file == "PUR-11_v1.pdf"
    assert "Invoices and payment files 10 years" in hit.chunk.document.pages[hit.page - 1]
    assert "Invoices" in [hit.chunk.text[a:b] for a, b in hit.marks]


def test_no_shared_word_gives_no_hits(engine):
    results = engine.search("zebra xylophone", None, ON)
    assert results.hits == [] and results.weak


class FakeEmbeddings:
    def index(self, texts):
        self.texts = texts

    def rank(self, question, allowed):
        return [(i, 1.0) for i in allowed if "airfare" in self.texts[i]]


def test_embeddings_add_passages_without_shared_words(make):
    documents = [make("flight price", file="1.pdf", number="1"), make("airfare rules", file="2.pdf", number="2")]
    search = Search(documents, by_page(), embeddings=FakeEmbeddings())
    assert {h.chunk.document.file for h in search.search("flight", None, ON).hits} == {"1.pdf", "2.pdf"}
