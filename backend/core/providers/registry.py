"""Provider registry. Adapters register themselves in M3."""

from __future__ import annotations

from .base import Provider

_PROVIDERS: dict[str, Provider] = {}


def register(provider: Provider) -> None:
    _PROVIDERS[provider.id] = provider


def get(provider_id: str) -> Provider | None:
    return _PROVIDERS.get(provider_id)


def all_providers() -> list[Provider]:
    return list(_PROVIDERS.values())
