"""Measure search on questions with known answers. Settings come from development questions, results from test ones."""

from __future__ import annotations

import json
import time
from collections import defaultdict
from datetime import date
from functools import cache
from itertools import combinations, product
from pathlib import Path

from .corpus import Document
from .search import SPLITTERS, Results, Search, build
from .stats import bootstrap, holm, mcnemar, wilson

ON = date(2025, 12, 31)  # fixed, so that the policies in force do not depend on the day of the run
WORDS = 500
DEPTH = 40
DEFAULT = "section"  # the app's splitter. Chosen by hand after the results: see "Design decisions" in the README
GRID = {
    "page": [{}],
    "size": [{"size": s, "overlap": o} for s in (500, 900, 1400) for o in (0, 150)],
    "section": [{"size": s} for s in (900, 1400, 2500)],
}
K1, B, CONTEXT = (0.8, 1.2, 1.8), (0.3, 0.6, 0.9), (True, False)


def read_questions(path: Path, split: str, *kinds: str) -> list[dict]:
    questions = json.loads(Path(path).read_text(encoding="utf-8"))
    return [q for q in questions if q["split"] == split and (not kinds or q["kind"] in kinds)]


def single(questions: list[dict]) -> list[dict]:
    return [q for q in questions if q["kind"] not in ("multi", "unanswerable")]


@cache
def position(document: Document, quote: str) -> tuple[int, int]:
    return document.locate(quote)


def judge(results: Results, evidence: dict, documents: dict[str, Document]) -> dict:
    """A passage counts only if it holds the complete evidence. The right page with half a sentence does not."""
    document = documents[evidence["file"]]
    start, end = position(document, evidence["quote"])
    rank, in_words, read = 0, False, 0
    for i, hit in enumerate(results.hits, 1):
        chunk = hit.chunk
        if chunk.document.file == evidence["file"] and chunk.start <= start and end <= chunk.end:
            rank = i
            in_words = read + len(document.text[chunk.start : end].split()) <= WORDS
            break
        read += len(chunk.text.split())
    first = results.hits[0] if results.hits else None
    return {
        "rank": rank,
        "r1": rank == 1,
        "r3": 1 <= rank <= 3,
        "r5": 1 <= rank <= 5,
        "mrr": 1 / rank if 1 <= rank <= 10 else 0.0,
        "in_words": in_words,
        "document": bool(first and first.chunk.document.file == evidence["file"]),
        "page": bool(first and first.chunk.document.file == evidence["file"] and first.page in document.pages_of(start, end)),
        "words3": sum(len(h.chunk.text.split()) for h in results.hits[:3]),
    }


def measure(search: Search, questions: list[dict], every_version: bool = False) -> list[dict]:
    documents = {d.file: d for d in search.documents}
    rows = []
    for q in questions:
        results = search.search(q["question"], q["country"], ON, DEPTH, every_version)
        rows.append(
            {
                "id": q["id"],
                "kind": q["kind"],
                "coverage": results.coverage,
                "weak": results.weak,
                "top": results.hits[0].chunk.document.file if results.hits else None,
                "evidence": [judge(results, e, documents) for e in q["evidence"]],
            }
        )
    return rows


def summary(rows: list[dict]) -> dict:
    items = [row["evidence"][0] for row in rows]
    out: dict = {"questions": len(items)}
    for name in ("r1", "r3", "r5", "in_words", "page", "document"):
        good = sum(item[name] for item in items)
        out[name] = {"good": good, "share": good / len(items), "ci": wilson(good, len(items))}
    values = [item["mrr"] for item in items]
    out["mrr"] = {"mean": sum(values) / len(values), "ci": bootstrap(values)}
    out["words3"] = sum(item["words3"] for item in items) / len(items)
    return out


def refusals(rows: list[dict], unanswerable: list[dict]) -> dict:
    """Without a model, 'weak' is the only warning that the policies may not hold the answer."""
    caught, wrongly = sum(r["weak"] for r in unanswerable), sum(r["weak"] for r in rows)
    pairs = [(a["coverage"], u["coverage"]) for a in rows for u in unanswerable]
    return {
        "unanswerable": len(unanswerable),
        "caught": caught,
        "caught_ci": wilson(caught, len(unanswerable)),
        "answerable": len(rows),
        "wrongly_warned": wrongly,
        "wrongly_warned_ci": wilson(wrongly, len(rows)),
        "separation": sum((a > u) + 0.5 * (a == u) for a, u in pairs) / len(pairs),
    }


def tune(documents: list[Document], questions: list[dict]) -> tuple[dict, list[dict]]:
    """Every splitter gets its own best settings, chosen by mean reciprocal rank on development questions."""
    answerable, unanswerable = single(questions), [q for q in questions if q["kind"] == "unanswerable"]
    grid, chosen = [], {}
    for name, all_options in GRID.items():
        best = None
        for options, context in product(all_options, CONTEXT):
            search = Search(documents, SPLITTERS[name](**options), context=context)
            for k1, b in product(K1, B):
                search.keyword.k1, search.keyword.b = k1, b
                rows = measure(search, answerable)
                items = [r["evidence"][0] for r in rows]
                score = (sum(i["mrr"] for i in items) / len(items), sum(i["in_words"] for i in items) / len(items))
                grid.append(
                    {
                        "splitter": name,
                        "options": options,
                        "context": context,
                        "k1": k1,
                        "b": b,
                        "mrr": round(score[0], 4),
                        "in_words": round(score[1], 4),
                    }
                )
                if best is None or score > best[0]:
                    best = (score, {"options": options, "context": context, "k1": k1, "b": b}, rows, measure(search, unanswerable))
        score, settings, rows, none = best
        chosen[name] = settings | {"weak_below": weak_level(rows, none), "dev_mrr": round(score[0], 4)}
    return {"default": DEFAULT, "splitters": chosen}, grid


def weak_level(rows: list[dict], unanswerable: list[dict]) -> float:
    """The coverage level that best separates answerable from unanswerable development questions."""

    def balance(level: float) -> float:
        return sum(r["coverage"] >= level for r in rows) / len(rows) + sum(r["coverage"] < level for r in unanswerable) / len(unanswerable)

    return max((i / 100 for i in range(0, 101)), key=lambda level: (balance(level), -level))


def compare(rows: dict[str, list[dict]]) -> list[dict]:
    out = []
    for name in ("r3", "in_words"):
        for a, b in combinations(rows, 2):
            first, second = ([r["evidence"][0][name] for r in rows[s]] for s in (a, b))
            gaps = [float(x) - float(y) for x, y in zip(first, second, strict=True)]
            out.append(
                {"measure": name, "first": a, "second": b, "difference": sum(gaps) / len(gaps), "ci": bootstrap(gaps)}
                | mcnemar(first, second)
            )
    for row, p in zip(out, holm([row["p"] for row in out]), strict=True):
        row["p_adjusted"] = p
    return out


def evaluate(documents: list[Document], questions: list[dict], settings: dict, embeddings=None) -> dict:
    """All search measurements. Without embeddings this needs no model and no key."""
    answerable, multi = single(questions), [q for q in questions if q["kind"] == "multi"]
    unanswerable = [q for q in questions if q["kind"] == "unanswerable"]
    report: dict = {
        "questions": {"answerable": len(answerable), "multi": len(multi), "unanswerable": len(unanswerable)},
        "documents": len(documents),
        "pages": sum(len(d.pages) for d in documents),
        "words_read": WORDS,
        "settings": settings,
        "splitters": {},
    }
    kept, seconds = {}, {}
    for name in SPLITTERS:
        started = time.perf_counter()
        search = build(documents, name, settings, embeddings)
        indexed = time.perf_counter()
        rows = kept[name] = measure(search, answerable)
        seconds[name] = {"index": indexed - started, "question": (time.perf_counter() - indexed) / len(answerable)}
        kinds = defaultdict(list)
        for row in rows:
            kinds[row["kind"]].append(row)
        both = [[e["r5"] for e in row["evidence"]] for row in measure(search, multi)]
        old = measure(search, answerable, every_version=True)
        files = {d.file for d in documents} - {c.document.file for c in (search.chunks[i] for i in search.allowed(on=ON))}
        report["splitters"][name] = summary(rows) | {
            "passages": len(search.chunks),
            "kinds": {kind: summary(group) for kind, group in sorted(kinds.items())},
            "multi": {
                "questions": len(both),
                "all_found": sum(all(b) for b in both),
                "all_found_ci": wilson(sum(all(b) for b in both), len(both)),
                "some_found": sum(any(b) for b in both),
            },
            "refusals": refusals(rows, measure(search, unanswerable)),
            "without_version_filter": {
                "r1": sum(r["evidence"][0]["r1"] for r in old),
                "outdated_first": sum(r["top"] in files for r in old),
            },
        }
    report["comparisons"] = compare(kept)
    report["rows"] = {
        name: [{"id": r["id"], "rank": r["evidence"][0]["rank"], "page": r["evidence"][0]["page"]} for r in rows]
        for name, rows in kept.items()
    }
    report["seconds"] = seconds
    return report


def layout_check(folders: list[Path], questions: list[dict], settings: dict) -> dict:
    """The same words with other fonts and margins: does the ranking of splitters depend on where pages break?"""
    from .corpus import load

    out: dict = {name: {"r3": [], "in_words": [], "mrr": []} for name in SPLITTERS}
    for folder in folders:
        documents = load(folder)
        for name in SPLITTERS:
            result = summary(measure(build(documents, name, settings), single(questions)))
            out[name]["r3"].append(result["r3"]["share"])
            out[name]["in_words"].append(result["in_words"]["share"])
            out[name]["mrr"].append(result["mrr"]["mean"])
    return out
