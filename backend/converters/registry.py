"""Converter registry and the single entry point used by the API and CLI."""

from __future__ import annotations

from pathlib import Path

from ..core.normalize import normalize_markdown
from ..core.probe import ProbeResult, sniff
from ..core.tokens import estimate_tokens
from ..core.validate import validate_markdown
from .base import ConversionOptions, ConversionResult, UnsupportedFormat
from .text import TextConverter

_CONVERTERS = (TextConverter(),)


def get_converters() -> tuple:
    return _CONVERTERS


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
        label = {
            "pdf": "PDF",
            "doc": "Word", "docx": "Word", "rtf": "RTF", "odt": "ODT",
            "ppt": "PowerPoint", "pptx": "PowerPoint", "odp": "ODP",
            "xls": "Excel", "xlsx": "Excel", "ods": "ODS",
            "epub": "EPUB", "mobi": "MOBI",
            "image": "Image", "audio": "Audio", "video": "Video",
            "archive": "Archive", "html": "HTML", "binary": "Binary",
        }.get(probe.kind, probe.kind.title() or "Unknown")
        raise UnsupportedFormat(
            f"Unsupported file type ({label}; {probe.extension or 'no extension'}). "
            "M0 handles text, Markdown, CSV/TSV, JSON, XML, YAML, TOML, and code files. "
            f"{label} conversion arrives in M1."
        )

    result = converter.convert(path, probe, options)
    result.markdown = normalize_markdown(result.markdown)
    result.markdown_tokens = estimate_tokens(result.markdown)

    for warning in validate_markdown(result.markdown):
        if warning not in result.warnings:
            result.warnings.append(warning)

    return result
