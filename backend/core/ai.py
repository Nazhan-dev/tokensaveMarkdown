"""Local-first / AI-first conversion routing for M3.

Policy, in order:

1. A per-job ``keep_local`` lock never sends a file anywhere.
2. Local mode never makes a network call.
3. AI-first jobs try a capable provider first, then fall back to local.
4. Local-first jobs try the local engine first and call AI only when local
   conversion fails or yields no usable text.
5. Provider choice is capability-aware (PDF/image/audio/video/text), then
   follows the configured default provider and fallbacks.
6. Daily request caps, PDF page caps, paid-model confirmation, free-tier
   warnings, and text redaction are enforced before any provider call.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

from ..converters.base import (
    ConversionError,
    ConversionOptions,
    ConversionResult,
    UnsupportedFormat,
)
from . import history
from .config import read_config
from .normalize import normalize_markdown
from .probe import ProbeResult, sniff
from .providers.base import TRANSCRIPTION_PROMPT, ProviderError, is_text_payload
from .providers.registry import PROVIDER_IDS, build_providers, provider_config
from .router import decide_route
from .tokens import estimate_tokens
from .validate import validate_markdown

try:  # local converter is injected by default at call time to avoid cycles in tests
    from ..converters.registry import convert_file as _registry_convert_file
except Exception:  # pragma: no cover
    _registry_convert_file = None  # type: ignore[assignment]

_SCANNED_MARKERS = (
    "had no text layer",
    "no text layer",
    "needs ocr",
    "were skipped",
    "contains no readable text",
)


def _safe_int(value: Any, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def required_capability(mime: str, extension: str = "", kind: str = "") -> str:
    mime = (mime or "").lower()
    ext = (extension or "").lower()
    if ext == ".pdf" or mime == "application/pdf" or kind == "pdf":
        return "pdf"
    if mime.startswith("image/") or kind == "image":
        return "vision"
    if mime.startswith("audio/") or kind == "audio":
        return "audio"
    if mime.startswith("video/") or kind == "video":
        return "video"
    return "text"


def provider_supports(provider: Any, probe: ProbeResult) -> bool:
    supports = getattr(provider, "supports_payload", None)
    if callable(supports):
        try:
            return bool(supports(probe.mime, probe.extension, probe.kind))
        except TypeError:
            return bool(supports(probe.mime, probe.extension))
    caps = set(getattr(provider, "capabilities", {"text"}) or {"text"})
    needed = required_capability(probe.mime, probe.extension, probe.kind)
    if needed == "text":
        return "text" in caps and is_text_payload(probe.mime, probe.extension)
    return needed in caps


def candidate_providers(
    config: dict,
    probe: ProbeResult,
    options: ConversionOptions,
    providers: dict[str, Any] | None = None,
) -> list[Any]:
    built = providers or build_providers(config)
    ai = config.get("ai") or {}

    sequence: list[str] = []
    explicit = (options.provider or "").strip().lower()
    if explicit:
        sequence = [explicit]
    else:
        ordered = [str(ai.get("default_provider") or "google")]
        fallback = ai.get("fallback") or []
        if isinstance(fallback, list):
            ordered.extend(str(item) for item in fallback)
        ordered.extend(PROVIDER_IDS)
        for item in ordered:
            if item not in sequence:
                sequence.append(item)

    result: list[Any] = []
    for provider_id in sequence:
        provider = built.get(provider_id)
        if provider is None:
            continue
        raw = provider_config(config, provider_id)
        # Production config always carries enabled flags. Injected test doubles
        # may omit provider config entirely; treat the injected double as enabled
        # only when there is no explicit provider section for it.
        configured_section = (config.get("providers") or {}).get(provider_id)
        if configured_section is not None and not raw.get("enabled", False):
            continue
        available = getattr(provider, "available", None)
        if callable(available) and not available():
            continue
        if not provider_supports(provider, probe):
            continue
        result.append(provider)
    return result


def redact_payload(payload: bytes, probe: ProbeResult, config: dict) -> bytes:
    patterns = ((config.get("privacy") or {}).get("redact") or [])
    if not patterns or not probe.is_text:
        return payload
    try:
        text = payload.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            text = payload.decode("cp1252")
        except UnicodeDecodeError:
            return payload
    changed = text
    for pattern in patterns:
        if not isinstance(pattern, str) or not pattern:
            continue
        try:
            changed = re.sub(pattern, "[redacted]", changed)
        except re.error:
            continue
    return changed.encode("utf-8") if changed != text else payload


def _pdf_page_count(path: Path) -> int:
    try:
        import pdfplumber

        with pdfplumber.open(str(path)) as document:
            return len(document.pages)
    except Exception:  # noqa: BLE001 - page cap is best-effort when the file is unreadable
        return 0


def _local_needs_ai(result: ConversionResult) -> bool:
    if not (result.markdown or "").strip():
        return True
    warnings = " ".join(result.warnings or []).lower()
    return any(marker in warnings for marker in _SCANNED_MARKERS)


def _short(text: str, limit: int = 240) -> str:
    cleaned = " ".join(str(text).split())
    return cleaned[:limit] + ("…" if len(cleaned) > limit else "")


def _title_from_markdown(markdown: str, fallback: str) -> str:
    match = re.search(r"^#{1,6}\s+(.+?)\s*$", markdown or "", re.MULTILINE)
    return match.group(1).strip() if match else fallback


def _finish_attempt(callback, attempt_id: int, status: str, usage: dict | None) -> None:
    if callback is None or not attempt_id:
        return
    input_tokens = (usage or {}).get("input_tokens") if isinstance(usage, dict) else None
    output_tokens = (usage or {}).get("output_tokens") if isinstance(usage, dict) else None
    try:
        callback(
            attempt_id,
            status=status,
            input_tokens=input_tokens if isinstance(input_tokens, int) else None,
            output_tokens=output_tokens if isinstance(output_tokens, int) else None,
        )
    except TypeError:
        callback(attempt_id, status)


def convert_with_routing(
    path: Path,
    options: ConversionOptions | None = None,
    config: dict | None = None,
    *,
    local_converter: Callable[..., ConversionResult] | None = None,
    providers: dict[str, Any] | None = None,
    usage_count: Callable[[], int] | None = None,
    record_attempt: Callable[..., int] | None = None,
    finish_attempt: Callable[..., None] | None = None,
    cache_lookup: Callable[[str, str], ConversionResult | None] | None = None,
    cache_store: Callable[[ConversionResult], None] | None = None,
    job_id: str | None = None,
) -> ConversionResult:
    """Convert ``path`` according to mode, locks, capabilities, and budgets."""
    options = options or ConversionOptions()
    config = config or read_config()
    path = Path(path)
    probe = sniff(path)
    local_convert = local_converter or _registry_convert_file
    if local_convert is None:  # pragma: no cover
        raise ConversionError("No local converter is available.")

    ai_config = config.get("ai") or {}
    privacy = config.get("privacy") or {}
    effective_mode = options.mode or config.get("mode", "local")
    assisted = effective_mode == "assisted" and (
        bool(ai_config.get("enabled", False)) or options.ai_first or bool(options.provider)
    )
    decision = decide_route(
        probe,
        {**config, "mode": "assisted" if assisted else "local", "ai": {**ai_config, "enabled": assisted}},
        options,
    )

    def try_local() -> ConversionResult:
        result = local_convert(path, options)
        result.route = "local"
        result.method = getattr(result, "method", "local") or "local"
        return result

    def local_with_note(note: str) -> ConversionResult:
        result = try_local()
        if note and note not in result.warnings:
            result.warnings.append(note)
        return result

    if decision.method == "local_only" or options.keep_local:
        if options.ai_first and not options.keep_local:
            return local_with_note("AI-first was requested, but Local mode is active; converted locally.")
        return try_local()

    def try_ai(local_error: Exception | None, local_result: ConversionResult | None) -> ConversionResult:
        candidates = candidate_providers(config, probe, options, providers)
        if not candidates:
            detail = (
                f"AI fallback unavailable for {probe.extension or probe.kind}: "
                "no enabled provider is configured for this file type. Add a key/model in Settings."
            )
            if local_result is not None:
                local_result.warnings.append(detail)
                return local_result
            if isinstance(local_error, UnsupportedFormat):
                raise UnsupportedFormat(f"{local_error} {detail}")
            if local_error is not None:
                raise ConversionError(f"{_short(str(local_error))} {detail}")
            raise ConversionError(detail)

        try:
            raw_payload = path.read_bytes()
        except OSError as exc:
            raise ConversionError(f"Could not read the source file: {exc}") from exc
        payload = redact_payload(raw_payload, probe, config)

        max_ai_bytes = max(1, _safe_int(options.max_file_mb, 50)) * 1024 * 1024
        daily_cap = _safe_int(ai_config.get("daily_request_cap"), 40)
        max_pages = _safe_int(ai_config.get("max_pages_per_job"), 8)
        confirm_paid = bool(ai_config.get("confirm_before_paid", True))
        warn_free = bool(privacy.get("warn_on_free_tier", True))
        record = record_attempt or history.record_ai_attempt
        finish = finish_attempt or history.finish_ai_attempt
        count_requests = usage_count or history.ai_requests_today

        failures: list[str] = []
        is_pdf = probe.extension == ".pdf" or probe.mime == "application/pdf"
        page_count = _pdf_page_count(path) if is_pdf else 0

        for index, provider in enumerate(candidates):
            provider_id = str(getattr(provider, "id", "provider"))
            if options.provider and str(options.provider).lower() == provider_id and options.model:
                model = options.model
            elif options.model and not options.provider and index == 0:
                model = options.model
            else:
                model = str(
                    getattr(provider, "configured_model", "")
                    or getattr(provider, "default_model", "")
                    or ""
                )
            if not model:
                failures.append(f"{provider_id}: no model configured")
                continue

            if cache_lookup is not None:
                try:
                    cached = cache_lookup(provider_id, model)
                except Exception:  # noqa: BLE001 - cache must never block conversion
                    cached = None
                if cached is not None:
                    cached.route = "ai"
                    cached.method = "cache"
                    cached.provider = provider_id
                    cached.model = model
                    prompt_note = "Reused a cached AI conversion; no provider request was made."
                    if prompt_note not in cached.warnings:
                        cached.warnings.append(prompt_note)
                    return cached

            tier = "unknown"
            tier_fn = getattr(provider, "model_tier", None)
            if callable(tier_fn):
                try:
                    tier = str(tier_fn(model) or "unknown")
                except Exception:  # noqa: BLE001
                    tier = "unknown"

            if confirm_paid and tier == "paid" and not (options.ai_first or options.confirmed_paid):
                failures.append(
                    f"{provider_id}/{model} is a paid model and this job did not confirm paid use; "
                    "mark it AI-first or disable 'Confirm before paid models'."
                )
                continue
            if len(payload) > max_ai_bytes:
                failures.append(f"{provider_id}: file exceeds the {options.max_file_mb} MB AI size limit")
                continue
            if is_pdf and page_count > max_pages:
                failures.append(
                    f"{provider_id}: PDF has {page_count} pages, above the AI per-job cap of {max_pages}"
                )
                continue
            try:
                used_today = int(count_requests())
            except Exception:  # noqa: BLE001 - usage ledger failure should not send costs blindly
                failures.append(f"{provider_id}: daily AI usage could not be verified; request blocked")
                continue
            if used_today >= daily_cap:
                failures.append(
                    f"daily AI request cap reached ({used_today}/{daily_cap}); "
                    "adjust ai.daily_request_cap in Settings to continue"
                )
                break

            prompt = TRANSCRIPTION_PROMPT + f"\nSource filename: {path.name}\n"
            effective_mime = probe.mime
            if effective_mime == "application/octet-stream" and is_text_payload(probe.mime, probe.extension):
                effective_mime = "text/plain"
            attempt_id = 0
            try:
                attempt_id = int(record(job_id, provider_id, model) or 0)
            except Exception:  # noqa: BLE001 - a ledger write failure blocks paid/network calls
                failures.append(f"{provider_id}: daily AI usage could not be recorded; request blocked")
                continue

            try:
                provider_result = provider.convert(payload, effective_mime, prompt, model)
            except ProviderError as exc:
                _finish_attempt(finish, attempt_id, "error", None)
                failures.append(f"{provider_id}/{model}: {_short(str(exc))}")
                continue
            except Exception as exc:  # noqa: BLE001 - try the next provider, then local
                _finish_attempt(finish, attempt_id, "error", None)
                failures.append(f"{provider_id}/{model}: {_short(str(exc))}")
                continue

            usage = provider_result.usage if isinstance(provider_result.usage, dict) else None
            _finish_attempt(finish, attempt_id, "done", usage)
            markdown = normalize_markdown((provider_result.markdown or "").strip() + "\n")
            if not markdown.strip():
                failures.append(f"{provider_id}/{model}: provider returned no text")
                continue

            warnings: list[str] = []
            for warning in provider_result.warnings or []:
                if warning not in warnings:
                    warnings.append(str(warning))
            if tier == "free" and warn_free:
                warnings.append(
                    "Sent to a free-tier provider; content may be logged by the provider. "
                    "Use Local mode or Keep local for sensitive files."
                )
            if options.ai_first:
                warnings.append("AI-first conversion was requested for this job.")
            elif local_error is not None:
                warnings.append(f"Local conversion failed ({_short(str(local_error), 160)}); used AI fallback.")
            elif local_result is not None:
                warnings.append("Local conversion produced no usable text; used AI fallback.")
            for warning in validate_markdown(markdown):
                if warning not in warnings:
                    warnings.append(warning)

            input_tokens = usage.get("input_tokens") if usage else None
            output_tokens = usage.get("output_tokens") if usage else None
            result = ConversionResult(
                markdown=markdown,
                engine=provider_id,
                method="ai",
                title=_title_from_markdown(
                    markdown,
                    str((local_result.title if local_result else None) or path.stem),
                ),
                warnings=warnings,
                source_tokens=input_tokens
                if isinstance(input_tokens, int)
                else estimate_tokens(payload.decode("utf-8", errors="ignore")),
                markdown_tokens=output_tokens if isinstance(output_tokens, int) else estimate_tokens(markdown),
                route="ai",
                provider=provider_id,
                model=model,
                input_tokens=input_tokens if isinstance(input_tokens, int) else None,
                output_tokens=output_tokens if isinstance(output_tokens, int) else None,
                ai_requests=1,
            )
            if cache_store is not None:
                try:
                    cache_store(result)
                except Exception:  # noqa: BLE001 - caching is best-effort
                    pass
            return result

        failure_text = "; ".join(failures) if failures else "no capable provider completed the conversion"
        detail = f"AI conversion unavailable: {failure_text}"
        if local_result is not None:
            if detail not in local_result.warnings:
                local_result.warnings.append(detail)
            return local_result
        if isinstance(local_error, UnsupportedFormat):
            raise UnsupportedFormat(f"{local_error} {detail}.")
        if local_error is not None:
            raise ConversionError(f"{_short(str(local_error))} {detail}.")
        raise ConversionError(detail)

    if decision.method == "ai_first":
        try:
            return try_ai(None, None)
        except (ConversionError, UnsupportedFormat, ProviderError) as ai_error:
            try:
                result = try_local()
            except Exception as local_error:  # noqa: BLE001 - surface both failures
                if isinstance(local_error, UnsupportedFormat):
                    raise UnsupportedFormat(f"AI conversion failed ({_short(str(ai_error))}); local conversion also failed: {local_error}") from local_error
                raise ConversionError(
                    f"AI conversion failed ({_short(str(ai_error))}); local conversion also failed: {_short(str(local_error))}"
                ) from local_error
            note = f"AI-first conversion failed ({_short(str(ai_error), 200)}); used local conversion instead."
            if note not in result.warnings:
                result.warnings.append(note)
            return result

    # Local-first: local success is free and private, so keep it unless unusable.
    try:
        local_result = try_local()
    except Exception as local_error:  # noqa: BLE001 - AI may still save this job
        return try_ai(local_error, None)
    if not _local_needs_ai(local_result):
        return local_result
    return try_ai(None, local_result)
