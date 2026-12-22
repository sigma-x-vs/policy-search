"""Command line: check a folder of PDFs, ask, start the web app, or start the MCP server."""

from __future__ import annotations

import argparse
import os
import secrets
import sys
from datetime import date
from pathlib import Path

from . import embeddings, llm
from .agent import answer
from .corpus import load
from .search import open_folder
from .splitters import headings


def check(folder: Path) -> None:
    """Show what was understood from each file, so that mistakes are seen before anybody searches."""
    for d in load(folder):
        empty = [str(i) for i, page in enumerate(d.pages, 1) if not page.strip()]
        print(
            f"{d.file}: {d.number} | {d.title} | version {d.version} from {d.effective} | {', '.join(d.applies)} | "
            f"{len(d.pages)} pages, {len(headings(d.text))} numbered sections"
        )
        if empty:
            print(f"  No text on page {', '.join(empty)}. Scanned pages need OCR first.")
    print("\nCorrect any of these details in register.json in the same folder. See the README.")


def ask(folder: Path, question: str, country: str | None, on: date | None) -> None:
    engine, model = open_folder(folder, embeddings.from_env()), llm.from_env()
    if model:
        result = answer(engine, model, question, country, on)
        for c in result.claims:
            print(f'{c.text}\n  "{c.quote}"\n  {c.document.number} {c.document.title}, version {c.document.version}, page {c.page}\n')
        for part in result.missing:
            print(f"Not in the policies: {part}")
        if result.reason:
            print(result.reason)
        return
    results = engine.search(question, country, on, 3)
    print("Weak match: the policies may not answer this.\n" if results.weak else "", end="")
    for h in results.hits:
        d = h.chunk.document
        print(f"{d.number} {d.title}, version {d.version}, page {h.page}\n{h.chunk.text.strip()}\n")
    if not results.hits:
        print("No passage shares a word with this question.")


def serve(host: str, port: int) -> None:
    import uvicorn

    from .app import from_env

    if not os.environ.get("APP_TOKEN"):
        if host != "127.0.0.1":
            sys.exit("Set APP_TOKEN before you open the app to other machines.")
        os.environ["APP_TOKEN"] = secrets.token_urlsafe(18)
        print(f"Access token for this run: {os.environ['APP_TOKEN']}", flush=True)
    uvicorn.run(from_env(), host=host, port=port)


def main() -> None:
    parser = argparse.ArgumentParser(prog="policy-search", description=__doc__)
    parser.add_argument("--policies", type=Path, default=Path(os.environ.get("POLICY_DIR") or "data/pdf"), help="folder with PDF files")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("check", help="show what was read from each PDF")
    commands.add_parser("mcp", help="start the MCP server on standard input and output")
    asking = commands.add_parser("ask", help="ask one question")
    asking.add_argument("question")
    asking.add_argument("--country")
    asking.add_argument("--on", type=date.fromisoformat, help="use the versions in force on this day, YYYY-MM-DD")
    serving = commands.add_parser("serve", help="start the web app")
    serving.add_argument("--host", default="127.0.0.1")
    serving.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    try:
        if args.command == "check":
            check(args.policies)
        elif args.command == "ask":
            ask(args.policies, args.question, args.country, args.on)
        elif args.command == "mcp":
            from .mcp_server import create

            create(args.policies).run()
        else:
            os.environ["POLICY_DIR"] = str(args.policies)
            serve(args.host, args.port)
    except ValueError as error:
        sys.exit(str(error))


if __name__ == "__main__":
    main()
