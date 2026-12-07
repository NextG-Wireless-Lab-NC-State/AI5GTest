"""Run history API + autofix proposals."""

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


class AutofixRequest(BaseModel):
    steps: List[str] = Field(default_factory=list)
    anomalies: List[dict[str, Any]] = Field(default_factory=list)
    docs_context: str = ""
    run_id: Optional[str] = None


@router.get("")
def list_runs(limit: int = 50):
    items = store.list_runs(limit=limit)
    return {"items": items, "count": len(items)}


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
        },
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
