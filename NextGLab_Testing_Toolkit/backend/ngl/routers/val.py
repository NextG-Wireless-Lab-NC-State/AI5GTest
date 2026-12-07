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
    raise HTTPException(400, "steps or steps_path required")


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
        results = run_validation(steps=steps, log_data=log_data, config=config)
    except Exception as exc:  # noqa: BLE001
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
    if req.run_id:
        try:
            store.update_run(req.run_id, meta={"validation_id": art["id"], "case_id": req.case_id})
        except Exception:  # noqa: BLE001
            pass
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
    }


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
    if req.run_id:
        try:
            store.update_run(req.run_id, meta={"validation_id": art["id"], "case_id": req.case_id})
        except Exception:  # noqa: BLE001
            pass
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
