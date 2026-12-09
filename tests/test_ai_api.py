"""AI settings, keychain-backed keys, budgets, and upload routing via the API."""

from __future__ import annotations

import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.core.providers.base import ProviderResult


class FakeProvider:
    id = "google"
    label = "Google Gemini"
    capabilities = frozenset({"text", "vision", "pdf"})
    configured_model = "fake-model"
    default_model = configured_model
    has_key = True

    def __init__(self) -> None:
        self.calls: list[dict] = []

    def available(self) -> bool:
        return True

    def supports_payload(self, mime: str, extension: str = "", kind: str = "") -> bool:
        return True

    def model_tier(self, model: str) -> str:
        return "unknown"

    def models(self):
        return []

    def list_models(self):
        return []

    def test_key(self):
        return True, "fake provider ok"

    def convert(self, payload: bytes, mime: str, prompt: str, model: str) -> ProviderResult:
        self.calls.append({"payload": payload, "mime": mime, "prompt": prompt, "model": model})
        return ProviderResult(
            markdown="# AI from API\n\nFaithful transcription.\n",
            provider=self.id,
            model=model,
            usage={"input_tokens": 5, "output_tokens": 4, "total_tokens": 9},
            warnings=["fake warning"],
        )


@pytest.fixture()
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    home = tmp_path / "home"
    monkeypatch.setenv("TOKENSAVE_HOME", str(home))

    saved_keys: dict[str, str] = {}
    monkeypatch.setattr("backend.core.keychain.set_api_key", lambda provider, key: saved_keys.__setitem__(provider, key))
    monkeypatch.setattr("backend.core.keychain.get_api_key", lambda provider: saved_keys.get(provider))
    monkeypatch.setattr("backend.core.keychain.delete_api_key", lambda provider: saved_keys.pop(provider, None) is not None)
    # Registry imports the keychain module object, so the patches above apply.
    monkeypatch.setattr("backend.core.keychain.available", lambda: True)
    monkeypatch.setattr("backend.core.keychain.backend_name", lambda: "TestKeyring")

    from backend.api import routes
    from backend.app import create_app

    routes.store.clear()
    with TestClient(create_app()) as client:
        yield client, home, saved_keys
    routes.store.clear()


def wait_for(client: TestClient, job_id: str, timeout: float = 5.0) -> dict:
    deadline = time.time() + timeout
    last: dict = {}
    while time.time() < deadline:
        last = client.get(f"/api/jobs/{job_id}").json()
        if last["status"] in {"done", "error"}:
            return last
        time.sleep(0.05)
    raise AssertionError(f"job did not finish: {last}")


def enable_gemini(client: TestClient) -> None:
    response = client.patch(
        "/api/config",
        json={
            "mode": "assisted",
            "ai": {"default_provider": "google", "daily_request_cap": 40},
            "providers": {"google": {"enabled": True, "model": "fake-model"}},
        },
    )
    assert response.status_code == 200, response.text


def test_settings_patch_and_key_endpoints_never_persist_keys(env) -> None:
    client, home, saved_keys = env

    rejected = client.patch("/api/config", json={"providers": {"google": {"api_key": "should-not-save"}}})
    assert rejected.status_code == 422
    assert "should-not-save" not in (home / "config.json").read_text(encoding="utf-8")

    saved = client.put("/api/providers/google/key", json={"api_key": "super-secret-key"})
    assert saved.status_code == 200
    assert saved.json()["has_key"] is True
    assert saved_keys["google"] == "super-secret-key"
    assert "super-secret-key" not in saved.text
    assert "super-secret-key" not in (home / "config.json").read_text(encoding="utf-8")
    assert "super-secret-key" not in client.get("/api/config").text
    assert "super-secret-key" not in client.get("/api/providers").text

    blank = client.put("/api/providers/google/key", json={"api_key": "  "})
    assert blank.status_code == 422

    removed = client.delete("/api/providers/google/key")
    assert removed.status_code == 200
    assert removed.json()["has_key"] is False
    assert "google" not in saved_keys


def test_provider_test_endpoint_uses_configured_provider(env, monkeypatch: pytest.MonkeyPatch) -> None:
    client, _home, _keys = env
    fake = FakeProvider()
    monkeypatch.setattr("backend.api.routes.build_provider", lambda provider_id, config: fake)

    response = client.post("/api/providers/google/test")
    assert response.status_code == 200
    assert response.json()["ok"] is True


def test_keep_local_upload_never_calls_provider(env, monkeypatch: pytest.MonkeyPatch) -> None:
    client, _home, _keys = env
    enable_gemini(client)
    fake = FakeProvider()
    monkeypatch.setattr("backend.core.ai.build_providers", lambda config, transport=None: {"google": fake})

    created = client.post(
        "/api/jobs",
        files={"file": ("note.txt", b"local only\n", "text/plain")},
        data={"keep_local": "true"},
    )
    assert created.status_code == 202
    final = wait_for(client, created.json()["id"])
    assert final["status"] == "done"
    assert final["route"] == "local"
    assert final["keep_local"] is True
    assert fake.calls == []


def test_ai_first_upload_records_provider_usage(env, monkeypatch: pytest.MonkeyPatch) -> None:
    client, _home, _keys = env
    enable_gemini(client)
    fake = FakeProvider()
    monkeypatch.setattr("backend.core.ai.build_providers", lambda config, transport=None: {"google": fake})

    created = client.post(
        "/api/jobs",
        files={"file": ("note.txt", b"please transcribe\n", "text/plain")},
        data={"ai_first": "true"},
    )
    assert created.status_code == 202
    final = wait_for(client, created.json()["id"])
    assert final["status"] == "done", final
    assert final["route"] == "ai"
    assert final["provider"] == "google"
    assert final["model"] == "fake-model"
    assert final["input_tokens"] == 5
    assert final["ai_requests"] == 1
    assert "# AI from API" in client.get(f"/api/jobs/{final['id']}/result.md").text
    assert fake.calls and "Do not summarize" in fake.calls[0]["prompt"]

    usage = client.get("/api/ai/usage").json()
    assert usage["requests_today"] >= 1
    assert usage["providers"][0]["provider"] == "google"


def test_ai_first_and_keep_local_conflict_is_rejected(env) -> None:
    client, _home, _keys = env
    response = client.post(
        "/api/jobs",
        files={"file": ("note.txt", b"x\n", "text/plain")},
        data={"ai_first": "true", "keep_local": "true"},
    )
    assert response.status_code == 422


def test_daily_cap_zero_falls_back_to_local_with_warning(env, monkeypatch: pytest.MonkeyPatch) -> None:
    client, _home, _keys = env
    response = client.patch(
        "/api/config",
        json={
            "mode": "assisted",
            "ai": {"default_provider": "google", "daily_request_cap": 0},
            "providers": {"google": {"enabled": True, "model": "fake-model"}},
        },
    )
    assert response.status_code == 200
    fake = FakeProvider()
    monkeypatch.setattr("backend.core.ai.build_providers", lambda config, transport=None: {"google": fake})

    created = client.post(
        "/api/jobs",
        files={"file": ("note.txt", b"local fallback\n", "text/plain")},
        data={"ai_first": "true"},
    )
    final = wait_for(client, created.json()["id"])
    assert final["status"] == "done"
    assert final["route"] == "local"
    assert fake.calls == []
    assert any("daily AI request cap" in warning for warning in final["warnings"])


def test_health_reports_ai_readiness_without_network(env, monkeypatch: pytest.MonkeyPatch) -> None:
    client, _home, _keys = env
    enable_gemini(client)
    fake = FakeProvider()
    monkeypatch.setattr("backend.core.ai.build_providers", lambda config, transport=None: {"google": fake})

    health = client.get("/api/health").json()
    # build_providers is patched at the routing module, not the registry used by
    # health, so readiness is driven by the saved fake key/config instead. Save
    # a key through the endpoint to make the real registry report ready.
    assert health["mode"] == "assisted"
    client.put("/api/providers/google/key", json={"api_key": "test-key"})
    health = client.get("/api/health").json()
    assert health["ai_ready"] is True
