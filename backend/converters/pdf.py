"""PDF to Markdown with page text, tables, and optional OCR.

The local engine is pdfplumber. Pages with no text layer are reported; they are
transcribed with Tesseract only when it is installed. Nothing is uploaded.
"""

from __future__ import annotations

import importlib.util
import re
import shutil
from pathlib import Path
from typing import Any

from ..core.tokens import estimate_tokens
from ..core.probe import ProbeResult
from .base import ConversionError, ConversionOptions, ConversionResult
from .tables import rows_to_markdown

MAX_OCR_PAGES = 25
LOW_TEXT_THRESHOLD = 15


class PdfConverter:
    name = "pdf"
    extensions = {".pdf"}

    def can_handle(self, probe: ProbeResult) -> bool:
        return probe.kind == "pdf"

    def available(self) -> bool:
        return _module_available("pdfplumber")

    def convert(
        self,
        path: Path,
        probe: ProbeResult,
        options: ConversionOptions,
    ) -> ConversionResult:
        try:
            import pdfplumber
        except ImportError as exc:
            raise ConversionError(
                "PDF support needs pdfplumber. Run: "
                ".venv\\Scripts\\python -m pip install pdfplumber"
            ) from exc

        warnings: list[str] = []
        try:
            document = pdfplumber.open(str(path))
        except Exception as exc:  # noqa: BLE001 - encrypted or corrupt files
            raise ConversionError(f"Could not open the PDF: {exc}") from exc

        with document as pdf:
            page_count = len(pdf.pages)
            if page_count == 0:
                raise ConversionError("The PDF has no pages.")

            max_pages = max(1, options.max_pdf_pages)
            pages = pdf.pages[:max_pages]
            if page_count > max_pages:
                warnings.append(
                    f"PDF truncated to the first {max_pages} of {page_count} pages."
                )

            title = _metadata_title(pdf.metadata) or path.stem
            parts: list[str] = []
            source_text: list[str] = []
            scanned: list[int] = []
            ocr_used = 0
            multiple_pages = len(pages) > 1

            for number, page in enumerate(pages, start=1):
                text, tables, table_warnings = _page_content(page)
                for warning in table_warnings:
                    _add_once(warnings, warning)

                if not text.strip() and not tables:
                    if ocr_used < MAX_OCR_PAGES:
                        ocr_text = _ocr_page(page, options.ocr_language)
                        if ocr_text:
                            text = ocr_text
                            ocr_used += 1
                            _add_once(
                                warnings,
                                f"Page {number} had no text layer; it was transcribed with OCR.",
                            )
                        else:
                            scanned.append(number)
                    else:
                        scanned.append(number)
                elif len(text.strip()) < LOW_TEXT_THRESHOLD and not tables:
                    if ocr_used < MAX_OCR_PAGES:
                        ocr_text = _ocr_page(page, options.ocr_language)
                        if ocr_text and len(ocr_text) > len(text):
                            text = ocr_text
                            ocr_used += 1

                blocks: list[str] = []
                if text.strip():
                    blocks.append(_clean_text(text))
                for rows in tables:
                    table_markdown, _ = rows_to_markdown(
                        rows,
                        row_warning=f"A table on page {number} was truncated to 200 rows.",
                        col_warning=f"A table on page {number} was truncated to 30 columns.",
                    )
                    if table_markdown.strip():
                        blocks.append(table_markdown.rstrip())

                source_text.extend(blocks)
                if not blocks:
                    continue

                chunk = "\n\n".join(blocks)
                if multiple_pages:
                    chunk = f"<!-- page {number} -->\n\n{chunk}"
                parts.append(chunk)

        if not parts:
            if scanned:
                raise ConversionError(
                    "The PDF has no text layer. "
                    f"{len(scanned)} page(s) need OCR; install Tesseract OCR and run tsm doctor."
                )
            raise ConversionError("The PDF contains no readable text.")

        if scanned:
            pages_label = "page" if len(scanned) == 1 else "pages"
            warnings.append(
                f"{len(scanned)} {pages_label} had no text layer and were skipped: "
                + _page_list(scanned)
                + ". Install Tesseract OCR to transcribe them."
            )

        markdown = "\n\n".join(parts) + "\n"
        return ConversionResult(
            markdown=markdown,
            engine=self.name,
            method="local",
            title=title,
            warnings=warnings,
            source_tokens=estimate_tokens("\n".join(source_text)),
        )


def _page_content(page: Any) -> tuple[str, list[list[list[Any]]], list[str]]:
    warnings: list[str] = []
    tables: list[list[list[Any]]] = []
    bboxes: list[tuple[float, float, float, float]] = []

    try:
        found = page.find_tables()
        table_objects = getattr(found, "tables", found) or []
        for table in table_objects:
            if hasattr(table, "extract"):
                rows = table.extract()
                bbox = getattr(table, "bbox", None)
            else:
                rows = [list(row) for row in table]
                bbox = None
            if rows and any(any(cell for cell in row) for row in rows):
                tables.append(rows)
                if bbox:
                    bboxes.append(tuple(bbox))
    except Exception as exc:  # noqa: BLE001 - table detection is best effort
        warnings.append(f"Table detection failed on one page: {exc}")

    try:
        source = page.filter(_outside(bboxes)) if bboxes else page
        text = source.extract_text() or ""
    except Exception as exc:  # noqa: BLE001 - text extraction is best effort
        warnings.append(f"Text extraction failed on one page: {exc}")
        text = ""

    return text, tables, warnings


def _outside(bboxes: list[tuple[float, float, float, float]]):
    def predicate(obj: dict[str, Any]) -> bool:
        try:
            center_x = (obj["x0"] + obj["x1"]) / 2
            center_y = (obj["top"] + obj["bottom"]) / 2
        except (KeyError, TypeError):
            return True
        for x0, top, x1, bottom in bboxes:
            if x0 <= center_x <= x1 and top <= center_y <= bottom:
                return False
        return True

    return predicate


def _clean_text(text: str) -> str:
    lines = [line.rstrip() for line in text.splitlines()]
    text = "\n".join(lines)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _metadata_title(metadata: dict[str, Any] | None) -> str | None:
    if not metadata:
        return None
    raw = metadata.get("Title")
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8", errors="replace")
    if isinstance(raw, str):
        title = raw.strip()
        if title and title.lower() not in {"untitled", "unknown"}:
            return title[:160]
    return None


def _ocr_page(page: Any, language: str) -> str | None:
    try:
        import pytesseract
    except ImportError:
        return None
    if not shutil.which("tesseract"):
        return None

    try:
        image = page.to_image(resolution=200).original
        text = pytesseract.image_to_string(image, lang=language or "eng")
    except Exception:  # noqa: BLE001 - OCR is optional and may fail per page
        return None
    return text.strip() or None


def _page_list(pages: list[int]) -> str:
    shown = ", ".join(str(page) for page in pages[:10])
    if len(pages) > 10:
        shown += f", and {len(pages) - 10} more"
    return "pages " + shown if len(pages) > 1 else "page " + shown


def _add_once(items: list[str], item: str) -> None:
    if item not in items:
        items.append(item)


def _module_available(name: str) -> bool:
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False
