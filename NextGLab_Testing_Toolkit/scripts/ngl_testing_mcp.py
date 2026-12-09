#!/usr/bin/env python3
"""NextGLab Testing Toolkit MCP — full API surface for OpenCode (stdio)."""

from __future__ import annotations

import os
import sys
from typing import Any, Optional

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path[:0] = [os.path.join(_ROOT, "backend"), _ROOT]

import httpx

API = os.environ.get("NEXTGLAB_API_BASE", os.environ.get("NGL_API_BASE", "http://127.0.0.1:8000")).rstrip("/")

try:
    from mcp.server.mcpserver import MCPServer

    server = MCPServer(
        name="nextglab-testing",
        instructions=(
            "NextGLab Testing Toolkit agent tools. Own the loop: library → generate → "
            "validate → debug → remediate SUT → re-verify. Prefer these over inventing APIs."
        ),
    )
except ImportError:  # pragma: no cover
    from mcp.server.fastmcp import FastMCP

    server = FastMCP("nextglab-testing")


def _http(method: str, path: str, **kwargs: Any) -> Any:
    url = f"{API}{path}"
    timeout = kwargs.pop("timeout", 600.0)
    with httpx.Client(timeout=timeout) as client:
        resp = client.request(method, url, **kwargs)
        resp.raise_for_status()
        if not resp.content:
            return {"ok": True}
        try:
            return resp.json()
        except Exception:  # noqa: BLE001
            return {"text": resp.text}


def tool(fn):
    return server.tool()(fn)


@tool
def env_connection() -> dict[str, Any]:
    return _http("GET", "/api/env/connection")


@tool
def get_stack() -> dict[str, Any]:
    return _http("GET", "/api/stack")


@tool
def list_runs(limit: int = 50, status: str = "", kind: str = "") -> dict[str, Any]:
    """List runs. kind: agent (chats) | validation (experiments). status: active | completed | empty."""
    q = f"?limit={limit}"
    if status:
        q += f"&status={status}"
    if kind:
        q += f"&kind={kind}"
    return _http("GET", f"/api/runs{q}")


@tool
def get_run(run_id: str) -> dict[str, Any]:
    return _http("GET", f"/api/runs/{run_id}")


@tool
def create_run(
    case_id: str = "",
    case_title: str = "",
    steps: Optional[list[str]] = None,
    log_artifact_id: str = "",
    log_file: str = "",
    log_name: str = "",
    title: str = "",
) -> dict[str, Any]:
    """Bind one test case + one protocol log as a workspace run."""
    body: dict[str, Any] = {
        "steps": steps or [],
        "kind": "validation",
    }
    if case_id:
        body["case_id"] = case_id
    if case_title:
        body["case_title"] = case_title
    if title:
        body["title"] = title
    if log_artifact_id:
        body["log_artifact_id"] = log_artifact_id
    if log_file:
        body["log_file"] = log_file
    if log_name:
        body["log_name"] = log_name
    return _http("POST", "/api/runs", json=body)


@tool
def stop_run(run_id: str, reason: str = "operator stop") -> dict[str, Any]:
    return _http("POST", f"/api/runs/{run_id}/stop", json={"reason": reason})


@tool
def list_sut_captures(limit: int = 100) -> dict[str, Any]:
    """Protocol packet captures under the SUT root (JSON windows for Val)."""
    return _http("GET", f"/api/sut/captures?limit={limit}")


@tool
def import_sut_capture(path: str, dest_name: str = "") -> dict[str, Any]:
    """Copy a SUT protocol JSON into data/logs and attach as an artifact for Validate."""
    body: dict[str, Any] = {"path": path}
    if dest_name:
        body["dest_name"] = dest_name
    return _http("POST", "/api/sut/captures/import", json=body)


@tool
def ingest_capture(path: str, name: str = "") -> dict[str, Any]:
    """Register a PCAP/PCAPNG/JSON capture for Val (converts PCAP → log windows).

    Prefer this when the operator gave a filesystem path. Chat uploads already
    yield a log_artifact_id — pass that to create_run / run_validation directly.
    """
    body: dict[str, Any] = {"kind": "logs", "path": path}
    if name:
        body["name"] = name
    return _http("POST", "/api/artifacts/register", json=body)


@tool
def process_pcap(
    file_1: str,
    file_2: str = "",
    file_3: str = "",
    output_name: str = "decoded.json",
    dest: str = "workspace",
    register_as_logs: bool = True,
) -> dict[str, Any]:
    """Run toolkit PCAP analyzer (mergecap + pyshark) → Val JSON windows.

    Writes under workspace/ by default so the Files tab can show/edit the result.
    Then use log_artifact_id with create_run / run_validation.
    """
    files = [p for p in (file_1, file_2, file_3) if p]
    return _http(
        "POST",
        "/api/artifacts/process-pcap",
        json={
            "files": files,
            "output_name": output_name,
            "dest": dest,
            "register_as_logs": register_as_logs,
        },
        timeout=1800.0,
    )


@tool
def workspace_info() -> dict[str, Any]:
    """Root of the operator/agent Files workspace (scripts, converted captures)."""
    return _http("GET", "/api/workspace")


@tool
def workspace_tree(limit: int = 200) -> dict[str, Any]:
    return _http("GET", "/api/workspace/tree", params={"limit": limit})


@tool
def workspace_read(path: str) -> dict[str, Any]:
    return _http("GET", "/api/workspace/file", params={"path": path})


@tool
def workspace_write(path: str, content: str, reason: str = "") -> dict[str, Any]:
    """Create/overwrite a file under workspace/ (visible in Files tab)."""
    return _http(
        "PUT",
        "/api/workspace/file",
        json={"path": path, "content": content, "reason": reason},
    )


@tool
def workspace_patch(path: str, old: str, new: str, reason: str = "") -> dict[str, Any]:
    return _http(
        "POST",
        "/api/workspace/patch",
        json={"path": path, "old": old, "new": new, "reason": reason},
    )


@tool
def gen_status() -> dict[str, Any]:
    return _http("GET", "/api/gen/status")


@tool
def gen_load(
    hf_repo: str = "",
    embedding_model: str = "",
    reranker_model: str = "",
    device: str = "",
    retrieve_k: int = 0,
) -> dict[str, Any]:
    body: dict[str, Any] = {}
    if hf_repo:
        body["hf_repo"] = hf_repo
    if embedding_model:
        body["embedding_model"] = embedding_model
    if reranker_model:
        body["reranker_model"] = reranker_model
    if device:
        body["device"] = device
    if retrieve_k:
        body["retrieve_k"] = retrieve_k
    return _http("POST", "/api/gen/load", json=body, timeout=3600.0)


@tool
def gen_search(
    query: str,
    top_n: int = 5,
    draft_with_llm: bool = True,
    llm_model: str = "",
) -> dict[str, Any]:
    return _http(
        "POST",
        "/api/gen/search",
        json={
            "query": query,
            "top_n": top_n,
            "draft_with_llm": draft_with_llm,
            "llm_model": llm_model,
        },
        timeout=600.0,
    )


@tool
def export_steps(steps: list[str], filename: str = "tc_steps.json") -> dict[str, Any]:
    return _http("POST", "/api/gen/export", json={"steps": steps, "filename": filename})


@tool
def list_testcases() -> dict[str, Any]:
    return _http("GET", "/api/testcases")


@tool
def get_testcase(case_id: str) -> dict[str, Any]:
    return _http("GET", f"/api/testcases/{case_id}")


@tool
def save_testcase(
    title: str,
    category: str = "General",
    query: str = "",
    steps: Optional[list[str]] = None,
    tags: Optional[list[str]] = None,
    case_id: str = "",
    status: str = "draft",
) -> dict[str, Any]:
    body: dict[str, Any] = {
        "title": title,
        "category": category,
        "query": query,
        "steps": steps or [],
        "tags": tags or [],
        "status": status,
    }
    if case_id:
        body["id"] = case_id
        try:
            return _http("PUT", f"/api/testcases/{case_id}", json=body)
        except Exception:
            pass
    return _http("POST", "/api/testcases", json=body)


@tool
def run_validation(
    steps: Optional[list[str]] = None,
    steps_path: str = "",
    log_file: str = "",
    log_artifact_id: str = "",
    run_id: str = "",
    case_id: str = "",
) -> dict[str, Any]:
    body: dict[str, Any] = {}
    if steps:
        body["steps"] = steps
    if steps_path:
        body["steps_path"] = steps_path
    if log_file:
        body["log_file"] = log_file
    if log_artifact_id:
        body["log_artifact_id"] = log_artifact_id
    if run_id:
        body["run_id"] = run_id
    if case_id:
        body["case_id"] = case_id
    return _http("POST", "/api/val/run", json=body, timeout=3600.0)


@tool
def run_debug(
    steps: Optional[list[str]] = None,
    steps_path: str = "",
    log_file: str = "",
    log_artifact_id: str = "",
    validation_id: str = "",
    run_id: str = "",
    case_id: str = "",
    start_step: int = 1,
) -> dict[str, Any]:
    body: dict[str, Any] = {"start_step": start_step}
    if steps:
        body["steps"] = steps
    if steps_path:
        body["steps_path"] = steps_path
    if log_file:
        body["log_file"] = log_file
    if log_artifact_id:
        body["log_artifact_id"] = log_artifact_id
    if validation_id:
        body["validation_id"] = validation_id
    if run_id:
        body["run_id"] = run_id
    if case_id:
        body["case_id"] = case_id
    return _http("POST", "/api/debug/run", json=body, timeout=3600.0)


@tool
def list_val_debug_logs(kind: str = "", limit: int = 50) -> dict[str, Any]:
    params: dict[str, Any] = {"limit": limit}
    if kind:
        params["kind"] = kind
    return _http("GET", "/api/logs", params=params)


@tool
def get_val_debug_log(log_id: str) -> dict[str, Any]:
    return _http("GET", f"/api/logs/{log_id}")


@tool
def propose_autofix(
    steps: list[str],
    anomalies: Optional[list[dict[str, Any]]] = None,
    run_id: str = "",
) -> dict[str, Any]:
    body: dict[str, Any] = {"steps": steps, "anomalies": anomalies or []}
    if run_id:
        body["run_id"] = run_id
    return _http("POST", "/api/runs/autofix", json=body)


@tool
def sut_info() -> dict[str, Any]:
    return _http("GET", "/api/sut")


@tool
def sut_tree(limit: int = 200) -> dict[str, Any]:
    return _http("GET", "/api/sut/tree", params={"limit": limit})


@tool
def sut_read(path: str) -> dict[str, Any]:
    return _http("GET", "/api/sut/file", params={"path": path})


@tool
def sut_write(path: str, content: str, reason: str = "") -> dict[str, Any]:
    return _http("PUT", "/api/sut/file", json={"path": path, "content": content, "reason": reason})


@tool
def sut_patch(path: str, old: str, new: str, reason: str = "") -> dict[str, Any]:
    return _http(
        "POST",
        "/api/sut/patch",
        json={"path": path, "old": old, "new": new, "reason": reason},
    )


@tool
def sut_remediate(
    steps: list[str],
    anomalies: Optional[list[dict[str, Any]]] = None,
    explanations: Optional[list[str]] = None,
) -> dict[str, Any]:
    """Propose SUT remediations from Val/Debug anomalies, then use sut_write/sut_patch."""
    return _http(
        "POST",
        "/api/sut/remediate",
        json={
            "steps": steps,
            "anomalies": anomalies or [],
            "explanations": explanations or [],
        },
    )


@tool
def get_llm_settings() -> dict[str, Any]:
    return _http("GET", "/api/settings/llm")


def _role_body(
    model: str = "",
    api_base: str = "",
    api_key: str = "",
    temperature: float | None = None,
    top_p: float | None = None,
    max_tokens: int | None = None,
) -> dict[str, Any]:
    out: dict[str, Any] = {}
    if model:
        out["model"] = model
    if api_base:
        out["api_base"] = api_base
    if api_key:
        out["api_key"] = api_key
    if temperature is not None:
        out["temperature"] = temperature
    if top_p is not None:
        out["top_p"] = top_p
    if max_tokens is not None:
        out["max_tokens"] = max_tokens
    return out


@tool
def update_llm_settings(
    model: str = "",
    temperature: float = 0.2,
    top_p: float = 0.7,
    max_tokens: int = 4000,
    api_base: str = "",
    api_key: str = "",
    use_shared_for_all: bool = True,
    gen_model: str = "",
    gen_api_base: str = "",
    gen_api_key: str = "",
    gen_temperature: float = -1.0,
    gen_top_p: float = -1.0,
    gen_max_tokens: int = -1,
    val_model: str = "",
    val_api_base: str = "",
    val_api_key: str = "",
    val_temperature: float = -1.0,
    val_top_p: float = -1.0,
    val_max_tokens: int = -1,
    agent_model: str = "",
    agent_api_base: str = "",
    agent_api_key: str = "",
    agent_temperature: float = -1.0,
    agent_top_p: float = -1.0,
    agent_max_tokens: int = -1,
) -> dict[str, Any]:
    """Configure shared LLM or full independent Gen / Val / Agent (model, base, key, sampling)."""
    body: dict[str, Any] = {
        "model": model,
        "temperature": temperature,
        "top_p": top_p,
        "max_tokens": max_tokens,
        "api_base": api_base or None,
        "use_shared_for_all": use_shared_for_all,
        "fixer": {},
    }
    if api_key:
        body["api_key"] = api_key
    if use_shared_for_all:
        body["generator"] = {}
        body["validator"] = {}
        body["agent"] = {}
    else:
        body["generator"] = _role_body(
            gen_model,
            gen_api_base,
            gen_api_key,
            None if gen_temperature < 0 else gen_temperature,
            None if gen_top_p < 0 else gen_top_p,
            None if gen_max_tokens < 0 else gen_max_tokens,
        )
        body["validator"] = _role_body(
            val_model,
            val_api_base,
            val_api_key,
            None if val_temperature < 0 else val_temperature,
            None if val_top_p < 0 else val_top_p,
            None if val_max_tokens < 0 else val_max_tokens,
        )
        body["agent"] = _role_body(
            agent_model,
            agent_api_base,
            agent_api_key,
            None if agent_temperature < 0 else agent_temperature,
            None if agent_top_p < 0 else agent_top_p,
            None if agent_max_tokens < 0 else agent_max_tokens,
        )
    return _http("PUT", "/api/settings/llm", json=body)


@tool
def get_faiss_settings() -> dict[str, Any]:
    return _http("GET", "/api/settings/faiss")


@tool
def update_faiss_settings(
    hf_repo: str,
    embedding_model: str,
    reranker_model: str,
    retrieve_k: int = 100,
    device: str = "cpu",
) -> dict[str, Any]:
    """FAISS / encoder settings including cpu|cuda|mps device."""
    return _http(
        "PUT",
        "/api/settings/faiss",
        json={
            "hf_repo": hf_repo,
            "embedding_model": embedding_model,
            "reranker_model": reranker_model,
            "retrieve_k": retrieve_k,
            "device": device,
        },
    )


@tool
def get_artifact(art_id: str) -> dict[str, Any]:
    return _http("GET", f"/api/artifacts/{art_id}")


@tool
def list_artifacts(kind: str = "", limit: int = 30) -> dict[str, Any]:
    params: dict[str, Any] = {"limit": limit}
    if kind:
        params["kind"] = kind
    return _http("GET", "/api/artifacts", params=params)


@tool
def register_logs(path: str, kind: str = "logs") -> dict[str, Any]:
    return _http("POST", "/api/artifacts/register", json={"kind": kind, "path": path})


if __name__ == "__main__":
    if hasattr(server, "run"):
        try:
            server.run(transport="stdio")
        except TypeError:
            server.run()
    else:  # pragma: no cover
        raise SystemExit("MCP server has no run()")
