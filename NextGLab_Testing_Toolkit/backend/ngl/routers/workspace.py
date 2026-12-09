"""Operator/agent Files workspace — browse and edit agent-created scripts & artifacts."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from ngl.toolkit_config import repo_root

router = APIRouter(prefix="/workspace", tags=["workspace"])

_DENY_NAMES = {".env", ".git"}
_DENY_SUFFIXES = {".pem", ".key", ".p12", ".pfx"}
_MAX_READ = 2_000_000


def _root() -> Path:
    path = repo_root() / "workspace"
    path.mkdir(parents=True, exist_ok=True)
    return path.resolve()


def _safe(rel: str) -> Path:
    root = _root()
    clean = (rel or "").replace("\\", "/").lstrip("/")
    if not clean or clean in {".", ".."}:
        raise HTTPException(400, "path required")
    parts = Path(clean).parts
    if any(p in ("..", "") for p in parts):
        raise HTTPException(400, "invalid path")
    if any(p in _DENY_NAMES for p in parts):
        raise HTTPException(403, "path denied")
    if ".pcap_work" in parts:
        raise HTTPException(403, "internal merge dir")
    target = (root / clean).resolve()
    if not str(target).startswith(str(root)):
        raise HTTPException(403, "path escapes workspace")
    if target.name in _DENY_NAMES or target.suffix.lower() in _DENY_SUFFIXES:
        raise HTTPException(403, "path denied")
    return target


@router.get("")
def workspace_info():
    root = _root()
    return {
        "root": str(root),
        "relative": "workspace",
        "purpose": "Agent-created scripts, converted captures, notes — editable in Files tab",
    }


@router.get("/tree")
def workspace_tree(limit: int = 400):
    root = _root()
    items: list[dict] = []
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        if path.name.startswith(".") and path.name != ".gitkeep":
            continue
        if ".pcap_work" in path.parts:
            continue
        rel = str(path.relative_to(root)).replace("\\", "/")
        items.append(
            {
                "path": rel,
                "size": path.stat().st_size,
                "editable": path.suffix.lower()
                in {".py", ".json", ".md", ".txt", ".yaml", ".yml", ".sh", ".ps1", ".ts", ".js"},
            }
        )
        if len(items) >= limit:
            break
    return {"items": items, "count": len(items), "root": str(root)}


@router.get("/file")
def workspace_read(path: str):
    target = _safe(path)
    if not target.is_file():
        raise HTTPException(404, "file not found")
    if target.stat().st_size > _MAX_READ:
        raise HTTPException(400, "file too large to open in editor")
    try:
        content = target.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        raise HTTPException(400, "binary file — download from disk instead") from None
    return {"path": path.replace("\\", "/"), "content": content, "size": target.stat().st_size}


class WriteBody(BaseModel):
    path: str
    content: str = ""
    reason: str = ""


@router.put("/file")
def workspace_write(body: WriteBody):
    target = _safe(body.path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(body.content, encoding="utf-8")
    return {"ok": True, "path": body.path.replace("\\", "/"), "size": target.stat().st_size, "reason": body.reason}


class PatchBody(BaseModel):
    path: str
    old: str
    new: str
    reason: str = ""


@router.post("/patch")
def workspace_patch(body: PatchBody):
    target = _safe(body.path)
    if not target.is_file():
        raise HTTPException(404, "file not found")
    text = target.read_text(encoding="utf-8")
    if body.old not in text:
        raise HTTPException(400, "old snippet not found")
    text = text.replace(body.old, body.new, 1)
    target.write_text(text, encoding="utf-8")
    return {"ok": True, "path": body.path.replace("\\", "/"), "reason": body.reason}
