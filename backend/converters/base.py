"""Converter interface and shared result types."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from ..core.probe import ProbeResult


class UnsupportedFormat(Exception):
    """Raised when no local converter can handle a file."""


class ConversionError(Exception):
    """Raised when a converter understands the file but cannot convert it."""


@dataclass
class ConversionOptions:
    mode: str = "local"
    ai_first: bool = False
    keep_local: bool = False
    provider: str = ""
    model: str = ""
    confirmed_paid: bool = False
    max_file_mb: int = 50
    max_pdf_pages: int = 200
    ocr_language: str = "eng"
    cache: bool = True


@dataclass
class ConversionResult:
    markdown: str
    engine: str
    method: str = "local"
    title: str | None = None
    warnings: list[str] = field(default_factory=list)
    source_tokens: int | None = None
    markdown_tokens: int | None = None
    route: str = "local"
    provider: str | None = None
    model: str | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    ai_requests: int = 0


class Converter(Protocol):
    name: str

    def can_handle(self, probe: ProbeResult) -> bool: ...

    def convert(
        self,
        path: Path,
        probe: ProbeResult,
        options: ConversionOptions,
    ) -> ConversionResult: ...
