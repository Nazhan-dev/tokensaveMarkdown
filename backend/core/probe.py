"""Cheap, local file probing.

The probe answers "what is this?" before any converter or AI call runs.
M1 will add text-density, table, and scan detection for PDFs.
"""

from __future__ import annotations

import mimetypes
from dataclasses import dataclass
from pathlib import Path

MARKDOWN_EXTENSIONS = {".md", ".markdown", ".mdx"}
DELIMITED_EXTENSIONS = {".csv", ".tsv"}
STRUCTURED_EXTENSIONS = {".json", ".jsonl", ".xml", ".yaml", ".yml", ".toml"}
HTML_EXTENSIONS = {".html", ".htm", ".xhtml"}

CODE_EXTENSIONS = {
    ".py", ".pyw", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx", ".java",
    ".c", ".h", ".cpp", ".hpp", ".cs", ".go", ".rs", ".rb", ".php", ".swift",
    ".kt", ".kts", ".scala", ".sh", ".bash", ".zsh", ".ps1", ".bat", ".cmd",
    ".sql", ".css", ".scss", ".sass", ".less", ".vue", ".svelte", ".lua",
    ".r", ".dart", ".ex", ".exs", ".erl", ".hs", ".clj", ".groovy", ".pl",
    ".ini", ".cfg", ".conf", ".env", ".dockerfile", ".makefile",
}

TEXT_EXTENSIONS = (
    MARKDOWN_EXTENSIONS
    | DELIMITED_EXTENSIONS
    | STRUCTURED_EXTENSIONS
    | HTML_EXTENSIONS
    | CODE_EXTENSIONS
    | {".txt", ".text", ".log", ".rst", ".tex"}
)

# Extensions that own a format no text converter may claim, even when the bytes
# happen to be ASCII (for example a hand-written PDF or an SVG image). M1 wires
# real converters for these; until then they are rejected instead of being
# passed through as plain text.
DOCUMENT_EXTENSIONS = {
    ".pdf": "pdf", ".doc": "doc", ".docx": "docx", ".rtf": "rtf", ".odt": "odt",
    ".ppt": "ppt", ".pptx": "pptx", ".odp": "odp",
    ".xls": "xls", ".xlsx": "xlsx", ".ods": "ods",
    ".epub": "epub", ".mobi": "mobi",
}
IMAGE_EXTENSIONS = {
    ".png": "image", ".jpg": "image", ".jpeg": "image", ".gif": "image",
    ".webp": "image", ".bmp": "image", ".tif": "image", ".tiff": "image",
    ".heic": "image", ".svg": "image",
}
MEDIA_EXTENSIONS = {
    ".mp3": "audio", ".wav": "audio", ".m4a": "audio", ".flac": "audio",
    ".ogg": "audio", ".mp4": "video", ".mov": "video", ".mkv": "video",
    ".webm": "video", ".avi": "video",
}
ARCHIVE_EXTENSIONS = {
    ".zip": "archive", ".7z": "archive", ".rar": "archive", ".tar": "archive",
    ".gz": "archive", ".bz2": "archive", ".xz": "archive",
}
NON_TEXT_EXTENSIONS = {
    **DOCUMENT_EXTENSIONS,
    **IMAGE_EXTENSIONS,
    **MEDIA_EXTENSIONS,
    **ARCHIVE_EXTENSIONS,
}


@dataclass(frozen=True)
class ProbeResult:
    path: Path
    mime: str
    extension: str
    kind: str
    is_text: bool
    size: int
    head: bytes


def sniff(path: Path) -> ProbeResult:
    path = Path(path)
    extension = path.suffix.lower()
    mime, _ = mimetypes.guess_type(path.name)
    mime = mime or "application/octet-stream"
    size = path.stat().st_size

    with path.open("rb") as handle:
        head = handle.read(8192)

    is_text = _looks_textual(head)
    kind = _kind_for(extension, is_text)

    return ProbeResult(
        path=path,
        mime=mime,
        extension=extension,
        kind=kind,
        is_text=is_text,
        size=size,
        head=head,
    )


def supported_extensions() -> list[str]:
    """Extensions the M0 text-family converter handles."""
    values = (
        MARKDOWN_EXTENSIONS
        | DELIMITED_EXTENSIONS
        | STRUCTURED_EXTENSIONS
        | CODE_EXTENSIONS
        | {".txt", ".text", ".log", ".rst", ".tex"}
    )
    return sorted(values)


def _looks_textual(head: bytes) -> bool:
    if not head:
        return True
    if b"\x00" in head:
        return False
    try:
        head.decode("utf-8")
        return True
    except UnicodeDecodeError:
        # Windows-1252 text is still text, but only if it has no binary noise.
        printable = sum(1 for byte in head if byte in b"\n\r\t" or 32 <= byte <= 126 or byte >= 160)
        return printable / len(head) > 0.9


def _kind_for(extension: str, is_text: bool) -> str:
    if extension in NON_TEXT_EXTENSIONS:
        return NON_TEXT_EXTENSIONS[extension]
    if not is_text:
        return "binary"
    if extension in MARKDOWN_EXTENSIONS:
        return "markdown"
    if extension in DELIMITED_EXTENSIONS:
        return "delimited"
    if extension in STRUCTURED_EXTENSIONS:
        return "structured"
    if extension in HTML_EXTENSIONS:
        return "html"
    if extension in CODE_EXTENSIONS:
        return "code"
    return "text"
