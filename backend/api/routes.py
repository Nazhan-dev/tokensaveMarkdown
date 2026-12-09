"""HTTP routes for uploads, jobs, previews, and downloads."""

from __future__ import annotations

import asyncio
import hashlib
import json
import re
import shutil
from pathlib import Path
from typing import AsyncIterator

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import (
    FileResponse,
    PlainTextResponse,
    Response,
    StreamingResponse,
)

from .. import __version__
from ..converters.base import ConversionOptions
from ..converters.registry import get_converters, supported_extensions
from ..core import cache, exports, keychain
from ..core.capabilities import capabilities
from ..core.config import ensure_app_dirs, public_config, read_config
from ..core.history import count as history_count
from ..core.jobs import Job, JobStore, new_job_id, run_job

router = APIRouter(prefix="/api")
store = JobStore()
_background: set[asyncio.Task] = set()


@router.get("/health")
def health() -> dict:
    paths = ensure_app_dirs()
    config = read_config()
    conversion = config.get("conversion", {})
    return {
        "status": "ok",
        "version": __version__,
        "mode": config.get("mode", "local"),
        "app_dir": str(paths.root),
        "keychain": {
            "backend": keychain.backend_name(),
            "available": keychain.available(),
        },
        "supported": supported_extensions(),
        "capabilities": capabilities(),
        "cache": cache.stats(),
        "history": {"jobs": history_count()},
        "limits": {
            "max_file_mb": int(config.get("max_file_mb", 50)),
            "max_pdf_pages": int(conversion.get("max_pdf_pages", 200)),
            "chunk_tokens": int(conversion.get("chunk_tokens", exports.DEFAULT_CHUNK_TOKENS)),
        },
        "ai_ready": False,
    }


@router.get("/config")
def get_config() -> dict:
    return public_config()


@router.get("/converters")
def converters() -> dict:
    return {
        "extensions": supported_extensions(),
        "converters": [converter.name for converter in get_converters()],
        "capabilities": capabilities(),
        "ai_ready": False,
    }


@router.get("/cache")
def cache_stats() -> dict:
    return cache.stats()


@router.delete("/cache")
def cache_clear() -> dict:
    removed = cache.clear()
    return {"removed": removed, **cache.stats()}


@router.post("/system/keychain-test")
async def keychain_test() -> dict:
    return await asyncio.to_thread(keychain.self_test)


@router.get("/jobs")
def list_jobs(limit: int = 200) -> dict:
    return {"jobs": [job.public() for job in store.all()[: max(1, min(limit, 500))]]}


@router.post("/jobs/clear-finished")
def clear_finished() -> dict:
    removed = 0
    for job in store.all():
        if job.status in {"done", "error"}:
            store.delete(job.id)
            shutil.rmtree(job.directory, ignore_errors=True)
            removed += 1
    return {"removed": removed}


@router.get("/jobs/{job_id}")
def get_job(job_id: str) -> dict:
    return _require_job(job_id).public()


@router.post("/jobs", status_code=202)
async def create_job(file: UploadFile = File(...)) -> dict:
    paths = ensure_app_dirs()
    config = read_config()
    max_mb = int(config.get("max_file_mb", 50))
    max_bytes = max_mb * 1024 * 1024

    job_id = new_job_id()
    job_dir = paths.jobs / job_id
    job_dir.mkdir(parents=True, exist_ok=False)

    display_name = Path(file.filename or "file").name or "file"
    source_path = job_dir / f"source{_safe_suffix(display_name)}"
    hasher = hashlib.sha256()
    size = 0

    try:
        with source_path.open("wb") as handle:
            while chunk := await file.read(1024 * 1024):
                size += len(chunk)
                if size > max_bytes:
                    raise ValueError(f"File is larger than the {max_mb} MB limit.")
                hasher.update(chunk)
                handle.write(chunk)
    except ValueError as exc:
        shutil.rmtree(job_dir, ignore_errors=True)
        raise HTTPException(status_code=413, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001 - convert to an HTTP error
        shutil.rmtree(job_dir, ignore_errors=True)
        raise HTTPException(status_code=500, detail=f"Upload failed: {exc}") from exc
    finally:
        await file.close()

    if size == 0:
        shutil.rmtree(job_dir, ignore_errors=True)
        raise HTTPException(status_code=400, detail="The uploaded file is empty.")

    options = _conversion_options(config)
    job = Job(
        id=job_id,
        filename=display_name,
        size=size,
        sha256=hasher.hexdigest(),
        extension=source_path.suffix,
        directory=job_dir,
    )
    store.create(job)

    task = asyncio.create_task(run_job(job, source_path, options))
    _background.add(task)
    task.add_done_callback(_background.discard)

    return job.public()


@router.get("/jobs/{job_id}/events")
async def job_events(job_id: str) -> StreamingResponse:
    _require_job(job_id)
    return StreamingResponse(
        _event_stream(job_id),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/jobs/{job_id}/result.md", response_class=PlainTextResponse)
def get_result(job_id: str) -> PlainTextResponse:
    job = _require_job(job_id)
    result_path = _result_path(job)
    return PlainTextResponse(
        result_path.read_text(encoding="utf-8"),
        media_type="text/markdown; charset=utf-8",
        headers={"Cache-Control": "no-store"},
    )


@router.get("/jobs/{job_id}/download")
def download(job_id: str) -> FileResponse:
    job = _require_job(job_id)
    result_path = _result_path(job)
    return FileResponse(
        result_path,
        media_type="text/markdown",
        filename=_download_name(job.filename),
    )


@router.get("/jobs/{job_id}/export/llm.md", response_class=PlainTextResponse)
def export_llm(job_id: str) -> PlainTextResponse:
    job = _require_job(job_id)
    body = _result_path(job).read_text(encoding="utf-8")
    text = exports.build_llm_markdown(exports.meta_from_job(job), body)
    return PlainTextResponse(
        text,
        media_type="text/markdown; charset=utf-8",
        headers={
            "Cache-Control": "no-store",
            "Content-Disposition": _attachment(_export_name(job, "llm.md")),
        },
    )


@router.get("/jobs/{job_id}/export/chunks")
def export_chunk_info(job_id: str, max_tokens: int | None = None) -> dict:
    job = _require_job(job_id)
    body = _result_path(job).read_text(encoding="utf-8")
    config = read_config()
    budget = _chunk_budget(config, max_tokens)
    return exports.chunk_summary(exports.meta_from_job(job), body, budget)


@router.get("/jobs/{job_id}/export/chunks.zip")
def export_chunks(job_id: str, max_tokens: int | None = None) -> Response:
    job = _require_job(job_id)
    body = _result_path(job).read_text(encoding="utf-8")
    config = read_config()
    budget = _chunk_budget(config, max_tokens)
    try:
        data, chunks = exports.build_chunks_zip(exports.meta_from_job(job), body, budget)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    return Response(
        content=data,
        media_type="application/zip",
        headers={
            "Cache-Control": "no-store",
            "Content-Disposition": _attachment(_export_name(job, "chunks.zip")),
            "X-Chunk-Count": str(len(chunks)),
        },
    )


@router.post("/jobs/{job_id}/retry", status_code=202)
async def retry_job(job_id: str) -> dict:
    job = _require_job(job_id)
    if job.status in {"queued", "running"}:
        raise HTTPException(status_code=409, detail="This conversion is already running.")

    source_path = job.directory / f"source{job.extension}"
    if not source_path.exists():
        raise HTTPException(
            status_code=409,
            detail="The original file is no longer available. Upload it again.",
        )

    config = read_config()
    options = _conversion_options(config)

    job.status = "queued"
    job.error = None
    job.warnings = []
    job.engine = None
    job.method = None
    job.title = None
    job.source_tokens = None
    job.markdown_tokens = None
    job.cached = False
    job.finished_at = None
    job.result_path = None
    store.save(job)

    task = asyncio.create_task(run_job(job, source_path, options))
    _background.add(task)
    task.add_done_callback(_background.discard)
    return job.public()


@router.delete("/jobs/{job_id}")
def delete_job(job_id: str) -> dict:
    job = _require_job(job_id)
    if job.status in {"queued", "running"}:
        raise HTTPException(status_code=409, detail="Wait for the conversion to finish.")
    store.delete(job_id)
    shutil.rmtree(job.directory, ignore_errors=True)
    return {"deleted": True}


async def _event_stream(job_id: str) -> AsyncIterator[str]:
    last: str | None = None
    while True:
        job = store.get(job_id)
        if job is None:
            yield "event: end\ndata: {}\n\n"
            return

        payload = job.public()
        serialized = json.dumps(payload)
        if serialized != last:
            yield f"data: {serialized}\n\n"
            last = serialized

        if job.status in {"done", "error"}:
            yield "event: end\ndata: {}\n\n"
            return

        await asyncio.sleep(0.25)


def _require_job(job_id: str) -> Job:
    job = store.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found.")
    return job


def _conversion_options(config: dict) -> ConversionOptions:
    conversion = config.get("conversion", {})
    return ConversionOptions(
        mode=str(config.get("mode", "local")),
        max_file_mb=int(config.get("max_file_mb", 50)),
        max_pdf_pages=int(conversion.get("max_pdf_pages", 200)),
        ocr_language=str(conversion.get("ocr_language", "eng")),
        cache=bool(conversion.get("cache", True)),
    )


def _chunk_budget(config: dict, requested: int | None) -> int:
    conversion = config.get("conversion", {})
    fallback = int(conversion.get("chunk_tokens", exports.DEFAULT_CHUNK_TOKENS))
    return exports.clamp_chunk_tokens(requested if requested is not None else fallback)


def _result_path(job: Job) -> Path:
    if job.status != "done" or job.result_path is None or not job.result_path.exists():
        raise HTTPException(status_code=409, detail="Conversion is not finished.")
    return job.result_path


def _safe_suffix(filename: str) -> str:
    suffix = Path(filename).suffix.lower()
    if not suffix or len(suffix) > 12 or not suffix.lstrip(".").isalnum():
        return ".bin"
    return suffix


def _download_name(filename: str) -> str:
    stem = Path(filename).stem.strip()[:80] or "converted"
    return f"{stem}.md"


def _export_name(job: Job, suffix: str) -> str:
    stem = re.sub(r"[^A-Za-z0-9._-]+", "-", Path(job.filename).stem).strip("-")
    return f"{stem or 'converted'}.{suffix}"


def _attachment(filename: str) -> str:
    return f'attachment; filename="{filename}"'
