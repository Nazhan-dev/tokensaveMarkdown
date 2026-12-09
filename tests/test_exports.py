"""LLM export profiles, chunking, and retry behaviour."""

from __future__ import annotations

import io
import time
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.core import exports


def test_llm_export_adds_safe_frontmatter() -> None:
    meta = exports.ExportMeta(
        title='Report "Q1"',
        source_name="report.pdf",
        extension=".pdf",
        engine="pdf",
        converted_at="2026-01-02T03:04:05+00:00",
        warnings=("Page 2 was skipped.",),
    )

    text = exports.build_llm_markdown(meta, "# Heading\n\nBody text.\n")

    assert text.startswith("---\n")
    assert 'title: "Report \\"Q1\\""' in text
    assert 'source: "report.pdf"' in text
    assert 'format: "pdf"' in text
    assert 'engine: "pdf"' in text
    assert "warnings: 1" in text
    assert text.rstrip().endswith("Body text.")


def test_chunks_respect_the_token_budget() -> None:
    body = "\n\n".join(
        f"## Section {index}\n\n" + ("word " * 260) for index in range(5)
    )

    chunks = exports.chunk_markdown(body, 200)

    assert len(chunks) > 1
    assert all(chunk.tokens <= 200 for chunk in chunks)
    combined = "\n\n".join(chunk.text for chunk in chunks)
    for index in range(5):
        assert f"## Section {index}" in combined


def test_fenced_code_stays_balanced_when_split() -> None:
    code = "\n".join(f"print('line {index}')" for index in range(300))
    body = f"# Code\n\n```python\n{code}\n```\n\nAfter the block.\n"

    chunks = exports.chunk_markdown(body, 200)

    assert len(chunks) > 1
    fenced = [chunk for chunk in chunks if "print(" in chunk.text]
    assert fenced
    for chunk in fenced:
        assert chunk.text.count("```") % 2 == 0
    assert "After the block." in chunks[-1].text


def test_chunk_files_include_index_and_parts() -> None:
    meta = exports.ExportMeta(title="Notes", source_name="notes.md")
    body = "\n\n".join(f"Paragraph {index} " + ("text " * 100) for index in range(8))

    files, chunks = exports.build_chunk_files(meta, body, 150)

    assert "index.md" in files
    assert len(chunks) > 1
    for chunk in chunks:
        name = exports.chunk_filename(chunk.index, len(chunks))
        assert files[name] == chunk.text
        assert name in files["index.md"]

    data, zipped = exports.build_chunks_zip(meta, body, 150)
    assert zipped == chunks
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        names = archive.namelist()
        assert "index.md" in names
        assert len(names) == len(chunks) + 1


def test_chunk_budget_is_clamped() -> None:
    assert exports.clamp_chunk_tokens(None) == exports.DEFAULT_CHUNK_TOKENS
    assert exports.clamp_chunk_tokens("not-a-number") == exports.DEFAULT_CHUNK_TOKENS
    assert exports.clamp_chunk_tokens(1) == exports.MIN_CHUNK_TOKENS
    assert exports.clamp_chunk_tokens(999_999) == exports.MAX_CHUNK_TOKENS


# --------------------------------------------------------------------------- API


def wait_for(client: TestClient, job_id: str, timeout: float = 5.0) -> dict:
    deadline = time.time() + timeout
    last: dict = {}
    while time.time() < deadline:
        response = client.get(f"/api/jobs/{job_id}")
        assert response.status_code == 200
        last = response.json()
        if last["status"] in {"done", "error"}:
            return last
        time.sleep(0.05)
    raise AssertionError(f"job did not finish: {last}")


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setenv("TOKENSAVE_HOME", str(tmp_path / "home"))
    from backend.api import routes
    from backend.app import create_app

    routes.store.clear()
    with TestClient(create_app()) as test_client:
        yield test_client
    routes.store.clear()


def upload(client: TestClient, name: str, body: bytes, media: str = "text/plain") -> dict:
    response = client.post("/api/jobs", files={"file": (name, body, media)})
    assert response.status_code == 202
    return response.json()


def test_export_endpoints_serve_llm_markdown_and_chunks(client: TestClient) -> None:
    body = ("# Long report\n\n" + "\n\n".join(f"Paragraph {i} " + ("text " * 120) for i in range(20))).encode()
    created = upload(client, "long-report.md", body, "text/markdown")
    final = wait_for(client, created["id"])
    assert final["status"] == "done"

    llm = client.get(f"/api/jobs/{created['id']}/export/llm.md")
    assert llm.status_code == 200
    assert llm.text.startswith("---\n")
    assert 'source: "long-report.md"' in llm.text
    assert "long-report.llm.md" in llm.headers["content-disposition"]

    info = client.get(f"/api/jobs/{created['id']}/export/chunks")
    assert info.status_code == 200
    payload = info.json()
    assert payload["parts"] > 1
    assert sum(payload["tokens"]) == payload["total_tokens"]

    archive = client.get(f"/api/jobs/{created['id']}/export/chunks.zip")
    assert archive.status_code == 200
    assert archive.headers["content-type"] == "application/zip"
    assert int(archive.headers["x-chunk-count"]) == payload["parts"]
    with zipfile.ZipFile(io.BytesIO(archive.content)) as zipped:
        names = zipped.namelist()
        assert "index.md" in names
        assert len(names) == payload["parts"] + 1
        assert b"Long report" in zipped.read(names[0]) or b"Long report" in zipped.read("index.md")


def test_retry_reruns_a_failed_job(client: TestClient) -> None:
    created = upload(
        client,
        "image.png",
        b"\x89PNG\r\n\x1a\n\x00\x00\x00",
        "image/png",
    )
    failed = wait_for(client, created["id"])
    assert failed["status"] == "error"

    retried = client.post(f"/api/jobs/{created['id']}/retry")
    assert retried.status_code == 202
    assert retried.json()["status"] == "queued"

    final = wait_for(client, created["id"])
    assert final["status"] == "error"
    assert "OCR" in final["error"]


def test_retry_requires_the_source_file(client: TestClient) -> None:
    created = upload(client, "note.txt", b"Hello retry\n")
    final = wait_for(client, created["id"])
    assert final["status"] == "done"

    from backend.api import routes

    job = routes.store.get(created["id"])
    source = job.directory / f"source{job.extension}"
    source.unlink()

    response = client.post(f"/api/jobs/{created['id']}/retry")
    assert response.status_code == 409
    assert "no longer available" in response.json()["detail"]
