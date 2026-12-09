"""LLM-ready exports: metadata frontmatter and token-bounded chunks.

These are derived views over a finished conversion; nothing here writes to the
job folder. Everything stays local and deterministic.
"""

from __future__ import annotations

import io
import json
import re
import zipfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from .tokens import estimate_tokens

DEFAULT_CHUNK_TOKENS = 2_000
MIN_CHUNK_TOKENS = 200
MAX_CHUNK_TOKENS = 16_000

_FENCE_RE = re.compile(r"^\s{0,3}(`{3,}|~{3,})")
_HEADING_RE = re.compile(r"^\s{0,3}(#{1,6})\s+(.+?)\s*#*\s*$")
_PAGE_RE = re.compile(r"^\s*<!--\s*page\s+\d+\s*-->\s*$", re.IGNORECASE)


@dataclass(frozen=True)
class ExportMeta:
    title: str
    source_name: str
    extension: str = ""
    engine: str = ""
    converted_at: str | None = None
    warnings: tuple[str, ...] = ()


@dataclass(frozen=True)
class Chunk:
    index: int
    text: str
    tokens: int
    heading: str | None = None


def clamp_chunk_tokens(value: int | str | None) -> int:
    try:
        number = int(value) if value is not None else DEFAULT_CHUNK_TOKENS
    except (TypeError, ValueError):
        number = DEFAULT_CHUNK_TOKENS
    return max(MIN_CHUNK_TOKENS, min(MAX_CHUNK_TOKENS, number))


def meta_from_job(job) -> ExportMeta:
    return ExportMeta(
        title=str(job.title or Path(job.filename).stem or "converted"),
        source_name=job.filename,
        extension=job.extension or Path(job.filename).suffix,
        engine=job.engine or "",
        converted_at=job.finished_at or job.created_at,
        warnings=tuple(job.warnings or ()),
    )


def build_llm_markdown(meta: ExportMeta, body: str) -> str:
    """Add small YAML frontmatter to an already-clean Markdown body."""
    text = body.strip()
    lines = [
        "---",
        f"title: {_yaml(meta.title)}",
        f"source: {_yaml(meta.source_name)}",
    ]
    if meta.extension:
        lines.append(f"format: {_yaml(meta.extension.lstrip('.'))}")
    if meta.engine:
        lines.append(f"engine: {_yaml(meta.engine)}")
    lines.append(f"tokens: {estimate_tokens(text)}")
    lines.append(f"generated: {_yaml(meta.converted_at or _now())}")
    if meta.warnings:
        lines.append(f"warnings: {len(meta.warnings)}")
    lines.extend(["---", "", text, ""])
    return "\n".join(lines)


def chunk_markdown(body: str, max_tokens: int | str | None = None) -> list[Chunk]:
    """Split Markdown into chunks that fit a token budget.

    Chunk boundaries prefer headings, blank lines, and code blocks so context is
    not cut in the middle of a paragraph. Fenced code is split only when it is
    larger than the budget, and each piece keeps its own fence.
    """
    budget = clamp_chunk_tokens(max_tokens)
    units: list[str] = []
    for block in _blocks(body):
        units.extend(_split_oversized(block, budget))

    packed: list[list[str]] = []
    current: list[str] = []
    for unit in units:
        candidate = "\n\n".join(current + [unit])
        if current and estimate_tokens(candidate) > budget:
            packed.append(current)
            current = [unit]
        else:
            current.append(unit)
    if current:
        packed.append(current)

    chunks: list[Chunk] = []
    for index, parts in enumerate(packed, start=1):
        text = "\n\n".join(parts).strip() + "\n"
        chunks.append(
            Chunk(
                index=index,
                text=text,
                tokens=estimate_tokens(text),
                heading=_first_heading(text),
            )
        )
    return chunks


def build_chunk_files(
    meta: ExportMeta,
    body: str,
    max_tokens: int | str | None = None,
) -> tuple[dict[str, str], list[Chunk]]:
    chunks = chunk_markdown(body, max_tokens)
    if not chunks:
        raise ValueError("There is no text to split into chunks.")

    files = {"index.md": _chunk_index(meta, chunks, max_tokens)}
    for chunk in chunks:
        files[chunk_filename(chunk.index, len(chunks))] = chunk.text
    return files, chunks


def build_chunks_zip(
    meta: ExportMeta,
    body: str,
    max_tokens: int | str | None = None,
) -> tuple[bytes, list[Chunk]]:
    files, chunks = build_chunk_files(meta, body, max_tokens)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return buffer.getvalue(), chunks


def chunk_summary(
    meta: ExportMeta,
    body: str,
    max_tokens: int | str | None = None,
) -> dict:
    chunks = chunk_markdown(body, max_tokens)
    return {
        "parts": len(chunks),
        "max_tokens": clamp_chunk_tokens(max_tokens),
        "total_tokens": sum(chunk.tokens for chunk in chunks),
        "tokens": [chunk.tokens for chunk in chunks],
        "headings": [chunk.heading for chunk in chunks],
        "source": meta.source_name,
    }


def chunk_filename(index: int, total: int) -> str:
    width = max(3, len(str(total)))
    return f"chunk-{index:0{width}d}.md"


def _chunk_index(meta: ExportMeta, chunks: list[Chunk], max_tokens: int | str | None) -> str:
    budget = clamp_chunk_tokens(max_tokens)
    total_tokens = sum(chunk.tokens for chunk in chunks)
    lines = [
        f"# {meta.title} — chunks",
        "",
        f"- Source: `{meta.source_name}`",
        f"- Parts: {len(chunks)}",
        f"- Budget: ~{budget} tokens per part",
        f"- Total: ~{total_tokens} tokens",
        "",
    ]
    for chunk in chunks:
        label = f" — {chunk.heading}" if chunk.heading else ""
        lines.append(
            f"- [{chunk_filename(chunk.index, len(chunks))}]"
            f"({chunk_filename(chunk.index, len(chunks))})"
            f" · {chunk.tokens} tokens{label}"
        )
    return "\n".join(lines).strip() + "\n"


def _blocks(text: str) -> list[str]:
    blocks: list[str] = []
    current: list[str] = []
    fence: str | None = None

    for raw in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        stripped = raw.strip()
        match = _FENCE_RE.match(raw)

        if fence is not None:
            current.append(raw)
            if match and stripped.startswith(fence):
                fence = None
            continue

        if match:
            if current:
                blocks.append("\n".join(current))
                current = []
            fence = match.group(1)
            current.append(raw)
            continue

        if not stripped:
            if current:
                blocks.append("\n".join(current))
                current = []
            continue

        if _HEADING_RE.match(raw) or _PAGE_RE.match(raw):
            if current:
                blocks.append("\n".join(current))
                current = []
        current.append(raw)

    if current:
        blocks.append("\n".join(current))

    return [block for block in blocks if block.strip()]


def _split_oversized(block: str, budget: int) -> list[str]:
    if estimate_tokens(block) <= budget:
        return [block]

    lines = block.split("\n")
    match = _FENCE_RE.match(lines[0]) if lines else None
    if match:
        marker = match.group(1)
        opener = lines[0]
        closing = len(lines) - 1
        while closing > 0 and not lines[closing].strip().startswith(marker):
            closing -= 1
        if closing > 0:
            inner = lines[1:closing]
            pieces = _pack_lines(inner, budget - estimate_tokens(opener + "\n" + marker) - 2)
            return [f"{opener}\n{piece}\n{marker}" for piece in pieces]

    return _pack_lines(lines, budget)


def _pack_lines(lines: list[str], budget: int) -> list[str]:
    budget = max(1, budget)
    pieces: list[str] = []
    current: list[str] = []
    current_tokens = 0

    for line in lines:
        for piece in _split_line(line, budget * 4):
            tokens = estimate_tokens(piece) + 1
            if current and current_tokens + tokens > budget:
                pieces.append("\n".join(current))
                current = []
                current_tokens = 0
            current.append(piece)
            current_tokens += tokens

    if current:
        pieces.append("\n".join(current))

    return pieces or [""]


def _split_line(line: str, max_chars: int) -> list[str]:
    max_chars = max(1, max_chars)
    if len(line) <= max_chars:
        return [line]

    pieces: list[str] = []
    rest = line
    while len(rest) > max_chars:
        cut = rest.rfind(" ", 0, max_chars)
        if cut <= 0:
            cut = max_chars
        pieces.append(rest[:cut].rstrip())
        rest = rest[cut:].lstrip()
    if rest:
        pieces.append(rest)
    return pieces


def _first_heading(markdown: str) -> str | None:
    match = re.search(r"^\s{0,3}#{1,6}\s+(.+?)\s*$", markdown, re.MULTILINE)
    return match.group(1).strip() if match else None


def _yaml(value: str) -> str:
    # JSON strings are valid YAML double-quoted scalars.
    return json.dumps(str(value), ensure_ascii=False)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")
