"""Turn measured results into the tables in reports/results.md and the README."""

from __future__ import annotations

NAMES = {"page": "By page", "size": "By size", "section": "By section"}
MEASURES = {"r3": "Found in the first 3", "in_words": "Found in the first 500 words"}


def share(cell: dict) -> str:
    low, high = cell["ci"]
    return f"{cell['share']:.1%} ({low:.0%}-{high:.0%})"


def table(head: list[str], rows: list[list]) -> str:
    return "\n".join(["| " + " | ".join(head) + " |", "|" + "---|" * len(head), *("| " + " | ".join(map(str, r)) + " |" for r in rows)])


def headline(report: dict) -> str:
    """The table that is copied into the README."""
    rows = []
    for key, name in NAMES.items():
        r = report["splitters"][key]
        rows.append(
            [
                name,
                share(r["r1"]),
                share(r["r3"]),
                share(r["r5"]),
                f"{r['mrr']['mean']:.3f}",
                share(r["page"]),
                share(r["in_words"]),
                round(r["words3"]),
            ]
        )
    return table(
        ["Split", "Recall@1", "Recall@3", "Recall@5", "MRR", "Right page cited first", "Recall in first 500 words", "Words in top 3"], rows
    )


def kinds(report: dict) -> str:
    names = list(report["splitters"]["page"]["kinds"])
    return table(
        ["Split", *(f"{n} ({report['splitters']['page']['kinds'][n]['questions']})" for n in names)],
        [[label, *(report["splitters"][key]["kinds"][n]["r3"]["good"] for n in names)] for key, label in NAMES.items()],
    )


def markdown(report: dict) -> str:
    q = report["questions"]
    tests = [
        [
            MEASURES[c["measure"]],
            f"{NAMES[c['first']]} / {NAMES[c['second']].lower()}",
            f"{100 * c['difference']:+.1f}",
            f"{100 * c['ci'][0]:+.1f} to {100 * c['ci'][1]:+.1f}",
            f"{c['only_first']} / {c['only_second']}",
            f"{c['p_adjusted']:.2f}",
        ]
        for c in report["comparisons"]
    ]
    refusal = [
        [label, f"{r['caught']} of {r['unanswerable']}", f"{r['wrongly_warned']} of {r['answerable']}", f"{r['separation']:.2f}"]
        for key, label in NAMES.items()
        for r in [report["splitters"][key]["refusals"]]
    ]
    multi = [
        [label, f"{m['all_found']} of {m['questions']}", f"{m['some_found']} of {m['questions']}"]
        for key, label in NAMES.items()
        for m in [report["splitters"][key]["multi"]]
    ]
    versions = [
        [
            label,
            f"{r['r1']['good']} of {q['answerable']}",
            f"{r['without_version_filter']['r1']} of {q['answerable']}",
            r["without_version_filter"]["outdated_first"],
        ]
        for key, label in NAMES.items()
        for r in [report["splitters"][key]]
    ]
    parts = [
        "# Results",
        "Written by `python tools/evaluate.py`. Do not edit by hand.",
        f"Keyword search (BM25), no model. {report['documents']} documents, {report['pages']} pages. Held-out test questions: "
        f"{q['answerable']} with one passage, {q['multi']} that need two, {q['unanswerable']} without an answer. Ranges are 95% intervals.",
        "## Which split finds the right passage?",
        headline(report),
        "A passage counts only if it holds the complete evidence.",
        "## Are the differences real?",
        table(["Measure", "Compared", "Difference, points", "95% interval", "Only one found it", "Adjusted p"], tests),
        "Exact McNemar tests, adjusted for six comparisons (Holm).",
        "## Found in the first 3, by kind of question",
        kinds(report),
        "## Questions that need two passages: one search, first 5 results",
        table(["Split", "Both found", "At least one found"], multi),
        "## Warning that the policies may not hold the answer",
        table(["Split", "Unanswerable, warned", "Answerable, wrongly warned", "Separation (0.5 is chance)"], refusal),
        "## Searching only versions in force",
        table(["Split", "Recall@1 with the filter", "Without it", "Outdated policy came first"], versions),
    ]
    if "layouts" in report:
        rows = [[NAMES[k], *(f"{min(v[m]):.1%} to {max(v[m]):.1%}" for m in ("r3", "in_words"))] for k, v in report["layouts"].items()]
        parts += [
            f"## The same words in {len(report['layouts']['page']['r3'])} other page layouts",
            table(["Split", *(f"{m}, lowest to highest" for m in MEASURES.values())], rows),
        ]
    return "\n\n".join(parts) + "\n"


def answers_markdown(reports: list[dict]) -> str:
    rows = []
    for r in reports:
        cells = [f"{g['right']} of {g['questions']}" for g in r["groups"].values()]
        rows.append(
            [
                "One search" if r["max_steps"] == 1 else f"Agent, up to {r['max_steps']} steps",
                *cells,
                f"{r['refused']} of {r['unanswerable']}",
                r["usage"]["calls"],
                r["usage"]["input_tokens"],
                r["usage"]["output_tokens"],
            ]
        )
    head = ["Method", *(f"Right: {n}" for n in reports[0]["groups"]), "Unanswerable, refused", "Calls", "Input tokens", "Output tokens"]
    intro = f"Model: {reports[0]['model']}. Right means that the facts and every needed page are correct."
    return f"# Written answers\n\n{intro}\n\n{table(head, rows)}\n"
