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

SCHEMA_VERSION = 1
DEFAULT_LIMIT = 200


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
    if version != SCHEMA_VERSION:
        connection.execute("DROP TABLE IF EXISTS jobs")
        connection.execute("PRAGMA user_version = %d" % SCHEMA_VERSION)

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
            result_name TEXT
        )
        """
    )
    connection.execute(
        "CREATE INDEX IF NOT EXISTS idx_jobs_created ON jobs(created_at DESC)"
    )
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
                cached, created_at, finished_at, result_name
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
                result_name = excluded.result_name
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
        connection.commit()


def count() -> int:
    with _connect() as connection:
        row = connection.execute("SELECT COUNT(*) FROM jobs").fetchone()
        return int(row[0]) if row else 0


def database_path() -> Path:
    return ensure_app_dirs().db
