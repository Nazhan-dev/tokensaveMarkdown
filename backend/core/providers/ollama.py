"""Local Ollama adapter (native chat API, no key required)."""

from __future__ import annotations

import base64

from .base import (
    HttpProviderMixin,
    ModelInfo,
    ProviderError,
    ProviderResult,
    clean_model_markdown,
    is_text_payload,
)

DEFAULT_BASE = "http://127.0.0.1:11434"


class OllamaProvider(HttpProviderMixin):
    id = "ollama"
    label = "Ollama (local)"
    capabilities = frozenset({"text", "vision"})
    default_model = ""
    requires_key = False

    def __init__(self, *args, **kwargs) -> None:
        kwargs.setdefault("base_url", DEFAULT_BASE)
        super().__init__(*args, **kwargs)

    def available(self) -> bool:
        return bool(self.base_url and (self.configured_model or self.default_model))

    def supports_payload(self, mime: str, extension: str = "", kind: str = "") -> bool:
        mime = (mime or "").lower()
        if mime.startswith("image/"):
            return True
        return is_text_payload(mime, extension)

    def model_tier(self, model: str) -> str:
        return "local"

    def models(self) -> list[ModelInfo]:
        return []

    def list_models(self) -> list[ModelInfo]:
        payload = self._request_json("GET", "/api/tags")
        models: list[ModelInfo] = []
        for item in payload.get("models") or []:
            if not isinstance(item, dict):
                continue
            model_id = str(item.get("name") or item.get("model") or "")
            if not model_id:
                continue
            models.append(
                ModelInfo(
                    id=model_id,
                    label=model_id,
                    provider=self.id,
                    capabilities=frozenset({"text", "vision"}),
                    tier="local",
                )
            )
        return models

    def test_key(self) -> tuple[bool, str]:
        if not self.base_url:
            return False, "Ollama base URL is not configured."
        try:
            models = self.list_models()
        except ProviderError as exc:
            return False, str(exc)
        return True, f"Ollama responded with {len(models)} local model(s)."

    def convert(
        self,
        payload: bytes,
        mime: str,
        prompt: str,
        model: str,
    ) -> ProviderResult:
        if not self.supports_payload(mime):
            raise ProviderError(f"Ollama vision/text models cannot ingest {mime or 'this file type'} directly.")
        chosen = self._require_model(model)

        user: dict = {"role": "user", "content": ""}
        if is_text_payload(mime):
            user["content"] = payload.decode("utf-8", errors="replace")
        elif (mime or "").lower().startswith("image/"):
            user["images"] = [base64.b64encode(payload).decode("ascii")]

        body = {
            "model": chosen,
            "stream": False,
            "messages": [
                {"role": "system", "content": prompt},
                user,
            ],
            "options": {"temperature": 0},
        }
        result = self._request_json("POST", "/api/chat", json_body=body)
        message = result.get("message") or {}
        markdown = clean_model_markdown(str(message.get("content") or ""))
        if not markdown.strip():
            raise ProviderError("Ollama returned no readable text for this file.")

        usage = {
            "input_tokens": result.get("prompt_eval_count"),
            "output_tokens": result.get("eval_count"),
            "total_tokens": None,
        }
        if usage["input_tokens"] is None and usage["output_tokens"] is None:
            usage = None
        return ProviderResult(
            markdown=markdown,
            provider=self.id,
            model=chosen,
            usage=usage,
            warnings=["Transcribed with a local AI model; review names, numbers, and tables before relying on it."],
        )
