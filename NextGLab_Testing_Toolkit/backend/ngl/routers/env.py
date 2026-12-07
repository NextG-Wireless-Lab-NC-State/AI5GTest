"""Environment / connection health."""

from __future__ import annotations

import httpx
from fastapi import APIRouter

from ngl import gen_state
from ngl.agent import opencode_bridge
from ngl.config import get_settings

router = APIRouter(prefix="/env", tags=["env"])


@router.get("")
def env_snapshot():
    settings = get_settings()
    return {
        "data_dir": str(settings.data_dir),
        "faiss_dir": str(settings.faiss_dir),
        "export_dir": str(settings.export_dir),
        "logs_dir": str(settings.logs_dir),
        "litellm_base_url": settings.litellm_base_url,
        "default_llm_model": settings.default_llm_model,
        "opencode_base_url": settings.opencode_base_url,
        "opencode_agent": settings.opencode_agent,
        "agent_backend": settings.agent_backend,
    }


@router.get("/connection")
async def env_connection():
    settings = get_settings()
    gen = gen_state.snapshot()
    faiss_ready = (settings.faiss_dir / "index.faiss").is_file() and (
        settings.faiss_dir / "index.pkl"
    ).is_file()

    litellm_ok = False
    litellm_detail = "skipped"
    try:
        base = settings.litellm_base_url.rstrip("/")
        async with httpx.AsyncClient(timeout=2.0) as client:
            r = await client.get(f"{base}/models")
            litellm_ok = r.status_code < 500
            litellm_detail = f"status={r.status_code}"
    except Exception as exc:  # noqa: BLE001
        litellm_detail = str(exc)

    agent_ok = await opencode_bridge.opencode_reachable()

    return {
        "faiss": {
            "index_on_disk": faiss_ready,
            "pipeline_ready": gen["ready"],
            "loading": gen["loading"],
            "status": gen["status"],
            "path": str(settings.faiss_dir),
        },
        "litellm": {
            "reachable": litellm_ok,
            "detail": litellm_detail,
            "base_url": settings.litellm_base_url,
            "model": settings.default_llm_model,
        },
        "agent": {
            "reachable": agent_ok,
            "base_url": settings.opencode_base_url,
            "backend": settings.agent_backend,
            "name": settings.opencode_agent,
        },
        "ok": True,
    }
