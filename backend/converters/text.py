"""Text-family converter.

Handles Markdown, plain text, CSV/TSV, structured text (JSON/XML/YAML/TOML),
and source code. Binary formats use the dedicated converters in this package.
"""

from __future__ import annotations

import csv
import io
import re
from pathlib import Path

from ..core.probe import HTML_EXTENSIONS, ProbeResult, TEXT_EXTENSIONS
from ..core.tokens import estimate_tokens
from .base import ConversionError, ConversionOptions, ConversionResult, UnsupportedFormat
from .tables import MAX_TABLE_ROWS, rows_to_markdown

LANGUAGE_BY_EXTENSION = {
    ".py": "python",
    ".pyw": "python",
    ".js": "javascript",
    ".mjs": "javascript",
    ".cjs": "javascript",
    ".ts": "typescript",
    ".tsx": "tsx",
    ".jsx": "jsx",
    ".java": "java",
    ".c": "c",
    ".h": "c",
    ".cpp": "cpp",
    ".hpp": "cpp",
    ".cs": "csharp",
    ".go": "go",
    ".rs": "rust",
    ".rb": "ruby",
    ".php": "php",
    ".swift": "swift",
    ".kt": "kotlin",
    ".kts": "kotlin",
    ".scala": "scala",
    ".sh": "bash",
    ".bash": "bash",
    ".zsh": "bash",
    ".ps1": "powershell",
    ".bat": "batch",
    ".cmd": "batch",
    ".sql": "sql",
    ".css": "css",
    ".scss": "scss",
    ".sass": "sass",
    ".less": "less",
    ".vue": "vue",
    ".svelte": "svelte",
    ".lua": "lua",
    ".r": "r",
    ".dart": "dart",
    ".ex": "elixir",
    ".exs": "elixir",
    ".erl": "erlang",
    ".hs": "haskell",
    ".clj": "clojure",
    ".groovy": "groovy",
    ".pl": "perl",
    ".ini": "ini",
    ".cfg": "ini",
    ".conf": "ini",
    ".env": "dotenv",
    ".dockerfile": "dockerfile",
    ".makefile": "makefile",
    ".json": "json",
    ".jsonl": "jsonl",
    ".xml": "xml",
    ".yaml": "yaml",
    ".yml": "yaml",
    ".toml": "toml",
}

HANDLED_KINDS = {"markdown", "text", "delimited", "structured", "code"}


class TextConverter:
    name = "text"
    extensions = TEXT_EXTENSIONS - HTML_EXTENSIONS

    def available(self) -> bool:
        return True

    def can_handle(self, probe: ProbeResult) -> bool:
        return probe.is_text and probe.kind in HANDLED_KINDS

    def convert(
        self,
        path: Path,
        probe: ProbeResult,
        options: ConversionOptions,
    ) -> ConversionResult:
        raw = path.read_bytes()
        if b"\x00" in raw[:8192]:
            raise UnsupportedFormat("File contains binary data; no text converter applies.")

        text = raw.decode("utf-8-sig", errors="replace")
        warnings: list[str] = []
        if "\ufffd" in text:
            warnings.append("Some bytes were not valid UTF-8 and were replaced.")

        markdown = ""
        title: str | None = None

        if probe.kind == "markdown":
            markdown = text
            title = _first_heading(text)
        elif probe.kind == "delimited":
            delimiter = "\t" if probe.extension == ".tsv" else ","
            markdown, csv_warnings = _delimited_to_markdown(text, delimiter)
            warnings.extend(csv_warnings)
            title = path.stem
        elif probe.kind == "code":
            language = LANGUAGE_BY_EXTENSION.get(
                probe.extension, probe.extension.lstrip(".") or "text"
            )
            markdown = _fenced(text, language)
            title = path.stem
        elif probe.kind == "structured":
            language = LANGUAGE_BY_EXTENSION.get(probe.extension, "text")
            markdown = _fenced(text, language)
            title = path.stem
        else:
            markdown = text
            title = _first_line(text)

        if not markdown.strip() and text.strip():
            raise ConversionError("The file produced no Markdown content.")

        return ConversionResult(
            markdown=markdown,
            engine=self.name,
            method="local",
            title=title,
            warnings=warnings,
            source_tokens=estimate_tokens(text),
        )


def _fenced(text: str, language: str) -> str:
    fence = "````" if "```" in text else "```"
    return f"{fence}{language}\n{text.rstrip()}\n{fence}\n"


def _first_heading(text: str) -> str | None:
    match = re.search(r"^#{1,6}\s+(.+?)\s*$", text, flags=re.MULTILINE)
    return match.group(1).strip() if match else None


def _first_line(text: str) -> str | None:
    for line in text.splitlines():
        stripped = line.strip()
        if stripped:
            return stripped[:120]
    return None


def _delimited_to_markdown(text: str, delimiter: str) -> tuple[str, list[str]]:
    if not text.strip():
        return "", ["Delimited file is empty."]

    rows: list[list[str]] = []
    try:
        reader = csv.reader(io.StringIO(text), delimiter=delimiter)
        for row in reader:
            rows.append(row)
            if len(rows) >= MAX_TABLE_ROWS + 2:
                break
    except csv.Error as exc:
        return text, [f"Could not parse delimited file: {exc}"]

    if not rows:
        return "", ["Delimited file has no rows."]

    return rows_to_markdown(rows)
