r"""Converter spike: compare the local text converter with MarkItDown.

Usage:
    python scripts/spike.py
    python scripts/spike.py samples "..\tryOn\samples"

Writes output/spike-report.md (gitignored) and prints a summary.
"""

from __future__ import annotations

import argparse
import shutil
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.converters.base import ConversionOptions, UnsupportedFormat  # noqa: E402
from backend.converters.registry import convert_file  # noqa: E402
from backend.core.config import ensure_app_dirs  # noqa: E402
from backend.core.probe import sniff  # noqa: E402

PREVIEW_CHARS = 1500


def markitdown_available() -> bool:
    try:
        import markitdown  # noqa: F401
    except ImportError:
        return False
    return True


def run_local(path: Path) -> dict:
    started = time.perf_counter()
    try:
        result = convert_file(path, ConversionOptions())
        return {
            "ok": True,
            "engine": result.engine,
            "ms": round((time.perf_counter() - started) * 1000, 1),
            "chars": len(result.markdown),
            "text": result.markdown,
            "warnings": result.warnings,
            "error": None,
        }
    except UnsupportedFormat as exc:
        return {
            "ok": False,
            "engine": "text",
            "ms": round((time.perf_counter() - started) * 1000, 1),
            "chars": 0,
            "text": "",
            "warnings": [],
            "error": str(exc),
        }
    except Exception as exc:  # noqa: BLE001 - spike reports everything
        return {
            "ok": False,
            "engine": "text",
            "ms": round((time.perf_counter() - started) * 1000, 1),
            "chars": 0,
            "text": "",
            "warnings": [],
            "error": f"{type(exc).__name__}: {exc}",
        }


def run_markitdown(path: Path) -> dict:
    started = time.perf_counter()
    try:
        from markitdown import MarkItDown

        converter = MarkItDown()
        result = converter.convert(str(path))
        text = result.text_content or ""
        return {
            "ok": True,
            "engine": "markitdown",
            "ms": round((time.perf_counter() - started) * 1000, 1),
            "chars": len(text),
            "text": text,
            "warnings": [],
            "error": None,
        }
    except Exception as exc:  # noqa: BLE001
        return {
            "ok": False,
            "engine": "markitdown",
            "ms": round((time.perf_counter() - started) * 1000, 1),
            "chars": 0,
            "text": "",
            "warnings": [],
            "error": f"{type(exc).__name__}: {exc}",
        }


def collect(paths: list[str]) -> list[Path]:
    files: list[Path] = []
    for raw in paths:
        path = Path(raw).expanduser().resolve()
        if path.is_dir():
            files.extend(sorted(item for item in path.rglob("*") if item.is_file()))
        elif path.is_file():
            files.append(path)
        else:
            print(f"Skipping missing path: {raw}", file=sys.stderr)
    return [item for item in files if not any(part.startswith(".") for part in item.relative_to(item.anchor).parts)]


def main() -> int:
    parser = argparse.ArgumentParser(description="Compare local conversion with MarkItDown.")
    parser.add_argument(
        "paths",
        nargs="*",
        default=["samples"],
        help="Files or directories to test (default: samples).",
    )
    args = parser.parse_args()

    markitdown_ok = markitdown_available()
    files = collect(args.paths)
    if not files:
        print("No files found.", file=sys.stderr)
        return 1

    print(f"Testing {len(files)} file(s). MarkItDown: {'installed' if markitdown_ok else 'missing'}")
    print(f"Tesseract: {shutil.which('tesseract') or 'missing'}")
    print(f"Pandoc:    {shutil.which('pandoc') or 'missing'}")
    print(f"LibreOffice: {shutil.which('soffice') or 'missing'}")

    results = []
    for path in files:
        probe = sniff(path)
        local = run_local(path)
        markit = run_markitdown(path) if markitdown_ok else None
        chosen = local if local["ok"] else markit
        results.append((path, probe, local, markit, chosen))
        label = chosen["engine"] if chosen and chosen["ok"] else "failed"
        print(f"  {path.name:<30} {probe.kind:<10} -> {label}")

    paths = ensure_app_dirs()
    report_path = paths.output / "spike-report.md"
    report_path.write_text(build_report(files, results, markitdown_ok), encoding="utf-8")
    print(f"\nReport: {report_path}")
    return 0


def build_report(files, results, markitdown_ok: bool) -> str:
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    lines = [
        "# Converter spike report",
        "",
        f"Generated: {now}",
        "",
        "## Environment",
        "",
        f"- MarkItDown: {'installed' if markitdown_ok else 'missing'}",
        f"- Tesseract: `{shutil.which('tesseract') or 'missing'}`",
        f"- Pandoc: `{shutil.which('pandoc') or 'missing'}`",
        f"- LibreOffice: `{shutil.which('soffice') or 'missing'}`",
        f"- FFmpeg: `{shutil.which('ffmpeg') or 'missing'}`",
        "",
        "## Summary",
        "",
        "| File | Kind | Local | MarkItDown | Chosen |",
        "| --- | --- | --- | --- | --- |",
    ]

    for path, probe, local, markit, chosen in results:
        lines.append(
            "| "
            + " | ".join(
                [
                    f"`{path.name}`",
                    probe.kind,
                    _cell(local),
                    _cell(markit),
                    chosen["engine"] if chosen and chosen["ok"] else "failed",
                ]
            )
            + " |"
        )

    lines.extend(["", "## Details", ""])
    for path, probe, local, markit, chosen in results:
        lines.extend(
            [
                f"### {path.name}",
                "",
                f"- Size: {probe.size} bytes",
                f"- MIME: `{probe.mime}`",
                f"- Probe: `{probe.kind}` (text={probe.is_text})",
                f"- Local: {_detail(local)}",
                f"- MarkItDown: {_detail(markit)}",
                "",
            ]
        )
        if chosen and chosen["ok"] and chosen["text"]:
            preview = chosen["text"][:PREVIEW_CHARS]
            lines.extend(
                [
                    "<details><summary>Output preview</summary>",
                    "",
                    "````markdown",
                    preview,
                    "````",
                    "",
                    "</details>",
                    "",
                ]
            )

    return "\n".join(lines)


def _cell(result: dict | None) -> str:
    if result is None:
        return "not installed"
    if result["ok"]:
        return f"ok, {result['chars']} chars, {result['ms']} ms"
    return "failed"


def _detail(result: dict | None) -> str:
    if result is None:
        return "not installed"
    if not result["ok"]:
        return f"failed: `{result['error']}`"
    warnings = f"; warnings: {', '.join(result['warnings'])}" if result["warnings"] else ""
    return f"ok, {result['chars']} chars, {result['ms']} ms{warnings}"


if __name__ == "__main__":
    raise SystemExit(main())
