"""Content-addressed cache for converted Markdown.

A conversion only depends on the file bytes and the local converter version,
so the SHA-256 of the source is the key. Cache hits skip parsing entirely:
the same file never costs compute twice.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from .config import ensure_app_dirs, get_paths
from .tokens import estimate_tokens

CACHE_VERSION = "m1.2"
SUFFIX = ".md"
META_SUFFIX = ".json"


@dataclass(frozen=True)
class CacheEntry:
    sha256: str
    markdown: str
    engine: str
    title: str | None = None
    warnings: list[str] = field(default_factory=list)
    source_tokens: int | None = None
    markdown_tokens: int | None = None
    source_name: str | None = None
    created_at: str | None = None


def _cache_dir() -> Path:
    return ensure_app_dirs().cache


def _key(sha256: str, extension: str | None) -> str:
    suffix = (extension or "").lower().lstrip(".")
    return f"{sha256}-{suffix}" if suffix else sha256


def _paths(key: str) -> tuple[Path, Path]:
    root = _cache_dir()
    return root / f"{key}{SUFFIX}", root / f"{key}{META_SUFFIX}"


def get(
    sha256: str,
    *,
    extension: str | None = None,
    max_pdf_pages: int | None = None,
    ocr_language: str | None = None,
) -> CacheEntry | None:
    if not sha256:
        return None
    markdown_path, meta_path = _paths(_key(sha256, extension))
    if not markdown_path.exists() or not meta_path.exists():
        return None

    try:
        metadata = json.loads(meta_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None

    if metadata.get("version") != CACHE_VERSION:
        return None
    if extension is not None and metadata.get("extension") != extension.lower():
        return None
    if max_pdf_pages is not None and metadata.get("max_pdf_pages") != max_pdf_pages:
        return None
    if ocr_language is not None and metadata.get("ocr_language") != ocr_language:
        return None

    try:
        markdown = markdown_path.read_text(encoding="utf-8")
    except OSError:
        return None

    return CacheEntry(
        sha256=sha256,
        markdown=markdown,
        engine=str(metadata.get("engine") or "cached"),
        title=metadata.get("title") or None,
        warnings=list(metadata.get("warnings") or []),
        source_tokens=metadata.get("source_tokens"),
        markdown_tokens=metadata.get("markdown_tokens"),
        source_name=metadata.get("source_name") or None,
        created_at=metadata.get("created_at") or None,
    )


def put(sha256: str, markdown: str, *, engine: str, title: str | None, warnings: list[str],
        source_tokens: int | None, markdown_tokens: int | None, source_name: str | None,
        extension: str | None = None, max_pdf_pages: int | None = None,
        ocr_language: str | None = None) -> None:
    if not sha256 or not markdown:
        return

    markdown_path, meta_path = _paths(_key(sha256, extension))
    markdown_path.write_text(markdown, encoding="utf-8", newline="\n")
    metadata = {
        "version": CACHE_VERSION,
        "engine": engine,
        "title": title,
        "warnings": list(warnings),
        "source_tokens": source_tokens,
        "markdown_tokens": markdown_tokens,
        "source_name": source_name,
        "extension": (extension or "").lower(),
        "max_pdf_pages": max_pdf_pages,
        "ocr_language": ocr_language,
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    temp = meta_path.with_suffix(".tmp")
    temp.write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")
    temp.replace(meta_path)


def put_result(sha256: str, result, source_name: str | None = None,
               extension: str | None = None, max_pdf_pages: int | None = None,
               ocr_language: str | None = None) -> None:
    """Store a ``ConversionResult`` from the converter registry."""
    put(
        sha256,
        result.markdown,
        engine=result.engine,
        title=result.title,
        warnings=list(result.warnings),
        source_tokens=result.source_tokens,
        markdown_tokens=result.markdown_tokens or estimate_tokens(result.markdown),
        source_name=source_name,
        extension=extension,
        max_pdf_pages=max_pdf_pages,
        ocr_language=ocr_language,
    )


def stats() -> dict:
    root = _cache_dir()
    entries = 0
    size = 0
    for path in root.glob(f"*{SUFFIX}"):
        try:
            size += path.stat().st_size
            entries += 1
        except OSError:
            continue
    return {
        "entries": entries,
        "bytes": size,
        "path": str(root),
        "enabled": True,
    }


def clear() -> int:
    root = _cache_dir()
    removed = 0
    for pattern in (f"*{SUFFIX}", f"*{META_SUFFIX}", "*.tmp"):
        for path in root.glob(pattern):
            try:
                path.unlink()
                if path.suffix == SUFFIX:
                    removed += 1
            except OSError:
                continue
    return removed


def cache_path() -> Path:
    return get_paths().cache
