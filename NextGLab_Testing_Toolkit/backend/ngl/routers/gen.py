"""Gen-LLM API — FAISS load, search, export."""

from __future__ import annotations

from pathlib import Path
from typing import List, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from ngl import gen_state, store
from ngl.config import get_settings
from ngl.pipelines.gen_llm import make_pipeline, search_and_draft
from ngl.pipelines.rag import steps_to_val_llm_json

router = APIRouter(prefix="/gen", tags=["gen"])


class LoadRequest(BaseModel):
    hf_repo: Optional[str] = None
    embedding_model: Optional[str] = None
    reranker_model: Optional[str] = None
    device: Optional[str] = None
    retrieve_k: Optional[int] = None


class SearchRequest(BaseModel):
    query: str
    top_n: int = 5
    llm_model: str = ""
    api_key: str = ""
    api_base: str = ""
    draft_with_llm: bool = False


class ExportRequest(BaseModel):
    steps: List[str] = Field(default_factory=list)
    filename: str = "tc_steps.json"


def _resolved_gen_defaults() -> dict:
    settings = get_settings()
    g = settings.gen_defaults
    cfg = settings.llm_config_dict()
    return {
        "hf_repo": g["hf_repo"] or None,
        "embedding_model": g["embedding_model"] or None,
        "reranker_model": g["reranker_model"] or None,
        "retrieve_k": int(g["retrieve_k"] or 100),
        "device": str(g.get("device") or cfg.get("device") or "cpu"),
        "llm_model": (cfg.get("llm") or {}).get("model") or settings.default_llm_model or "",
    }


@router.get("/status")
def gen_status():
    settings = get_settings()
    snap = gen_state.snapshot()
    d = _resolved_gen_defaults()
    return {
        **snap,
        "faiss_dir": str(settings.faiss_dir),
        "defaults": d,
        "product": settings.product,
    }


@router.post("/load")
def gen_load(req: LoadRequest):
    if not gen_state.begin_load():
        raise HTTPException(409, "Already loading")
    settings = get_settings()
    d = _resolved_gen_defaults()

    hf_repo = (req.hf_repo or d["hf_repo"] or "").strip()
    embedding = (req.embedding_model or d["embedding_model"] or "").strip()
    reranker = (req.reranker_model or d["reranker_model"] or "").strip()
    device = (req.device or d["device"] or "cpu").strip()
    retrieve_k = int(req.retrieve_k or d["retrieve_k"] or 100)

    if not hf_repo or not embedding or not reranker:
        gen_state.finish_load(error="gen models not configured")
        raise HTTPException(
            400,
            "Configure gen.hf_repo / embedding_model / reranker_model in config/toolkit.yaml "
            "or pass them in the load request.",
        )

    def progress_cb(msg: str):
        gen_state.set_progress(msg)

    try:
        pipe = make_pipeline(
            faiss_dir=str(settings.faiss_dir),
            hf_repo=hf_repo,
            embedding_model=embedding,
            reranker_model=reranker,
            device=device,
            retrieve_k=retrieve_k,
            top_n=5,
        )
        pipe.load(progress_cb=progress_cb)
        gen_state.finish_load(pipe)
        return {"ok": True, "status": gen_state.snapshot()["status"]}
    except Exception as e:  # noqa: BLE001
        gen_state.finish_load(error=str(e))
        raise HTTPException(500, str(e)) from e


@router.post("/search")
def gen_search(req: SearchRequest):
    pipe = gen_state.get_pipeline()
    if not gen_state.snapshot()["ready"] or pipe is None:
        raise HTTPException(400, "Load FAISS + models first")
    query = req.query.strip()
    if not query:
        raise HTTPException(400, "Query is required")

    settings = get_settings()
    role = settings.role_llm("generator")
    llm = dict(role.get("llm") or {})
    llm_model = req.llm_model.strip() or str(llm.get("model") or "")
    api_key = req.api_key.strip() or str(llm.get("api_key") or "") or settings.litellm_api_key
    api_base = req.api_base.strip() or str(llm.get("api_base") or "") or settings.litellm_base_url

    return search_and_draft(
        pipe,
        query=query,
        top_n=req.top_n,
        draft_with_llm=req.draft_with_llm,
        llm_model=llm_model,
        api_key=api_key,
        api_base=api_base,
    )


@router.post("/export")
def gen_export(req: ExportRequest):
    cleaned = [s.strip() for s in req.steps if s and s.strip()]
    if not cleaned:
        raise HTTPException(400, "No steps to export")
    settings = get_settings()
    settings.export_dir.mkdir(parents=True, exist_ok=True)
    name = Path(req.filename or "tc_steps.json").name
    path = settings.export_dir / name
    text = steps_to_val_llm_json(cleaned)
    path.write_text(text, encoding="utf-8")
    art = store.save_artifact(
        kind="steps",
        name=name,
        path=str(path.resolve()),
        meta={"count": len(cleaned)},
    )
    return {
        "ok": True,
        "path": str(path.resolve()),
        "json": text,
        "count": len(cleaned),
        "artifact_id": art["id"],
        "steps_path": str(path.resolve()),
    }
