"""Environment checks used by ``tsm doctor`` and ``scripts/check_env.py``."""

from __future__ import annotations

import importlib.util
import platform
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path

from . import keychain
from .config import ensure_app_dirs


@dataclass(frozen=True)
class Check:
    name: str
    ok: bool
    detail: str
    required: bool = True


OPTIONAL_MODULES = [
    ("markitdown", "MarkItDown"),
    ("docling", "Docling (PDF layout)"),
    ("pdfplumber", "pdfplumber (PDF text)"),
    ("mammoth", "Mammoth (DOCX)"),
    ("markdownify", "markdownify (DOCX to MD)"),
    ("fitz", "PyMuPDF"),
    ("pptx", "python-pptx"),
    ("openpyxl", "openpyxl"),
    ("trafilatura", "Trafilatura (HTML)"),
    ("pytesseract", "pytesseract (OCR)"),
    ("ebooklib", "EbookLib"),
]

CAPABILITY_LABELS = [
    ("pdf", "PDF conversion"),
    ("office", "Office conversion"),
    ("html", "HTML conversion"),
    ("ocr", "Image OCR"),
]

OPTIONAL_BINARIES = [
    ("tesseract", "Tesseract OCR"),
    ("pandoc", "Pandoc"),
    ("soffice", "LibreOffice"),
    ("ffmpeg", "FFmpeg"),
]


def run_checks(keychain_test: bool = False) -> list[Check]:
    checks: list[Check] = []

    python_ok = sys.version_info >= (3, 11)
    checks.append(
        Check(
            "Python >= 3.11",
            python_ok,
            platform.python_version(),
        )
    )

    paths = ensure_app_dirs()
    writable = False
    probe = paths.root / ".write-test"
    try:
        probe.write_text("ok", encoding="utf-8")
        writable = probe.read_text(encoding="utf-8") == "ok"
        probe.unlink(missing_ok=True)
    except OSError:
        writable = False
    checks.append(Check("App data folder", writable, str(paths.root)))

    backend = keychain.backend_name()
    checks.append(
        Check(
            "Keychain backend",
            keychain.available(),
            backend,
            required=False,
        )
    )
    if keychain_test:
        result = keychain.self_test()
        checks.append(
            Check(
                "Keychain round-trip",
                bool(result["ok"]),
                str(result["error"] or "stored, read, and deleted a test secret"),
            )
        )

    for module, label in OPTIONAL_MODULES:
        exists = importlib.util.find_spec(module) is not None
        checks.append(
            Check(
                label,
                exists,
                "installed" if exists else "optional, not installed",
                required=module == "markitdown",
            )
        )

    checks.append(_database_check())
    checks.append(_ai_check())

    from .capabilities import capabilities

    features = capabilities()
    for key, label in CAPABILITY_LABELS:
        ready = bool(features.get(key))
        detail = "ready" if ready else _missing_detail(key)
        checks.append(Check(label, ready, detail, required=False))

    for binary, label in OPTIONAL_BINARIES:
        found = shutil.which(binary)
        checks.append(
            Check(
                label,
                bool(found),
                found or "optional, not on PATH",
                required=False,
            )
        )

    return checks


def _database_check() -> Check:
    try:
        from . import history

        jobs = history.count()
        return Check("History database", True, f"{jobs} saved job(s) at {history.database_path()}")
    except Exception as exc:  # noqa: BLE001 - report any SQLite failure as a check
        return Check("History database", False, f"unavailable: {exc}")


def _ai_check() -> Check:
    try:
        from .config import read_config
        from .providers.registry import provider_status

        statuses = provider_status(read_config())
        configured = [status["label"] for status in statuses if status["enabled"] and status["configured"]]
        if configured:
            return Check("AI providers", True, "configured: " + ", ".join(configured), required=False)
        return Check(
            "AI providers",
            False,
            "optional, none configured (add a key/model in Settings)",
            required=False,
        )
    except Exception as exc:  # noqa: BLE001
        return Check("AI providers", False, f"unavailable: {exc}", required=False)


def _missing_detail(key: str) -> str:
    hints = {
        "pdf": "install pdfplumber",
        "office": "install mammoth, python-pptx, and openpyxl",
        "html": "install markitdown or trafilatura",
        "ocr": "install Tesseract OCR plus pytesseract and Pillow",
    }
    return "unavailable: " + hints.get(key, "missing dependency")


def format_report(checks: list[Check]) -> str:
    lines: list[str] = []
    for check in checks:
        if check.ok:
            mark = "[ok]"
        elif check.required:
            mark = "[!!]"
        else:
            mark = "[--]"
        lines.append(f"{mark:5} {check.name:<26} {check.detail}")
    return "\n".join(lines)
