"""OS keychain wrapper.

API keys are stored in the operating system's credential store
(Windows Credential Manager, macOS Keychain, libsecret on Linux).
They never enter ``config.json``, logs, or the browser.
"""

from __future__ import annotations

import secrets

import keyring
from keyring.errors import KeyringError

SERVICE = "tokensave-markdown"
SELF_TEST_ACCOUNT = "__tokensave_self_test__"


def backend_name() -> str:
    try:
        return keyring.get_keyring().__class__.__name__
    except Exception:
        return "unavailable"


def available() -> bool:
    return backend_name() not in {"unavailable", "FailKeyring", "null"}


def set_api_key(provider: str, api_key: str) -> None:
    keyring.set_password(SERVICE, provider, api_key)


def get_api_key(provider: str) -> str | None:
    try:
        return keyring.get_password(SERVICE, provider)
    except KeyringError:
        return None


def delete_api_key(provider: str) -> bool:
    try:
        keyring.delete_password(SERVICE, provider)
        return True
    except Exception:
        return False


def self_test() -> dict[str, object]:
    """Write, read, and delete a throwaway secret to prove the store works."""
    token = secrets.token_hex(12)
    backend = backend_name()
    try:
        keyring.set_password(SERVICE, SELF_TEST_ACCOUNT, token)
        read_back = keyring.get_password(SERVICE, SELF_TEST_ACCOUNT)
        keyring.delete_password(SERVICE, SELF_TEST_ACCOUNT)
        return {
            "ok": read_back == token,
            "backend": backend,
            "error": None if read_back == token else "round-trip mismatch",
        }
    except Exception as exc:  # noqa: BLE001 - surfaced to the UI/CLI
        return {"ok": False, "backend": backend, "error": str(exc)}
