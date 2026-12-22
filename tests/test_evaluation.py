import json
from collections import Counter
from pathlib import Path

import pytest

from policy_search.corpus import load
from policy_search.evaluate import evaluate, read_questions
from policy_search.keyword import words
from policy_search.report import headline
from policy_search.search import read_settings
from policy_search.stats import bootstrap, holm, mcnemar, wilson

ROOT = Path(__file__).resolve().parents[1]
QUESTIONS = json.loads((ROOT / "data" / "questions.json").read_text(encoding="utf-8"))


def test_every_question_points_to_its_page(documents):
    files = {d.file: d for d in documents}
    for q in QUESTIONS:
        assert bool(q["evidence"]) == (q["kind"] != "unanswerable") == bool(q["key"])
        for e in q["evidence"]:
            start, end = files[e["file"]].locate(e["quote"])
            assert e["page"] == files[e["file"]].page_at(start) and end > start


def test_question_set_is_balanced_and_split_cleanly():
    kinds = Counter((q["split"], q["kind"]) for q in QUESTIONS)
    assert sum(n for (_, kind), n in kinds.items() if kind != "multi") >= 120
    assert kinds["dev", "unanswerable"] + kinds["test", "unanswerable"] >= 20
    assert kinds["dev", "multi"] == 0
    facts = {
        split: {(e["file"], e["quote"]) for q in QUESTIONS if q["split"] == split and q["kind"] != "multi" for e in q["evidence"]}
        for split in ("dev", "test")
    }
    assert not facts["dev"] & facts["test"]
    assert len({q["question"] for q in QUESTIONS}) == len(QUESTIONS)


def test_paraphrases_share_no_keyword_with_the_evidence():
    for q in QUESTIONS:
        if q["kind"] == "paraphrase":
            assert not set(words(q["question"])) & set(words(q["evidence"][0]["quote"])), q["question"]


def test_questions_about_changed_rules_use_the_new_version():
    assert all(e["file"] == "PUR-01_v4.pdf" for q in QUESTIONS if q["kind"] == "version" for e in q["evidence"])


def rounded(value):
    """Other processors may differ in the last digit."""
    if isinstance(value, dict):
        return {k: rounded(v) for k, v in value.items()}
    if isinstance(value, list):
        return [rounded(v) for v in value]
    return round(value, 9) if isinstance(value, float) else value


def test_published_results_can_be_repeated(documents):
    """Runs the full search evaluation again and compares every number except the timings."""
    published = json.loads((ROOT / "reports" / "results.json").read_text(encoding="utf-8"))
    fresh = json.loads(json.dumps(evaluate(documents, read_questions(ROOT / "data" / "questions.json", "test"), read_settings())))
    for key in ("questions", "settings", "splitters", "comparisons", "rows"):
        assert rounded(fresh[key]) == rounded(published[key]), key


def test_readme_shows_the_published_numbers():
    published = json.loads((ROOT / "reports" / "results.json").read_text(encoding="utf-8"))
    assert headline(published) in (ROOT / "README.md").read_text(encoding="utf-8")


def test_policy_sources_give_the_same_pdfs(tmp_path, documents):
    pytest.importorskip("reportlab")
    from make_policies import SEED, render

    render(ROOT / "data" / "policies" / "PUR-06_v3.txt", tmp_path / "x.pdf", SEED)
    [fresh] = load(tmp_path)
    assert fresh.pages == next(d.pages for d in documents if d.file == "PUR-06_v3.pdf")


def test_statistics():
    low, high = wilson(50, 100)
    assert low == pytest.approx(0.404, abs=0.001) and high == pytest.approx(0.596, abs=0.001)
    assert mcnemar([True] * 6, [False] * 6)["p"] == pytest.approx(2 / 64)
    assert mcnemar([True], [True])["p"] == 1.0
    assert holm([0.01, 0.04, 0.03]) == pytest.approx([0.03, 0.06, 0.06])
    low, high = bootstrap([0.0, 1.0] * 50)
    assert 0.38 < low < 0.5 < high < 0.62
