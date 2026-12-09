"""Lazy, thread-safe wrapper around MarkItDown.

Used as a fallback engine for HTML and DOCX, and as the comparison engine in
the converter spike. Importing MarkItDown is deferred so the app starts fast
and still runs when the package is missing.
"""

from __future__ import annotations

import threading
from pathlib import Path

from .base import ConversionError

_lock = threading.Lock()
_instance = None


def available() -> bool:
    try:
        import importlib.util

        return importlib.util.find_spec("markitdown") is not None
    except (ImportError, ValueError):
        return False


def convert(path: Path) -> str:
    global _instance

    try:
        from markitdown import MarkItDown
    except ImportError as exc:  # pragma: no cover - dependency is required
        raise ConversionError(
            "MarkItDown is not installed. Run: .venv\\Scripts\\python -m pip install -e ."
        ) from exc

    with _lock:
        if _instance is None:
            _instance = MarkItDown()
        try:
            result = _instance.convert(str(path))
        except Exception as exc:  # noqa: BLE001 - engine errors become conversion errors
            raise ConversionError(f"MarkItDown could not read the file: {exc}") from exc

    return (getattr(result, "text_content", "") or "").strip()
