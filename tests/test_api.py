from __future__ import annotations

import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setenv("TOKENSAVE_HOME", str(tmp_path / "home"))
    from backend.api.routes import store
    from backend.app import create_app

    store.clear()
    app = create_app()
    with TestClient(app) as test_client:
        yield test_client
    store.clear()


def wait_for(client: TestClient, job_id: str, timeout: float = 5.0) -> dict:
    deadline = time.time() + timeout
    last = {}
    while time.time() < deadline:
        response = client.get(f"/api/jobs/{job_id}")
        assert response.status_code == 200
        last = response.json()
        if last["status"] in {"done", "error"}:
            return last
        time.sleep(0.05)
    raise AssertionError(f"job did not finish: {last}")


def test_health_and_config(client: TestClient) -> None:
    health = client.get("/api/health")
    assert health.status_code == 200
    payload = health.json()
    assert payload["status"] == "ok"
    assert payload["mode"] == "local"
    assert payload["ai_ready"] is False
    assert ".md" in payload["supported"]

    config = client.get("/api/config")
    assert config.status_code == 200
    assert config.json()["mode"] == "local"


def test_upload_convert_preview_and_download(client: TestClient) -> None:
    response = client.post(
        "/api/jobs",
        files={"file": ("hello.txt", b"Hello world\n\nSecond line\n", "text/plain")},
    )
    assert response.status_code == 202
    created = response.json()
    assert created["filename"] == "hello.txt"

    final = wait_for(client, created["id"])
    assert final["status"] == "done"
    assert final["result_ready"] is True
    assert final["markdown_tokens"] > 0
    assert final["route"] == "local"

    result = client.get(f"/api/jobs/{created['id']}/result.md")
    assert result.status_code == 200
    assert "Hello world" in result.text
    assert result.headers["content-type"].startswith("text/markdown")

    download = client.get(f"/api/jobs/{created['id']}/download")
    assert download.status_code == 200
    assert "attachment" in download.headers["content-disposition"].lower()


def test_markdown_input_keeps_its_content(client: TestClient) -> None:
    body = b"# Report\n\n- one\n- two\n\n| A | B |\n| --- | --- |\n| 1 | 2 |\n"
    response = client.post(
        "/api/jobs",
        files={"file": ("report.md", body, "text/markdown")},
    )
    created = response.json()
    final = wait_for(client, created["id"])
    assert final["status"] == "done"

    result = client.get(f"/api/jobs/{created['id']}/result.md")
    assert "# Report" in result.text
    assert "| A | B |" in result.text


def test_unsupported_file_reports_an_error(client: TestClient) -> None:
    response = client.post(
        "/api/jobs",
        files={"file": ("image.png", b"\x89PNG\r\n\x1a\n\x00\x00\x00", "image/png")},
    )
    assert response.status_code == 202
    created = response.json()
    final = wait_for(client, created["id"])
    assert final["status"] == "error"
    assert "OCR" in final["error"]


def test_binary_office_and_pdf_uploads(client: TestClient, tmp_path: Path) -> None:
    from tools.fixtures import build_pdf, build_xlsx

    workbook = build_xlsx(
        tmp_path / "rates.xlsx",
        [("Rates", [["Format", "Engine"], ["PDF", "pdfplumber"]])],
    )
    created = client.post(
        "/api/jobs",
        files={
            "file": (
                "rates.xlsx",
                workbook.read_bytes(),
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    ).json()
    final = wait_for(client, created["id"])
    assert final["status"] == "done"
    assert final["engine"] == "openpyxl"
    result = client.get(f"/api/jobs/{created['id']}/result.md")
    assert "| Format | Engine |" in result.text

    report = build_pdf(tmp_path / "report.pdf", [["Hello from a PDF"]])
    created = client.post(
        "/api/jobs",
        files={"file": ("report.pdf", report.read_bytes(), "application/pdf")},
    ).json()
    final = wait_for(client, created["id"])
    assert final["status"] == "done"
    assert final["engine"] == "pdf"
    assert "Hello from a PDF" in client.get(f"/api/jobs/{created['id']}/result.md").text


def test_empty_upload_is_rejected(client: TestClient) -> None:
    response = client.post(
        "/api/jobs",
        files={"file": ("empty.txt", b"", "text/plain")},
    )
    assert response.status_code == 400


def test_delete_requires_finished_job(client: TestClient) -> None:
    response = client.post(
        "/api/jobs",
        files={"file": ("hello.txt", b"Hello\n", "text/plain")},
    )
    created = response.json()
    final = wait_for(client, created["id"])
    assert final["status"] == "done"

    deleted = client.delete(f"/api/jobs/{created['id']}")
    assert deleted.status_code == 200
    assert client.get(f"/api/jobs/{created['id']}").status_code == 404


def test_unknown_job_returns_404(client: TestClient) -> None:
    assert client.get("/api/jobs/doesnotexist").status_code == 404
