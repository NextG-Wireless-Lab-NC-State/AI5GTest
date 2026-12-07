"""Artifact upload / list / get."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from pydantic import BaseModel

from ngl import store
from ngl.config import get_settings

router = APIRouter(prefix="/artifacts", tags=["artifacts"])


class RegisterBody(BaseModel):
    kind: str
    path: str
    name: Optional[str] = None


@router.get("")
def list_artifacts(kind: Optional[str] = None, limit: int = 50):
    items = store.list_artifacts(kind=kind, limit=limit)
    return {"items": items, "count": len(items)}


@router.get("/{art_id}")
def get_artifact(art_id: str):
    art = store.get_artifact(art_id)
    if not art:
        raise HTTPException(404, "artifact not found")
    body = None
    path = art.get("path")
    if path and Path(path).is_file():
        try:
            body = json.loads(Path(path).read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            body = Path(path).read_text(encoding="utf-8")[:50_000]
    return {**art, "body": body}


@router.post("/upload")
async def upload_artifact(
    kind: str = Form("logs"),
    file: UploadFile = File(...),
):
    settings = get_settings()
    if kind not in {"logs", "steps", "other"}:
        raise HTTPException(400, "kind must be logs|steps|other")
    dest_dir = settings.logs_dir if kind == "logs" else settings.uploads_dir
    if kind == "steps":
        dest_dir = settings.export_dir
    dest_dir.mkdir(parents=True, exist_ok=True)
    name = Path(file.filename or "upload.json").name
    dest = dest_dir / name
    with dest.open("wb") as f:
        shutil.copyfileobj(file.file, f)

    # basic JSON check for logs/steps
    meta: dict = {}
    try:
        data = json.loads(dest.read_text(encoding="utf-8"))
        if isinstance(data, list):
            meta["count"] = len(data)
    except Exception:  # noqa: BLE001
        pass

    art = store.save_artifact(kind=kind, name=name, path=str(dest.resolve()), meta=meta)
    return {"ok": True, "artifact": art}


@router.post("/register")
def register_artifact(body: RegisterBody):
    path = Path(body.path)
    if not path.is_file():
        raise HTTPException(404, f"file not found: {body.path}")
    art = store.save_artifact(
        kind=body.kind,
        name=body.name or path.name,
        path=str(path.resolve()),
    )
    return {"ok": True, "artifact": art}
