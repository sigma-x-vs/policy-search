"""Run the measurements.

python tools/evaluate.py                 search, on held-out test questions (no key needed)
python tools/evaluate.py --tune          choose the settings again, on development questions
python tools/evaluate.py --embeddings    search with an embedding model added (EMBED_MODEL and a key or address)
python tools/evaluate.py --answers       written answers (LLM_MODEL and a key or address). This costs money
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tools")]

from policy_search import embeddings, llm, report  # noqa: E402
from policy_search.corpus import load  # noqa: E402
from policy_search.evaluate import evaluate, layout_check, read_questions, tune  # noqa: E402
from policy_search.evaluate_answers import evaluate_answers  # noqa: E402
from policy_search.search import SETTINGS, build, read_settings  # noqa: E402

REPORTS = ROOT / "reports"
LAYOUTS = range(1, 6)


def save(name: str, data, text: str = "") -> None:
    REPORTS.mkdir(exist_ok=True)
    (REPORTS / f"{name}.json").write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8", newline="\n")
    if text:
        (REPORTS / f"{name}.md").write_text(text, encoding="utf-8", newline="\n")
        print(text)


def update_readme(results: dict) -> None:
    path = ROOT / "README.md"
    if path.exists():
        block = f"<!-- results -->\n{report.headline(results)}\n<!-- /results -->"
        text = re.sub(r"<!-- results -->.*?<!-- /results -->", lambda _: block, path.read_text(encoding="utf-8"), flags=re.DOTALL)
        path.write_text(text, encoding="utf-8", newline="\n")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--policies", type=Path, default=ROOT / "data" / "pdf")
    parser.add_argument("--questions", type=Path, default=ROOT / "data" / "questions.json")
    parser.add_argument("--no-layouts", action="store_true", help="skip the check with other page layouts")
    for flag in ("--tune", "--embeddings", "--answers"):
        parser.add_argument(flag, action="store_true")
    args = parser.parse_args()
    documents = load(args.policies)

    if args.tune:
        settings, grid = tune(documents, read_questions(args.questions, "dev"))
        SETTINGS.write_text(json.dumps(settings, indent=1) + "\n", encoding="utf-8", newline="\n")
        save("tuning", grid)
        print(json.dumps(settings, indent=1))
        return
    settings, questions = read_settings(), read_questions(args.questions, "test")
    if args.answers:
        if not (model := llm.from_env()):
            sys.exit("Set LLM_MODEL, and LLM_API_KEY or LLM_BASE_URL.")
        engine, results = build(documents, settings["default"], settings), []
        for steps in (1, 5):
            model.usage = llm.Usage()
            results.append(evaluate_answers(engine, model, questions, steps))
        save("answers", results, report.answers_markdown(results))
        return
    if args.embeddings:
        if not (embedder := embeddings.from_env()):
            sys.exit("Set EMBED_MODEL, and EMBED_API_KEY or EMBED_BASE_URL.")
        results = evaluate(documents, questions, settings, embedder)
        save(
            "embeddings",
            results,
            report.markdown(results).replace("Keyword search (BM25), no model.", f"BM25 joined with {embedder.model}."),
        )
        return
    results = evaluate(documents, questions, settings)
    if not args.no_layouts:
        from make_policies import build as make_pdfs

        with tempfile.TemporaryDirectory() as folder:
            folders = [Path(folder) / str(seed) for seed in LAYOUTS]
            for seed, target in zip(LAYOUTS, folders, strict=True):
                make_pdfs(target, seed)
            results["layouts"] = layout_check(folders, questions, settings)
    save("results", results, report.markdown(results))
    update_readme(results)


if __name__ == "__main__":
    main()
