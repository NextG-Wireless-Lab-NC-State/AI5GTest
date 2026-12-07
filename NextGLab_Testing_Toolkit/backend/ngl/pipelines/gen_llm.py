"""Callable Gen-LLM helpers wrapping the RAG pipeline."""

from __future__ import annotations

from typing import Any, Callable, List, Optional

from ngl.pipelines.rag import (
    DEFAULT_EMBEDDING,
    DEFAULT_HF_REPO,
    DEFAULT_RERANKER,
    RagPipeline,
    RankedDoc,
    draft_steps_with_litellm,
)

ProgressCb = Optional[Callable[[str], None]]


def make_pipeline(
    *,
    faiss_dir: str,
    hf_repo: str = DEFAULT_HF_REPO,
    embedding_model: str = DEFAULT_EMBEDDING,
    reranker_model: str = DEFAULT_RERANKER,
    device: str = "cpu",
    retrieve_k: int = 100,
    top_n: int = 5,
) -> RagPipeline:
    return RagPipeline(
        faiss_dir=faiss_dir,
        hf_repo_id=hf_repo,
        embedding_model=embedding_model,
        reranker_model=reranker_model,
        device=device,
        retrieve_k=retrieve_k,
        top_n=top_n,
    )


def search_and_draft(
    pipeline: RagPipeline,
    *,
    query: str,
    top_n: int = 5,
    draft_with_llm: bool = False,
    llm_model: str = "",
    api_key: str = "",
    api_base: str = "",
) -> dict[str, Any]:
    docs: List[RankedDoc] = pipeline.retrieve_and_rerank(query, top_n=top_n)
    payload: dict[str, Any] = {
        "docs": [
            {
                "rank": d.rank,
                "score": d.score,
                "content": d.content,
                "source": d.source,
            }
            for d in docs
        ],
        "steps": [],
        "raw_draft": "",
        "draft_error": None,
    }
    if draft_with_llm and llm_model.strip():
        try:
            steps, raw = draft_steps_with_litellm(
                query=query,
                docs=docs,
                model=llm_model.strip(),
                api_key=api_key.strip() or None,
                api_base=api_base.strip() or None,
            )
            payload["steps"] = steps
            payload["raw_draft"] = raw
        except Exception as exc:  # noqa: BLE001
            payload["draft_error"] = str(exc)
    return payload
