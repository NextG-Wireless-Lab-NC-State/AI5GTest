"""SQLite persistence for runs, messages, and artifacts."""

from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Generator, Iterable

from ngl.config import get_settings

_SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id TEXT PRIMARY KEY,
    status TEXT NOT NULL DEFAULT 'pending',
    title TEXT,
    meta_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS messages (
    id TEXT PRIMARY KEY,
    run_id TEXT,
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    meta_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    FOREIGN KEY (run_id) REFERENCES runs(id)
);

CREATE TABLE IF NOT EXISTS artifacts (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    name TEXT,
    path TEXT,
    meta_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_messages_run ON messages(run_id);
CREATE INDEX IF NOT EXISTS idx_artifacts_kind ON artifacts(kind);
"""

_lock = threading.Lock()
_conn: sqlite3.Connection | None = None


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _new_id() -> str:
    return str(uuid.uuid4())


def get_db_path() -> Path:
    return get_settings().db_path


def _connect() -> sqlite3.Connection:
    path = get_db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    with conn:
        conn.executescript(_SCHEMA)
    return conn


def get_connection() -> sqlite3.Connection:
    global _conn
    with _lock:
        if _conn is None:
            _conn = _connect()
        return _conn


@contextmanager
def transaction() -> Generator[sqlite3.Connection, None, None]:
    conn = get_connection()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def row_to_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
    if row is None:
        return None
    return {k: row[k] for k in row.keys()}


def rows_to_list(rows: Iterable[sqlite3.Row]) -> list[dict[str, Any]]:
    return [row_to_dict(r) for r in rows if r is not None]  # type: ignore[misc]


def get_run(run_id: str) -> dict[str, Any] | None:
    conn = get_connection()
    row = conn.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
    if row is None:
        return None
    data = row_to_dict(row)
    if data and data.get("meta_json"):
        try:
            data["meta"] = json.loads(data["meta_json"])
        except json.JSONDecodeError:
            data["meta"] = {}
    return data


def update_run(run_id: str, *, status: str | None = None, meta: dict[str, Any] | None = None) -> None:
    conn = get_connection()
    row = conn.execute("SELECT meta_json FROM runs WHERE id = ?", (run_id,)).fetchone()
    if row is None:
        raise KeyError(run_id)
    merged: dict[str, Any] = {}
    try:
        merged = json.loads(row["meta_json"])
    except json.JSONDecodeError:
        merged = {}
    if meta:
        merged.update(meta)
    sets = ["updated_at = ?"]
    params: list[Any] = [_utc_now()]
    if status is not None:
        sets.append("status = ?")
        params.append(status)
    sets.append("meta_json = ?")
    params.append(json.dumps(merged))
    params.append(run_id)
    conn.execute(f"UPDATE runs SET {', '.join(sets)} WHERE id = ?", params)
    conn.commit()


def create_run(title: str | None = None, meta: dict[str, Any] | None = None) -> dict[str, Any]:
    run_id = _new_id()
    now = _utc_now()
    conn = get_connection()
    conn.execute(
        """
        INSERT INTO runs (id, status, title, meta_json, created_at, updated_at)
        VALUES (?, 'pending', ?, ?, ?, ?)
        """,
        (run_id, title, json.dumps(meta or {}), now, now),
    )
    conn.commit()
    return {"id": run_id, "status": "pending", "title": title, "meta": meta or {}, "created_at": now}


def append_message(
    run_id: str | None,
    role: str,
    content: str,
    meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    msg_id = _new_id()
    now = _utc_now()
    conn = get_connection()
    conn.execute(
        """
        INSERT INTO messages (id, run_id, role, content, meta_json, created_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (msg_id, run_id, role, content, json.dumps(meta or {}), now),
    )
    if run_id:
        conn.execute("UPDATE runs SET updated_at = ? WHERE id = ?", (now, run_id))
    conn.commit()
    return {
        "id": msg_id,
        "run_id": run_id,
        "role": role,
        "content": content,
        "meta": meta or {},
        "created_at": now,
    }


def list_messages(run_id: str, *, limit: int = 500) -> list[dict[str, Any]]:
    conn = get_connection()
    rows = conn.execute(
        """
        SELECT * FROM messages
        WHERE run_id = ?
        ORDER BY created_at ASC
        LIMIT ?
        """,
        (run_id, limit),
    ).fetchall()
    out: list[dict[str, Any]] = []
    for row in rows:
        data = row_to_dict(row)
        if not data:
            continue
        try:
            data["meta"] = json.loads(data.get("meta_json") or "{}")
        except json.JSONDecodeError:
            data["meta"] = {}
        out.append(data)
    return out


def list_runs(*, limit: int = 50) -> list[dict[str, Any]]:
    conn = get_connection()
    rows = conn.execute(
        "SELECT * FROM runs ORDER BY updated_at DESC LIMIT ?",
        (limit,),
    ).fetchall()
    out: list[dict[str, Any]] = []
    for row in rows:
        data = row_to_dict(row)
        if not data:
            continue
        try:
            data["meta"] = json.loads(data.get("meta_json") or "{}")
        except json.JSONDecodeError:
            data["meta"] = {}
        out.append(data)
    return out


def save_artifact(
    *,
    kind: str,
    name: str | None = None,
    path: str | None = None,
    meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    art_id = _new_id()
    now = _utc_now()
    conn = get_connection()
    conn.execute(
        """
        INSERT INTO artifacts (id, kind, name, path, meta_json, created_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (art_id, kind, name, path, json.dumps(meta or {}), now),
    )
    conn.commit()
    return {
        "id": art_id,
        "kind": kind,
        "name": name,
        "path": path,
        "meta": meta or {},
        "created_at": now,
    }


def get_artifact(art_id: str) -> dict[str, Any] | None:
    conn = get_connection()
    row = conn.execute("SELECT * FROM artifacts WHERE id = ?", (art_id,)).fetchone()
    data = row_to_dict(row)
    if not data:
        return None
    try:
        data["meta"] = json.loads(data.get("meta_json") or "{}")
    except json.JSONDecodeError:
        data["meta"] = {}
    return data


def list_artifacts(*, kind: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
    conn = get_connection()
    if kind:
        rows = conn.execute(
            "SELECT * FROM artifacts WHERE kind = ? ORDER BY created_at DESC LIMIT ?",
            (kind, limit),
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM artifacts ORDER BY created_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
    out: list[dict[str, Any]] = []
    for row in rows:
        data = row_to_dict(row)
        if not data:
            continue
        try:
            data["meta"] = json.loads(data.get("meta_json") or "{}")
        except json.JSONDecodeError:
            data["meta"] = {}
        out.append(data)
    return out
