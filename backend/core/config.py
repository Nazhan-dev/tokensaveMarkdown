"""Application paths and non-secret configuration.

Config lives in the OS app-data directory and never contains API keys.
Keys are handled separately by ``core.keychain``.
"""

from __future__ import annotations

import json
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

APP_NAME = "TokenSaveMarkdown"
DEFAULT_PORT = 8765
CONFIG_VERSION = 2


@dataclass(frozen=True)
class AppPaths:
    root: Path
    jobs: Path
    output: Path
    cache: Path
    config: Path
    db: Path
    logs: Path


def app_root() -> Path:
    override = os.environ.get("TOKENSAVE_HOME")
    if override:
        return Path(override).expanduser().resolve()
    if os.name == "nt":
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
        return base / APP_NAME
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / APP_NAME
    base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
    return base / APP_NAME


def get_paths() -> AppPaths:
    root = app_root()
    return AppPaths(
        root=root,
        jobs=root / "jobs",
        output=root / "output",
        cache=root / "cache",
        config=root / "config.json",
        db=root / "tokensave.db",
        logs=root / "logs",
    )


def default_config(paths: AppPaths | None = None) -> dict[str, Any]:
    paths = paths or get_paths()
    return {
        "version": CONFIG_VERSION,
        "mode": "local",
        "max_file_mb": 50,
        "output_dir": str(paths.output),
        "conversion": {
            "cache": True,
            "max_pdf_pages": 200,
            "ocr_language": "eng",
            "chunk_tokens": 2000,
        },
        "ai": {
            "enabled": False,
            "default_provider": "google",
            "fallback": [],
            "max_pages_per_job": 8,
            "daily_request_cap": 40,
            "confirm_before_paid": True,
        },
        "providers": {
            "google": {"enabled": False, "model": "gemini-2.5-flash"},
            "openai_compatible": {"enabled": False, "base_url": "", "model": ""},
            "ollama": {
                "enabled": False,
                "base_url": "http://127.0.0.1:11434",
                "model": "",
            },
        },
        "privacy": {"redact": [], "warn_on_free_tier": True},
    }


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> None:
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            _deep_merge(base[key], value)
        else:
            base[key] = value


def read_config() -> dict[str, Any]:
    paths = get_paths()
    config = default_config(paths)
    if not paths.config.exists():
        return config
    try:
        loaded = json.loads(paths.config.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError):
        return config
    if isinstance(loaded, dict):
        _deep_merge(config, loaded)
    return config


def write_config(config: dict[str, Any]) -> None:
    paths = get_paths()
    paths.root.mkdir(parents=True, exist_ok=True)
    temp = paths.config.with_suffix(".tmp")
    temp.write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
    temp.replace(paths.config)


def ensure_app_dirs() -> AppPaths:
    paths = get_paths()
    for directory in (paths.root, paths.jobs, paths.output, paths.cache, paths.logs):
        directory.mkdir(parents=True, exist_ok=True)
    if not paths.config.exists():
        write_config(default_config(paths))
    return paths


def _strip_secrets(value: Any, key_hint: str = "") -> Any:
    secret_names = {
        "key",
        "api_key",
        "apikey",
        "secret",
        "token",
        "password",
        "credential",
        "credentials",
    }
    if isinstance(value, dict):
        return {
            key: _strip_secrets(item, key)
            for key, item in value.items()
            if key.lower() not in secret_names
        }
    if isinstance(value, list):
        return [_strip_secrets(item, key_hint) for item in value]
    return value


def public_config() -> dict[str, Any]:
    """Return config safe to expose to the browser."""
    return _strip_secrets(read_config())


_PROVIDER_IDS = {"google", "openai_compatible", "ollama"}
_SECRET_KEYS = {
    "key",
    "api_key",
    "apikey",
    "secret",
    "token",
    "access_token",
    "password",
    "credential",
    "credentials",
}


def _reject_secret_keys(value: Any, path: str = "config") -> None:
    if isinstance(value, dict):
        for key, item in value.items():
            lowered = str(key).lower()
            if lowered in _SECRET_KEYS or lowered.endswith("_api_key") or lowered.endswith("apikey"):
                raise ValueError(f"{path}.{key}: API keys belong in the OS keychain, not config.")
            _reject_secret_keys(item, f"{path}.{key}")
    elif isinstance(value, list):
        for index, item in enumerate(value):
            _reject_secret_keys(item, f"{path}[{index}]")


def _as_bool(value: Any, name: str) -> bool:
    if not isinstance(value, bool):
        raise ValueError(f"{name} must be true or false.")
    return value


def _as_int(value: Any, name: str, *, minimum: int, maximum: int) -> int:
    if isinstance(value, bool):
        raise ValueError(f"{name} must be a number.")
    try:
        number = int(float(value)) if isinstance(value, float) else int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} must be a number.") from exc
    return max(minimum, min(maximum, number))


def _as_text(value: Any, name: str, *, maximum: int = 300) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{name} must be text.")
    text = value.strip()
    if len(text) > maximum or any(ord(char) < 32 for char in text):
        raise ValueError(f"{name} is too long or contains control characters.")
    return text


def _validate_base_url(value: Any, name: str) -> str:
    text = _as_text(value, name, maximum=300)
    if not text:
        return ""
    parsed = urlsplit(text)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError(f"{name} must be an http(s) URL.")
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError(f"{name} must not contain credentials, a query, or a fragment.")
    return text.rstrip("/")


def _provider_list(value: Any, name: str) -> list[str]:
    if not isinstance(value, list):
        raise ValueError(f"{name} must be a list of provider ids.")
    result: list[str] = []
    for item in value:
        if item not in _PROVIDER_IDS:
            raise ValueError(f"{name} contains an unknown provider: {item!r}.")
        if item not in result:
            result.append(item)
    return result


def update_config(updates: dict[str, Any]) -> dict[str, Any]:
    """Apply an allow-listed settings patch and return the public config.

    This is the only settings write path used by the API. Secret-shaped keys
    are rejected outright; real keys go through the keychain endpoints.
    """
    if not isinstance(updates, dict):
        raise ValueError("Settings must be a JSON object.")
    _reject_secret_keys(updates)

    allowed_top = {"mode", "max_file_mb", "conversion", "ai", "providers", "privacy"}
    unknown = set(updates) - allowed_top
    if unknown:
        raise ValueError(f"Unknown setting section(s): {', '.join(sorted(str(item) for item in unknown))}.")

    config = _strip_secrets(read_config())
    config.setdefault("conversion", {})
    config.setdefault("ai", {})
    config.setdefault("providers", {})
    config.setdefault("privacy", {})

    if "mode" in updates:
        mode = updates["mode"]
        if mode not in {"local", "assisted"}:
            raise ValueError("mode must be 'local' or 'assisted'.")
        config["mode"] = mode
    if "max_file_mb" in updates:
        config["max_file_mb"] = _as_int(updates["max_file_mb"], "max_file_mb", minimum=1, maximum=500)

    if "conversion" in updates:
        patch = updates["conversion"]
        if not isinstance(patch, dict):
            raise ValueError("conversion must be an object.")
        allowed = {"cache", "max_pdf_pages", "ocr_language", "chunk_tokens"}
        if set(patch) - allowed:
            raise ValueError("Unknown conversion setting(s).")
        if "cache" in patch:
            config["conversion"]["cache"] = _as_bool(patch["cache"], "conversion.cache")
        if "max_pdf_pages" in patch:
            config["conversion"]["max_pdf_pages"] = _as_int(
                patch["max_pdf_pages"], "conversion.max_pdf_pages", minimum=1, maximum=1000
            )
        if "chunk_tokens" in patch:
            config["conversion"]["chunk_tokens"] = _as_int(
                patch["chunk_tokens"], "conversion.chunk_tokens", minimum=200, maximum=16000
            )
        if "ocr_language" in patch:
            language = _as_text(patch["ocr_language"], "conversion.ocr_language", maximum=32)
            if not re.fullmatch(r"[A-Za-z0-9_+.\-]+", language):
                raise ValueError("conversion.ocr_language contains unsupported characters.")
            config["conversion"]["ocr_language"] = language or "eng"

    if "ai" in updates:
        patch = updates["ai"]
        if not isinstance(patch, dict):
            raise ValueError("ai must be an object.")
        allowed = {"enabled", "default_provider", "fallback", "max_pages_per_job", "daily_request_cap", "confirm_before_paid"}
        if set(patch) - allowed:
            raise ValueError("Unknown AI setting(s).")
        if "enabled" in patch:
            config["ai"]["enabled"] = _as_bool(patch["enabled"], "ai.enabled")
        if "default_provider" in patch:
            default_provider = _as_text(patch["default_provider"], "ai.default_provider", maximum=40)
            if default_provider not in _PROVIDER_IDS:
                raise ValueError("ai.default_provider is not a known provider.")
            config["ai"]["default_provider"] = default_provider
        if "fallback" in patch:
            config["ai"]["fallback"] = _provider_list(patch["fallback"], "ai.fallback")
        if "max_pages_per_job" in patch:
            config["ai"]["max_pages_per_job"] = _as_int(
                patch["max_pages_per_job"], "ai.max_pages_per_job", minimum=1, maximum=200
            )
        if "daily_request_cap" in patch:
            config["ai"]["daily_request_cap"] = _as_int(
                patch["daily_request_cap"], "ai.daily_request_cap", minimum=0, maximum=100000
            )
        if "confirm_before_paid" in patch:
            config["ai"]["confirm_before_paid"] = _as_bool(
                patch["confirm_before_paid"], "ai.confirm_before_paid"
            )

    if "providers" in updates:
        patch = updates["providers"]
        if not isinstance(patch, dict):
            raise ValueError("providers must be an object.")
        unknown_providers = set(patch) - _PROVIDER_IDS
        if unknown_providers:
            raise ValueError(f"Unknown provider(s): {', '.join(sorted(str(item) for item in unknown_providers))}.")
        for provider_id, provider_patch in patch.items():
            if not isinstance(provider_patch, dict):
                raise ValueError(f"providers.{provider_id} must be an object.")
            allowed = {"enabled", "model", "base_url"}
            if set(provider_patch) - allowed:
                raise ValueError(f"Unknown setting(s) for provider {provider_id}.")
            target = config["providers"].setdefault(provider_id, {})
            if "enabled" in provider_patch:
                target["enabled"] = _as_bool(provider_patch["enabled"], f"providers.{provider_id}.enabled")
            if "model" in provider_patch:
                target["model"] = _as_text(provider_patch["model"], f"providers.{provider_id}.model", maximum=160)
            if "base_url" in provider_patch:
                target["base_url"] = _validate_base_url(
                    provider_patch["base_url"], f"providers.{provider_id}.base_url"
                )

    if "privacy" in updates:
        patch = updates["privacy"]
        if not isinstance(patch, dict):
            raise ValueError("privacy must be an object.")
        allowed = {"warn_on_free_tier", "redact"}
        if set(patch) - allowed:
            raise ValueError("Unknown privacy setting(s).")
        if "warn_on_free_tier" in patch:
            config["privacy"]["warn_on_free_tier"] = _as_bool(
                patch["warn_on_free_tier"], "privacy.warn_on_free_tier"
            )
        if "redact" in patch:
            patterns = patch["redact"]
            if not isinstance(patterns, list) or len(patterns) > 100:
                raise ValueError("privacy.redact must be a list of at most 100 patterns.")
            cleaned: list[str] = []
            for index, pattern in enumerate(patterns):
                text = _as_text(pattern, f"privacy.redact[{index}]", maximum=200)
                if not text:
                    continue
                try:
                    re.compile(text)
                except re.error as exc:
                    raise ValueError(f"privacy.redact[{index}] is not a valid pattern: {exc}") from exc
                cleaned.append(text)
            config["privacy"]["redact"] = cleaned

    # Mode is the master switch: assisted implies AI routing is on, local turns
    # provider calls off even if individual providers stay enabled.
    if config.get("mode") == "assisted":
        if updates.get("mode") == "assisted" or "ai" in updates:
            config["ai"]["enabled"] = bool(config["ai"].get("enabled", False)) or updates.get("mode") == "assisted"
    elif updates.get("mode") == "local":
        config["ai"]["enabled"] = False

    fallback = config["ai"].get("fallback") or []
    default_provider = config["ai"].get("default_provider")
    if isinstance(fallback, list) and default_provider in fallback:
        config["ai"]["fallback"] = [item for item in fallback if item != default_provider]

    write_config(config)
    return public_config()
