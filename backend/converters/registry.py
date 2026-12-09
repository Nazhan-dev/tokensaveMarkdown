"""Converter registry and the single entry point used by the API and CLI."""

from __future__ import annotations

from pathlib import Path

from ..core.normalize import normalize_markdown
from ..core.probe import ProbeResult, sniff
from ..core.tokens import estimate_tokens
from ..core.validate import validate_markdown
from .base import ConversionOptions, ConversionResult, UnsupportedFormat
from .html import HtmlConverter
from .image import ImageConverter
from .office import DocxConverter, PptxConverter, XlsxConverter
from .pdf import PdfConverter
from .text import TextConverter

_CONVERTERS = (
    TextConverter(),
    HtmlConverter(),
    PdfConverter(),
    DocxConverter(),
    PptxConverter(),
    XlsxConverter(),
    ImageConverter(),
)

_KIND_LABELS = {
    "pdf": "PDF",
    "doc": "Word", "docx": "Word", "rtf": "RTF", "odt": "ODT",
    "ppt": "PowerPoint", "pptx": "PowerPoint", "odp": "ODP",
    "xls": "Excel", "xlsx": "Excel", "ods": "ODS",
    "epub": "EPUB", "mobi": "MOBI",
    "image": "Image", "audio": "Audio", "video": "Video",
    "archive": "Archive", "html": "HTML", "binary": "Binary",
}

_LEGACY_HINTS = {
    "doc": "Save it as .docx first.",
    "ppt": "Save it as .pptx first.",
    "xls": "Save it as .xlsx first.",
    "odt": "Save it as .docx first.",
    "odp": "Save it as .pptx first.",
    "ods": "Save it as .xlsx first.",
    "rtf": "Save it as .docx first.",
}

SUPPORTED_SUMMARY = (
    "text, Markdown, CSV/TSV, JSON, XML, YAML, TOML, code, HTML, PDF, "
    "Word (.docx), PowerPoint (.pptx), Excel (.xlsx), and images with OCR"
)


def get_converters() -> tuple:
    return _CONVERTERS


def supported_extensions() -> list[str]:
    """Extensions this installation can convert right now."""
    extensions: set[str] = set()
    for converter in _CONVERTERS:
        available = getattr(converter, "available", None)
        if callable(available) and not available():
            continue
        extensions |= set(getattr(converter, "extensions", set()))
    return sorted(extensions)


def find_converter(probe: ProbeResult):
    for converter in _CONVERTERS:
        if converter.can_handle(probe):
            return converter
    return None


def convert_file(
    path: Path,
    options: ConversionOptions | None = None,
) -> ConversionResult:
    options = options or ConversionOptions()
    path = Path(path)
    probe = sniff(path)
    converter = find_converter(probe)
    if converter is None:
        label = _KIND_LABELS.get(probe.kind, probe.kind.title() or "Unknown")
        hint = _LEGACY_HINTS.get(probe.kind)
        message = f"Unsupported file type ({label}; {probe.extension or 'no extension'}). "
        if hint:
            message += hint + " "
        message += f"Supported now: {SUPPORTED_SUMMARY}."
        raise UnsupportedFormat(message)

    result = converter.convert(path, probe, options)
    result.markdown = normalize_markdown(result.markdown)
    result.markdown_tokens = estimate_tokens(result.markdown)

    for warning in validate_markdown(result.markdown):
        if warning not in result.warnings:
            result.warnings.append(warning)

    return result
