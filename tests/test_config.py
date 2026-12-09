"""Config loading and safe public output."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from backend.core.config import public_config, read_config


@pytest.fixture()
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "home"
    root.mkdir()
    monkeypatch.setenv("TOKENSAVE_HOME", str(root))
    return root


def test_read_config_accepts_a_utf8_bom(home: Path) -> None:
    payload = {
        "conversion": {
            "max_pdf_pages": 7,
            "chunk_tokens": 333,
        }
    }
    (home / "config.json").write_bytes(
        b"\xef\xbb\xbf" + json.dumps(payload).encode("utf-8")
    )

    config = read_config()

    assert config["conversion"]["max_pdf_pages"] == 7
    assert config["conversion"]["chunk_tokens"] == 333
    # Missing keys still come from the defaults.
    assert config["conversion"]["ocr_language"] == "eng"


def test_broken_config_falls_back_to_defaults(home: Path) -> None:
    (home / "config.json").write_text("{not json", encoding="utf-8")

    config = read_config()

    assert config["mode"] == "local"
    assert config["conversion"]["max_pdf_pages"] == 200


def test_public_config_strips_secret_fields(home: Path) -> None:
    payload = {
        "providers": {
            "openai_compatible": {
                "api_key": "sk-should-not-leak",
                "base_url": "https://example.test/v1",
            }
        },
        "ai": {"token": "also-secret", "daily_request_cap": 5},
    }
    (home / "config.json").write_text(json.dumps(payload), encoding="utf-8")

    public = public_config()

    text = json.dumps(public)
    assert "sk-should-not-leak" not in text
    assert "also-secret" not in text
    assert public["providers"]["openai_compatible"]["base_url"] == "https://example.test/v1"
    assert public["ai"]["daily_request_cap"] == 5
