"""Generate optional Office samples for the converter spike.

Run: python scripts/make_samples.py
"""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = ROOT / "samples"
GENERATED = SAMPLES / "generated"


def make_docx() -> str:
    from docx import Document

    doc = Document()
    doc.add_heading("Quarterly update", level=1)
    doc.add_paragraph("This document exercises the DOCX converter.")
    doc.add_heading("Highlights", level=2)
    for item in ("Local conversion first", "AI only when needed", "Token report in every job"):
        doc.add_paragraph(item, style="List Bullet")
    table = doc.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "Metric"
    table.cell(0, 1).text = "Value"
    table.cell(1, 0).text = "Files converted"
    table.cell(1, 1).text = "42"
    path = GENERATED / "quarterly-update.docx"
    doc.save(path)
    return str(path)


def make_pptx() -> str:
    from pptx import Presentation

    presentation = Presentation()
    slide = presentation.slides.add_slide(presentation.slide_layouts[1])
    slide.shapes.title.text = "TokenSave Markdown"
    slide.placeholders[1].text = "Local-first conversion\nBYOK AI fallback\nToken savings"
    path = GENERATED / "pitch.pptx"
    presentation.save(path)
    return str(path)


def make_xlsx() -> str:
    from openpyxl import Workbook

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Rates"
    sheet.append(["Format", "Engine", "AI needed"])
    sheet.append(["PDF text", "Docling", "No"])
    sheet.append(["Scanned PDF", "Tesseract", "Optional"])
    sheet.append(["DOCX", "MarkItDown", "No"])
    path = GENERATED / "rates.xlsx"
    workbook.save(path)
    return str(path)


def main() -> int:
    GENERATED.mkdir(parents=True, exist_ok=True)
    builders = [
        ("docx", make_docx),
        ("pptx", make_pptx),
        ("xlsx", make_xlsx),
    ]
    for label, builder in builders:
        try:
            print(f"created {builder()}")
        except ImportError:
            print(f"skipped {label}: library not installed")
        except Exception as exc:  # noqa: BLE001
            print(f"failed {label}: {exc}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
