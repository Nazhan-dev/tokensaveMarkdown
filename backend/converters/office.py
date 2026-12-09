"""Office converters: DOCX, PPTX, and XLSX to Markdown.

Native libraries are preferred (mammoth, python-pptx, openpyxl); MarkItDown is
the fallback. Legacy binary formats (.doc/.xls/.ppt) are rejected with a hint.
Output is text-only: images, charts, and shapes are skipped to save tokens.
"""

from __future__ import annotations

import importlib.util
import re
from datetime import date, datetime, time
from pathlib import Path
from typing import Any

from ..core.probe import ProbeResult
from ..core.tokens import estimate_tokens
from . import engine
from .base import ConversionError, ConversionOptions, ConversionResult
from .tables import MAX_TABLE_COLS, MAX_TABLE_ROWS, rows_to_markdown

MAX_SHEETS = 20
MAX_SLIDES = 200
MAX_MESSAGES = 3


class DocxConverter:
    name = "docx"
    extensions = {".docx"}

    def can_handle(self, probe: ProbeResult) -> bool:
        return probe.kind == "docx"

    def available(self) -> bool:
        return _module("mammoth") or engine.available()

    def convert(
        self,
        path: Path,
        probe: ProbeResult,
        options: ConversionOptions,
    ) -> ConversionResult:
        warnings: list[str] = []

        if _module("mammoth") and _module("markdownify"):
            try:
                markdown, html, messages = _docx_mammoth(path)
                warnings.extend(messages)
                if not markdown.strip():
                    raise ConversionError("No readable text was found in the document.")
                return ConversionResult(
                    markdown=markdown,
                    engine="mammoth",
                    method="local",
                    title=_first_heading(markdown) or path.stem,
                    warnings=warnings,
                    source_tokens=estimate_tokens(_visible_text(html)),
                )
            except ConversionError:
                raise
            except Exception as exc:  # noqa: BLE001 - fall back to MarkItDown
                warnings.append(f"DOCX engine fell back to MarkItDown: {exc}")

        markdown = engine.convert(path)
        if not markdown.strip():
            raise ConversionError("No readable text was found in the document.")
        return ConversionResult(
            markdown=markdown,
            engine="markitdown",
            method="local",
            title=_first_heading(markdown) or path.stem,
            warnings=warnings,
            source_tokens=estimate_tokens(_visible_text(markdown)),
        )


class PptxConverter:
    name = "pptx"
    extensions = {".pptx"}

    def can_handle(self, probe: ProbeResult) -> bool:
        return probe.kind == "pptx"

    def available(self) -> bool:
        return _module("pptx") or engine.available()

    def convert(
        self,
        path: Path,
        probe: ProbeResult,
        options: ConversionOptions,
    ) -> ConversionResult:
        warnings: list[str] = []

        if _module("pptx"):
            try:
                return _pptx_native(path, warnings)
            except ConversionError:
                raise
            except Exception as exc:  # noqa: BLE001 - fall back to MarkItDown
                warnings.append(f"PPTX engine fell back to MarkItDown: {exc}")

        markdown = engine.convert(path)
        if not markdown.strip():
            raise ConversionError("The presentation has no readable text.")
        return ConversionResult(
            markdown=markdown,
            engine="markitdown",
            method="local",
            title=path.stem,
            warnings=warnings,
            source_tokens=estimate_tokens(markdown),
        )


class XlsxConverter:
    name = "xlsx"
    extensions = {".xlsx"}

    def can_handle(self, probe: ProbeResult) -> bool:
        return probe.kind == "xlsx"

    def available(self) -> bool:
        return _module("openpyxl") or engine.available()

    def convert(
        self,
        path: Path,
        probe: ProbeResult,
        options: ConversionOptions,
    ) -> ConversionResult:
        warnings: list[str] = []

        if _module("openpyxl"):
            try:
                return _xlsx_native(path, warnings)
            except ConversionError:
                raise
            except Exception as exc:  # noqa: BLE001 - fall back to MarkItDown
                warnings.append(f"XLSX engine fell back to MarkItDown: {exc}")

        markdown = engine.convert(path)
        if not markdown.strip():
            raise ConversionError("The workbook has no data.")
        return ConversionResult(
            markdown=markdown,
            engine="markitdown",
            method="local",
            title=path.stem,
            warnings=warnings,
            source_tokens=estimate_tokens(markdown),
        )


def _docx_mammoth(path: Path) -> tuple[str, str, list[str]]:
    import mammoth
    from markdownify import markdownify

    with path.open("rb") as handle:
        result = mammoth.convert_to_html(handle)

    html = result.value or ""
    html = _promote_table_headers(html)
    markdown = markdownify(
        html,
        heading_style="ATX",
        bullets="-",
        strip=["script", "style", "img"],
    ).strip()
    markdown = re.sub(r"\n{3,}", "\n\n", markdown) + "\n"

    messages: list[str] = []
    for message in result.messages[:MAX_MESSAGES]:
        text = getattr(message, "message", str(message)).strip()
        if text and text not in messages:
            messages.append(f"DOCX: {text}")
    if len(result.messages) > MAX_MESSAGES:
        messages.append(f"DOCX: {len(result.messages) - MAX_MESSAGES} more import notices.")

    return markdown, html, messages


def _promote_table_headers(html: str) -> str:
    """Give headerless DOCX tables a first-row header so GFM renders correctly."""
    if "<table" not in html:
        return html
    try:
        from bs4 import BeautifulSoup
    except ImportError:  # pragma: no cover - bs4 ships with MarkItDown
        return html

    soup = BeautifulSoup(html, "html.parser")
    changed = False
    for table in soup.find_all("table"):
        if table.find("th"):
            continue
        first_row = table.find("tr")
        if first_row is None:
            continue
        cells = first_row.find_all("td")
        for cell in cells:
            cell.name = "th"
        if cells:
            changed = True
    return str(soup) if changed else html


def _pptx_native(path: Path, warnings: list[str]) -> ConversionResult:
    from pptx import Presentation
    from pptx.enum.shapes import MSO_SHAPE_TYPE

    try:
        presentation = Presentation(str(path))
    except Exception as exc:  # noqa: BLE001
        raise ConversionError(f"Could not open the presentation: {exc}") from exc

    slides = list(presentation.slides)
    if not slides:
        raise ConversionError("The presentation has no slides.")
    if len(slides) > MAX_SLIDES:
        warnings.append(f"Presentation truncated to the first {MAX_SLIDES} slides.")

    parts: list[str] = []
    source: list[str] = []
    skipped_graphics = False

    for number, slide in enumerate(slides[:MAX_SLIDES], start=1):
        title_shape = slide.shapes.title
        title = ""
        if title_shape is not None and title_shape.has_text_frame:
            title = title_shape.text_frame.text.strip().splitlines()[0] if title_shape.text_frame.text.strip() else ""

        blocks: list[str] = []
        for shape in slide.shapes:
            if title_shape is not None and shape.shape_id == title_shape.shape_id:
                continue
            if getattr(shape, "has_table", False):
                rows = [[cell.text for cell in row.cells] for row in shape.table.rows]
                table, _ = rows_to_markdown(
                    rows,
                    row_warning=f"A table on slide {number} was truncated to 200 rows.",
                    col_warning=f"A table on slide {number} was truncated to 30 columns.",
                )
                if table.strip():
                    blocks.append(table.rstrip())
            elif getattr(shape, "has_text_frame", False):
                lines = _paragraph_lines(shape.text_frame)
                if lines:
                    blocks.append("\n".join(lines))
            elif shape.shape_type == MSO_SHAPE_TYPE.PICTURE or getattr(shape, "has_chart", False):
                skipped_graphics = True

        if not blocks:
            continue

        heading = f"## Slide {number}" + (f" — {title}" if title else "")
        parts.append(heading + "\n\n" + "\n\n".join(blocks))
        source.append(title)
        source.extend(blocks)

    if not parts:
        raise ConversionError("The presentation has no readable text.")
    if skipped_graphics:
        warnings.append("Images and charts on slides were skipped; output is text-only.")

    core_title = ""
    try:
        core_title = (presentation.core_properties.title or "").strip()
    except Exception:  # noqa: BLE001 - metadata is optional
        core_title = ""

    return ConversionResult(
        markdown="\n\n".join(parts).strip() + "\n",
        engine="python-pptx",
        method="local",
        title=core_title or path.stem,
        warnings=warnings,
        source_tokens=estimate_tokens("\n".join(source)),
    )


def _paragraph_lines(text_frame: Any) -> list[str]:
    lines: list[str] = []
    for paragraph in text_frame.paragraphs:
        text = "".join(run.text for run in paragraph.runs).strip() or paragraph.text.strip()
        if not text:
            continue
        level = max(0, min(int(getattr(paragraph, "level", 0) or 0), 4))
        lines.append(f"{'  ' * level}- {text}")
    return lines


def _xlsx_native(path: Path, warnings: list[str]) -> ConversionResult:
    from openpyxl import load_workbook

    try:
        workbook = load_workbook(filename=str(path), read_only=True, data_only=True)
    except Exception as exc:  # noqa: BLE001
        raise ConversionError(f"Could not open the workbook: {exc}") from exc

    try:
        sheets = list(workbook.worksheets)
        if len(sheets) > MAX_SHEETS:
            warnings.append(f"Workbook truncated to the first {MAX_SHEETS} sheets.")

        parts: list[str] = []
        source: list[str] = []

        for sheet in sheets[:MAX_SHEETS]:
            rows: list[list[str]] = []
            truncated = False
            for index, row in enumerate(sheet.iter_rows(values_only=True)):
                if index > MAX_TABLE_ROWS:
                    truncated = True
                    break
                values = [_cell_text(value) for value in row]
                while values and not values[-1]:
                    values.pop()
                if not values:
                    continue
                rows.append(values[: MAX_TABLE_COLS + 1])

            if not rows:
                continue

            if truncated:
                rows = rows[: MAX_TABLE_ROWS + 1]

            table, _ = rows_to_markdown(
                rows,
                row_warning=f"Sheet '{sheet.title}' was truncated to 200 data rows.",
                col_warning=f"Sheet '{sheet.title}' was truncated to 30 columns.",
            )
            if not table.strip():
                continue

            parts.append(f"## Sheet: {sheet.title}\n\n{table.rstrip()}")
            source.extend(cell for row in rows for cell in row if cell)

        if not parts:
            raise ConversionError("The workbook has no data.")

        title = ""
        try:
            title = (workbook.properties.title or "").strip()
        except Exception:  # noqa: BLE001 - metadata is optional
            title = ""

        return ConversionResult(
            markdown="\n\n".join(parts).strip() + "\n",
            engine="openpyxl",
            method="local",
            title=title or path.stem,
            warnings=warnings,
            source_tokens=estimate_tokens("\n".join(source)),
        )
    finally:
        workbook.close()


def _cell_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    if isinstance(value, datetime):
        return value.isoformat(sep=" ", timespec="seconds")
    if isinstance(value, (date, time)):
        return value.isoformat()
    return str(value).strip()


def _first_heading(markdown: str) -> str | None:
    match = re.search(r"^#{1,6}\s+(.+?)\s*$", markdown, flags=re.MULTILINE)
    return match.group(1).strip() if match else None


def _visible_text(markup: str) -> str:
    if "<" not in markup:
        return markup
    text = re.sub(r"<(script|style)\b.*?</\1>", " ", markup, flags=re.IGNORECASE | re.DOTALL)
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _module(name: str) -> bool:
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False
