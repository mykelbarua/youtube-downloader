"""SQLite job store for ytd-helper.

One ``jobs`` table persists download jobs across daemon restarts.
Every public method opens a fresh ``sqlite3.connect`` per call and
closes it afterwards, so the store is thread-safe by construction
(no shared connection, no check_same_thread games).

``options`` and ``file_paths`` are stored as JSON text and decoded
back to dict/list by get_job/list_jobs; update_job json-encodes
dict/list values passed for those columns.
"""

from __future__ import annotations

import json
import os
import sqlite3
import time
import uuid
from contextlib import closing
from pathlib import Path

__all__ = ["ACTIVE_STATUSES", "Store"]

ACTIVE_STATUSES = ("queued", "probing", "downloading", "postprocessing")

_COLUMNS = (
    "id", "url", "title", "options", "status", "progress", "speed",
    "eta", "downloaded", "total", "file_paths", "file_size", "duration",
    "error", "created_at", "updated_at",
)

# update_job() may set any column except the identity and the creation
# stamp; updated_at is always overwritten by update_job itself.
_UPDATABLE = tuple(c for c in _COLUMNS if c not in ("id", "created_at"))

_SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY,
    url TEXT,
    title TEXT DEFAULT '',
    options TEXT DEFAULT '{}',
    status TEXT,
    progress REAL DEFAULT 0,
    speed TEXT DEFAULT '',
    eta TEXT DEFAULT '',
    downloaded TEXT DEFAULT '',
    total TEXT DEFAULT '',
    file_paths TEXT DEFAULT '[]',
    file_size INTEGER DEFAULT 0,
    duration REAL,
    error TEXT DEFAULT '',
    created_at REAL,
    updated_at REAL
)
"""

_INSERT = (
    "INSERT INTO jobs (" + ", ".join(_COLUMNS) + ") VALUES ("
    + ", ".join(":" + c for c in _COLUMNS) + ")"
)


def _row_to_dict(row: sqlite3.Row) -> dict:
    """Turn a jobs row into a dict with options/file_paths decoded."""
    job = dict(row)
    job["options"] = json.loads(job["options"] or "{}")
    job["file_paths"] = json.loads(job["file_paths"] or "[]")
    return job


class Store:
    """SQLite-backed job store; fresh connection per method call."""

    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as conn:
            conn.execute(_SCHEMA)
            conn.commit()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        return conn

    def record_job(self, job: dict) -> str:
        """Insert a new job; return its id (uuid4().hex if not given).

        created_at and updated_at are both stamped with one time.time()
        call. Unknown keys in *job* are ignored; options/file_paths are
        json-encoded for storage.
        """
        job_id = job.get("id") or uuid.uuid4().hex
        now = time.time()
        row = {
            "id": job_id,
            "url": job.get("url") or "",
            "title": job.get("title") or "",
            "options": json.dumps(job.get("options") or {}),
            "status": job.get("status"),
            "progress": job.get("progress") or 0,
            "speed": job.get("speed") or "",
            "eta": job.get("eta") or "",
            "downloaded": job.get("downloaded") or "",
            "total": job.get("total") or "",
            "file_paths": json.dumps(job.get("file_paths") or []),
            "file_size": job.get("file_size") or 0,
            "duration": job.get("duration"),
            "error": job.get("error") or "",
            "created_at": now,
            "updated_at": now,
        }
        with closing(self._connect()) as conn:
            conn.execute(_INSERT, row)
            conn.commit()
        return job_id

    def update_job(self, job_id: str, **fields) -> None:
        """Set *fields* on job *job_id* and bump updated_at.

        Field names are whitelisted to the jobs columns minus id and
        created_at; an unknown name raises ValueError. dict/list values
        (e.g. options, file_paths) are json-encoded for storage.
        """
        unknown = sorted(name for name in fields if name not in _UPDATABLE)
        if unknown:
            raise ValueError(
                "cannot update job field(s): " + ", ".join(unknown))
        values = {name: (json.dumps(v) if isinstance(v, (dict, list)) else v)
                  for name, v in fields.items()}
        values["updated_at"] = time.time()
        values["job_id"] = job_id
        assignments = ", ".join(f"{name} = :{name}" for name in values
                                if name != "job_id")
        with closing(self._connect()) as conn:
            conn.execute(
                f"UPDATE jobs SET {assignments} WHERE id = :job_id", values)
            conn.commit()

    def get_job(self, job_id: str) -> dict | None:
        """Return job *job_id* as a dict, or None when unknown."""
        with closing(self._connect()) as conn:
            row = conn.execute(
                "SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        return _row_to_dict(row) if row is not None else None

    def list_jobs(self, statuses: tuple | None = None, limit: int = 100,
                  offset: int = 0) -> list[dict]:
        """List jobs newest-first (ORDER BY created_at DESC).

        *statuses* None returns all jobs; a tuple filters to those
        statuses (an empty tuple matches nothing).
        """
        if statuses is not None and not statuses:
            return []
        sql = "SELECT * FROM jobs"
        params: list = []
        if statuses is not None:
            placeholders = ",".join("?" for _ in statuses)
            sql += f" WHERE status IN ({placeholders})"
            params.extend(statuses)
        sql += " ORDER BY created_at DESC LIMIT ? OFFSET ?"
        params += [limit, offset]
        with closing(self._connect()) as conn:
            rows = conn.execute(sql, params).fetchall()
        return [_row_to_dict(row) for row in rows]

    def path_for_job(self, job_id: str) -> str | None:
        """First entry of the job's file_paths that exists on disk.

        Returns None when the job is unknown or no listed path exists.
        """
        job = self.get_job(job_id)
        if job is None:
            return None
        for path in job["file_paths"]:
            if path and os.path.exists(path):
                return path
        return None