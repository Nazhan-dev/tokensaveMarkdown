"""Durable history and content-addressed cache behaviour."""

from __future__ import annotations

import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient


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


def upload(client: TestClient, name: str, body: bytes) -> dict:
    response = client.post(
        "/api/jobs", files={"file": (name, body, "text/plain")}
    )
    assert response.status_code == 202
    return response.json()


@pytest.fixture()
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    home = tmp_path / "home"
    monkeypatch.setenv("TOKENSAVE_HOME", str(home))
    from backend.api import routes
    from backend.core.jobs import JobStore

    routes.store.clear()
    routes.store = JobStore()
    return home


def make_client():
    from backend.app import create_app

    return TestClient(create_app())


def test_job_history_survives_a_restart(home: Path) -> None:
    from backend.api import routes
    from backend.core.jobs import JobStore

    with make_client() as client:
        created = upload(client, "hello.txt", b"Hello durable history\n")
        final = wait_for(client, created["id"])
        assert final["status"] == "done"

    # Simulate a fresh process: a new store reads the same SQLite database.
    routes.store = JobStore()
    with make_client() as client:
        jobs = client.get("/api/jobs").json()["jobs"]
        assert [job["id"] for job in jobs] == [created["id"]]
        restored = jobs[0]
        assert restored["status"] == "done"
        assert restored["filename"] == "hello.txt"

        result = client.get(f"/api/jobs/{created['id']}/result.md")
        assert result.status_code == 200
        assert "Hello durable history" in result.text


def test_identical_files_use_the_cache(home: Path) -> None:
    with make_client() as client:
        first = upload(client, "one.txt", b"The same bytes\n")
        first_final = wait_for(client, first["id"])
        assert first_final["status"] == "done"
        assert first_final["cached"] is False

        stats = client.get("/api/cache").json()
        assert stats["entries"] == 1
        assert stats["bytes"] > 0

        second = upload(client, "two.txt", b"The same bytes\n")
        second_final = wait_for(client, second["id"])
        assert second_final["status"] == "done"
        assert second_final["cached"] is True
        assert second_final["method"] == "cache"

        assert client.get("/api/cache").json()["entries"] == 1

        result = client.get(f"/api/jobs/{second['id']}/result.md")
        assert "The same bytes" in result.text


def test_cache_can_be_cleared(home: Path) -> None:
    with make_client() as client:
        created = upload(client, "note.txt", b"Cache me\n")
        wait_for(client, created["id"])
        assert client.get("/api/cache").json()["entries"] == 1

        cleared = client.delete("/api/cache")
        assert cleared.status_code == 200
        assert cleared.json()["removed"] == 1
        assert client.get("/api/cache").json()["entries"] == 0

        again = upload(client, "note-copy.txt", b"Cache me\n")
        final = wait_for(client, again["id"])
        assert final["cached"] is False


def test_cache_is_scoped_by_extension(home: Path) -> None:
    with make_client() as client:
        first = upload(client, "data.csv", b"a,b\n1,2\n")
        assert wait_for(client, first["id"])["status"] == "done"

        second = upload(client, "data.txt", b"a,b\n1,2\n")
        final = wait_for(client, second["id"])
        assert final["status"] == "done"
        assert final["cached"] is False

        csv_result = client.get(f"/api/jobs/{first['id']}/result.md").text
        txt_result = client.get(f"/api/jobs/{second['id']}/result.md").text
        assert csv_result != txt_result
        assert "| a | b |" in csv_result


def test_deleting_a_job_keeps_its_cache_entry(home: Path) -> None:
    with make_client() as client:
        created = upload(client, "keep.txt", b"Keep the cache\n")
        wait_for(client, created["id"])

        assert client.delete(f"/api/jobs/{created['id']}").status_code == 200
        assert client.get("/api/jobs").json()["jobs"] == []
        assert client.get("/api/cache").json()["entries"] == 1


def test_clear_finished_removes_jobs_but_not_cache(home: Path) -> None:
    with make_client() as client:
        first = upload(client, "a.txt", b"First file\n")
        second = upload(client, "b.txt", b"Second file\n")
        wait_for(client, first["id"])
        wait_for(client, second["id"])

        response = client.post("/api/jobs/clear-finished")
        assert response.status_code == 200
        assert response.json()["removed"] == 2
        assert client.get("/api/jobs").json()["jobs"] == []
        assert client.get("/api/cache").json()["entries"] == 2
