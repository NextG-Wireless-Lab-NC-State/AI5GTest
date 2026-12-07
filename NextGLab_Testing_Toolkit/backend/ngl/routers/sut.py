"""System-under-test API for agent remediations."""

from __future__ import annotations

from pathlib import Path
from typing import Any, List, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from ngl import sut as sut_svc
from ngl.toolkit_config import sut_config

router = APIRouter(prefix="/sut", tags=["sut"])


class WriteBody(BaseModel):
    path: str
    content: str
    reason: str = ""


class PatchBody(BaseModel):
    path: str
    old: str
    new: str
    reason: str = ""


class RemediateBody(BaseModel):
    steps: List[str] = Field(default_factory=list)
    anomalies: List[dict[str, Any]] = Field(default_factory=list)
    explanations: List[str] = Field(default_factory=list)


class ConnectBody(BaseModel):
    root: str
    enabled: Optional[bool] = None


def _sut_info_payload() -> dict[str, Any]:
    cfg = sut_config()
    try:
        root = str(sut_svc.sut_root())
        enabled = bool(cfg.get("enabled", True))
        err = None
        exists = Path(root).is_dir()
    except Exception as exc:  # noqa: BLE001
        root = str(cfg.get("root") or "")
        enabled = bool(cfg.get("enabled", True))
        err = str(exc)
        exists = False
    linked = bool(cfg.get("linked", False))
    return {
        "enabled": enabled,
        "root": root,
        "root_configured": str(cfg.get("root") or ""),
        "exists": exists,
        # Only "connected" after an explicit Connect (linked), not merely because ./sut exists
        "connected": bool(linked and enabled and exists),
        "linked": linked,
        "editable_globs": cfg.get("editable_globs") or [],
        "deny_globs": cfg.get("deny_globs") or [],
        "error": err,
    }


@router.get("")
@router.get("/")
def sut_info():
    return _sut_info_payload()


@router.post("/connect")
def sut_connect(body: ConnectBody):
    """Point the toolkit at a lab stack directory (configs + packet captures)."""
    from ngl.toolkit_config import update_sut_root

    root = (body.root or "").strip()
    if not root:
        raise HTTPException(400, "root path required")
    try:
        cfg = update_sut_root(root, enabled=True if body.enabled is None else body.enabled)
        # Re-resolve after cache clear
        resolved = str(sut_svc.sut_root())
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(400, str(exc)) from exc
    return {
        "ok": True,
        **_sut_info_payload(),
        "root": resolved,
        "root_configured": cfg.get("root"),
    }


@router.get("/tree")
def sut_tree(limit: int = 500):
    try:
        items = sut_svc.list_tree(limit=limit)
    except sut_svc.SutError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"items": items, "count": len(items)}


@router.get("/file")
def sut_read(path: str):
    try:
        return sut_svc.read_file(path)
    except sut_svc.SutError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.put("/file")
def sut_write(body: WriteBody):
    try:
        return {"ok": True, **sut_svc.write_file(body.path, body.content, reason=body.reason)}
    except sut_svc.SutError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.post("/patch")
def sut_patch(body: PatchBody):
    try:
        return {
            "ok": True,
            **sut_svc.apply_patch(body.path, body.old, body.new, reason=body.reason),
        }
    except sut_svc.SutError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.post("/remediate")
def sut_remediate(body: RemediateBody):
    """Propose SUT remediations from Val/Debug anomalies (agent then applies writes/patches)."""
    try:
        proposals = sut_svc.propose_sut_fixes_from_anomalies(
            anomalies=body.anomalies,
            steps=body.steps,
            val_explanations=body.explanations,
        )
    except sut_svc.SutError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"ok": True, "proposals": proposals, "count": len(proposals)}


class ImportCaptureBody(BaseModel):
    path: str
    dest_name: Optional[str] = None


@router.get("/captures")
def sut_captures(limit: int = 100):
    """Protocol packet captures under the SUT (JSON windows for Val-LLM)."""
    try:
        items = sut_svc.list_protocol_captures(limit=limit)
    except sut_svc.SutError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"items": items, "count": len(items)}


@router.post("/captures/import")
def sut_import_capture(body: ImportCaptureBody):
    """Copy a SUT capture into data/logs and return an artifact for the active run."""
    try:
        return sut_svc.import_protocol_capture(body.path, dest_name=body.dest_name)
    except sut_svc.SutError as exc:
        raise HTTPException(400, str(exc)) from exc
