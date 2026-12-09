"""Packaging metadata and bundled-asset checks for the 1.0 release."""

from __future__ import annotations

import tomllib
from pathlib import Path

from backend import __version__
from backend.app import FRONTEND_DIR

ROOT = Path(__file__).resolve().parents[1]


def load_pyproject() -> dict:
    return tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))


def test_version_is_in_sync() -> None:
    data = load_pyproject()
    assert data["project"]["version"] == __version__


def test_release_metadata_points_at_real_files() -> None:
    data = load_pyproject()
    project = data["project"]
    assert project["readme"] == "README.md"
    assert (ROOT / project["readme"]).exists()
    assert project["license"]["text"] == "MIT"
    assert (ROOT / "LICENSE").exists()
    assert (ROOT / "CHANGELOG.md").exists()
    assert project["urls"]["Repository"].startswith("https://github.com/")
    assert "dependencies" in project.get("dynamic", []) or "dependencies" in project
    assert (ROOT / "requirements.txt").exists()


def test_console_scripts_are_declared() -> None:
    scripts = load_pyproject()["project"]["scripts"]
    assert scripts["tsm"] == "cli:main"
    assert scripts["tokensave-markdown"] == "backend.app:run"


def test_frontend_assets_live_inside_the_package() -> None:
    # The wheel must be self-contained: assets ship under backend/frontend.
    assert FRONTEND_DIR == ROOT / "backend" / "frontend"
    for relative in (
        "index.html",
        "styles.css",
        "app.js",
        "favicon.svg",
        "vendor/marked.min.js",
        "vendor/purify.min.js",
    ):
        assert (FRONTEND_DIR / relative).exists(), f"missing packaged asset: {relative}"


def test_package_data_and_manifest_cover_the_assets() -> None:
    data = load_pyproject()
    patterns = data["tool"]["setuptools"]["package-data"]["backend"]
    assert any("vendor" in pattern for pattern in patterns)
    manifest = (ROOT / "MANIFEST.in").read_text(encoding="utf-8")
    assert "graft backend/frontend" in manifest
    assert "graft tests/golden" in manifest
