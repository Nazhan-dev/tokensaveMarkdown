"""``tsm`` command line interface."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from backend import __version__


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="tsm",
        description="TokenSave Markdown — local-first file to Markdown converter.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"TokenSave Markdown {__version__}",
    )

    subparsers = parser.add_subparsers(dest="command")

    convert = subparsers.add_parser("convert", help="Convert one file to Markdown.")
    convert.add_argument("path", help="File to convert.")
    convert.add_argument("-o", "--output", help="Output .md path (default: alongside input).")
    convert.add_argument(
        "--mode",
        choices=["local", "assisted"],
        default="local",
        help="Conversion mode. AI is not wired yet, so assisted still runs locally.",
    )
    convert.add_argument(
        "--max-pages",
        type=int,
        default=200,
        help="Maximum PDF pages to convert (default 200).",
    )
    convert.add_argument(
        "--ocr-language",
        default="eng",
        help="Tesseract language for scanned pages and images (default eng).",
    )
    convert.set_defaults(func=cmd_convert)

    serve = subparsers.add_parser("serve", help="Run the local web app.")
    serve.add_argument("--port", type=int, default=None, help="Port (default 8765).")
    serve.add_argument("--no-browser", action="store_true", help="Do not open a browser.")
    serve.set_defaults(func=cmd_serve)

    cache = subparsers.add_parser("cache", help="Show or clear the conversion cache.")
    cache.add_argument("--clear", action="store_true", help="Delete every cached conversion.")
    cache.set_defaults(func=cmd_cache)

    doctor = subparsers.add_parser("doctor", help="Check Python, keychain, and optional engines.")
    doctor.add_argument(
        "--keychain-test",
        action="store_true",
        help="Write, read, and delete a test secret in the OS keychain.",
    )
    doctor.set_defaults(func=cmd_doctor)

    return parser


def cmd_convert(args: argparse.Namespace) -> int:
    from backend.converters.base import ConversionError, ConversionOptions, UnsupportedFormat
    from backend.converters.registry import convert_file
    from backend.core.tokens import savings_percent

    path = Path(args.path)
    if not path.exists():
        print(f"error: file not found: {path}", file=sys.stderr)
        return 2

    try:
        result = convert_file(
            path,
            ConversionOptions(
                mode=args.mode,
                max_pdf_pages=max(1, args.max_pages),
                ocr_language=args.ocr_language,
            ),
        )
    except (UnsupportedFormat, ConversionError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    if args.output:
        output = Path(args.output)
    else:
        output = path.with_suffix(".md")
        if output.resolve() == path.resolve():
            output = path.with_name(f"{path.stem}.converted.md")

    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(result.markdown, encoding="utf-8")

    saved = savings_percent(result.source_tokens, result.markdown_tokens)
    print(f"Converted {path} -> {output}")
    print(
        f"Engine: {result.engine} | "
        f"~{result.source_tokens or 0} -> ~{result.markdown_tokens or 0} tokens"
        + (f" ({saved}% smaller)" if saved is not None else "")
    )
    for warning in result.warnings:
        print(f"warning: {warning}", file=sys.stderr)
    return 0


def cmd_serve(args: argparse.Namespace) -> int:
    if args.port:
        os.environ["TOKENSAVE_PORT"] = str(args.port)
    if args.no_browser:
        os.environ["TOKENSAVE_NO_BROWSER"] = "1"

    from backend.app import run

    run()
    return 0


def cmd_cache(args: argparse.Namespace) -> int:
    from backend.core import cache

    if args.clear:
        removed = cache.clear()
        print(f"Cleared {removed} cached conversion{'s' if removed != 1 else ''}.")

    stats = cache.stats()
    print(f"Entries: {stats['entries']}")
    print(f"Size:    {stats['bytes']} bytes")
    print(f"Path:    {stats['path']}")
    return 0


def cmd_doctor(args: argparse.Namespace) -> int:
    from backend.core.doctor import format_report, run_checks

    checks = run_checks(keychain_test=args.keychain_test)
    print(format_report(checks))
    failed = [check for check in checks if check.required and not check.ok]
    if failed:
        print("\nRequired checks failed. Install the missing pieces and run again.", file=sys.stderr)
        return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "command", None):
        parser.print_help()
        return 0
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
