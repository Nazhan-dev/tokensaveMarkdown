"""Feature availability derived from installed modules and binaries."""

from __future__ import annotations

import importlib.util
import shutil


def _has_module(name: str) -> bool:
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False


def capabilities() -> dict[str, bool]:
    """Return which conversion features this installation can perform.

    Checks are import-only; no engine is imported or started.
    """
    tesseract = shutil.which("tesseract")
    ocr = bool(tesseract) and _has_module("pytesseract") and _has_module("PIL")

    return {
        "text": True,
        "html": _has_module("markitdown") or _has_module("trafilatura"),
        "pdf": _has_module("pdfplumber"),
        "pdf_ocr": ocr,
        "docx": _has_module("mammoth") or _has_module("markitdown"),
        "pptx": _has_module("pptx") or _has_module("markitdown"),
        "xlsx": _has_module("openpyxl") or _has_module("markitdown"),
        "office": (
            (_has_module("mammoth") or _has_module("markitdown"))
            and (_has_module("pptx") or _has_module("markitdown"))
            and (_has_module("openpyxl") or _has_module("markitdown"))
        ),
        "ocr": ocr,
        "ai": _has_module("httpx"),
        "tesseract": bool(tesseract),
    }
