"""Measure written answers. This needs a model, and calls it for every question."""

from __future__ import annotations

import re
from datetime import date

from .agent import answer
from .evaluate import ON
from .search import Search
from .stats import wilson

NUMBER_WORDS = {
    w: str(i) for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen".split())
}
YES_NO = {"no": r"\b(no|not|never|cannot)\b", "yes": r"\b(yes|can|may|must|need(s|ed)?|required|allowed)\b"}


def plain(text: str) -> str:
    text = re.sub(r"(?<=\d),(?=\d)", "", text.lower())
    return re.sub(r"[a-z]+", lambda m: NUMBER_WORDS.get(m[0], m[0]), text)


def has_facts(text: str, facts: list[str]) -> bool:
    """True when every expected fact is in the answer. A word check, so read a sample of answers as well."""
    text = plain(text)
    return all(re.search(YES_NO.get(fact) or rf"(?<!\w){re.escape(plain(fact))}(?!\d)", text) for fact in facts)


def grade(result, question: dict, documents: dict) -> dict:
    cited = {(c.document.file, page) for c in result.claims for page in c.document.pages_of(c.start, c.end)}
    wanted = [
        {(e["file"], p) for p in documents[e["file"]].pages_of(*documents[e["file"]].locate(e["quote"]))} for e in question["evidence"]
    ]
    facts = has_facts(" ".join(c.text for c in result.claims), question["key"]) if question["key"] else False
    return {
        "id": question["id"],
        "kind": question["kind"],
        "status": result.status,
        "facts": facts,
        "cited": bool(wanted) and all(pages & cited for pages in wanted),
        "searches": len(result.searches),
        "claims": [{"text": c.text, "quote": c.quote, "file": c.document.file, "page": c.page} for c in result.claims],
    }


def evaluate_answers(search: Search, model, questions: list[dict], max_steps: int, on: date = ON) -> dict:
    documents = {d.file: d for d in search.documents}
    rows = [grade(answer(search, model, q["question"], q["country"], on, max_steps), q, documents) for q in questions]
    groups = {
        "one passage needed": [r for r in rows if r["kind"] not in ("multi", "unanswerable", "paraphrase")],
        "paraphrased": [r for r in rows if r["kind"] == "paraphrase"],
        "two passages needed": [r for r in rows if r["kind"] == "multi"],
    }
    none = [r for r in rows if r["kind"] == "unanswerable"]
    refused = sum(r["status"] == "refused" for r in none)
    out = {
        "model": model.name,
        "max_steps": max_steps,
        "groups": {},
        "unanswerable": len(none),
        "refused": refused,
        "refused_ci": wilson(refused, len(none)),
        "usage": vars(model.usage).copy(),
        "rows": rows,
    }
    for name, group in groups.items():
        right = sum(r["facts"] and r["cited"] for r in group)
        out["groups"][name] = {
            "questions": len(group),
            "right": right,
            "ci": wilson(right, len(group)),
            "refused": sum(r["status"] == "refused" for r in group),
        }
    return out
