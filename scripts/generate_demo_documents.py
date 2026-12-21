"""Render the synthetic demo policy sources into PDF, DOCX and TXT files.

The sources in data/demo/source are plain text with a metadata header and
'# ' section headings. Rendering them into several real file formats lets the
ingestion pipeline be exercised end to end (page tracking for PDF, paragraph
styles for DOCX, plain text for TXT).

Usage:
  uv run --project backend python scripts/generate_demo_documents.py           # demo corpus
  uv run --project backend python scripts/generate_demo_documents.py heldout   # former held-out corpus
  uv run --project backend python scripts/generate_demo_documents.py blind     # blind test corpus
"""

from __future__ import annotations

import sys
from datetime import UTC, datetime
from pathlib import Path

from docx import Document as DocxDocument
from fpdf import FPDF

ROOT = Path(__file__).resolve().parents[1]
CORPORA = {
    "demo": ROOT / "data" / "demo",
    "heldout": ROOT / "data" / "heldout",
    "blind": ROOT / "data" / "blind",
}

# Which output format each demo document is rendered to. Most are PDF because
# PDF is the most common format for policies and has real page numbers.
FORMATS = {
    "HB-EMP-007_v4.0": "docx",
    "POL-AI-011_v1.0": "docx",
    "POL-RET-010_v1.0": "txt",
    "BL-HB-203_v2.0": "docx",
    "BL-PRC-204_v1.0": "txt",
}

FOOTER = "Fictional company - synthetic document"
# Fixed timestamps keep the generated files byte-for-byte reproducible.
FIXED_DATE = datetime(2026, 1, 1, tzinfo=UTC)


class PolicyPdf(FPDF):
    def footer(self) -> None:
        self.set_y(-15)
        self.set_font("Helvetica", size=8)
        self.set_text_color(110, 110, 110)
        self.cell(0, 10, f"{FOOTER} - Page {self.page_no()}", align="C")


def render_pdf(lines: list[str], target: Path) -> None:
    pdf = PolicyPdf(format=(148, 210))  # A5 in millimetres
    pdf.set_creation_date(FIXED_DATE)
    pdf.set_auto_page_break(auto=True, margin=18)
    pdf.set_margins(14, 14, 14)
    pdf.add_page()
    for line in lines:
        if not line.strip():
            pdf.ln(2)
        elif line.startswith("# "):
            pdf.ln(3)
            pdf.set_font("Helvetica", style="B", size=11)
            pdf.multi_cell(0, 6, line[2:], new_x="LMARGIN", new_y="NEXT")
            pdf.ln(1)
        elif line.startswith("Title: "):
            pdf.set_font("Helvetica", style="B", size=14)
            # Controlled documents usually carry an explicit "Title:" field in the header.
            pdf.multi_cell(0, 8, line, new_x="LMARGIN", new_y="NEXT")
            pdf.set_title(line[len("Title: ") :])
        else:
            pdf.set_font("Helvetica", size=9.5)
            pdf.multi_cell(0, 5, line, new_x="LMARGIN", new_y="NEXT")
    pdf.output(str(target))


def render_docx(lines: list[str], target: Path) -> None:
    doc = DocxDocument()
    doc.core_properties.created = doc.core_properties.modified = FIXED_DATE.replace(tzinfo=None)
    doc.core_properties.author = "RuleTrace demo generator"
    for line in lines:
        if not line.strip():
            continue
        if line.startswith("# "):
            doc.add_heading(line[2:], level=1)
        elif line.startswith("Title: "):
            doc.add_paragraph(line).runs[0].bold = True
            doc.core_properties.title = line[len("Title: ") :]
        else:
            doc.add_paragraph(line)
    doc.save(str(target))


def render_txt(lines: list[str], target: Path) -> None:
    out = []
    for line in lines:
        out.append(line[2:].upper() if line.startswith("# ") else line)
    target.write_text("\n".join(out) + "\n", encoding="utf-8")


def main(corpus: str = "demo") -> None:
    source_dir, output_dir = CORPORA[corpus] / "source", CORPORA[corpus] / "documents"
    output_dir.mkdir(parents=True, exist_ok=True)
    for source in sorted(source_dir.glob("*.md")):
        lines = source.read_text(encoding="utf-8").splitlines()
        fmt = FORMATS.get(source.stem, "pdf")
        target = output_dir / f"{source.stem}.{fmt}"
        {"pdf": render_pdf, "docx": render_docx, "txt": render_txt}[fmt](lines, target)
        print(f"rendered {target.relative_to(ROOT)}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "demo")
