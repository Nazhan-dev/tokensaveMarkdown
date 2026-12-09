from __future__ import annotations

from pathlib import Path

import pytest

from backend.converters.base import ConversionError, ConversionOptions, UnsupportedFormat
from backend.converters.registry import convert_file
from backend.core.tokens import savings_percent


def test_markdown_passthrough_normalizes_line_endings(tmp_path: Path) -> None:
    source = tmp_path / "note.md"
    source.write_bytes(b"# Title\r\n\r\nBody line.\r\n")

    result = convert_file(source, ConversionOptions())

    assert result.markdown.startswith("# Title\n")
    assert "\r" not in result.markdown
    assert result.engine == "text"
    assert result.source_tokens and result.source_tokens > 0
    assert result.markdown_tokens and result.markdown_tokens > 0


def test_plain_text_preserves_content(tmp_path: Path) -> None:
    source = tmp_path / "hello.txt"
    source.write_text("Hello world\n\nSecond paragraph\n", encoding="utf-8")

    result = convert_file(source, ConversionOptions())

    assert "Hello world" in result.markdown
    assert "Second paragraph" in result.markdown
    assert result.title == "Hello world"


def test_code_is_fenced_with_language(tmp_path: Path) -> None:
    source = tmp_path / "script.py"
    source.write_text("def answer():\n    return 42\n", encoding="utf-8")

    result = convert_file(source, ConversionOptions())

    assert result.markdown.startswith("```python\n")
    assert "return 42" in result.markdown
    assert result.markdown.rstrip().endswith("```")


def test_structured_text_is_fenced(tmp_path: Path) -> None:
    source = tmp_path / "data.json"
    source.write_text('{"ok": true}\n', encoding="utf-8")

    result = convert_file(source, ConversionOptions())

    assert result.markdown.startswith("```json\n")
    assert '"ok": true' in result.markdown


def test_csv_becomes_gfm_table_and_escapes_pipes(tmp_path: Path) -> None:
    source = tmp_path / "table.csv"
    source.write_text("Name,Note\nAda,\"ships | tests\"\n", encoding="utf-8")

    result = convert_file(source, ConversionOptions())

    assert "| Name | Note |" in result.markdown
    assert "| --- | --- |" in result.markdown
    assert "ships \\| tests" in result.markdown


def test_binary_file_is_rejected(tmp_path: Path) -> None:
    source = tmp_path / "blob.bin"
    source.write_bytes(b"\x00\x01\x02\x03\xff\xfe")

    with pytest.raises(UnsupportedFormat):
        convert_file(source, ConversionOptions())


def test_textual_pdf_is_not_treated_as_plain_text(tmp_path: Path) -> None:
    source = tmp_path / "drawing.pdf"
    source.write_text("%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\n", encoding="utf-8")

    with pytest.raises((UnsupportedFormat, ConversionError)):
        convert_file(source, ConversionOptions())


def test_image_with_text_bytes_is_not_treated_as_plain_text(tmp_path: Path) -> None:
    source = tmp_path / "logo.png"
    source.write_text("not really a png\n", encoding="utf-8")

    with pytest.raises(ConversionError, match="OCR"):
        convert_file(source, ConversionOptions())


def test_savings_percent_is_clamped_and_rounded() -> None:
    assert savings_percent(1000, 750) == 25.0
    assert savings_percent(1000, 1200) == 0.0
    assert savings_percent(None, 100) is None
