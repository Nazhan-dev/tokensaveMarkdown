"""OpenAI-compatible adapter — implemented in M3.

Covers OpenRouter, Groq, Together, LM Studio, vLLM, and Ollama's
OpenAI-compatible endpoint through a single base-URL setting.
"""

from __future__ import annotations

from .base import ModelInfo, ProviderResult


class OpenAICompatibleProvider:
    id = "openai_compatible"
    label = "OpenAI-compatible"
    capabilities = frozenset({"text"})

    def available(self) -> bool:
        return False

    def test_key(self) -> tuple[bool, str]:
        return False, "OpenAI-compatible provider integration ships in M3."

    def models(self) -> list[ModelInfo]:
        return []

    def convert(
        self,
        payload: bytes,
        mime: str,
        prompt: str,
        model: str,
    ) -> ProviderResult:
        raise NotImplementedError("OpenAI-compatible conversion ships in M3.")
