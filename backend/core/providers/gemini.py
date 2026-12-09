"""Google Gemini adapter.

Uses the AI Studio REST API with the user's own key in the ``x-goog-api-key``
header. Keys are supplied by the registry from the OS keychain and are never
put in URLs, logs, config, or error messages.
"""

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

API_BASE = "https://generativelanguage.googleapis.com"
DEFAULT_MODEL = "gemini-2.5-flash"

_CURATED = (
    ModelInfo(
        id="gemini-2.5-flash",
        label="Gemini 2.5 Flash",
        provider="google",
        capabilities=frozenset({"text", "vision", "pdf", "audio", "video"}),
        tier="free",
    ),
    ModelInfo(
        id="gemini-2.5-pro",
        label="Gemini 2.5 Pro",
        provider="google",
        capabilities=frozenset({"text", "vision", "pdf", "audio", "video"}),
        tier="paid",
    ),
    ModelInfo(
        id="gemini-2.0-flash",
        label="Gemini 2.0 Flash",
        provider="google",
        capabilities=frozenset({"text", "vision", "pdf", "audio", "video"}),
        tier="free",
    ),
)


class GeminiProvider(HttpProviderMixin):
    id = "google"
    label = "Google Gemini"
    capabilities = frozenset({"text", "vision", "pdf", "audio", "video"})
    default_model = DEFAULT_MODEL
    requires_key = True

    def __init__(self, *args, **kwargs) -> None:
        kwargs.setdefault("base_url", API_BASE)
        super().__init__(*args, **kwargs)

    def available(self) -> bool:
        return bool(self._api_key.strip())

    def supports_payload(self, mime: str, extension: str = "", kind: str = "") -> bool:
        mime = (mime or "").lower()
        ext = (extension or "").lower()
        if ext in {".zip", ".7z", ".rar", ".tar", ".gz"} or kind == "archive":
            return False
        if mime.startswith(("image/", "audio/", "video/")):
            return True
        if mime in {"application/pdf"} or ext == ".pdf":
            return True
        if is_text_payload(mime, ext):
            return True
        return False

    def model_tier(self, model: str) -> str:
        chosen = (model or "").lower()
        for info in _CURATED:
            if info.id == chosen:
                return info.tier
        if "flash" in chosen or "lite" in chosen:
            return "free"
        if "pro" in chosen:
            return "paid"
        return "unknown"

    def models(self) -> list[ModelInfo]:
        return list(_CURATED)

    def list_models(self) -> list[ModelInfo]:
        if not self._api_key:
            return self.models()
        payload = self._request_json(
            "GET",
            "/v1beta/models",
            headers={"x-goog-api-key": self._api_key},
            params={"pageSize": 100},
        )
        models: list[ModelInfo] = []
        for item in payload.get("models") or []:
            if not isinstance(item, dict):
                continue
            methods = item.get("supportedGenerationMethods") or []
            if methods and "generateContent" not in methods:
                continue
            raw_id = str(item.get("name") or "")
            model_id = raw_id.removeprefix("models/")
            if not model_id:
                continue
            caps = frozenset({"text", "vision", "pdf", "audio", "video"})
            models.append(
                ModelInfo(
                    id=model_id,
                    label=str(item.get("displayName") or model_id),
                    provider=self.id,
                    context=item.get("inputTokenLimit") if isinstance(item.get("inputTokenLimit"), int) else None,
                    capabilities=caps,
                    tier=self.model_tier(model_id),
                )
            )
        return models or self.models()

    def test_key(self) -> tuple[bool, str]:
        if not self._api_key:
            return False, "No Gemini API key is saved. Add one, then test again."
        try:
            models = self.list_models()
        except ProviderError as exc:
            return False, str(exc)
        return True, f"Gemini responded with {len(models)} model(s)."

    def convert(
        self,
        payload: bytes,
        mime: str,
        prompt: str,
        model: str,
    ) -> ProviderResult:
        if not self._api_key:
            raise ProviderError("No Gemini API key is saved. Add one in Settings.")
        if not self.supports_payload(mime):
            raise ProviderError(f"Gemini cannot ingest this file type ({mime or 'unknown'}).")
        chosen = self._require_model(model)

        parts: list[dict] = [{"text": prompt}]
        if is_text_payload(mime):
            parts.append({"text": payload.decode("utf-8", errors="replace")})
        else:
            parts.append(
                {
                    "inline_data": {
                        "mime_type": mime or "application/octet-stream",
                        "data": base64.b64encode(payload).decode("ascii"),
                    }
                }
            )

        body = {
            "contents": [{"role": "user", "parts": parts}],
            "generationConfig": {"temperature": 0},
        }
        result = self._request_json(
            "POST",
            f"/v1beta/models/{chosen}:generateContent",
            json_body=body,
            headers={"x-goog-api-key": self._api_key},
        )

        prompt_feedback = result.get("promptFeedback") or {}
        if isinstance(prompt_feedback, dict) and prompt_feedback.get("blockReason"):
            raise ProviderError(f"Gemini blocked this file: {prompt_feedback.get('blockReason')}.")

        texts: list[str] = []
        for candidate in result.get("candidates") or []:
            if not isinstance(candidate, dict):
                continue
            content = candidate.get("content") or {}
            for part in content.get("parts") or []:
                if isinstance(part, dict) and isinstance(part.get("text"), str):
                    texts.append(part["text"])
            break

        markdown = clean_model_markdown("\n".join(texts))
        if not markdown.strip():
            raise ProviderError("Gemini returned no readable text for this file.")

        usage_meta = result.get("usageMetadata") or {}
        usage = None
        if isinstance(usage_meta, dict) and usage_meta:
            usage = {
                "input_tokens": usage_meta.get("promptTokenCount"),
                "output_tokens": usage_meta.get("candidatesTokenCount"),
                "total_tokens": usage_meta.get("totalTokenCount"),
            }
        return ProviderResult(
            markdown=markdown,
            provider=self.id,
            model=chosen,
            usage=usage,
            warnings=["Transcribed with AI; review names, numbers, and tables before relying on it."],
        )
