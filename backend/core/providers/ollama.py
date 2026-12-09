"""Ollama adapter — implemented in M3."""

from __future__ import annotations

from .base import ModelInfo, ProviderResult


class OllamaProvider:
    id = "ollama"
    label = "Ollama (local)"
    capabilities = frozenset({"text"})

    def available(self) -> bool:
        return False

    def test_key(self) -> tuple[bool, str]:
        return False, "Ollama integration ships in M3."

    def models(self) -> list[ModelInfo]:
        return []

    def convert(
        self,
        payload: bytes,
        mime: str,
        prompt: str,
        model: str,
    ) -> ProviderResult:
        raise NotImplementedError("Ollama conversion ships in M3.")
