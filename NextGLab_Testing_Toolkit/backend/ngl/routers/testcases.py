"""Test-case library CRUD over data/testcases/."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, List, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from ngl.config import get_settings

router = APIRouter(prefix="/testcases", tags=["testcases"])


class TestCaseBody(BaseModel):
    id: Optional[str] = None
    title: str
    category: str = "General"
    query: str = ""
    steps: List[str] = Field(default_factory=list)
    tags: List[str] = Field(default_factory=list)
    status: str = "draft"
    last_run: Optional[str] = None


def _dir() -> Path:
    settings = get_settings()
    path = settings.testcases_dir
    path.mkdir(parents=True, exist_ok=True)
    return path


def _slug(text: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9]+", "-", text.strip().lower()).strip("-")
    return s or "testcase"


def _path_for(case_id: str) -> Path:
    safe = _slug(case_id)
    return _dir() / f"{safe}.json"


def _load(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("testcase must be an object")
    data.setdefault("id", path.stem)
    data.setdefault("steps", [])
    data.setdefault("tags", [])
    data.setdefault("status", "draft")
    data.setdefault("category", "General")
    data.setdefault("query", "")
    data.setdefault("last_run", None)
    return data


def list_cases() -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for path in sorted(_dir().glob("*.json")):
        try:
            items.append(_load(path))
        except Exception:  # noqa: BLE001
            continue
    return items


@router.get("")
def get_testcases():
    items = list_cases()
    return {"items": items, "count": len(items)}


@router.get("/{case_id}")
def get_testcase(case_id: str):
    path = _path_for(case_id)
    if not path.is_file():
        raise HTTPException(404, f"testcase not found: {case_id}")
    return _load(path)


@router.post("")
def create_testcase(body: TestCaseBody):
    case_id = _slug(body.id or body.title)
    path = _path_for(case_id)
    if path.is_file():
        raise HTTPException(409, f"testcase already exists: {case_id}")
    payload = body.model_dump()
    payload["id"] = case_id
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return {"ok": True, "item": payload}


@router.put("/{case_id}")
def update_testcase(case_id: str, body: TestCaseBody):
    path = _path_for(case_id)
    if not path.is_file():
        raise HTTPException(404, f"testcase not found: {case_id}")
    payload = body.model_dump()
    payload["id"] = _slug(case_id)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return {"ok": True, "item": payload}


@router.post("/{case_id}/clone")
def clone_testcase(case_id: str):
    src = _path_for(case_id)
    if not src.is_file():
        raise HTTPException(404, f"testcase not found: {case_id}")
    data = _load(src)
    new_id = _slug(f"{data['id']}-copy")
    n = 2
    while _path_for(new_id).is_file():
        new_id = _slug(f"{data['id']}-copy-{n}")
        n += 1
    data["id"] = new_id
    data["title"] = f"{data.get('title', new_id)} (copy)"
    data["status"] = "draft"
    data["last_run"] = None
    _path_for(new_id).write_text(
        json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return {"ok": True, "item": data}


@router.post("/{case_id}/touch-run")
def touch_run(case_id: str):
    path = _path_for(case_id)
    if not path.is_file():
        raise HTTPException(404, f"testcase not found: {case_id}")
    data = _load(path)
    data["last_run"] = datetime.now(timezone.utc).isoformat()
    data["status"] = "running"
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return {"ok": True, "item": data}
