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
        default=None,
        help="Conversion mode (default: saved config, otherwise local).",
    )
    convert.add_argument(
        "--ai-first",
        action="store_true",
        help="Try a configured AI provider before local conversion (implies assisted).",
    )
    convert.add_argument(
        "--keep-local",
        action="store_true",
        help="Lock this conversion to local engines; never send the file to a provider.",
    )
    convert.add_argument(
        "--provider",
        choices=["google", "openai_compatible", "ollama"],
        default="",
        help="Use only this configured provider when AI is needed.",
    )
    convert.add_argument("--model", default="", help="Override the configured provider model.")
    convert.add_argument(
        "--confirmed-paid",
        action="store_true",
        help="Confirm use of a paid model for this conversion.",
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
    convert.add_argument(
        "--profile",
        choices=["raw", "llm"],
        default="raw",
        help="raw keeps the converted Markdown; llm adds metadata frontmatter.",
    )
    convert.add_argument(
        "--chunks",
        action="store_true",
        help="Write token-bounded chunks plus an index instead of one file.",
    )
    convert.add_argument(
        "--chunk-tokens",
        type=int,
        default=2000,
        help="Token budget per chunk when --chunks is used (default 2000).",
    )
    convert.set_defaults(func=cmd_convert)

    serve = subparsers.add_parser("serve", help="Run the local web app.")
    serve.add_argument("--port", type=int, default=None, help="Port (default 8765).")
    serve.add_argument("--no-browser", action="store_true", help="Do not open a browser.")
    serve.set_defaults(func=cmd_serve)

    cache = subparsers.add_parser("cache", help="Show or clear the conversion cache.")
    cache.add_argument("--clear", action="store_true", help="Delete every cached conversion.")
    cache.set_defaults(func=cmd_cache)

    providers = subparsers.add_parser("providers", help="Show BYOK provider configuration (never keys).")
    providers.add_argument(
        "provider",
        nargs="?",
        choices=["google", "openai_compatible", "ollama"],
        help="Limit the output to one provider.",
    )
    providers.add_argument("--test", action="store_true", help="Test the selected provider(s) over the network.")
    providers.add_argument("--models", action="store_true", help="List live models for the selected provider(s).")
    providers.set_defaults(func=cmd_providers)

    doctor = subparsers.add_parser("doctor", help="Check Python, keychain, and optional engines.")
    doctor.add_argument(
        "--keychain-test",
        action="store_true",
        help="Write, read, and delete a test secret in the OS keychain.",
    )
    doctor.set_defaults(func=cmd_doctor)

    return parser


def cmd_convert(args: argparse.Namespace) -> int:
    from backend.converters.base import ConversionError, UnsupportedFormat
    from backend.core import exports
    from backend.core.ai import convert_with_routing
    from backend.core.config import read_config
    from backend.core.providers.base import ProviderError
    from backend.core.tokens import savings_percent

    if args.ai_first and args.keep_local:
        print("error: --ai-first and --keep-local cannot be used together", file=sys.stderr)
        return 2

    path = Path(args.path)
    if not path.exists():
        print(f"error: file not found: {path}", file=sys.stderr)
        return 2

    config = read_config()
    mode = args.mode or config.get("mode", "local")
    if args.ai_first:
        mode = "assisted"

    from backend.converters.base import ConversionOptions

    try:
        result = convert_with_routing(
            path,
            ConversionOptions(
                mode=mode,
                ai_first=args.ai_first,
                keep_local=args.keep_local,
                provider=args.provider,
                model=args.model,
                confirmed_paid=args.confirmed_paid or args.ai_first,
                max_file_mb=int(config.get("max_file_mb", 50)),
                max_pdf_pages=max(1, args.max_pages),
                ocr_language=args.ocr_language,
            ),
            config,
        )
    except (UnsupportedFormat, ConversionError, ProviderError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    if args.output:
        output = Path(args.output)
    else:
        suffix = ".llm.md" if args.profile == "llm" else ".md"
        output = path.with_suffix(suffix)
        if output.resolve() == path.resolve():
            output = path.with_name(f"{path.stem}.converted{suffix}")

    meta = exports.ExportMeta(
        title=str(result.title or path.stem),
        source_name=path.name,
        extension=path.suffix,
        engine=result.engine,
    )

    saved = savings_percent(result.source_tokens, result.markdown_tokens)

    if args.chunks:
        try:
            files, chunks = exports.build_chunk_files(
                meta, result.markdown, args.chunk_tokens
            )
        except ValueError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1
        directory = output if args.output else path.with_name(f"{path.stem}.chunks")
        directory.mkdir(parents=True, exist_ok=True)
        for name, content in files.items():
            (directory / name).write_text(content, encoding="utf-8", newline="\n")
        print(f"Converted {path} -> {directory} ({len(chunks)} chunk{'s' if len(chunks) != 1 else ''})")
        print(
            f"Engine: {result.engine} | "
            f"~{result.source_tokens or 0} -> ~{result.markdown_tokens or 0} tokens"
            + (f" ({saved}% smaller)" if saved is not None else "")
        )
        if result.route == "ai":
            print(f"AI: {result.provider}/{result.model} | input ~{result.input_tokens or 0} -> output ~{result.output_tokens or 0} tokens")
        for warning in result.warnings:
            print(f"warning: {warning}", file=sys.stderr)
        return 0

    markdown = (
        exports.build_llm_markdown(meta, result.markdown)
        if args.profile == "llm"
        else result.markdown
    )

    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(markdown, encoding="utf-8", newline="\n")

    print(f"Converted {path} -> {output}")
    print(
        f"Engine: {result.engine} | "
        f"~{result.source_tokens or 0} -> ~{result.markdown_tokens or 0} tokens"
        + (f" ({saved}% smaller)" if saved is not None else "")
    )
    if result.route == "ai":
        print(f"AI: {result.provider}/{result.model} | input ~{result.input_tokens or 0} -> output ~{result.output_tokens or 0} tokens")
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


def cmd_providers(args: argparse.Namespace) -> int:
    from backend.core.config import read_config
    from backend.core.providers.base import ProviderError
    from backend.core.providers.registry import build_provider, provider_status

    config = read_config()
    statuses = provider_status(config)
    if args.provider:
        statuses = [status for status in statuses if status["id"] == args.provider]

    for status in statuses:
        state_bits = []
        state_bits.append("enabled" if status["enabled"] else "disabled")
        state_bits.append("configured" if status["configured"] else "not configured")
        if status["key_supported"]:
            state_bits.append("key saved" if status["has_key"] else "no key")
        print(f"{status['label']} ({status['id']}): {', '.join(state_bits)}")
        if status["model"]:
            print(f"  model: {status['model']}")
        if status["base_url"]:
            print(f"  base:  {status['base_url']}")
        print(f"  capabilities: {', '.join(status['capabilities'])}")

        if not (args.test or args.models):
            continue
        provider = build_provider(status["id"], config)
        if provider is None:
            continue
        if args.test:
            try:
                ok, detail = provider.test_key()
            except ProviderError as exc:
                ok, detail = False, str(exc)
            print(f"  test: {'ok' if ok else 'failed'} — {detail}")
        if args.models:
            try:
                models = provider.list_models()
                print(f"  models ({len(models)}):")
                for model in models[:50]:
                    print(f"    - {model.id} ({model.tier})")
            except ProviderError as exc:
                print(f"  models: unavailable — {exc}")
                curated = provider.models()
                if curated:
                    print(f"  suggested models: {', '.join(model.id for model in curated)}")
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
