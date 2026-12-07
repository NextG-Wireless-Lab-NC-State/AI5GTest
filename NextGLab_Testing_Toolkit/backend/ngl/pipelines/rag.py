#!/usr/bin/env python3
"""
RAG helpers for the Gen-LLM UI.

Encoder:  BAAI/bge-large-en-v1.5  (same as Gen-LLM / this FAISS index)
Reranker: BAAI/bge-reranker-v2-m3
FAISS:    HuggingFace dataset prnshv/3gpp_RAG  (index.faiss + index.pkl)
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Tuple

import torch
from huggingface_hub import snapshot_download
from langchain_community.embeddings import HuggingFaceEmbeddings
from langchain_community.vectorstores import FAISS
from langchain_core.prompts import PromptTemplate
from transformers import AutoModelForSequenceClassification, AutoTokenizer

DEFAULT_HF_REPO = "prnshv/3gpp_RAG"
DEFAULT_EMBEDDING = "BAAI/bge-large-en-v1.5"
DEFAULT_RERANKER = "BAAI/bge-reranker-v2-m3"


@dataclass
class RankedDoc:
    rank: int
    score: float
    content: str
    source: str


class RagPipeline:
    def __init__(
        self,
        faiss_dir: str = "FAISS",
        hf_repo_id: str = DEFAULT_HF_REPO,
        embedding_model: str = DEFAULT_EMBEDDING,
        reranker_model: str = DEFAULT_RERANKER,
        device: str = "cpu",
        retrieve_k: int = 100,
        top_n: int = 5,
    ):
        self.faiss_dir = Path(faiss_dir)
        self.hf_repo_id = hf_repo_id
        self.embedding_model = embedding_model
        self.reranker_model = reranker_model
        self.device = device
        self.retrieve_k = retrieve_k
        self.top_n = top_n

        self.embeddings: Optional[HuggingFaceEmbeddings] = None
        self.vectorstore: Optional[FAISS] = None
        self.reranker_tokenizer = None
        self.reranker_model_obj = None
        self._ready = False

    @property
    def ready(self) -> bool:
        return self._ready

    def ensure_faiss(self, progress_cb=None) -> Path:
        index_file = self.faiss_dir / "index.faiss"
        pkl_file = self.faiss_dir / "index.pkl"
        if index_file.exists() and pkl_file.exists():
            if progress_cb:
                progress_cb(f"FAISS already present at {self.faiss_dir}")
            return self.faiss_dir

        self.faiss_dir.mkdir(parents=True, exist_ok=True)
        if progress_cb:
            progress_cb(
                f"Downloading {self.hf_repo_id} into {self.faiss_dir} "
                "(~27 GB — first run only)..."
            )
        snapshot_download(
            repo_id=self.hf_repo_id,
            repo_type="dataset",
            local_dir=str(self.faiss_dir),
            local_dir_use_symlinks=False,
        )
        if not index_file.exists() or not pkl_file.exists():
            raise FileNotFoundError(
                f"Download finished but index.faiss / index.pkl missing under {self.faiss_dir}"
            )
        if progress_cb:
            progress_cb("FAISS download complete.")
        return self.faiss_dir

    def load(self, progress_cb=None) -> None:
        if self._ready:
            return

        self.ensure_faiss(progress_cb=progress_cb)

        if progress_cb:
            progress_cb(f"Loading encoder {self.embedding_model} on {self.device}...")
        self.embeddings = HuggingFaceEmbeddings(
            model_name=self.embedding_model,
            model_kwargs={"device": self.device},
        )

        if progress_cb:
            progress_cb(f"Loading FAISS from {self.faiss_dir}...")
        self.vectorstore = FAISS.load_local(
            str(self.faiss_dir),
            self.embeddings,
            allow_dangerous_deserialization=True,
        )

        if progress_cb:
            progress_cb(f"Loading reranker {self.reranker_model}...")
        self.reranker_tokenizer = AutoTokenizer.from_pretrained(self.reranker_model)
        self.reranker_model_obj = AutoModelForSequenceClassification.from_pretrained(
            self.reranker_model
        )
        self.reranker_model_obj.eval()
        if self.device.startswith("cuda") and torch.cuda.is_available():
            self.reranker_model_obj.to(self.device)

        self._ready = True
        if progress_cb:
            progress_cb("RAG pipeline ready.")

    def retrieve_and_rerank(self, query: str, top_n: Optional[int] = None) -> List[RankedDoc]:
        if not self._ready:
            raise RuntimeError("Call load() before retrieve_and_rerank().")

        n = top_n or self.top_n
        retriever = self.vectorstore.as_retriever(
            search_type="similarity",
            search_kwargs={"k": self.retrieve_k},
        )
        results = retriever.get_relevant_documents(query)
        if not results:
            return []

        pairs = [(query, doc.page_content) for doc in results]
        encoded = self.reranker_tokenizer.batch_encode_plus(
            pairs,
            padding=True,
            truncation=True,
            return_tensors="pt",
            max_length=512,
        )
        if self.device.startswith("cuda") and torch.cuda.is_available():
            encoded = {k: v.to(self.device) for k, v in encoded.items()}

        with torch.no_grad():
            scores = self.reranker_model_obj(**encoded).logits.squeeze(-1)
            if scores.ndim == 0:
                scores = scores.unsqueeze(0)
            scores = scores.detach().cpu()

        ranked = sorted(zip(scores.tolist(), results), key=lambda x: x[0], reverse=True)

        unique: List[RankedDoc] = []
        seen = set()
        for score, doc in ranked:
            text = doc.page_content
            if text in seen:
                continue
            seen.add(text)
            unique.append(
                RankedDoc(
                    rank=len(unique) + 1,
                    score=float(score),
                    content=text,
                    source=str(doc.metadata.get("source", "unknown")),
                )
            )
            if len(unique) >= n:
                break
        return unique


STEP_PROMPT = PromptTemplate.from_template(
    """
You are an O-RAN / 3GPP assistant for procedural flow generation.
Use the retrieved context below to produce a numbered list of test-case steps.
Each step must be one clear sentence that names the message and the entities
(e.g. UE, gNB-DU, gNB-CU-CP, AMF).

Context:
{context}

User request:
{input}

Rules:
- Output ONLY numbered steps, one per line, like: 1. The UE sends ...
- Do not invent messages that are not supported by the context.
- Keep steps in chronological order.
"""
)


def format_context(docs: List[RankedDoc]) -> str:
    parts = []
    for d in docs:
        parts.append(f"[rank {d.rank} | score {d.score:.4f} | {d.source}]\n{d.content}")
    return "\n\nDocument:\n\n".join(parts)


def parse_numbered_steps(text: str) -> List[str]:
    steps: List[str] = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        m = re.match(r"^\s*\d+[\.\)\-:]\s*(.+)$", line)
        if m:
            steps.append(m.group(1).strip())
        elif steps and not line.lower().startswith("confidence"):
            # continuation of previous step
            steps[-1] = f"{steps[-1]} {line}".strip()
    return steps


def draft_steps_with_litellm(
    query: str,
    docs: List[RankedDoc],
    model: str,
    api_key: Optional[str] = None,
    api_base: Optional[str] = None,
    temperature: float = 0.3,
    max_tokens: int = 4000,
) -> Tuple[List[str], str]:
    """Draft steps via LiteLLM. Returns (steps, raw_text)."""
    import litellm

    litellm.drop_params = True
    prompt = STEP_PROMPT.format(input=query, context=format_context(docs))
    kwargs = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    if api_key:
        kwargs["api_key"] = api_key
    if api_base:
        kwargs["api_base"] = api_base

    response = litellm.completion(**kwargs)
    raw = response.choices[0].message.content or ""
    return parse_numbered_steps(raw), raw


def steps_to_val_llm_json(steps: List[str]) -> str:
    cleaned = [s.strip() for s in steps if s and s.strip()]
    return json.dumps(cleaned, indent=2, ensure_ascii=False)


def save_steps_json(steps: List[str], path: str) -> str:
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    text = steps_to_val_llm_json(steps)
    out.write_text(text, encoding="utf-8")
    return str(out.resolve())
