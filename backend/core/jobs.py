"""In-memory job store and the conversion worker.

M0 keeps jobs in memory for the current session and writes the Markdown
result to disk. Durable history and the content-addressed cache arrive in M1.
"""

from __future__ import annotations

import asyncio
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from ..converters.base import (
    ConversionError,
    ConversionOptions,
    UnsupportedFormat,
)
from ..converters.registry import convert_file
from .tokens import savings_percent


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass
class Job:
    id: str
    filename: str
    size: int
    sha256: str
    extension: str
    directory: Path
    status: str = "queued"
    route: str = "local"
    engine: str | None = None
    method: str | None = None
    title: str | None = None
    warnings: list[str] = field(default_factory=list)
    error: str | None = None
    source_tokens: int | None = None
    markdown_tokens: int | None = None
    created_at: str = field(default_factory=utc_now)
    finished_at: str | None = None
    result_path: Path | None = None

    def public(self) -> dict:
        return {
            "id": self.id,
            "filename": self.filename,
            "size": self.size,
            "sha256": self.sha256,
            "status": self.status,
            "route": self.route,
            "engine": self.engine,
            "method": self.method,
            "title": self.title,
            "warnings": list(self.warnings),
            "error": self.error,
            "source_tokens": self.source_tokens,
            "markdown_tokens": self.markdown_tokens,
            "savings_pct": savings_percent(self.source_tokens, self.markdown_tokens),
            "created_at": self.created_at,
            "finished_at": self.finished_at,
            "result_ready": self.status == "done",
            "result_url": f"/api/jobs/{self.id}/result.md",
            "download_url": f"/api/jobs/{self.id}/download",
        }


class JobStore:
    def __init__(self) -> None:
        self._jobs: dict[str, Job] = {}

    def create(self, job: Job) -> Job:
        self._jobs[job.id] = job
        return job

    def get(self, job_id: str) -> Job | None:
        return self._jobs.get(job_id)

    def all(self) -> list[Job]:
        return sorted(self._jobs.values(), key=lambda job: job.created_at, reverse=True)

    def delete(self, job_id: str) -> Job | None:
        return self._jobs.pop(job_id, None)

    def clear(self) -> None:
        self._jobs.clear()


def new_job_id() -> str:
    return uuid.uuid4().hex[:12]


async def run_job(
    job: Job,
    source_path: Path,
    options: ConversionOptions,
) -> None:
    job.status = "running"
    try:
        result = await asyncio.to_thread(convert_file, source_path, options)
        job.engine = result.engine
        job.method = result.method
        job.title = result.title
        job.warnings = result.warnings
        job.source_tokens = result.source_tokens
        job.markdown_tokens = result.markdown_tokens

        result_path = job.directory / "result.md"
        result_path.write_text(result.markdown, encoding="utf-8")
        job.result_path = result_path
        job.status = "done"
    except UnsupportedFormat as exc:
        job.status = "error"
        job.error = str(exc)
    except ConversionError as exc:
        job.status = "error"
        job.error = str(exc)
    except Exception as exc:  # noqa: BLE001 - report any converter failure to the UI
        job.status = "error"
        job.error = f"Unexpected conversion error: {exc}"
    finally:
        job.finished_at = utc_now()
