"""Run history API + autofix proposals.

A workspace run binds one test case + one protocol log. Only one
validation stream is meant to be active in the console at a time.
"""

from __future__ import annotations

import json
import re
from typing import Any, List, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from ngl import store
from ngl.agent import opencode_bridge
from ngl.config import get_settings

router = APIRouter(prefix="/runs", tags=["runs"])

ACTIVE_STATUSES = {"pending", "running", "validating", "debugging"}


class AutofixRequest(BaseModel):
    steps: List[str] = Field(default_factory=list)
    anomalies: List[dict[str, Any]] = Field(default_factory=list)
    docs_context: str = ""
    run_id: Optional[str] = None


class CreateRunRequest(BaseModel):
    title: Optional[str] = None
    case_id: Optional[str] = None
    case_title: Optional[str] = None
    steps: List[str] = Field(default_factory=list)
    log_artifact_id: Optional[str] = None
    log_file: Optional[str] = None
    log_name: Optional[str] = None
    kind: str = "validation"


class StopRunRequest(BaseModel):
    reason: str = "operator stop"


@router.get("")
def list_runs(
    limit: int = 50,
    status: Optional[str] = None,
    kind: Optional[str] = None,
):
    items = store.list_runs(limit=max(limit * 4, limit) if kind else limit)
    if kind:
        want = kind.strip().lower()
        filtered: list[dict[str, Any]] = []
        for r in items:
            meta = r.get("meta") or {}
            rk = str(meta.get("kind") or "").lower()
            is_validation = rk == "validation" or bool(
                meta.get("case_id") or meta.get("log_file") or meta.get("log_artifact_id")
            )
            if want == "agent":
                if rk == "agent" or (not rk and not is_validation):
                    filtered.append(r)
            elif want == "validation":
                if is_validation:
                    filtered.append(r)
            elif rk == want:
                filtered.append(r)
        items = filtered[:limit]
    if status == "active":
        items = [r for r in items if str(r.get("status") or "") in ACTIVE_STATUSES]
    elif status == "completed":
        items = [
            r
            for r in items
            if str(r.get("status") or "") in {"completed", "failed", "stopped", "done", "idle"}
        ]
    elif status:
        items = [r for r in items if str(r.get("status") or "") == status]
    return {"items": items, "count": len(items)}


@router.post("")
def create_run(body: CreateRunRequest):
    """Start a workspace run record for one case + one protocol log."""
    title = (body.title or body.case_title or "Validation run").strip()
    steps = list(body.steps or [])
    case_title = body.case_title or title
    if body.case_id and not steps:
        try:
            from ngl.routers.testcases import _load, _path_for

            path = _path_for(body.case_id)
            if path.is_file():
                data = _load(path)
                steps = [str(s) for s in (data.get("steps") or []) if str(s).strip()]
                case_title = str(data.get("title") or case_title)
                if not body.title:
                    title = case_title
        except Exception:  # noqa: BLE001
            pass
    meta: dict[str, Any] = {
        "kind": body.kind,
        "case_id": body.case_id,
        "case_title": case_title,
        "steps": steps,
        "log_artifact_id": body.log_artifact_id,
        "log_file": body.log_file,
        "log_name": body.log_name,
        "val_results": [],
        "val_live_points": [],
        "anomalies": [],
    }
    row = store.create_run(title=title, meta=meta)
    store.update_run(row["id"], status="pending")
    full = store.get_run(row["id"]) or row
    # Top-level mirrors so agent artifact extraction / UI open Experiment easily.
    return {
        **full,
        "case_id": body.case_id,
        "log_artifact_id": body.log_artifact_id,
        "experiment_id": full.get("id") or row["id"],
        "kind": body.kind,
    }


class PatchRunRequest(BaseModel):
    status: Optional[str] = None
    meta: Optional[dict[str, Any]] = None


@router.patch("/{run_id}")
def patch_run(run_id: str, body: PatchRunRequest):
    row = store.get_run(run_id)
    if not row:
        raise HTTPException(404, "run not found")
    store.update_run(run_id, status=body.status, meta=body.meta)
    return store.get_run(run_id)


@router.post("/{run_id}/stop")
def stop_run(run_id: str, body: StopRunRequest | None = None):
    row = store.get_run(run_id)
    if not row:
        raise HTTPException(404, "run not found")
    reason = (body.reason if body else "operator stop") or "operator stop"
    meta = dict(row.get("meta") or {})
    meta["stop_reason"] = reason
    store.update_run(run_id, status="stopped", meta=meta)
    return store.get_run(run_id)


@router.get("/{run_id}")
def get_run(run_id: str):
    row = store.get_run(run_id)
    if not row:
        raise HTTPException(404, "run not found")
    messages = store.list_messages(run_id)
    meta = row.get("meta") or {}
    plan_md = meta.get("plan_markdown") or ""
    checklist = meta.get("checklist") or []
    if not checklist:
        plan_md2, checklist2 = opencode_bridge.plan_from_run_messages(run_id)
        if checklist2:
            checklist = checklist2
            plan_md = plan_md or plan_md2
    return {
        **row,
        "messages": messages,
        "plan_markdown": plan_md,
        "checklist": checklist,
        "artifacts": {
            "steps_path": meta.get("steps_path"),
            "validation_id": meta.get("validation_id"),
            "debug_id": meta.get("debug_id"),
            "log_artifact_id": meta.get("log_artifact_id"),
            "log_file": meta.get("log_file"),
            "log_name": meta.get("log_name"),
        },
        "case_id": meta.get("case_id"),
        "steps": meta.get("steps") or [],
        "val_results": meta.get("val_results") or [],
        "val_live_points": meta.get("val_live_points") or [],
        "anomalies": meta.get("anomalies") or [],
    }


@router.post("/autofix")
def propose_autofix(body: AutofixRequest):
    """Propose revised step wording for anomaly steps (v1 LLM or heuristic stub)."""
    settings = get_settings()
    steps = [s.strip() for s in body.steps if s and str(s).strip()]
    anomaly_steps = {
        int(a["step"])
        for a in (body.anomalies or [])
        if isinstance(a, dict) and a.get("step") is not None
    }
    if not steps:
        raise HTTPException(400, "steps required")
    if not anomaly_steps:
        # treat all as candidates if none given
        anomaly_steps = set(range(1, len(steps) + 1))

    proposed: list[dict[str, Any]] = []
    cfg = settings.role_llm("fixer")
    llm_cfg = dict(cfg.get("llm") or {})
    model = (llm_cfg.get("model") or settings.default_llm_model or "").strip()
    if not model:
        return {
            "ok": False,
            "used_llm": False,
            "model": "",
            "proposed": [],
            "raw": "No fixer/LLM model configured",
            "error": "Configure llm.model or roles.fixer.model",
        }

    prompt = (
        "You are an O-RAN test-case editor. Given steps and anomaly step numbers, "
        "propose clearer step wording that keeps exact message names. "
        "Return ONLY a JSON array of objects: "
        '[{"step": <int>, "original": "...", "proposed": "...", "rationale": "..."}]\n\n'
        f"Anomaly steps: {sorted(anomaly_steps)}\n"
        f"Steps:\n{json.dumps(steps, indent=2)}\n"
        f"Context:\n{body.docs_context[:4000]}"
    )

    used_llm = False
    raw = ""
    try:
        import litellm

        litellm.drop_params = True
        kwargs: dict[str, Any] = {
            "model": model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": float(llm_cfg.get("temperature", 0.2)),
            "max_tokens": int(llm_cfg.get("max_tokens", 4000)),
        }
        if llm_cfg.get("api_key"):
            kwargs["api_key"] = llm_cfg["api_key"]
        if llm_cfg.get("api_base"):
            kwargs["api_base"] = llm_cfg["api_base"]
        resp = litellm.completion(**kwargs)
        raw = resp.choices[0].message.content or ""
        m = re.search(r"\[[\s\S]*\]", raw)
        if m:
            parsed = json.loads(m.group(0))
            if isinstance(parsed, list):
                proposed = [p for p in parsed if isinstance(p, dict)]
                used_llm = True
    except Exception as exc:  # noqa: BLE001
        raw = str(exc)

    if not proposed:
        for n in sorted(anomaly_steps):
            if 1 <= n <= len(steps):
                original = steps[n - 1]
                proposed.append(
                    {
                        "step": n,
                        "original": original,
                        "proposed": original,
                        "rationale": "Stub: LLM unavailable — review message name and entities manually.",
                    }
                )

    sut_proposals: list[dict[str, Any]] = []
    try:
        from ngl import sut as sut_svc

        sut_proposals = sut_svc.propose_sut_fixes_from_anomalies(
            anomalies=body.anomalies or [],
            steps=steps,
        )
    except Exception:  # noqa: BLE001
        sut_proposals = []

    if body.run_id:
        try:
            store.update_run(
                body.run_id,
                meta={"proposed_fixes": proposed, "sut_proposals": sut_proposals},
            )
        except Exception:  # noqa: BLE001
            pass

    return {
        "ok": True,
        "used_llm": used_llm,
        "model": model,
        "proposed": proposed,
        "sut_proposals": sut_proposals,
        "raw": raw[:2000],
    }
