"""Local-first/AI-first routing, capability selection, and budgets."""

from __future__ import annotations

from pathlib import Path

import pytest

from backend.converters.base import (
    ConversionError,
    ConversionOptions,
    ConversionResult,
)
from backend.core.ai import convert_with_routing, redact_payload
from backend.core.probe import sniff
from backend.core.providers.base import ProviderError, ProviderResult


class FakeProvider:
    def __init__(
        self,
        provider_id: str = "fake",
        *,
        tier: str = "unknown",
        supports: bool = True,
        error: Exception | None = None,
    ) -> None:
        self.id = provider_id
        self.label = provider_id
        self.capabilities = frozenset({"text", "vision", "pdf"})
        self.configured_model = f"{provider_id}-model"
        self.default_model = self.configured_model
        self.has_key = True
        self.tier = tier
        self.supports = supports
        self.error = error
        self.calls: list[dict] = []

    def available(self) -> bool:
        return True

    def supports_payload(self, mime: str, extension: str = "", kind: str = "") -> bool:
        return self.supports

    def model_tier(self, model: str) -> str:
        return self.tier

    def convert(self, payload: bytes, mime: str, prompt: str, model: str) -> ProviderResult:
        self.calls.append({"payload": payload, "mime": mime, "prompt": prompt, "model": model})
        if self.error is not None:
            raise self.error
        return ProviderResult(
            markdown="# AI result\n\nTranscribed text.\n",
            provider=self.id,
            model=model,
            usage={"input_tokens": 11, "output_tokens": 7, "total_tokens": 18},
            warnings=["provider warning"],
        )


def config(**ai_overrides) -> dict:
    ai = {
        "enabled": True,
        "default_provider": "fake",
        "fallback": [],
        "daily_request_cap": 40,
        "max_pages_per_job": 8,
        "confirm_before_paid": True,
    }
    ai.update(ai_overrides)
    return {
        "mode": "assisted",
        "ai": ai,
        "providers": {
            "fake": {"enabled": True, "model": "fake-model"},
            "google": {"enabled": True, "model": "gemini-2.5-flash"},
            "ollama": {"enabled": True, "base_url": "http://127.0.0.1:11434", "model": "llava:test"},
        },
        "privacy": {"warn_on_free_tier": True, "redact": []},
    }


def usage_callbacks(counter: dict | None = None):
    return {
        "usage_count": lambda: 0,
        "record_attempt": lambda job_id, provider, model: 1,
        "finish_attempt": lambda *args, **kwargs: counter.update(done=True) if counter is not None else None,
    }


def assisted_options(**overrides) -> ConversionOptions:
    values = {"mode": "assisted"}
    values.update(overrides)
    return ConversionOptions(**values)


def test_local_first_success_never_calls_provider(tmp_path: Path) -> None:
    source = tmp_path / "note.txt"
    source.write_text("hello", encoding="utf-8")
    provider = FakeProvider()

    def local(path, options):
        return ConversionResult(markdown="# Local\n", engine="text")

    result = convert_with_routing(
        source,
        assisted_options(),
        config(),
        local_converter=local,
        providers={"fake": provider},
        **usage_callbacks(),
    )
    assert result.route == "local"
    assert provider.calls == []


def test_local_failure_falls_back_to_capable_ai(tmp_path: Path) -> None:
    source = tmp_path / "scan.png"
    source.write_bytes(b"\x89PNG fake")
    provider = FakeProvider()

    def local(path, options):
        raise ConversionError("OCR is not available.")

    result = convert_with_routing(
        source,
        assisted_options(),
        config(),
        local_converter=local,
        providers={"fake": provider},
        **usage_callbacks(),
    )
    assert result.route == "ai"
    assert result.provider == "fake"
    assert result.input_tokens == 11
    assert provider.calls and "Do not summarize" in provider.calls[0]["prompt"]
    assert any("Local conversion failed" in warning for warning in result.warnings)


def test_keep_local_lock_never_calls_ai(tmp_path: Path) -> None:
    source = tmp_path / "note.txt"
    source.write_text("hello", encoding="utf-8")
    provider = FakeProvider()

    def local(path, options):
        raise ConversionError("local failed")

    with pytest.raises(ConversionError, match="local failed"):
        convert_with_routing(
            source,
            assisted_options(keep_local=True),
            config(),
            local_converter=local,
            providers={"fake": provider},
            **usage_callbacks(),
        )
    assert provider.calls == []


def test_ai_first_skips_local_and_falls_back_when_provider_fails(tmp_path: Path) -> None:
    source = tmp_path / "note.txt"
    source.write_text("hello", encoding="utf-8")
    provider = FakeProvider(error=ProviderError("provider unavailable"))

    def exploding_local(path, options):
        raise AssertionError("local should be skipped on the first attempt")

    def working_local(path, options):
        return ConversionResult(markdown="# Local\n", engine="text")

    # First prove AI-first does not call local when AI succeeds.
    ok_provider = FakeProvider()
    result = convert_with_routing(
        source,
        assisted_options(ai_first=True),
        config(),
        local_converter=exploding_local,
        providers={"fake": ok_provider},
        **usage_callbacks(),
    )
    assert result.route == "ai"
    assert any("AI-first" in warning for warning in result.warnings)

    # Then prove a provider failure still lands on local.
    result = convert_with_routing(
        source,
        assisted_options(ai_first=True),
        config(),
        local_converter=working_local,
        providers={"fake": provider},
        **usage_callbacks(),
    )
    assert result.route == "local"
    assert any("AI-first conversion failed" in warning for warning in result.warnings)


def test_capability_chain_skips_unsupported_provider(tmp_path: Path) -> None:
    source = tmp_path / "note.txt"
    source.write_text("hello", encoding="utf-8")
    unsupported = FakeProvider("google", supports=False)
    supported = FakeProvider("ollama")
    cfg = config(default_provider="google", fallback=["ollama"])

    def local(path, options):
        raise ConversionError("local failed")

    result = convert_with_routing(
        source,
        assisted_options(),
        cfg,
        local_converter=local,
        providers={"google": unsupported, "ollama": supported},
        **usage_callbacks(),
    )
    assert result.provider == "ollama"
    assert unsupported.calls == []
    assert supported.calls


def test_daily_cap_blocks_provider_call(tmp_path: Path) -> None:
    source = tmp_path / "note.txt"
    source.write_text("hello", encoding="utf-8")
    provider = FakeProvider()

    def local(path, options):
        raise ConversionError("local failed")

    with pytest.raises(ConversionError, match="daily AI request cap"):
        convert_with_routing(
            source,
            assisted_options(),
            config(daily_request_cap=40),
            local_converter=local,
            providers={"fake": provider},
            usage_count=lambda: 40,
            record_attempt=lambda *args: 1,
            finish_attempt=lambda *args, **kwargs: None,
        )
    assert provider.calls == []


def test_paid_model_requires_confirmation(tmp_path: Path) -> None:
    source = tmp_path / "note.txt"
    source.write_text("hello", encoding="utf-8")
    provider = FakeProvider(tier="paid")

    def local(path, options):
        raise ConversionError("local failed")

    with pytest.raises(ConversionError, match="paid model"):
        convert_with_routing(
            source,
            assisted_options(),
            config(),
            local_converter=local,
            providers={"fake": provider},
            **usage_callbacks(),
        )
    assert provider.calls == []


def test_free_tier_warning_and_cache_hit_avoids_request(tmp_path: Path) -> None:
    source = tmp_path / "note.txt"
    source.write_text("hello", encoding="utf-8")
    provider = FakeProvider(tier="free")

    def local(path, options):
        raise ConversionError("local failed")

    result = convert_with_routing(
        source,
        assisted_options(),
        config(),
        local_converter=local,
        providers={"fake": provider},
        **usage_callbacks(),
    )
    assert any("free-tier provider" in warning for warning in result.warnings)

    cached_provider = FakeProvider()

    def cache_lookup(provider_id: str, model: str):
        return ConversionResult(
            markdown="# Cached AI\n",
            engine=provider_id,
            method="local",
            route="local",
            provider=provider_id,
            model=model,
        )

    cached = convert_with_routing(
        source,
        assisted_options(),
        config(),
        local_converter=local,
        providers={"fake": cached_provider},
        cache_lookup=cache_lookup,
        **usage_callbacks(),
    )
    assert cached.markdown.startswith("# Cached AI")
    assert cached.method == "cache"
    assert cached_provider.calls == []


def test_redaction_applies_before_provider_call(tmp_path: Path) -> None:
    source = tmp_path / "note.txt"
    source.write_text("token SECRET-123 and public text", encoding="utf-8")
    cfg = config()
    cfg["privacy"]["redact"] = [r"SECRET-\d+"]
    probe = sniff(source)
    assert b"SECRET-123" not in redact_payload(source.read_bytes(), probe, cfg)

    provider = FakeProvider()

    def local(path, options):
        raise ConversionError("local failed")

    result = convert_with_routing(
        source,
        assisted_options(),
        cfg,
        local_converter=local,
        providers={"fake": provider},
        **usage_callbacks(),
    )
    assert result.route == "ai"
    assert b"SECRET-123" not in provider.calls[0]["payload"]
    assert b"[redacted]" in provider.calls[0]["payload"]


def test_local_mode_is_hard_local_even_if_ai_first_was_marked(tmp_path: Path) -> None:
    source = tmp_path / "note.txt"
    source.write_text("hello", encoding="utf-8")
    provider = FakeProvider()

    def local(path, options):
        return ConversionResult(markdown="# Local\n", engine="text")

    cfg = config()
    cfg["mode"] = "local"
    result = convert_with_routing(
        source,
        assisted_options(mode="local", ai_first=True),
        cfg,
        local_converter=local,
        providers={"fake": provider},
        **usage_callbacks(),
    )
    assert result.route == "local"
    assert any("Local mode is active" in warning for warning in result.warnings)
    assert provider.calls == []
