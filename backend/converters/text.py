"""M0 converter for text-family files.

Handles Markdown, plain text, CSV/TSV, structured text (JSON/XML/YAML/TOML),
and source code. Binary formats arrive in M1.
"""

from __future__ import annotations

import csv
import io
import re
from pathlib import Path

from ..core.probe import ProbeResult
from ..core.tokens import estimate_tokens
from .base import ConversionError, ConversionOptions, ConversionResult, UnsupportedFormat

MAX_CSV_ROWS = 200
MAX_CSV_COLS = 30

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


def _md_cell(value: str) -> str:
    return value.replace("|", "\\|").replace("\r", "").replace("\n", "<br>").strip()


def _delimited_to_markdown(text: str, delimiter: str) -> tuple[str, list[str]]:
    warnings: list[str] = []
    if not text.strip():
        return "", ["Delimited file is empty."]

    rows: list[list[str]] = []
    try:
        reader = csv.reader(io.StringIO(text), delimiter=delimiter)
        for index, row in enumerate(reader):
            rows.append(row)
            if index > MAX_CSV_ROWS:
                break
    except csv.Error as exc:
        return text, [f"Could not parse delimited file: {exc}"]

    if not rows:
        return "", ["Delimited file has no rows."]

    if len(rows) > MAX_CSV_ROWS + 1:
        rows = rows[: MAX_CSV_ROWS + 1]
        warnings.append(f"Delimited file truncated to the first {MAX_CSV_ROWS} data rows.")
    if any(len(row) > MAX_CSV_COLS for row in rows):
        warnings.append(f"Delimited file truncated to the first {MAX_CSV_COLS} columns.")

    width = min(max(len(row) for row in rows), MAX_CSV_COLS)
    if width == 0:
        return "", ["Delimited file has no columns."]

    header = rows[0][:width] + [""] * max(0, width - len(rows[0]))
    lines = [
        "| " + " | ".join(_md_cell(cell) or " " for cell in header) + " |",
        "| " + " | ".join("---" for _ in range(width)) + " |",
    ]

    for row in rows[1:]:
        padded = row[:width] + [""] * max(0, width - len(row))
        lines.append("| " + " | ".join(_md_cell(cell) for cell in padded) + " |")

    return "\n".join(lines) + "\n", warnings
