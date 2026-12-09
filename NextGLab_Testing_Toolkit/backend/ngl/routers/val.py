"""Val-LLM API — batch + live SSE stream (AI5GTest-Demo style progress)."""

from __future__ import annotations

import json
import queue
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator, List, Optional

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from ngl import store
from ngl.config import get_settings
from ngl.pipelines.val_llm import load_log_data, load_steps, run_validation
from ngl.run_logs import append_run_log

router = APIRouter(prefix="/val", tags=["val"])


class ValRunRequest(BaseModel):
    steps: List[str] = Field(default_factory=list)
    steps_path: Optional[str] = None
    log_file: Optional[str] = None
    log_artifact_id: Optional[str] = None
    output_name: str = ""
    run_id: Optional[str] = None
    case_id: Optional[str] = None


def _resolve_logs(req: ValRunRequest) -> list:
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
                # try relative to repo
                from ngl.toolkit_config import repo_root

                cand = repo_root() / req.log_file
                if cand.is_file():
                    path = cand
                else:
                    raise HTTPException(404, f"log file not found: {req.log_file}")
        return load_log_data(path)
    raise HTTPException(400, "log_file or log_artifact_id required")


def _resolve_steps(req: ValRunRequest) -> list[str]:
    if req.steps:
        return [s.strip() for s in req.steps if s and s.strip()]
    if req.steps_path:
        return load_steps(req.steps_path)
    if req.run_id:
        row = store.get_run(req.run_id)
        meta = (row or {}).get("meta") or {}
        steps = meta.get("steps") or (row or {}).get("steps") or []
        if isinstance(steps, list) and steps:
            return [str(s).strip() for s in steps if str(s).strip()]
    if req.case_id:
        from ngl.routers.testcases import _load, _path_for

        path = _path_for(req.case_id)
        if path.is_file():
            data = _load(path)
            steps = data.get("steps") or []
            if isinstance(steps, list) and steps:
                return [str(s).strip() for s in steps if str(s).strip()]
    raise HTTPException(400, "steps, steps_path, run_id, or case_id required")


@router.post("/run")
def val_run(req: ValRunRequest):
    settings = get_settings()
    steps = _resolve_steps(req)
    log_data = _resolve_logs(req)
    if not steps:
        raise HTTPException(400, "No steps provided")
    if not log_data:
        raise HTTPException(400, "Log data is empty")

    config = settings.role_llm("validator")
    try:
        results = run_validation(
            steps=steps, log_data=log_data, config=config, event_cb=_run_progress_cb(req)
        )
    except Exception as exc:  # noqa: BLE001
        if req.run_id:
            store.update_run(req.run_id, status="failed", meta={"error": str(exc)})
        raise HTTPException(500, str(exc)) from exc

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    name = Path(req.output_name or f"validation_{stamp}.json").name
    out_path = settings.runs_dir / name
    out_path.write_text(json.dumps(results, indent=2), encoding="utf-8")

    yes = sum(1 for r in results if str(r.get("label", "")).upper() == "YES")
    summary = {"total_rows": len(results), "yes": yes, "steps": len(steps)}
    art = store.save_artifact(
        kind="validation",
        name=name,
        path=str(out_path.resolve()),
        meta={**summary, "case_id": req.case_id, "run_id": req.run_id},
    )
    _write_experiment_results(req, art["id"], results, summary)
    log_entry = append_run_log(
        kind="validation",
        path=str(out_path.resolve()),
        summary=summary,
        artifact_id=art["id"],
        case_id=req.case_id,
        run_id=req.run_id,
    )
    return {
        "ok": True,
        "id": art["id"],
        "validation_id": art["id"],
        "log_id": log_entry["id"],
        "path": str(out_path.resolve()),
        "results": results,
        "summary": summary,
        "case_id": req.case_id,
        "run_id": req.run_id,
        "experiment_id": req.run_id,
    }


def _live_point(step: Any, log_index: Any, label: Any, confidence: Any) -> dict[str, Any]:
    """Same shape the dashboard ProgressChart plots (step × log window)."""
    return {
        "step": int(step or 0),
        "log_index": int(log_index),
        "label": str(label or ""),
        "confidence_score": confidence or 0,
    }


def _live_points_from_results(results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        _live_point(r.get("step"), r["log_window"], r.get("label"), r.get("confidence_score"))
        for r in results
        if r.get("log_window") is not None
    ]


def _run_progress_cb(req: ValRunRequest):
    """Persist Val progress onto the experiment run so pollers (agent-driven runs) see it live."""
    if not req.run_id:
        return None
    points: list[dict[str, Any]] = []
    partial: list[dict[str, Any]] = []

    def cb(ev: dict[str, Any]) -> None:
        etype = ev.get("type")
        meta: dict[str, Any] = {}
        if etype == "start":
            meta = {"val_results": [], "val_live_points": [], "val_status": ev.get("status")}
        elif etype == "compare":
            points.append(
                _live_point(
                    ev.get("step"), ev.get("log_index"), ev.get("label"), ev.get("confidence_score")
                )
            )
            if isinstance(ev.get("result"), dict):
                partial.append(ev["result"])
            meta = {
                "val_live_points": points,
                "val_results": partial,
                "val_status": ev.get("status"),
                "val_last_explanation": str(ev.get("explanation") or "")[:1200],
            }
        elif etype == "miss" and isinstance(ev.get("result"), dict):
            partial.append(ev["result"])
            meta = {"val_results": partial, "val_status": ev.get("status")}
        if not meta:
            return
        try:
            store.update_run(req.run_id, status="running", meta=meta)
        except Exception:  # noqa: BLE001
            pass

    return cb


def _write_experiment_results(
    req: ValRunRequest,
    validation_id: str,
    results: list[dict[str, Any]],
    summary: dict[str, Any],
) -> None:
    if not req.run_id:
        return
    yes = int(summary.get("yes") or 0)
    total_steps = int(summary.get("steps") or 0)
    status = "completed" if yes == total_steps and total_steps > 0 else "failed"
    try:
        store.update_run(
            req.run_id,
            status=status,
            meta={
                "validation_id": validation_id,
                "case_id": req.case_id,
                "log_artifact_id": req.log_artifact_id,
                "log_file": req.log_file,
                "val_results": results,
                "val_live_points": _live_points_from_results(results),
                "val_summary": summary,
                "val_status": f"Val-LLM complete · {yes}/{total_steps} steps matched",
            },
        )
    except Exception:  # noqa: BLE001
        pass


def _persist_validation(
    *,
    results: list[dict[str, Any]],
    steps: list[str],
    req: ValRunRequest,
) -> dict[str, Any]:
    settings = get_settings()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    name = Path(req.output_name or f"validation_{stamp}.json").name
    out_path = settings.runs_dir / name
    out_path.write_text(json.dumps(results, indent=2), encoding="utf-8")
    yes = sum(1 for r in results if str(r.get("label", "")).upper() == "YES")
    summary = {"total_rows": len(results), "yes": yes, "steps": len(steps)}
    art = store.save_artifact(
        kind="validation",
        name=name,
        path=str(out_path.resolve()),
        meta={**summary, "case_id": req.case_id, "run_id": req.run_id},
    )
    _write_experiment_results(req, art["id"], results, summary)
    log_entry = append_run_log(
        kind="validation",
        path=str(out_path.resolve()),
        summary=summary,
        artifact_id=art["id"],
        case_id=req.case_id,
        run_id=req.run_id,
    )
    return {
        "validation_id": art["id"],
        "log_id": log_entry["id"],
        "path": str(out_path.resolve()),
        "summary": summary,
        "case_id": req.case_id,
        "run_id": req.run_id,
        "experiment_id": req.run_id,
    }


@router.post("/run/stream")
def val_run_stream(req: ValRunRequest):
    """SSE stream of Val-LLM progress: status / compare / found / miss / done."""
    settings = get_settings()
    steps = _resolve_steps(req)
    log_data = _resolve_logs(req)
    if not steps:
        raise HTTPException(400, "No steps provided")
    if not log_data:
        raise HTTPException(400, "Log data is empty")

    config = settings.role_llm("validator")
    q: queue.Queue = queue.Queue()

    def event_cb(ev: dict[str, Any]) -> None:
        q.put(ev)

    def worker() -> None:
        try:
            results = run_validation(
                steps=steps, log_data=log_data, config=config, event_cb=event_cb
            )
            meta = _persist_validation(results=results, steps=steps, req=req)
            q.put({"type": "done", "ok": True, "results": results, **meta})
        except Exception as exc:  # noqa: BLE001
            q.put({"type": "error", "error": str(exc)})
        finally:
            q.put(None)

    def gen() -> Iterator[str]:
        import threading

        t = threading.Thread(target=worker, daemon=True)
        t.start()
        while True:
            item = q.get()
            if item is None:
                break
            yield f"data: {json.dumps(item, ensure_ascii=False)}\n\n"
        yield "data: [DONE]\n\n"

    return StreamingResponse(gen(), media_type="text/event-stream")
