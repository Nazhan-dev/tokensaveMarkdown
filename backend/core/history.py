"""SQLite-backed job history.

History is metadata only: converted Markdown still lives in the job folder, and
file contents are never stored in the database. One connection is opened per
operation so FastAPI worker threads stay safe.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from .config import ensure_app_dirs

SCHEMA_VERSION = 2
DEFAULT_LIMIT = 200

_JOB_COLUMNS = (
    ("provider", "TEXT"),
    ("model", "TEXT"),
    ("ai_first", "INTEGER NOT NULL DEFAULT 0"),
    ("keep_local", "INTEGER NOT NULL DEFAULT 0"),
    ("confirmed_paid", "INTEGER NOT NULL DEFAULT 0"),
    ("input_tokens", "INTEGER"),
    ("output_tokens", "INTEGER"),
    ("ai_requests", "INTEGER NOT NULL DEFAULT 0"),
)


def _connect() -> sqlite3.Connection:
    paths = ensure_app_dirs()
    connection = sqlite3.connect(paths.db, timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA journal_mode=WAL")
    connection.execute("PRAGMA busy_timeout=5000")
    _ensure_schema(connection)
    return connection


def _ensure_schema(connection: sqlite3.Connection) -> None:
    version = connection.execute("PRAGMA user_version").fetchone()[0]

    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS jobs (
            id TEXT PRIMARY KEY,
            filename TEXT NOT NULL,
            size INTEGER NOT NULL,
            sha256 TEXT NOT NULL,
            extension TEXT NOT NULL,
            status TEXT NOT NULL,
            route TEXT NOT NULL,
            engine TEXT,
            method TEXT,
            title TEXT,
            warnings TEXT NOT NULL DEFAULT '[]',
            error TEXT,
            source_tokens INTEGER,
            markdown_tokens INTEGER,
            cached INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            finished_at TEXT,
            result_name TEXT,
            provider TEXT,
            model TEXT,
            ai_first INTEGER NOT NULL DEFAULT 0,
            keep_local INTEGER NOT NULL DEFAULT 0,
            confirmed_paid INTEGER NOT NULL DEFAULT 0,
            input_tokens INTEGER,
            output_tokens INTEGER,
            ai_requests INTEGER NOT NULL DEFAULT 0
        )
        """
    )

    existing = {row[1] for row in connection.execute("PRAGMA table_info(jobs)")}
    for name, definition in _JOB_COLUMNS:
        if name not in existing:
            connection.execute(f"ALTER TABLE jobs ADD COLUMN {name} {definition}")

    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS ai_requests (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            job_id TEXT,
            provider TEXT NOT NULL,
            model TEXT,
            status TEXT NOT NULL DEFAULT 'started',
            input_tokens INTEGER,
            output_tokens INTEGER,
            created_at TEXT NOT NULL,
            finished_at TEXT
        )
        """
    )
    connection.execute(
        "CREATE INDEX IF NOT EXISTS idx_jobs_created ON jobs(created_at DESC)"
    )
    connection.execute(
        "CREATE INDEX IF NOT EXISTS idx_ai_requests_created ON ai_requests(created_at DESC)"
    )
    if version != SCHEMA_VERSION:
        connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
    connection.commit()


def save(job: Any) -> None:
    warnings = json.dumps(list(job.warnings or []), ensure_ascii=False)
    result_name = job.result_path.name if job.result_path is not None else None

    with _connect() as connection:
        connection.execute(
            """
            INSERT INTO jobs (
                id, filename, size, sha256, extension, status, route, engine,
                method, title, warnings, error, source_tokens, markdown_tokens,
                cached, created_at, finished_at, result_name, provider, model,
                ai_first, keep_local, confirmed_paid, input_tokens, output_tokens,
                ai_requests
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                filename = excluded.filename,
                size = excluded.size,
                sha256 = excluded.sha256,
                extension = excluded.extension,
                status = excluded.status,
                route = excluded.route,
                engine = excluded.engine,
                method = excluded.method,
                title = excluded.title,
                warnings = excluded.warnings,
                error = excluded.error,
                source_tokens = excluded.source_tokens,
                markdown_tokens = excluded.markdown_tokens,
                cached = excluded.cached,
                created_at = excluded.created_at,
                finished_at = excluded.finished_at,
                result_name = excluded.result_name,
                provider = excluded.provider,
                model = excluded.model,
                ai_first = excluded.ai_first,
                keep_local = excluded.keep_local,
                confirmed_paid = excluded.confirmed_paid,
                input_tokens = excluded.input_tokens,
                output_tokens = excluded.output_tokens,
                ai_requests = excluded.ai_requests
            """,
            (
                job.id,
                job.filename,
                job.size,
                job.sha256,
                job.extension,
                job.status,
                job.route,
                job.engine,
                job.method,
                job.title,
                warnings,
                job.error,
                job.source_tokens,
                job.markdown_tokens,
                int(bool(job.cached)),
                job.created_at,
                job.finished_at,
                result_name,
                getattr(job, "provider", None),
                getattr(job, "model", None),
                int(bool(getattr(job, "ai_first", False))),
                int(bool(getattr(job, "keep_local", False))),
                int(bool(getattr(job, "confirmed_paid", False))),
                getattr(job, "input_tokens", None),
                getattr(job, "output_tokens", None),
                int(getattr(job, "ai_requests", 0) or 0),
            ),
        )
        connection.commit()


def load_jobs(limit: int = DEFAULT_LIMIT) -> list[sqlite3.Row]:
    with _connect() as connection:
        return list(
            connection.execute(
                "SELECT * FROM jobs ORDER BY created_at DESC, id DESC LIMIT ?",
                (max(1, limit),),
            )
        )


def delete(job_id: str) -> None:
    with _connect() as connection:
        connection.execute("DELETE FROM jobs WHERE id = ?", (job_id,))
        connection.commit()


def clear() -> None:
    with _connect() as connection:
        connection.execute("DELETE FROM jobs")
        connection.execute("DELETE FROM ai_requests")
        connection.commit()


def count() -> int:
    with _connect() as connection:
        row = connection.execute("SELECT COUNT(*) FROM jobs").fetchone()
        return int(row[0]) if row else 0


def database_path() -> Path:
    return ensure_app_dirs().db


def _utc_now() -> str:
    from datetime import datetime, timezone

    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _today_prefix() -> str:
    from datetime import datetime, timezone

    return datetime.now(timezone.utc).date().isoformat()


def record_ai_attempt(job_id: str | None, provider: str, model: str | None) -> int:
    with _connect() as connection:
        cursor = connection.execute(
            "INSERT INTO ai_requests (job_id, provider, model, status, created_at) VALUES (?, ?, ?, 'started', ?)",
            (job_id, provider, model, _utc_now()),
        )
        connection.commit()
        return int(cursor.lastrowid or 0)


def finish_ai_attempt(
    attempt_id: int,
    *,
    status: str,
    input_tokens: int | None = None,
    output_tokens: int | None = None,
) -> None:
    if not attempt_id:
        return
    with _connect() as connection:
        connection.execute(
            "UPDATE ai_requests SET status = ?, input_tokens = ?, output_tokens = ?, finished_at = ? WHERE id = ?",
            (status, input_tokens, output_tokens, _utc_now(), attempt_id),
        )
        connection.commit()


def ai_requests_today() -> int:
    with _connect() as connection:
        row = connection.execute(
            "SELECT COUNT(*) FROM ai_requests WHERE substr(created_at, 1, 10) = ?",
            (_today_prefix(),),
        ).fetchone()
        return int(row[0]) if row else 0


def ai_usage_summary(daily_request_cap: int | None = None) -> dict[str, Any]:
    today = _today_prefix()
    with _connect() as connection:
        rows = connection.execute(
            """
            SELECT provider, model, COUNT(*) AS requests,
                   COALESCE(SUM(input_tokens), 0) AS input_tokens,
                   COALESCE(SUM(output_tokens), 0) AS output_tokens
            FROM ai_requests
            WHERE substr(created_at, 1, 10) = ?
            GROUP BY provider, model
            ORDER BY requests DESC, provider
            """,
            (today,),
        ).fetchall()
        total_row = connection.execute(
            "SELECT COUNT(*) FROM ai_requests WHERE substr(created_at, 1, 10) = ?",
            (today,),
        ).fetchone()
    total = int(total_row[0]) if total_row else 0
    return {
        "date": today,
        "requests_today": total,
        "daily_request_cap": daily_request_cap,
        "remaining_today": None if daily_request_cap is None else max(0, daily_request_cap - total),
        "providers": [
            {
                "provider": row["provider"],
                "model": row["model"],
                "requests": int(row["requests"]),
                "input_tokens": int(row["input_tokens"]),
                "output_tokens": int(row["output_tokens"]),
            }
            for row in rows
        ],
    }
