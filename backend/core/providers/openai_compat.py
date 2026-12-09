"""OpenAI-compatible chat completions adapter.

One base-URL setting covers OpenAI, OpenRouter, Groq, Together, LM Studio,
vLLM, and similar services. Remote endpoints need the user's key from the OS
keychain; loopback endpoints may work without one.
"""

from __future__ import annotations

from urllib.parse import urlparse

from .base import (
    HttpProviderMixin,
    ModelInfo,
    ProviderError,
    ProviderResult,
    clean_model_markdown,
    data_uri,
    is_text_payload,
)


def _is_local_base(base_url: str) -> bool:
    try:
        host = (urlparse(base_url).hostname or "").lower()
    except ValueError:
        return False
    return host in {"localhost", "127.0.0.1", "::1"} or host.endswith(".local")


class OpenAICompatibleProvider(HttpProviderMixin):
    id = "openai_compatible"
    label = "OpenAI-compatible"
    capabilities = frozenset({"text", "vision"})
    default_model = ""
    requires_key = True

    def available(self) -> bool:
        if not self.base_url or not (self.configured_model or self.default_model):
            return False
        return self.has_key or _is_local_base(self.base_url)

    def supports_payload(self, mime: str, extension: str = "", kind: str = "") -> bool:
        mime = (mime or "").lower()
        if mime.startswith("image/"):
            return "vision" in self.capabilities
        return is_text_payload(mime, extension)

    def model_tier(self, model: str) -> str:
        return "unknown"

    def models(self) -> list[ModelInfo]:
        return []

    def list_models(self) -> list[ModelInfo]:
        if not self.base_url:
            raise ProviderError("OpenAI-compatible base URL is not configured.")
        payload = self._request_json("GET", "/models")
        models: list[ModelInfo] = []
        for item in payload.get("data") or []:
            if not isinstance(item, dict):
                continue
            model_id = str(item.get("id") or "")
            if not model_id:
                continue
            context = item.get("context_length") or item.get("context") or item.get("max_context_length")
            models.append(
                ModelInfo(
                    id=model_id,
                    label=model_id,
                    provider=self.id,
                    context=context if isinstance(context, int) else None,
                    capabilities=frozenset({"text", "vision"}),
                    tier="unknown",
                )
            )
        return models

    def test_key(self) -> tuple[bool, str]:
        if not self.base_url:
            return False, "Base URL is not configured. Add the endpoint URL, then test again."
        if not self.has_key and not _is_local_base(self.base_url):
            return False, "No API key is saved for this provider."
        try:
            models = self.list_models()
        except ProviderError as exc:
            return False, str(exc)
        return True, f"Endpoint responded with {len(models)} model(s)."

    def convert(
        self,
        payload: bytes,
        mime: str,
        prompt: str,
        model: str,
    ) -> ProviderResult:
        if not self.base_url:
            raise ProviderError("OpenAI-compatible base URL is not configured.")
        if self.has_key is False and not _is_local_base(self.base_url):
            raise ProviderError("No API key is saved for this provider.")
        if not self.supports_payload(mime):
            raise ProviderError(f"This OpenAI-compatible endpoint/model cannot ingest {mime or 'this file type'}.")
        chosen = self._require_model(model)

        if is_text_payload(mime):
            user_content: list[dict] = [
                {"type": "text", "text": prompt},
                {"type": "text", "text": payload.decode("utf-8", errors="replace")},
            ]
        elif (mime or "").lower().startswith("image/"):
            user_content = [
                {"type": "text", "text": prompt},
                {"type": "image_url", "image_url": {"url": data_uri(payload, mime)}},
            ]
        else:  # pragma: no cover - guarded by supports_payload
            raise ProviderError(f"Unsupported file type for chat completions: {mime}")

        body = {
            "model": chosen,
            "messages": [
                {"role": "system", "content": prompt},
                {"role": "user", "content": user_content},
            ],
            "temperature": 0,
        }
        result = self._request_json("POST", "/chat/completions", json_body=body)

        text = ""
        choices = result.get("choices") or []
        if choices and isinstance(choices[0], dict):
            message = choices[0].get("message") or {}
            content = message.get("content")
            if isinstance(content, str):
                text = content
            elif isinstance(content, list):
                pieces = []
                for part in content:
                    if isinstance(part, dict) and isinstance(part.get("text"), str):
                        pieces.append(part["text"])
                    elif isinstance(part, str):
                        pieces.append(part)
                text = "\n".join(pieces)

        markdown = clean_model_markdown(text)
        if not markdown.strip():
            raise ProviderError("The provider returned no readable text for this file.")

        usage_raw = result.get("usage") or {}
        usage = None
        if isinstance(usage_raw, dict) and usage_raw:
            usage = {
                "input_tokens": usage_raw.get("prompt_tokens"),
                "output_tokens": usage_raw.get("completion_tokens"),
                "total_tokens": usage_raw.get("total_tokens"),
            }
        return ProviderResult(
            markdown=markdown,
            provider=self.id,
            model=chosen,
            usage=usage,
            warnings=["Transcribed with AI; review names, numbers, and tables before relying on it."],
        )
