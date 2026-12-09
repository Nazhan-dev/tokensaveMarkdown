"""Provider interface and shared HTTP helpers for the BYOK AI layer.

Providers are synchronous because job conversion already runs in a worker
thread. Their only job is to turn one source payload into Markdown; routing,
budgets, caching, and privacy/redaction live in ``core.ai``.
"""

from __future__ import annotations

import base64
import json
from dataclasses import dataclass, field
from typing import Protocol

import httpx

TRANSCRIPTION_PROMPT = """Transcribe the attached file into clean GitHub-flavored Markdown.

Rules:
- Reproduce all readable content faithfully. Do not summarize, paraphrase, or omit sections.
- Preserve headings, paragraphs, lists, tables, code blocks, footnotes, and reading order.
- For images and scanned pages, transcribe the visible text. Correct only obvious OCR ambiguities.
- Keep numbers, names, dates, and URLs exactly as shown when legible.
- Return Markdown only. Do not add explanations, commentary, or a preface.
"""

TEXT_MIME_PREFIXES = ("text/",)
TEXT_MIMES = {
    "application/json",
    "application/xml",
    "application/xhtml+xml",
    "application/javascript",
    "application/x-javascript",
    "application/yaml",
    "application/x-yaml",
    "application/toml",
}
TEXT_EXTENSIONS = {
    ".md", ".markdown", ".mdx", ".txt", ".text", ".log", ".csv", ".tsv",
    ".json", ".jsonl", ".xml", ".yaml", ".yml", ".toml", ".ini", ".cfg",
    ".conf", ".env", ".rst", ".tex", ".html", ".htm", ".xhtml", ".py",
    ".js", ".mjs", ".ts", ".tsx", ".jsx", ".java", ".c", ".h", ".cpp",
    ".cs", ".go", ".rs", ".rb", ".php", ".sh", ".ps1", ".bat", ".sql",
    ".css", ".scss", ".vue", ".svelte",
}


class ProviderError(Exception):
    """A provider request failed in a way that is safe to show to the user."""


@dataclass(frozen=True)
class ModelInfo:
    id: str
    label: str
    provider: str
    context: int | None = None
    capabilities: frozenset[str] = frozenset({"text"})
    tier: str = "unknown"  # free | paid | local | unknown


@dataclass
class ProviderResult:
    markdown: str
    provider: str
    model: str
    usage: dict | None = None
    warnings: list[str] = field(default_factory=list)


class Provider(Protocol):
    id: str
    label: str
    capabilities: frozenset[str]
    configured_model: str
    has_key: bool

    def available(self) -> bool: ...

    def test_key(self) -> tuple[bool, str]: ...

    def models(self) -> list[ModelInfo]: ...

    def list_models(self) -> list[ModelInfo]: ...

    def supports_payload(self, mime: str, extension: str = "", kind: str = "") -> bool: ...

    def model_tier(self, model: str) -> str: ...

    def convert(
        self,
        payload: bytes,
        mime: str,
        prompt: str,
        model: str,
    ) -> ProviderResult: ...


def is_text_payload(mime: str, extension: str = "") -> bool:
    mime = (mime or "").lower().split(";", 1)[0].strip()
    if mime.startswith(TEXT_MIME_PREFIXES) or mime in TEXT_MIMES:
        return True
    return (extension or "").lower() in TEXT_EXTENSIONS


def clean_model_markdown(text: str) -> str:
    """Trim whitespace and unwrap a single outer Markdown code fence, if present."""
    cleaned = (text or "").strip()
    lines = cleaned.splitlines()
    if len(lines) >= 2 and lines[0].strip().startswith("```") and lines[-1].strip() == "```":
        marker = lines[0].strip()[3:].strip().lower()
        if marker in {"", "md", "markdown", "text"}:
            cleaned = "\n".join(lines[1:-1]).strip()
    return cleaned + ("\n" if cleaned and not cleaned.endswith("\n") else "")


def data_uri(payload: bytes, mime: str) -> str:
    encoded = base64.b64encode(payload).decode("ascii")
    return f"data:{mime};base64,{encoded}"


def scrub_secret(text: str, secret: str | None) -> str:
    if secret and len(secret) >= 4:
        return text.replace(secret, "[redacted]")
    return text


class HttpProviderMixin:
    """Shared synchronous HTTP behaviour for the concrete adapters."""

    id: str = ""
    label: str = ""
    capabilities: frozenset[str] = frozenset({"text"})
    default_model: str = ""
    requires_key: bool = True

    def __init__(
        self,
        *,
        api_key: str | None = None,
        base_url: str = "",
        model: str = "",
        timeout: float = 90.0,
        transport: httpx.BaseTransport | None = None,
        client: httpx.Client | None = None,
    ) -> None:
        self._api_key = api_key or ""
        self.base_url = (base_url or "").rstrip("/")
        self.configured_model = (model or "").strip()
        self.timeout = timeout
        self._transport = transport
        self._client = client

    @property
    def has_key(self) -> bool:
        return bool(self._api_key.strip())

    def _headers(self) -> dict[str, str]:
        headers = {"Accept": "application/json"}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"
        return headers

    def _url(self, path: str) -> str:
        return f"{self.base_url}/{path.lstrip('/')}"

    def _request_json(
        self,
        method: str,
        path: str,
        *,
        json_body: dict | None = None,
        headers: dict[str, str] | None = None,
        params: dict | None = None,
    ) -> dict:
        url = path if "://" in path else self._url(path)
        request_headers = {**self._headers(), **(headers or {})}
        try:
            if self._client is not None:
                response = self._client.request(
                    method, url, json=json_body, headers=request_headers, params=params
                )
            else:
                with httpx.Client(timeout=self.timeout, transport=self._transport) as client:
                    response = client.request(
                        method, url, json=json_body, headers=request_headers, params=params
                    )
        except httpx.TimeoutException as exc:
            raise ProviderError(f"{self.label} request timed out. Check the network or base URL.") from exc
        except httpx.HTTPError as exc:
            raise ProviderError(f"{self.label} could not be reached. Check the network or base URL.") from exc

        if response.status_code >= 400:
            raise ProviderError(self._error_detail(response))

        try:
            payload = response.json()
        except ValueError as exc:
            raise ProviderError(f"{self.label} returned a non-JSON response.") from exc
        if not isinstance(payload, dict):
            raise ProviderError(f"{self.label} returned an unexpected response shape.")
        return payload

    def _error_detail(self, response: httpx.Response) -> str:
        detail = ""
        try:
            payload = response.json()
        except ValueError:
            payload = {}
        if isinstance(payload, dict):
            error = payload.get("error")
            if isinstance(error, dict):
                detail = str(error.get("message") or error.get("status") or "")
            elif error:
                detail = str(error)
            detail = detail or str(payload.get("message") or "")
        if not detail:
            detail = (response.text or "").strip()[:300]
        detail = scrub_secret(detail, self._api_key)
        detail = " ".join(detail.split())[:300]
        hints = {
            401: "check the API key",
            403: "check the API key or model access",
            404: "check the base URL and model name",
            429: "rate limited; wait and retry",
        }
        hint = hints.get(response.status_code)
        message = f"{self.label} request failed ({response.status_code})"
        if detail:
            message += f": {detail}"
        if hint:
            message += f" ({hint})"
        return message

    def _require_model(self, model: str) -> str:
        chosen = (model or "").strip() or self.configured_model or self.default_model
        if not chosen:
            raise ProviderError(f"{self.label} has no model configured. Pick a model in Settings.")
        return chosen
