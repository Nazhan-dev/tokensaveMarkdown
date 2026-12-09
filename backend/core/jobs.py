"""Job store and conversion worker.

Jobs persist their metadata in SQLite and their Markdown on disk. Converted
files are cached by content hash, so re-uploading the same bytes is instant.
"""

from __future__ import annotations

import asyncio
import json
import threading
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from ..converters.base import (
    ConversionError,
    ConversionOptions,
    ConversionResult,
    UnsupportedFormat,
)
from . import cache, history
from .ai import convert_with_routing
from .config import ensure_app_dirs, get_paths, read_config
from .providers.base import ProviderError
from .tokens import estimate_tokens, savings_percent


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
    provider: str | None = None
    model: str | None = None
    ai_first: bool = False
    keep_local: bool = False
    confirmed_paid: bool = False
    input_tokens: int | None = None
    output_tokens: int | None = None
    ai_requests: int = 0
    title: str | None = None
    warnings: list[str] = field(default_factory=list)
    error: str | None = None
    source_tokens: int | None = None
    markdown_tokens: int | None = None
    created_at: str = field(default_factory=utc_now)
    finished_at: str | None = None
    result_path: Path | None = None
    cached: bool = False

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
            "provider": self.provider,
            "model": self.model,
            "ai_first": self.ai_first,
            "keep_local": self.keep_local,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "ai_requests": self.ai_requests,
            "title": self.title,
            "warnings": list(self.warnings),
            "error": self.error,
            "source_tokens": self.source_tokens,
            "markdown_tokens": self.markdown_tokens,
            "savings_pct": savings_percent(self.source_tokens, self.markdown_tokens),
            "created_at": self.created_at,
            "finished_at": self.finished_at,
            "cached": self.cached,
            "result_ready": self.status == "done",
            "result_url": f"/api/jobs/{self.id}/result.md",
            "download_url": f"/api/jobs/{self.id}/download",
            "export_llm_url": f"/api/jobs/{self.id}/export/llm.md",
            "export_chunks_url": f"/api/jobs/{self.id}/export/chunks.zip",
            "chunks_url": f"/api/jobs/{self.id}/export/chunks",
        }


class JobStore:
    """In-memory view of the SQLite history for the current app-data folder."""

    def __init__(self) -> None:
        self._jobs: dict[str, Job] = {}
        self._home: str | None = None
        self._lock = threading.RLock()

    def _sync(self) -> None:
        home = str(get_paths().root)
        if home == self._home:
            return
        self._home = home
        self._jobs = {}
        self._load()

    def _load(self) -> None:
        paths = ensure_app_dirs()
        for row in history.load_jobs(limit=500):
            job = _job_from_row(row, paths.jobs)
            if job.status in {"queued", "running"}:
                job.status = "error"
                job.error = "Interrupted when the app stopped before conversion finished."
                job.finished_at = utc_now()
                history.save(job)
            elif job.status == "done" and (
                job.result_path is None or not job.result_path.exists()
            ):
                job.status = "error"
                job.error = "The converted file is no longer on disk."
                job.result_path = None
                job.finished_at = utc_now()
                history.save(job)
            self._jobs[job.id] = job

    def create(self, job: Job) -> Job:
        with self._lock:
            self._sync()
            self._jobs[job.id] = job
            history.save(job)
            return job

    def get(self, job_id: str) -> Job | None:
        with self._lock:
            self._sync()
            return self._jobs.get(job_id)

    def save(self, job: Job) -> None:
        with self._lock:
            history.save(job)

    def all(self) -> list[Job]:
        with self._lock:
            self._sync()
            return sorted(
                self._jobs.values(),
                key=lambda job: (job.created_at, job.id),
                reverse=True,
            )

    def delete(self, job_id: str) -> Job | None:
        with self._lock:
            self._sync()
            history.delete(job_id)
            return self._jobs.pop(job_id, None)

    def clear(self) -> None:
        with self._lock:
            self._jobs.clear()
            self._home = str(get_paths().root)
            history.clear()


def new_job_id() -> str:
    return uuid.uuid4().hex[:12]


async def run_job(
    job: Job,
    source_path: Path,
    options: ConversionOptions,
) -> None:
    job.status = "running"
    history.save(job)

    try:
        markdown = await _convert(job, source_path, options)
        result_path = job.directory / "result.md"
        result_path.write_text(markdown, encoding="utf-8", newline="\n")
        job.result_path = result_path
        job.status = "done"
    except UnsupportedFormat as exc:
        job.status = "error"
        job.error = str(exc)
    except (ConversionError, ProviderError) as exc:
        job.status = "error"
        job.error = str(exc)
    except Exception as exc:  # noqa: BLE001 - report any converter failure to the UI
        job.status = "error"
        job.error = f"Unexpected conversion error: {exc}"
    finally:
        job.finished_at = utc_now()
        history.save(job)


async def _convert(job: Job, source_path: Path, options: ConversionOptions) -> str:
    assisted = (options.mode or "local") == "assisted" and not options.keep_local

    def apply_result(result: ConversionResult) -> None:
        job.route = str(getattr(result, "route", "local") or "local")
        job.engine = result.engine
        job.method = result.method
        job.provider = getattr(result, "provider", None)
        job.model = getattr(result, "model", None)
        job.input_tokens = getattr(result, "input_tokens", None)
        job.output_tokens = getattr(result, "output_tokens", None)
        job.ai_requests = int(getattr(result, "ai_requests", 0) or 0)
        job.title = result.title
        job.warnings = list(result.warnings)
        job.source_tokens = result.source_tokens
        job.markdown_tokens = result.markdown_tokens or estimate_tokens(result.markdown)

    def apply_cache_entry(entry) -> None:
        job.cached = True
        job.route = str(getattr(entry, "route", "local") or "local")
        job.engine = entry.engine
        job.method = "cache"
        job.provider = getattr(entry, "provider", None)
        job.model = getattr(entry, "model", None)
        job.input_tokens = getattr(entry, "input_tokens", None)
        job.output_tokens = getattr(entry, "output_tokens", None)
        job.ai_requests = int(getattr(entry, "ai_requests", 0) or 0)
        job.title = entry.title
        job.warnings = list(entry.warnings)
        job.source_tokens = entry.source_tokens
        job.markdown_tokens = entry.markdown_tokens or estimate_tokens(entry.markdown)

    # Local entries are route-scoped. AI-first jobs must not accidentally reuse
    # them, because the user explicitly asked for a provider transcription.
    if options.cache and not (assisted and options.ai_first):
        entry = cache.get(
            job.sha256,
            extension=job.extension,
            max_pdf_pages=options.max_pdf_pages,
            ocr_language=options.ocr_language,
            route="local",
        )
        if entry is not None:
            apply_cache_entry(entry)
            return entry.markdown

    def ai_cache_lookup(provider_id: str, model: str) -> ConversionResult | None:
        if not options.cache:
            return None
        entry = cache.get(
            job.sha256,
            extension=job.extension,
            max_pdf_pages=options.max_pdf_pages,
            ocr_language=options.ocr_language,
            route="ai",
            provider=provider_id,
            model=model,
        )
        if entry is None:
            return None
        return ConversionResult(
            markdown=entry.markdown,
            engine=entry.engine,
            method="cache",
            title=entry.title,
            warnings=list(entry.warnings),
            source_tokens=entry.source_tokens,
            markdown_tokens=entry.markdown_tokens or estimate_tokens(entry.markdown),
            route="ai",
            provider=entry.provider,
            model=entry.model,
            input_tokens=entry.input_tokens,
            output_tokens=entry.output_tokens,
            ai_requests=int(entry.ai_requests or 0),
        )

    def ai_cache_store(result: ConversionResult) -> None:
        if options.cache:
            cache.put_result(
                job.sha256,
                result,
                job.filename,
                extension=job.extension,
                max_pdf_pages=options.max_pdf_pages,
                ocr_language=options.ocr_language,
            )

    result = await asyncio.to_thread(
        convert_with_routing,
        source_path,
        options,
        read_config(),
        cache_lookup=ai_cache_lookup,
        cache_store=ai_cache_store,
        job_id=job.id,
    )
    if getattr(result, "method", None) == "cache":
        job.cached = True
    apply_result(result)

    if options.cache and str(getattr(result, "route", "local")) == "local":
        cache.put_result(
            job.sha256,
            result,
            job.filename,
            extension=job.extension,
            max_pdf_pages=options.max_pdf_pages,
            ocr_language=options.ocr_language,
        )

    return result.markdown


def _row_value(row, name: str, default=None):
    try:
        value = row[name]
    except (IndexError, KeyError, TypeError):
        return default
    return default if value is None else value


def _job_from_row(row, jobs_root: Path) -> Job:
    try:
        warnings = json.loads(row["warnings"] or "[]")
    except json.JSONDecodeError:
        warnings = []
    if not isinstance(warnings, list):
        warnings = []

    result_name = row["result_name"]
    result_path = jobs_root / row["id"] / result_name if result_name else None

    return Job(
        id=row["id"],
        filename=row["filename"],
        size=row["size"],
        sha256=row["sha256"],
        extension=row["extension"],
        directory=jobs_root / row["id"],
        status=row["status"],
        route=row["route"],
        engine=row["engine"],
        method=row["method"],
        provider=_row_value(row, "provider"),
        model=_row_value(row, "model"),
        ai_first=bool(_row_value(row, "ai_first", 0)),
        keep_local=bool(_row_value(row, "keep_local", 0)),
        confirmed_paid=bool(_row_value(row, "confirmed_paid", 0)),
        input_tokens=_row_value(row, "input_tokens"),
        output_tokens=_row_value(row, "output_tokens"),
        ai_requests=int(_row_value(row, "ai_requests", 0) or 0),
        title=row["title"],
        warnings=[str(item) for item in warnings],
        error=row["error"],
        source_tokens=row["source_tokens"],
        markdown_tokens=row["markdown_tokens"],
        created_at=row["created_at"],
        finished_at=row["finished_at"],
        result_path=result_path,
        cached=bool(row["cached"]),
    )
