"""Google Gemini adapter — implemented in M3."""

from __future__ import annotations

from .base import ModelInfo, ProviderResult


class GeminiProvider:
    id = "google"
    label = "Google Gemini"
    capabilities = frozenset({"text", "vision", "pdf", "audio", "video"})

    def available(self) -> bool:
        return False

    def test_key(self) -> tuple[bool, str]:
        return False, "Gemini provider integration ships in M3."

    def models(self) -> list[ModelInfo]:
        return []

    def convert(
        self,
        payload: bytes,
        mime: str,
        prompt: str,
        model: str,
    ) -> ProviderResult:
        raise NotImplementedError("Gemini conversion ships in M3.")
