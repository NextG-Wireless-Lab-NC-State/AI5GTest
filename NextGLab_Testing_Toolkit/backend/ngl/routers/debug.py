"""Debug-LLM API."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, List, Optional, Set

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from ngl import store
from ngl.config import get_settings
from ngl.pipelines.debug_llm import run_debug, used_indices_from_val_results
from ngl.pipelines.val_llm import load_log_data, load_steps
from ngl.run_logs import append_run_log
from ngl.toolkit_config import repo_root

router = APIRouter(prefix="/debug", tags=["debug"])


class DebugRunRequest(BaseModel):
    steps: List[str] = Field(default_factory=list)
    steps_path: Optional[str] = None
    log_file: Optional[str] = None
    log_artifact_id: Optional[str] = None
    validation_id: Optional[str] = None
    used_indices: List[int] = Field(default_factory=list)
    start_step: int = 1
    output_name: str = ""
    anomalies_name: str = ""
    run_id: Optional[str] = None
    case_id: Optional[str] = None


def _resolve_logs(req: DebugRunRequest) -> list:
    settings = get_settings()
    if req.log_artifact_id:
        art = store.get_artifact(req.log_artifact_id)
        if not art or not art.get("path"):
            raise HTTPException(404, "log artifact not found")
        return load_log_data(art["path"])
    if req.log_file:
        path = Path(req.log_file)
        if not path.is_file():
            alt = settings.logs_dir / Path(req.log_file).name
            if alt.is_file():
                path = alt
            else:
                cand = repo_root() / req.log_file
                if cand.is_file():
                    path = cand
                else:
                    raise HTTPException(404, f"log file not found: {req.log_file}")
        return load_log_data(path)
    raise HTTPException(400, "log_file or log_artifact_id required")


def _resolve_steps(req: DebugRunRequest) -> list[str]:
    if req.steps:
        return [s.strip() for s in req.steps if s and s.strip()]
    if req.steps_path:
        return load_steps(req.steps_path)
    raise HTTPException(400, "steps or steps_path required")


@router.post("/run")
def debug_run(req: DebugRunRequest):
    settings = get_settings()
    steps = _resolve_steps(req)
    log_data = _resolve_logs(req)
    if not steps:
        raise HTTPException(400, "No steps provided")
    if not log_data:
        raise HTTPException(400, "Log data is empty")
    # Debug is the heavier follow-up — require a prior validation artifact unless
    # the caller already supplied used_indices from a Val pass.
    if not req.validation_id and not req.used_indices:
        raise HTTPException(
            400,
            "Run Validate first, then Debug with validation_id (Debug needs Val results)",
        )

    used: Set[int] = set(req.used_indices or [])
    val_results: list[dict[str, Any]] | None = None
    if req.validation_id:
        art = store.get_artifact(req.validation_id)
        if art and art.get("path") and Path(art["path"]).is_file():
            val_results = json.loads(Path(art["path"]).read_text(encoding="utf-8"))
            used |= used_indices_from_val_results(val_results)

    config = settings.role_llm("validator")
    try:
        payload = run_debug(
            steps=steps,
            log_data=log_data,
            config=config,
            start_step=req.start_step,
            used_indices=used,
            val_results=val_results,
        )
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(500, str(exc)) from exc

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out_path = settings.runs_dir / Path(req.output_name or f"debug_{stamp}.json").name
    anom_path = settings.runs_dir / Path(req.anomalies_name or f"anomalies_{stamp}.json").name
    out_path.write_text(json.dumps(payload["matches"], indent=2), encoding="utf-8")
    anom_path.write_text(json.dumps(payload["anomalies"], indent=2), encoding="utf-8")

    summary = {
        "matches": len(payload["matches"]),
        "anomalies": len(payload["anomalies"]),
    }
    art = store.save_artifact(
        kind="debug",
        name=out_path.name,
        path=str(out_path.resolve()),
        meta={
            **summary,
            "anomalies_path": str(anom_path.resolve()),
            "case_id": req.case_id,
            "run_id": req.run_id,
        },
    )
    if req.run_id:
        try:
            store.update_run(req.run_id, meta={"debug_id": art["id"], "case_id": req.case_id})
        except Exception:  # noqa: BLE001
            pass
    log_entry = append_run_log(
        kind="debug",
        path=str(out_path.resolve()),
        summary=summary,
        artifact_id=art["id"],
        case_id=req.case_id,
        run_id=req.run_id,
        extra={"anomalies_path": str(anom_path.resolve())},
    )
    return {
        "ok": True,
        "id": art["id"],
        "debug_id": art["id"],
        "log_id": log_entry["id"],
        "path": str(out_path.resolve()),
        "anomalies_path": str(anom_path.resolve()),
        "matches": payload["matches"],
        "anomalies": payload["anomalies"],
        "used_indices": payload["used_indices"],
        "summary": summary,
    }
