"""Generate optional sample documents for manual testing and the spike.

Run: python scripts/make_samples.py
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.fixtures import build_docx, build_html, build_pdf, build_pptx, build_xlsx  # noqa: E402

GENERATED = ROOT / "samples" / "generated"


def make_docx() -> str:
    path = build_docx(
        GENERATED / "quarterly-update.docx",
        "Quarterly update",
        ["This document exercises the DOCX converter."],
        bullets=["Local conversion first", "AI only when needed", "Token report in every job"],
        table=[["Metric", "Value"], ["Files converted", "42"]],
    )
    return str(path)


def make_pptx() -> str:
    path = build_pptx(
        GENERATED / "pitch.pptx",
        [
            {
                "title": "TokenSave Markdown",
                "bullets": ["Local-first conversion", "BYOK AI fallback", "Token savings"],
            },
            {
                "title": "Formats",
                "table": [["Format", "Engine"], ["PDF", "pdfplumber"], ["DOCX", "mammoth"]],
            },
        ],
    )
    return str(path)


def make_xlsx() -> str:
    path = build_xlsx(
        GENERATED / "rates.xlsx",
        [
            (
                "Rates",
                [
                    ["Format", "Engine", "AI needed"],
                    ["PDF text", "pdfplumber", "No"],
                    ["Scanned PDF", "Tesseract", "Optional"],
                    ["DOCX", "mammoth", "No"],
                ],
            )
        ],
    )
    return str(path)


def make_pdf() -> str:
    path = build_pdf(
        GENERATED / "report.pdf",
        [["Quarterly report", "Converted locally."], ["Highlights", "Zero tokens."]],
        title="Quarterly report",
    )
    return str(path)


def make_html() -> str:
    path = build_html(
        GENERATED / "page.html",
        "Sample page",
        "<h1>Sample page</h1><p>Local <strong>HTML</strong> conversion.</p><ul><li>One</li><li>Two</li></ul>",
    )
    return str(path)


def main() -> int:
    GENERATED.mkdir(parents=True, exist_ok=True)
    builders = [
        ("docx", make_docx),
        ("pptx", make_pptx),
        ("xlsx", make_xlsx),
        ("pdf", make_pdf),
        ("html", make_html),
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
