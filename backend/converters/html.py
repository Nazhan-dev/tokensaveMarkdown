"""HTML to Markdown using trafilatura when present, MarkItDown otherwise."""

from __future__ import annotations

import html as html_lib
import re
from pathlib import Path

from ..core.probe import HTML_EXTENSIONS, ProbeResult
from ..core.tokens import estimate_tokens
from . import engine
from .base import ConversionError, ConversionOptions, ConversionResult

_TITLE_RE = re.compile(r"<title[^>]*>(.*?)</title>", flags=re.IGNORECASE | re.DOTALL)
_HIDDEN_RE = re.compile(r"<(script|style|noscript)\b.*?</\1>", flags=re.IGNORECASE | re.DOTALL)
_TAG_RE = re.compile(r"<[^>]+>")
_HEADING_RE = re.compile(r"^#{1,6}\s+(.+?)\s*$", flags=re.MULTILINE)


class HtmlConverter:
    name = "html"
    extensions = HTML_EXTENSIONS

    def can_handle(self, probe: ProbeResult) -> bool:
        return probe.kind == "html"

    def available(self) -> bool:
        return engine.available() or _trafilatura_available()

    def convert(
        self,
        path: Path,
        probe: ProbeResult,
        options: ConversionOptions,
    ) -> ConversionResult:
        raw = _decode(path.read_bytes())
        warnings: list[str] = []

        markdown, used_engine = _extract(raw, path)
        if not markdown.strip():
            raise ConversionError("No readable text was found in the HTML file.")

        title = _html_title(raw) or _first_heading(markdown) or path.stem
        if "\ufffd" in markdown:
            warnings.append("Some characters could not be decoded; the page encoding may be wrong.")

        return ConversionResult(
            markdown=markdown,
            engine=used_engine,
            method="local",
            title=title,
            warnings=warnings,
            source_tokens=estimate_tokens(_visible_text(raw)),
        )


def _extract(raw: str, path: Path) -> tuple[str, str]:
    try:
        import trafilatura
    except ImportError:
        trafilatura = None

    if trafilatura is not None:
        try:
            extracted = trafilatura.extract(
                raw,
                output_format="markdown",
                include_tables=True,
                include_links=False,
                include_images=False,
                favor_recall=True,
            )
        except Exception:  # noqa: BLE001 - fall back to MarkItDown
            extracted = None
        if extracted and len(extracted.strip()) >= 40:
            return extracted.strip() + "\n", "trafilatura"

    return engine.convert(path) + "\n", "markitdown"


def _decode(data: bytes) -> str:
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        pass
    try:
        from charset_normalizer import from_bytes

        best = from_bytes(data).best()
        if best is not None:
            return str(best)
    except Exception:  # noqa: BLE001 - decoding is best effort
        pass
    return data.decode("utf-8", errors="replace")


def _html_title(raw: str) -> str | None:
    match = _TITLE_RE.search(raw)
    if not match:
        return None
    title = html_lib.unescape(_TAG_RE.sub("", match.group(1))).strip()
    return title or None


def _first_heading(markdown: str) -> str | None:
    match = _HEADING_RE.search(markdown)
    return match.group(1).strip() if match else None


def _visible_text(raw: str) -> str:
    text = _HIDDEN_RE.sub(" ", raw)
    text = _TAG_RE.sub(" ", text)
    return re.sub(r"\s+", " ", html_lib.unescape(text)).strip()


def _trafilatura_available() -> bool:
    try:
        import importlib.util

        return importlib.util.find_spec("trafilatura") is not None
    except (ImportError, ValueError):
        return False
