"""Structured Val/Debug run log index under data/runs/."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from ngl.config import get_settings


def _index_path() -> Path:
    settings = get_settings()
    settings.runs_dir.mkdir(parents=True, exist_ok=True)
    return settings.runs_dir / "index.jsonl"


def append_run_log(
    *,
    kind: str,
    path: str,
    summary: dict[str, Any] | None = None,
    artifact_id: str | None = None,
    case_id: str | None = None,
    run_id: str | None = None,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    entry = {
        "id": str(uuid4()),
        "kind": kind,
        "ts": datetime.now(timezone.utc).isoformat(),
        "path": path,
        "artifact_id": artifact_id,
        "case_id": case_id,
        "run_id": run_id,
        "summary": summary or {},
    }
    if extra:
        entry["extra"] = extra
    with _index_path().open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return entry


def list_run_logs(*, kind: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
    path = _index_path()
    if not path.is_file():
        return []
    rows: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if kind and row.get("kind") != kind:
            continue
        rows.append(row)
    rows.reverse()
    return rows[:limit]


def get_run_log(entry_id: str) -> dict[str, Any] | None:
    for row in list_run_logs(limit=10_000):
        if row.get("id") == entry_id:
            body = None
            p = Path(str(row.get("path") or ""))
            if p.is_file():
                try:
                    body = json.loads(p.read_text(encoding="utf-8"))
                except Exception:  # noqa: BLE001
                    body = p.read_text(encoding="utf-8")[:100_000]
            return {**row, "body": body}
    return None
