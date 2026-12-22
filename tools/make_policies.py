"""Turn data/policies/*.txt into PDFs. Needs the development extras (reportlab).

The words are fixed. The seed decides the layout of every document (font, size, margins) and the
hotel table, so page breaks fall in places nobody chose. The same seed always gives the same documents.
"""

from __future__ import annotations

import argparse
import json
import random
import sys
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

ROOT = Path(__file__).resolve().parents[1]
SEED = 20250701
CITIES = {
    "Austria": ["Vienna", "Graz"],
    "Brazil": ["Sao Paulo"],
    "Czech Republic": ["Prague", "Brno"],
    "Denmark": ["Copenhagen"],
    "France": ["Paris", "Lyon"],
    "Germany": ["Berlin", "Hamburg", "Munich", "Leipzig"],
    "Italy": ["Milan", "Turin"],
    "Japan": ["Tokyo", "Osaka"],
    "Netherlands": ["Amsterdam", "Rotterdam"],
    "Poland": ["Warsaw", "Gdansk"],
    "Portugal": ["Lisbon", "Porto"],
    "Singapore": ["Singapore"],
    "Spain": ["Madrid", "Valencia"],
    "Sweden": ["Stockholm"],
    "United Kingdom": ["London", "Leeds", "Glasgow"],
    "United States": ["New York", "Chicago", "Austin", "Denver"],
}


def hotel_table() -> list[str]:
    rng = random.Random(SEED)
    rows = [f"| {city} | {country} | EUR {rng.randrange(95, 260, 5)} |" for country, cities in CITIES.items() for city in cities]
    return ["| City | Country | Limit per night |", *rows]


def read_source(path: Path) -> tuple[dict, list[str]]:
    head, body = path.read_text(encoding="utf-8").split("---\n", 1)
    meta = dict(line.split(": ", 1) for line in head.strip().splitlines())
    lines = []
    for line in body.strip().splitlines():
        lines += hotel_table() if line == "{{hotel_table}}" else [line]
    return meta, lines


def table(rows: list[str], font: str, size: float) -> Table:
    cells = [[c.strip() for c in row.strip("|").split("|")] for row in rows]
    result = Table(cells, repeatRows=1, hAlign="LEFT", spaceBefore=4, spaceAfter=10)
    result.setStyle(
        TableStyle(
            [
                ("FONT", (0, 0), (-1, -1), font, size),
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e6ebf0")),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#9aa5b1")),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    return result


def render(source: Path, out: Path, layout_seed: int) -> None:
    meta, lines = read_source(source)
    rng = random.Random(f"{layout_seed}/{source.stem}")
    font, bold = rng.choice([("Helvetica", "Helvetica-Bold"), ("Times-Roman", "Times-Bold")])
    size, margin = rng.choice([10.5, 11, 11.5, 12]), rng.randrange(62, 90, 4)
    body = ParagraphStyle("body", fontName=font, fontSize=size, leading=size * 1.5, spaceAfter=size * 0.7)
    h1 = ParagraphStyle("h1", parent=body, fontName=bold, fontSize=size + 3, leading=size * 1.8, spaceBefore=size * 0.8, keepWithNext=1)
    h2 = ParagraphStyle("h2", parent=h1, fontSize=size + 0.5, leading=size * 1.5)
    title = ParagraphStyle("title", parent=h1, fontSize=20, leading=26)

    def furniture(canvas, doc):
        canvas.setFont(font, 8.5)
        canvas.drawString(margin, A4[1] - 36, f"Brindlemark - {meta['number']} {meta['title']}")
        canvas.drawString(margin, 30, f"Version {meta['version']} - Page {doc.page}")

    control = [
        f"| {label} | {meta[key]} |"
        for label, key in (
            ("Policy number", "number"),
            ("Version", "version"),
            ("Effective date", "effective"),
            ("Applies to", "applies"),
            ("Owner", "owner"),
        )
    ]
    story = [Paragraph(meta["title"], title), table(control, font, size - 1), Spacer(1, 6)]
    rows: list[str] = []
    for line in [*lines, ""]:
        if line.startswith("|"):
            rows.append(line)
            continue
        if rows:
            story.append(table(rows, font, size - 1))
            rows = []
        if line.startswith("#"):
            level, text = line.split(" ", 1)
            story.append(Paragraph(text, h1 if level == "#" else h2))
        elif line.startswith("- "):
            story.append(Paragraph(line[2:], ParagraphStyle("li", parent=body, leftIndent=14, spaceAfter=3), bulletText="-"))
        elif line:
            story.append(Paragraph(line, body))
    SimpleDocTemplate(
        str(out),
        pagesize=A4,
        leftMargin=margin,
        rightMargin=margin,
        topMargin=62,
        bottomMargin=58,
        title=meta["title"],
        author="Brindlemark",
        invariant=1,
    ).build(story, onFirstPage=furniture, onLaterPages=furniture)


def build(out: Path, layout_seed: int = SEED) -> None:
    out.mkdir(parents=True, exist_ok=True)
    for source in sorted((ROOT / "data" / "policies").glob("*.txt")):
        render(source, out / f"{source.stem}.pdf", layout_seed)


def fill_pages() -> None:
    """Write the page of each question's evidence. It is looked up by exact text, never by search."""
    sys.path.insert(0, str(ROOT / "src"))
    from policy_search.corpus import load

    documents = {d.file: d for d in load(ROOT / "data" / "pdf")}
    path = ROOT / "data" / "questions.json"
    questions = json.loads(path.read_text(encoding="utf-8"))
    for question in questions:
        for item in question["evidence"]:
            start, _ = documents[item["file"]].locate(item["quote"])
            item["page"] = documents[item["file"]].page_at(start)
    path.write_text(json.dumps(questions, indent=1) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pages-only", action="store_true", help="only refresh the page numbers in questions.json")
    if not parser.parse_args().pages_only:
        build(ROOT / "data" / "pdf")
    fill_pages()
