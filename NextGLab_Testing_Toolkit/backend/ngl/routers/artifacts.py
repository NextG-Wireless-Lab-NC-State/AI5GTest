"""Artifact upload / list / get — including PCAP → Val JSON ingest."""

from __future__ import annotations

import json
import shutil
import tempfile
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from pydantic import BaseModel

from ngl import store
from ngl.config import get_settings
from ngl.pcap_convert import ingest_upload, is_pcap

router = APIRouter(prefix="/artifacts", tags=["artifacts"])


class RegisterBody(BaseModel):
    kind: str
    path: str
    name: Optional[str] = None


class ProcessPcapBody(BaseModel):
    """Run the toolkit PCAP analyzer (mergecap + pyshark) on one or more files."""

    files: list[str]
    output_name: str = "decoded.json"
    register_as_logs: bool = True
    dest: str = "workspace"  # workspace | logs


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
    if kind not in {"logs", "steps", "other", "capture"}:
        raise HTTPException(400, "kind must be logs|steps|other|capture")
    kind_norm = "logs" if kind in {"logs", "capture"} else kind

    name = Path(file.filename or "upload.bin").name
    suffix = Path(name).suffix.lower()

    with tempfile.TemporaryDirectory(prefix="ngl_upload_") as tmp:
        tmp_path = Path(tmp) / name
        with tmp_path.open("wb") as f:
            shutil.copyfileobj(file.file, f)

        meta: dict = {"original_name": name}

        if kind_norm == "logs" and (is_pcap(tmp_path) or suffix == ".json"):
            try:
                dest, windows, conv_meta = ingest_upload(
                    tmp_path, settings.logs_dir, preferred_name=name
                )
            except Exception as exc:  # noqa: BLE001
                raise HTTPException(400, str(exc)) from exc
            meta.update(conv_meta)
            art = store.save_artifact(
                kind="logs",
                name=dest.name,
                path=str(dest.resolve()),
                meta=meta,
            )
            return {
                "ok": True,
                "artifact": art,
                "log_artifact_id": art["id"],
                "windows": windows,
                "path": str(dest.resolve()),
                "converted_from_pcap": bool(conv_meta.get("converted_from_pcap")),
            }

        dest_dir = settings.uploads_dir if kind_norm == "other" else settings.export_dir
        if kind_norm == "logs":
            dest_dir = settings.logs_dir
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest = dest_dir / name
        shutil.copy2(tmp_path, dest)
        try:
            data = json.loads(dest.read_text(encoding="utf-8"))
            if isinstance(data, list):
                meta["count"] = len(data)
                meta["windows"] = len(data)
        except Exception:  # noqa: BLE001
            pass
        art = store.save_artifact(
            kind=kind_norm, name=name, path=str(dest.resolve()), meta=meta
        )
        return {"ok": True, "artifact": art, "path": str(dest.resolve())}


@router.post("/register")
def register_artifact(body: RegisterBody):
    path = Path(body.path)
    if not path.is_file():
        raise HTTPException(404, f"file not found: {body.path}")

    settings = get_settings()
    kind = body.kind or "logs"
    meta: dict = {}
    final_path = path
    name = body.name or path.name

    if kind in {"logs", "capture"} and (is_pcap(path) or path.suffix.lower() == ".json"):
        try:
            dest, windows, conv_meta = ingest_upload(
                path, settings.logs_dir, preferred_name=name
            )
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(400, str(exc)) from exc
        final_path = dest
        name = dest.name
        kind = "logs"
        meta.update(conv_meta)
        meta["windows"] = windows

    art = store.save_artifact(
        kind=kind,
        name=name,
        path=str(final_path.resolve()),
        meta=meta,
    )
    return {
        "ok": True,
        "artifact": art,
        "log_artifact_id": art["id"] if kind == "logs" else None,
        "windows": meta.get("windows"),
        "path": str(final_path.resolve()),
    }


@router.post("/process-pcap")
def process_pcap(body: ProcessPcapBody):
    """Decode PCAP(s) with tools/pcap_analyzer → JSON windows (agent + UI)."""
    from ngl.toolkit_config import repo_root

    if not body.files:
        raise HTTPException(400, "files required")
    paths: list[Path] = []
    root = repo_root()
    for raw in body.files:
        p = Path(raw)
        if not p.is_file():
            alt = root / raw
            if alt.is_file():
                p = alt
            else:
                raise HTTPException(404, f"pcap not found: {raw}")
        paths.append(p.resolve())

    settings = get_settings()
    if body.dest == "logs":
        out_dir = settings.logs_dir
    else:
        out_dir = root / "workspace"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_name = Path(body.output_name or "decoded.json").name
    if not out_name.lower().endswith(".json"):
        out_name += ".json"
    out_path = out_dir / out_name

    # Import analyzer from toolkit tools/
    import sys

    tools_parent = str(root)
    if tools_parent not in sys.path:
        sys.path.insert(0, tools_parent)
    try:
        from tools.pcap_analyzer import process_pcaps
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(500, f"PCAP analyzer unavailable: {exc}") from exc

    work = out_dir / ".pcap_work"
    work.mkdir(parents=True, exist_ok=True)
    try:
        written, n = process_pcaps(paths, out_path, work_dir=work)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(400, str(exc)) from exc

    art = None
    log_id = None
    if body.register_as_logs:
        art = store.save_artifact(
            kind="logs",
            name=written.name,
            path=str(written.resolve()),
            meta={
                "windows": n,
                "source_pcaps": [str(p) for p in paths],
                "analyzer": "tools.pcap_analyzer",
            },
        )
        log_id = art["id"]

    return {
        "ok": True,
        "path": str(written.resolve()),
        "windows": n,
        "artifact": art,
        "log_artifact_id": log_id,
        "workspace_relative": str(written.relative_to(root)) if root in written.parents or written.parent == root else written.name,
    }
