"""BYOK provider adapters and registry behaviour (mocked HTTP)."""

from __future__ import annotations

import base64
import json

import httpx
import pytest

from backend.core.providers.base import ProviderError, clean_model_markdown
from backend.core.providers.gemini import GeminiProvider
from backend.core.providers.ollama import OllamaProvider
from backend.core.providers.openai_compat import OpenAICompatibleProvider
from backend.core.providers.registry import build_providers, provider_status


def test_gemini_convert_sends_pdf_inline_and_parses_usage() -> None:
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["header"] = request.headers.get("x-goog-api-key")
        seen["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "candidates": [{"content": {"parts": [{"text": "```markdown\n# Scanned\n\nHello.\n```"}]}}],
                "usageMetadata": {
                    "promptTokenCount": 12,
                    "candidatesTokenCount": 4,
                    "totalTokenCount": 16,
                },
            },
        )

    provider = GeminiProvider(
        api_key="gemini-secret-key",
        transport=httpx.MockTransport(handler),
    )
    result = provider.convert(b"%PDF-fake", "application/pdf", "Transcribe", "gemini-2.5-flash")

    assert seen["url"].endswith("/v1beta/models/gemini-2.5-flash:generateContent")
    assert seen["header"] == "gemini-secret-key"
    parts = seen["body"]["contents"][0]["parts"]
    assert parts[0]["text"] == "Transcribe"
    assert parts[1]["inline_data"]["mime_type"] == "application/pdf"
    assert base64.b64decode(parts[1]["inline_data"]["data"]) == b"%PDF-fake"
    assert result.markdown == "# Scanned\n\nHello.\n"
    assert result.usage == {"input_tokens": 12, "output_tokens": 4, "total_tokens": 16}
    assert "gemini-secret-key" not in repr(result)


def test_gemini_models_and_error_scrubbing() -> None:
    def ok_handler(request: httpx.Request) -> httpx.Response:
        assert request.headers.get("x-goog-api-key") == "gemini-secret-key"
        return httpx.Response(
            200,
            json={
                "models": [
                    {
                        "name": "models/gemini-test-flash",
                        "displayName": "Gemini Test Flash",
                        "inputTokenLimit": 100000,
                        "supportedGenerationMethods": ["generateContent"],
                    },
                    {
                        "name": "models/embedding-only",
                        "supportedGenerationMethods": ["embedContent"],
                    },
                ]
            },
        )

    provider = GeminiProvider(api_key="gemini-secret-key", transport=httpx.MockTransport(ok_handler))
    models = provider.list_models()
    assert [model.id for model in models] == ["gemini-test-flash"]
    assert models[0].tier == "free"
    ok, detail = provider.test_key()
    assert ok and "1 model" in detail

    def bad_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": {"message": "bad key gemini-secret-key"}})

    bad = GeminiProvider(api_key="gemini-secret-key", transport=httpx.MockTransport(bad_handler))
    with pytest.raises(ProviderError) as caught:
        bad.list_models()
    assert "gemini-secret-key" not in str(caught.value)
    assert "[redacted]" in str(caught.value)


def test_openai_compatible_text_image_and_models() -> None:
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen.setdefault("paths", []).append(request.url.path)
        if request.url.path.endswith("/models"):
            return httpx.Response(200, json={"data": [{"id": "vision-model", "context_length": 8192}]})
        seen["body"] = json.loads(request.content)
        seen["auth"] = request.headers.get("authorization")
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": "# Heading\n\nFrom chat."}}],
                "usage": {"prompt_tokens": 9, "completion_tokens": 5, "total_tokens": 14},
            },
        )

    provider = OpenAICompatibleProvider(
        api_key="oai-secret",
        base_url="https://example.test/v1",
        model="vision-model",
        transport=httpx.MockTransport(handler),
    )
    models = provider.list_models()
    assert models[0].id == "vision-model"

    text_result = provider.convert(b"hello world", "text/plain", "Transcribe", "")
    user = seen["body"]["messages"][1]["content"]
    assert seen["body"]["model"] == "vision-model"
    assert seen["auth"] == "Bearer oai-secret"
    assert user[1]["text"] == "hello world"
    assert text_result.markdown.startswith("# Heading")

    image_result = provider.convert(b"pngbytes", "image/png", "Transcribe", "")
    user = seen["body"]["messages"][1]["content"]
    assert user[1]["image_url"]["url"].startswith("data:image/png;base64,")
    assert image_result.usage["input_tokens"] == 9


def test_openai_compatible_rejects_pdf_before_network() -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(200, json={})

    provider = OpenAICompatibleProvider(
        api_key="oai-secret",
        base_url="https://example.test/v1",
        model="vision-model",
        transport=httpx.MockTransport(handler),
    )
    with pytest.raises(ProviderError, match="cannot ingest"):
        provider.convert(b"%PDF", "application/pdf", "Transcribe", "")
    assert calls == 0


def test_ollama_tags_and_image_chat() -> None:
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/api/tags"):
            return httpx.Response(200, json={"models": [{"name": "llava:test"}]})
        seen["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "message": {"content": "Local OCR text"},
                "prompt_eval_count": 20,
                "eval_count": 3,
            },
        )

    provider = OllamaProvider(
        base_url="http://127.0.0.1:11434",
        model="llava:test",
        transport=httpx.MockTransport(handler),
    )
    assert provider.available()
    assert provider.test_key()[0] is True
    result = provider.convert(b"img", "image/png", "Transcribe", "")
    assert seen["body"]["messages"][1]["images"] == [base64.b64encode(b"img").decode("ascii")]
    assert result.markdown == "Local OCR text\n"
    assert result.usage == {"input_tokens": 20, "output_tokens": 3, "total_tokens": None}


def test_registry_reads_keys_without_leaking_them(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "backend.core.keychain.get_api_key",
        lambda provider_id: "top-secret-value" if provider_id == "google" else None,
    )
    config = {
        "providers": {
            "google": {"enabled": True, "model": "gemini-2.5-flash"},
            "openai_compatible": {"enabled": False, "base_url": "https://example.test/v1", "model": "m"},
            "ollama": {"enabled": True, "base_url": "http://127.0.0.1:11434", "model": "llava:test"},
        }
    }

    providers = build_providers(config)
    assert providers["google"].available()
    assert providers["ollama"].available()
    assert not providers["openai_compatible"].available()

    status = provider_status(config, providers)
    encoded = json.dumps(status)
    assert "top-secret-value" not in encoded
    google = next(item for item in status if item["id"] == "google")
    assert google["has_key"] is True
    assert google["configured"] is True


def test_clean_model_markdown_unwraps_only_plain_fences() -> None:
    assert clean_model_markdown("```markdown\n# Hi\n```") == "# Hi\n"
    assert clean_model_markdown("```python\nprint(1)\n```") == "```python\nprint(1)\n```\n"
