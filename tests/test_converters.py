"""M1 engine tests: DOCX, PPTX, XLSX, PDF, and HTML."""

from __future__ import annotations

from pathlib import Path

import pytest

from backend.converters.base import ConversionError, ConversionOptions, UnsupportedFormat
from backend.converters.registry import convert_file
from tools.fixtures import build_docx, build_html, build_pdf, build_pdf_table, build_pptx, build_xlsx


def test_docx_keeps_headings_lists_and_tables(tmp_path: Path) -> None:
    source = build_docx(
        tmp_path / "update.docx",
        "Quarterly update",
        ["This document exercises the DOCX converter."],
        bullets=["Local conversion first", "AI only when needed"],
        table=[["Metric", "Value"], ["Files converted", "42"]],
    )

    result = convert_file(source, ConversionOptions())

    assert result.engine == "mammoth"
    assert result.title == "Quarterly update"
    assert result.markdown.startswith("# Quarterly update")
    assert "- Local conversion first" in result.markdown
    assert "| Metric | Value |" in result.markdown
    assert "| Files converted | 42 |" in result.markdown


def test_pptx_uses_slides_bullets_and_tables(tmp_path: Path) -> None:
    source = build_pptx(
        tmp_path / "pitch.pptx",
        [
            {"title": "TokenSave", "bullets": ["Local first", "Cache results"]},
            {"title": "Numbers", "table": [["Metric", "Value"], ["Files", "42"]]},
        ],
    )

    result = convert_file(source, ConversionOptions())

    assert result.engine == "python-pptx"
    assert "## Slide 1" in result.markdown
    assert "TokenSave" in result.markdown
    assert "- Local first" in result.markdown
    assert "## Slide 2" in result.markdown
    assert "| Metric | Value |" in result.markdown


def test_xlsx_renders_each_sheet_as_a_table(tmp_path: Path) -> None:
    source = build_xlsx(
        tmp_path / "rates.xlsx",
        [
            ("Rates", [["Format", "Engine"], ["PDF", "pdfplumber"], ["DOCX", "mammoth"]]),
            ("Empty", []),
        ],
    )

    result = convert_file(source, ConversionOptions())

    assert result.engine == "openpyxl"
    assert "## Sheet: Rates" in result.markdown
    assert "| Format | Engine |" in result.markdown
    assert "| PDF | pdfplumber |" in result.markdown
    assert "Sheet: Empty" not in result.markdown


def test_pdf_extracts_pages_and_metadata_title(tmp_path: Path) -> None:
    source = build_pdf(
        tmp_path / "report.pdf",
        [["First page heading", "Line two."], ["Second page text"]],
        title="PDF sample",
    )

    result = convert_file(source, ConversionOptions())

    assert result.engine == "pdf"
    assert result.title == "PDF sample"
    assert "<!-- page 1 -->" in result.markdown
    assert "First page heading" in result.markdown
    assert "<!-- page 2 -->" in result.markdown
    assert "%PDF" not in result.markdown


def test_pdf_tables_become_gfm_tables(tmp_path: Path) -> None:
    source = build_pdf_table(
        tmp_path / "table.pdf",
        [["Metric", "Value"], ["Files", "42"], ["Engine", "pdfplumber"]],
    )

    result = convert_file(source, ConversionOptions())

    assert "| Metric | Value |" in result.markdown
    assert "| Files | 42 |" in result.markdown
    assert "| Engine | pdfplumber |" in result.markdown


def test_pdf_page_cap_warns(tmp_path: Path) -> None:
    source = build_pdf(tmp_path / "long.pdf", [["One"], ["Two"], ["Three"]])

    result = convert_file(source, ConversionOptions(max_pdf_pages=2))

    assert "Two" in result.markdown
    assert "Three" not in result.markdown
    assert any("truncated to the first 2 of 3 pages" in warning for warning in result.warnings)


def test_scanned_pdf_without_ocr_is_actionable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import backend.converters.pdf as pdf_module

    monkeypatch.setattr(pdf_module, "_ocr_page", lambda page, language: None)
    source = build_pdf(tmp_path / "scan.pdf", [[]])

    with pytest.raises(ConversionError, match="no text layer|Tesseract"):
        convert_file(source, ConversionOptions())


def test_html_converts_rich_content(tmp_path: Path) -> None:
    source = build_html(
        tmp_path / "page.html",
        "HTML sample",
        "<h1>Title</h1><p>Hello <strong>world</strong>.</p>"
        "<ul><li>One</li><li>Two</li></ul>"
        "<table><tr><th>A</th><th>B</th></tr><tr><td>1</td><td>2</td></tr></table>",
    )

    result = convert_file(source, ConversionOptions())

    assert result.title == "HTML sample"
    assert "# Title" in result.markdown
    assert "**world**" in result.markdown
    assert "One" in result.markdown
    assert "| A | B |" in result.markdown


def test_legacy_office_extension_is_rejected_with_a_hint(tmp_path: Path) -> None:
    source = tmp_path / "old.doc"
    source.write_bytes(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1")

    with pytest.raises(UnsupportedFormat, match="\\.docx"):
        convert_file(source, ConversionOptions())
