import json
from datetime import date
from pathlib import Path

import pytest

from policy_search.corpus import find_quote, in_force, load, strip_furniture

ROOT = Path(__file__).resolve().parents[1]


def test_details_are_read_from_the_first_page(documents):
    policy = next(d for d in documents if d.file == "TRV-02_v2.pdf")
    assert (policy.number, policy.version, policy.effective, policy.applies) == ("TRV-02", "2.0", date(2025, 4, 1), ("India",))


def test_headers_and_footers_are_removed(documents):
    assert not any("Brindlemark - " in d.text or "- Page " in d.text for d in documents)


def test_furniture_keeps_lines_that_do_not_repeat():
    assert strip_furniture(["Head\nPage 1\none\nfoot", "Head\nPage 2\ntwo\nfoot"]) == ["one", "two"]
    assert strip_furniture(["Only page\ntext"]) == ["Only page\ntext"]


def test_only_the_latest_started_version_is_in_force(make):
    old, new = make("x", file="1.pdf", version="1"), make("y", file="2.pdf", version="2", effective=date(2025, 7, 1))
    assert in_force([old, new], on=date(2025, 6, 30)) == [old]
    assert in_force([old, new], on=date(2025, 7, 1)) == [new]
    assert in_force([old, new], on=date(2020, 1, 1)) == []


def test_country_filter_keeps_general_rules(make):
    everywhere, india = make("x", number="A"), make("y", number="B", applies=("India",))
    assert in_force([everywhere, india], "India") == [everywhere, india]
    assert in_force([everywhere, india], "Germany") == [everywhere]


def test_quotes_match_across_lines_but_not_with_other_words(make):
    text = "Orders above EUR 5,000\nneed the manager\u2019s approval."
    assert find_quote(text, "EUR 5,000 need the manager's approval")
    assert not find_quote(text, "EUR 5,000 need approval")
    assert not find_quote(text, "EUR 5,00")
    assert not find_quote(text, "")


def test_page_of_a_position(make):
    d = make("first", "second", "third")
    assert [d.page_at(d.text.index(w)) for w in ("first", "second", "third")] == [1, 2, 3]
    assert list(d.pages_of(d.text.index("second"), d.text.index("third") + 1)) == [2, 3]


def test_register_overrides_details_and_plain_files_get_defaults(tmp_path):
    source = (ROOT / "data" / "pdf" / "TRV-03_v2.pdf").read_bytes()
    (tmp_path / "a.pdf").write_bytes(source)
    (tmp_path / "register.json").write_text(json.dumps({"a.pdf": {"number": "X-1", "applies": "Germany, India"}}), encoding="utf-8")
    [document] = load(tmp_path)
    assert (document.number, document.applies, document.version) == ("X-1", ("Germany", "India"), "2.2")
    (tmp_path / "register.json").write_text(json.dumps({"a.pdf": {"effective": "1 July"}}), encoding="utf-8")
    with pytest.raises(ValueError, match="YYYY-MM-DD"):
        load(tmp_path)


def test_empty_folder_is_a_clear_error(tmp_path):
    with pytest.raises(ValueError, match="No PDF"):
        load(tmp_path)
