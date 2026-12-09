"""Settings: LLM (shared or full Gen/Val/Agent) + FAISS (device/cpu-gpu)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from ngl.config import get_settings, repo_root
from ngl.toolkit_config import clear_toolkit_cache, load_toolkit, toolkit_yaml_path

router = APIRouter(prefix="/settings", tags=["settings"])


class RoleLlm(BaseModel):
    model: Optional[str] = None
    api_base: Optional[str] = None
    api_key: Optional[str] = None
    clear_api_key: bool = False
    temperature: Optional[float] = None
    top_p: Optional[float] = None
    max_tokens: Optional[int] = None


class LlmSettingsIn(BaseModel):
    model: str = ""
    api_base: Optional[str] = None
    api_key: Optional[str] = None
    clear_api_key: bool = False
    temperature: float = 0.2
    top_p: float = 0.7
    max_tokens: int = 4000
    use_shared_for_all: bool = True
    generator: RoleLlm = Field(default_factory=RoleLlm)
    validator: RoleLlm = Field(default_factory=RoleLlm)
    agent: RoleLlm = Field(default_factory=RoleLlm)
    fixer: RoleLlm = Field(default_factory=RoleLlm)


class FaissSettingsIn(BaseModel):
    hf_repo: str = ""
    embedding_model: str = ""
    reranker_model: str = ""
    retrieve_k: int = 100
    device: str = "cpu"  # cpu | cuda | cuda:0 | mps …


def _config_path() -> Path:
    settings = get_settings()
    path = settings.litellm_config_path
    if not path.is_file():
        example = repo_root() / "config" / "litellm-config.example.json"
        if example.is_file():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(example.read_text(encoding="utf-8"), encoding="utf-8")
    return path


def _toolkit_yaml_path() -> Path:
    return toolkit_yaml_path()


def _mask_key(key: Any) -> str | None:
    if not key or not isinstance(key, str):
        return None
    if len(key) <= 8:
        return "********"
    return f"{key[:4]}…{key[-4:]}"


def _public_role(role: dict[str, Any]) -> dict[str, Any]:
    out = {k: v for k, v in (role or {}).items() if k != "api_key"}
    key = (role or {}).get("api_key")
    out["api_key_set"] = bool(key)
    out["api_key_masked"] = _mask_key(key)
    return out


def _merge_role_write(
    incoming: RoleLlm,
    previous: dict[str, Any],
) -> dict[str, Any]:
    data = incoming.model_dump(exclude_none=True)
    clear = bool(data.pop("clear_api_key", False))
    new_key = data.pop("api_key", None)
    prev = dict(previous or {})
    for k, v in data.items():
        if v == "" and k in ("model", "api_base"):
            prev.pop(k, None)
        elif v is not None:
            prev[k] = v
    if clear:
        prev.pop("api_key", None)
    elif new_key:
        prev["api_key"] = new_key
    # drop empty strings
    return {k: v for k, v in prev.items() if v not in (None, "")}


def _role_model(roles: dict[str, Any], name: str) -> str:
    return str((roles.get(name) or {}).get("model") or "").strip()


def read_llm_settings() -> dict[str, Any]:
    settings = get_settings()
    cfg = settings.llm_config_dict()
    llm = dict(cfg.get("llm") or {})
    roles = dict(cfg.get("roles") or {})
    shared = str(llm.get("model") or settings.default_llm_model or "").strip()

    gen_own = _role_model(roles, "generator")
    val_own = _role_model(roles, "validator")
    agent_own = _role_model(roles, "agent")
    fix_own = _role_model(roles, "fixer")

    if "use_shared_for_all" in cfg:
        use_shared = bool(cfg.get("use_shared_for_all"))
    else:
        use_shared = not (gen_own or val_own or agent_own)

    return {
        "model": shared,
        "api_base": llm.get("api_base") or settings.litellm_base_url or None,
        "api_key_set": bool(
            llm.get("api_key")
            or settings.litellm_api_key
            or settings.llm_api_key
            or settings.deepseek_api_key
            or settings.gemini_api_key
        ),
        "api_key_masked": _mask_key(
            llm.get("api_key")
            or settings.litellm_api_key
            or settings.llm_api_key
            or settings.deepseek_api_key
            or settings.gemini_api_key
        ),
        "temperature": float(llm.get("temperature", 0.2)),
        "top_p": float(llm.get("top_p", 0.7)),
        "max_tokens": int(llm.get("max_tokens", 4000)),
        "use_shared_for_all": use_shared,
        "generator": _public_role(roles.get("generator") or {}),
        "validator": _public_role(roles.get("validator") or {}),
        "agent": _public_role(roles.get("agent") or {}),
        "fixer": _public_role(roles.get("fixer") or {}),
        "effective": {
            "gen": gen_own or shared,
            "val": val_own or shared,
            "agent": agent_own or settings.resolved_agent_model() or shared,
            "fixer": fix_own or val_own or shared,
        },
    }


def read_faiss_settings() -> dict[str, Any]:
    settings = get_settings()
    g = settings.gen_defaults
    cfg = settings.llm_config_dict()
    device = str(
        (load_toolkit().get("gen") or {}).get("device")
        or cfg.get("device")
        or "cpu"
    )
    from ngl import gen_state

    snap = gen_state.snapshot()
    faiss_on_disk = (settings.faiss_dir / "index.faiss").is_file() and (
        settings.faiss_dir / "index.pkl"
    ).is_file()
    if snap.get("ready"):
        status, detail = "ok", snap.get("status") or "ready"
    elif snap.get("loading"):
        status, detail = "degraded", snap.get("status") or "loading"
    elif faiss_on_disk:
        status, detail = "degraded", "index on disk · not loaded"
    else:
        status, detail = "down", "not loaded"
    return {
        "hf_repo": g.get("hf_repo") or "",
        "embedding_model": g.get("embedding_model") or "",
        "reranker_model": g.get("reranker_model") or "",
        "retrieve_k": int(g.get("retrieve_k") or 100),
        "device": device,
        "faiss_dir": str(settings.faiss_dir),
        "status": status,
        "detail": detail,
        "ready": bool(snap.get("ready")),
        "loading": bool(snap.get("loading")),
    }


@router.get("/llm")
def get_llm_settings():
    return read_llm_settings()


@router.put("/llm")
def put_llm_settings(body: LlmSettingsIn):
    path = _config_path()
    cfg: dict[str, Any] = {}
    if path.is_file():
        try:
            cfg = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            cfg = {}

    prev_roles = dict(cfg.get("roles") or {})
    llm = dict(cfg.get("llm") or {})
    prev_key = llm.get("api_key")

    if body.use_shared_for_all:
        llm.update(
            {
                "model": body.model,
                "api_base": body.api_base,
                "temperature": body.temperature,
                "top_p": body.top_p,
                "max_tokens": body.max_tokens,
            }
        )
        if body.clear_api_key:
            llm["api_key"] = None
        elif body.api_key:
            llm["api_key"] = body.api_key
        else:
            llm["api_key"] = prev_key
        roles = {
            "generator": {},
            "validator": {},
            "agent": {},
            "fixer": {},
        }
    else:
        # Independent Gen / Val / Agent — shared block is optional fallback only
        llm.update(
            {
                "model": body.model or llm.get("model") or "",
                "api_base": body.api_base if body.api_base is not None else llm.get("api_base"),
                "temperature": body.temperature,
                "top_p": body.top_p,
                "max_tokens": body.max_tokens,
            }
        )
        if body.clear_api_key:
            llm["api_key"] = None
        elif body.api_key:
            llm["api_key"] = body.api_key
        else:
            llm["api_key"] = prev_key

        roles = {
            "generator": _merge_role_write(body.generator, prev_roles.get("generator") or {}),
            "validator": _merge_role_write(body.validator, prev_roles.get("validator") or {}),
            "agent": _merge_role_write(body.agent, prev_roles.get("agent") or {}),
            "fixer": _merge_role_write(body.fixer, prev_roles.get("fixer") or {})
            or _merge_role_write(body.validator, prev_roles.get("validator") or {}),
        }

    cfg["llm"] = llm
    cfg["roles"] = roles
    cfg["use_shared_for_all"] = body.use_shared_for_all
    # device lives under FAISS settings; keep existing if present
    if "device" not in cfg:
        cfg["device"] = "cpu"

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(cfg, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    get_settings.cache_clear()
    return {"ok": True, "settings": read_llm_settings()}


@router.get("/faiss")
def get_faiss_settings():
    return read_faiss_settings()


@router.put("/faiss")
def put_faiss_settings(body: FaissSettingsIn):
    """Persist FAISS / encoder settings into toolkit.yaml gen + litellm device."""
    import yaml  # type: ignore

    device = (body.device or "cpu").strip() or "cpu"
    path = _toolkit_yaml_path()
    data: dict[str, Any] = {}
    if path.is_file():
        try:
            data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(400, f"Cannot parse toolkit.yaml: {exc}") from exc
    if not isinstance(data, dict):
        data = {}

    gen = dict(data.get("gen") or {})
    gen.update(
        {
            "hf_repo": body.hf_repo.strip(),
            "embedding_model": body.embedding_model.strip(),
            "reranker_model": body.reranker_model.strip(),
            "retrieve_k": int(body.retrieve_k or 100),
            "device": device,
        }
    )
    data["gen"] = gen
    # keep llm.device in sync for older readers
    llm = dict(data.get("llm") or {})
    llm["device"] = device
    data["llm"] = llm

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        yaml.safe_dump(data, sort_keys=False, allow_unicode=True),
        encoding="utf-8",
    )

    # also mirror device into litellm-config.json
    cfg_path = _config_path()
    cfg: dict[str, Any] = {}
    if cfg_path.is_file():
        try:
            cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            cfg = {}
    cfg["device"] = device
    cfg["faiss"] = {
        "hf_repo": body.hf_repo.strip(),
        "embedding_model": body.embedding_model.strip(),
        "reranker_model": body.reranker_model.strip(),
        "retrieve_k": int(body.retrieve_k or 100),
        "device": device,
    }
    cfg_path.write_text(json.dumps(cfg, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    clear_toolkit_cache()
    get_settings.cache_clear()
    return {"ok": True, "settings": read_faiss_settings()}
