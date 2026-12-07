"""Val-LLM / Debug-LLM run log browser."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query

from ngl.run_logs import get_run_log, list_run_logs

router = APIRouter(prefix="/logs", tags=["logs"])


@router.get("")
def list_logs(kind: str | None = Query(None), limit: int = 100):
    items = list_run_logs(kind=kind, limit=limit)
    return {"items": items, "count": len(items)}


@router.get("/{log_id}")
def get_log(log_id: str):
    row = get_run_log(log_id)
    if not row:
        raise HTTPException(404, "log not found")
    return row
