"""In-process Gen-LLM / FAISS load state."""

from __future__ import annotations

import threading
from typing import Any, Optional

from ngl.pipelines.rag import RagPipeline

_state: dict[str, Any] = {
    "pipeline": None,
    "ready": False,
    "loading": False,
    "status": "Not loaded",
    "error": None,
    "lock": threading.Lock(),
}


def snapshot() -> dict[str, Any]:
    return {
        "ready": bool(_state["ready"]),
        "loading": bool(_state["loading"]),
        "status": str(_state["status"]),
        "error": _state["error"],
    }


def get_pipeline() -> Optional[RagPipeline]:
    return _state["pipeline"]


def set_progress(msg: str) -> None:
    _state["status"] = msg


def begin_load() -> bool:
    with _state["lock"]:
        if _state["loading"]:
            return False
        _state["loading"] = True
        _state["error"] = None
        _state["status"] = "Starting load..."
        return True


def finish_load(pipeline: RagPipeline | None = None, error: str | None = None) -> None:
    with _state["lock"]:
        if error:
            _state["ready"] = False
            _state["pipeline"] = None
            _state["error"] = error
            _state["status"] = "Load failed"
        else:
            _state["pipeline"] = pipeline
            _state["ready"] = pipeline is not None
            _state["error"] = None
            _state["status"] = "Ready"
        _state["loading"] = False
