"""Provider construction and safe status reporting.

Providers are built from non-secret config plus keys read from the OS keychain.
Status payloads expose only booleans and configured model/base values — never
key material.
"""

from __future__ import annotations

from typing import Any

from .. import keychain
from .base import Provider
from .gemini import API_BASE, DEFAULT_MODEL, GeminiProvider
from .ollama import DEFAULT_BASE, OllamaProvider
from .openai_compat import OpenAICompatibleProvider

PROVIDER_IDS = ("google", "openai_compatible", "ollama")

_CATALOG: dict[str, dict[str, Any]] = {
    "google": {
        "label": "Google Gemini",
        "description": "Gemini API with your own Google AI Studio key. Handles PDF, images, audio, and video.",
        "requires_key": True,
        "default_base_url": API_BASE,
        "default_model": DEFAULT_MODEL,
        "capabilities": ["text", "vision", "pdf", "audio", "video"],
        "key_supported": True,
    },
    "openai_compatible": {
        "label": "OpenAI-compatible",
        "description": "OpenAI, OpenRouter, Groq, LM Studio, vLLM, or another chat-completions endpoint.",
        "requires_key": True,
        "default_base_url": "",
        "default_model": "",
        "capabilities": ["text", "vision"],
        "key_supported": True,
    },
    "ollama": {
        "label": "Ollama (local)",
        "description": "A model running on this machine through Ollama. Files stay local except for the model call itself.",
        "requires_key": False,
        "default_base_url": DEFAULT_BASE,
        "default_model": "",
        "capabilities": ["text", "vision"],
        "key_supported": True,
    },
}

_CLASSES = {
    "google": GeminiProvider,
    "openai_compatible": OpenAICompatibleProvider,
    "ollama": OllamaProvider,
}


def _safe_key(provider_id: str) -> str | None:
    try:
        return keychain.get_api_key(provider_id)
    except Exception:  # noqa: BLE001 - a broken keychain must not crash status/routing
        return None


def provider_config(config: dict, provider_id: str) -> dict:
    providers = config.get("providers") or {}
    raw = providers.get(provider_id) or {}
    return raw if isinstance(raw, dict) else {}


def build_provider(provider_id: str, config: dict, *, transport=None) -> Provider | None:
    cls = _CLASSES.get(provider_id)
    if cls is None:
        return None
    raw = provider_config(config, provider_id)
    catalog = _CATALOG[provider_id]
    return cls(
        api_key=_safe_key(provider_id),
        base_url=str(raw.get("base_url") or catalog["default_base_url"]),
        model=str(raw.get("model") or catalog["default_model"]),
        transport=transport,
    )


def build_providers(config: dict, *, transport=None) -> dict[str, Provider]:
    return {provider_id: build_provider(provider_id, config, transport=transport) for provider_id in PROVIDER_IDS}  # type: ignore[misc]


def provider_status(config: dict, providers: dict[str, Provider] | None = None) -> list[dict[str, Any]]:
    built = providers or build_providers(config)
    statuses: list[dict[str, Any]] = []
    for provider_id in PROVIDER_IDS:
        provider = built.get(provider_id)
        catalog = _CATALOG[provider_id]
        raw = provider_config(config, provider_id)
        curated = provider.models() if provider is not None else []
        statuses.append(
            {
                "id": provider_id,
                "label": catalog["label"],
                "description": catalog["description"],
                "capabilities": list(catalog["capabilities"]),
                "requires_key": bool(catalog["requires_key"]),
                "key_supported": bool(catalog["key_supported"]),
                "enabled": bool(raw.get("enabled", False)),
                "configured": bool(provider.available()) if provider is not None else False,
                "has_key": bool(getattr(provider, "has_key", False)),
                "model": str(raw.get("model") or catalog["default_model"] or ""),
                "base_url": str(raw.get("base_url") or catalog["default_base_url"] or ""),
                "models": [
                    {
                        "id": model.id,
                        "label": model.label,
                        "context": model.context,
                        "capabilities": sorted(model.capabilities),
                        "tier": model.tier,
                    }
                    for model in curated
                ],
            }
        )
    return statuses


def ai_ready(config: dict, providers: dict[str, Provider] | None = None) -> bool:
    ai = config.get("ai") or {}
    if config.get("mode") != "assisted" or not ai.get("enabled", False):
        return False
    built = providers or build_providers(config)
    for provider_id in PROVIDER_IDS:
        raw = provider_config(config, provider_id)
        provider = built.get(provider_id)
        if raw.get("enabled", False) and provider is not None and provider.available():
            return True
    return False


# Compatibility helpers for older callers/tests. Real configured instances are
# built through ``build_provider`` so keys come from the keychain at call time.
_PROVIDERS: dict[str, Provider] = {}


def register(provider: Provider) -> None:
    _PROVIDERS[provider.id] = provider


def get(provider_id: str) -> Provider | None:
    """Return a configured provider for the current saved config, if known."""
    from ..config import read_config

    if provider_id in _PROVIDERS:
        return _PROVIDERS[provider_id]
    return build_provider(provider_id, read_config())


def all_providers() -> list[Provider]:
    from ..config import read_config

    return list(build_providers(read_config()).values())
