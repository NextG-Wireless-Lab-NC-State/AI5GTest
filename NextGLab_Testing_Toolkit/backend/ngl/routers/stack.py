"""Aggregated toolkit stack node health for the console diagram."""

from __future__ import annotations

from typing import Any

import httpx
from fastapi import APIRouter

from ngl import gen_state
from ngl.agent import opencode_bridge
from ngl.config import get_settings
from ngl.routers import testcases
from ngl.routers.settings import read_llm_settings

router = APIRouter(prefix="/stack", tags=["stack"])


def _status(ok: bool | None, detail: str = "") -> dict[str, Any]:
    if ok is True:
        state = "ok"
    elif ok is False:
        state = "down"
    else:
        state = "unknown"
    return {"status": state, "detail": detail}


def _model_status(configured: str, gateway_ok: bool | None, gateway_detail: str) -> dict[str, Any]:
    label = configured or "(unset)"
    if not configured:
        return _status(None, f"{label} · configure in Settings")
    if gateway_ok is True:
        return _status(True, f"{label} · {gateway_detail}")
    if gateway_ok is False:
        return _status(False, f"{label} · {gateway_detail}")
    return _status(None, f"{label} · {gateway_detail}")


@router.get("")
async def get_stack():
    settings = get_settings()
    gen = gen_state.snapshot()
    faiss_on_disk = (settings.faiss_dir / "index.faiss").is_file() and (
        settings.faiss_dir / "index.pkl"
    ).is_file()

    llm_settings = read_llm_settings()
    effective = dict(llm_settings.get("effective") or {})
    litellm_ok: bool | None = None
    litellm_detail = "not probed"
    try:
        base = (llm_settings.get("api_base") or settings.litellm_base_url or "").rstrip("/")
        if base:
            async with httpx.AsyncClient(timeout=2.0) as client:
                r = await client.get(f"{base}/models")
                litellm_ok = r.status_code < 500
                litellm_detail = f"HTTP {r.status_code}"
        else:
            litellm_ok = None
            litellm_detail = "no api_base"
    except Exception as exc:  # noqa: BLE001
        litellm_ok = False
        litellm_detail = str(exc)

    agent_ok = await opencode_bridge.opencode_reachable()
    cases = testcases.list_cases()
    log_files = list(settings.logs_dir.glob("*.json")) if settings.logs_dir.is_dir() else []

    sut_ok: bool | None = None
    sut_detail = "disabled"
    try:
        from ngl import sut as sut_svc
        from ngl.toolkit_config import sut_config

        sc = sut_config()
        if not sc.get("enabled", True):
            sut_ok = None
            sut_detail = "disabled in toolkit.yaml"
        else:
            root = sut_svc.sut_root()
            sut_ok = root.is_dir()
            nfiles = sum(1 for _ in root.rglob("*") if _.is_file())
            sut_detail = f"{root} · {nfiles} files"
    except Exception as exc:  # noqa: BLE001
        sut_ok = False
        sut_detail = str(exc)

    gen_model = str(effective.get("gen") or "")
    val_model = str(effective.get("val") or "")
    agent_model = str(effective.get("agent") or settings.resolved_agent_model() or "")

    gen_node = _model_status(gen_model, litellm_ok, litellm_detail)
    if gen["ready"]:
        gen_node = _status(True, f"{gen_model or 'ready'} · FAISS ready")
    elif gen["loading"]:
        gen_node = _status(None, f"{gen_model or '…'} · loading FAISS")
    elif faiss_on_disk and gen_model:
        gen_node["status"] = "degraded"
        gen_node["detail"] = f"{gen_model} · index on disk"

    val_node = _model_status(val_model, litellm_ok, litellm_detail)

    agent_node = _status(
        agent_ok,
        f"{agent_model or '(unset)'} · {settings.opencode_base_url}",
    )
    if agent_ok and not agent_model:
        agent_node = _status(None, f"(unset model) · {settings.opencode_base_url}")

    tools = (
        await opencode_bridge.toolkit_mcp_status()
        if agent_ok
        else {"status": "unknown", "error": "agent offline"}
    )
    tools_state = tools.get("status")
    tools_node = _status(
        True if tools_state == "connected" else (None if tools_state == "unknown" else False),
        tools_state if tools_state == "connected" else f"{tools_state} · {tools.get('error')}",
    )
    if agent_ok and tools_state != "connected":
        agent_node["status"] = "degraded"
        agent_node["detail"] += " · toolkit tools not connected"

    faiss_node = _status(
        True if gen["ready"] else (True if faiss_on_disk else False),
        (
            f"{gen['status']} · {settings.gen_defaults.get('device') or 'cpu'}"
            if gen["ready"] or gen["loading"]
            else (
                f"index on disk · {settings.gen_defaults.get('device') or 'cpu'}"
                if faiss_on_disk
                else f"not loaded · {settings.gen_defaults.get('device') or 'cpu'}"
            )
        ),
    )
    if not gen["ready"] and faiss_on_disk:
        faiss_node["status"] = "degraded"

    nodes = {
        "faiss": faiss_node,
        "specs": faiss_node,
        # Canonical three LLM surfaces
        "gen": gen_node,
        "val": val_node,
        "agent": agent_node,
        "agent_tools": tools_node,
        # Graph aliases
        "generator": gen_node,
        "validator": val_node,
        "debugger": _status(
            litellm_ok if val_model else None,
            f"{val_model or '(unset)'} · debug uses Val model",
        ),
        "library": _status(True, f"{len(cases)} test cases"),
        "logs": _status(True if log_files else False, f"{len(log_files)} log file(s)"),
        "autofix": _status(
            litellm_ok if (effective.get("fixer") or val_model) else None,
            "step + SUT remediations",
        ),
        "sut": _status(sut_ok, sut_detail),
    }

    return {
        "nodes": nodes,
        "edges": [
            {"from": "specs", "to": "generator"},
            {"from": "gen", "to": "generator"},
            {"from": "val", "to": "validator"},
            {"from": "val", "to": "debugger"},
            {"from": "library", "to": "validator"},
            {"from": "logs", "to": "validator"},
            {"from": "generator", "to": "library"},
            {"from": "validator", "to": "debugger"},
            {"from": "debugger", "to": "autofix"},
            {"from": "autofix", "to": "library"},
            {"from": "autofix", "to": "sut"},
            {"from": "debugger", "to": "sut"},
            {"from": "agent", "to": "library"},
            {"from": "agent", "to": "generator"},
            {"from": "agent", "to": "validator"},
            {"from": "agent", "to": "sut"},
        ],
        "llm": llm_settings,
        "product": settings.product,
        "counts": {
            "testcases": len(cases),
            "logs": len(log_files),
        },
    }
