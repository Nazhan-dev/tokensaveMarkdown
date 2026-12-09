"""Application paths and non-secret configuration.

Config lives in the OS app-data directory and never contains API keys.
Keys are handled separately by ``core.keychain``.
"""

from __future__ import annotations

import json
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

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
            "google": {"enabled": False, "model": ""},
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
