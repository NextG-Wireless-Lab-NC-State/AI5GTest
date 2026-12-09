"""Chat ↔ OpenCode bridge."""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from ngl import store
from ngl.agent import opencode_bridge
from ngl.config import get_settings

router = APIRouter(prefix="/chat", tags=["chat"])


class ChatAttachment(BaseModel):
    log_artifact_id: str
    name: str = ""
    windows: int | None = None
    path: str = ""
    converted_from_pcap: bool = False


class ChatMessageIn(BaseModel):
    run_id: str | None = None
    content: str | None = None
    message: str | None = None
    role: str = "user"
    new_run: bool = False
    attachments: list[ChatAttachment] = []

    def text(self) -> str:
        value = (self.content or self.message or "").strip()
        if not value and not self.attachments:
            raise ValueError("content or message required")
        return value

    def agent_prompt(self) -> str:
        """User text plus structured capture context for the agent."""
        base = (self.content or self.message or "").strip()
        if not self.attachments:
            return base
        lines = [
            "Operator attached protocol capture(s) for validation. "
            "Do not wait for extra confirmation: pick the best matching library "
            "test case (list_testcases / get_testcase), create_run with the "
            "log_artifact_id below, run_validation with case_id + run_id + "
            "log_artifact_id, then summarize pass/fail. The console will open "
            "the Experiment pane from your tool results.",
            "",
            "Attached captures:",
        ]
        for att in self.attachments:
            bits = [f"- {att.name or 'capture'} · log_artifact_id={att.log_artifact_id}"]
            if att.windows is not None:
                bits.append(f"windows={att.windows}")
            if att.converted_from_pcap:
                bits.append("converted_from_pcap=true")
            if att.path:
                bits.append(f"path={att.path}")
            lines.append(" · ".join(bits))
        if base:
            lines.extend(["", "Operator message:", base])
        return "\n".join(lines)


@router.get("/starters")
def chat_starters():
    from ngl.toolkit_config import starters

    items = starters()
    return {"items": items, "count": len(items), "source": "data/starters.json"}


@router.post("/interrupt")
async def chat_interrupt(run_id: str = Query(...)):
    row = store.get_run(run_id)
    if not row:
        raise HTTPException(404, "run not found")
    meta = row.get("meta") or {}
    sid = meta.get("opencode_session_id")
    if not sid:
        return {"ok": False, "reason": "no session"}
    await opencode_bridge.interrupt_session(str(sid))
    return {"ok": True, "session_id": sid}


async def _ensure_run(body: ChatMessageIn) -> tuple[str, str, str]:
    """Returns (run_id, display_user_text, agent_prompt)."""
    display = body.text() or (
        f"Attached {len(body.attachments)} capture(s)" if body.attachments else ""
    )
    prompt = body.agent_prompt()
    agent_meta: dict[str, Any] = {"kind": "agent"}
    if body.attachments:
        agent_meta["attachments"] = [a.model_dump() for a in body.attachments]
    if body.new_run or not body.run_id:
        run = store.create_run(title=display[:80] or "Agent chat", meta=agent_meta)
        run_id = run["id"]
    else:
        run_id = body.run_id
        if not store.get_run(run_id):
            run = store.create_run(
                title=display[:80] or "Agent chat",
                meta={**agent_meta, "resumed": True},
            )
            run_id = run["id"]
        else:
            store.update_run(run_id, meta=agent_meta)
    store.append_message(
        run_id,
        "user",
        display,
        meta={"attachments": [a.model_dump() for a in body.attachments]}
        if body.attachments
        else None,
    )
    store.update_run(run_id, status="running")
    return run_id, display, prompt


@router.post("")
async def chat(body: ChatMessageIn):
    settings = get_settings()
    if not settings.uses_agent_engine:
        raise HTTPException(400, "Agent backend is not enabled")
    try:
        run_id, display, prompt = await _ensure_run(body)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc

    if not await opencode_bridge.opencode_reachable():
        msg = "Agent is not reachable. Check Agent status in the top bar and start the agent service."
        store.append_message(run_id, "assistant", msg)
        store.update_run(run_id, status="idle")
        return {
            "run_id": run_id,
            "content": msg,
            "options": [],
            "phase": "AGENT",
            "artifacts": {},
        }

    sid = await opencode_bridge.ensure_session(run_id, title=display[:80] or "Agent chat")
    result = await opencode_bridge.prompt_session(sid, prompt)
    content = result.get("content") or ""
    options = result.get("options") or []
    artifacts = result.get("artifacts") or {}
    store.append_message(run_id, "assistant", content, meta={"options": options})
    opencode_bridge.persist_run_artifacts(run_id, artifacts)
    plan_md, checklist = opencode_bridge.persist_run_plan(
        run_id, content, artifacts=artifacts
    )
    store.update_run(run_id, status="idle")
    return {
        "run_id": run_id,
        "session_id": sid,
        "content": content,
        "options": options,
        "phase": "AGENT",
        "artifacts": artifacts,
        "plan_markdown": plan_md,
        "checklist": checklist,
        "latency": result.get("latency"),
    }


@router.post("/stream")
async def chat_stream(body: ChatMessageIn):
    settings = get_settings()
    if not settings.uses_agent_engine:
        raise HTTPException(400, "Agent backend is not enabled")
    try:
        run_id, display, prompt = await _ensure_run(body)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc

    async def event_gen():
        def _sse(obj: dict[str, Any]) -> str:
            return f"data: {json.dumps(obj, ensure_ascii=False)}\n\n"

        if not await opencode_bridge.opencode_reachable():
            msg = (
                "Agent is not reachable. Check Agent status in the top bar "
                "and start the agent service."
            )
            store.append_message(run_id, "assistant", msg)
            store.update_run(run_id, status="idle")
            yield _sse(
                {
                    "type": "done",
                    "result": {
                        "run_id": run_id,
                        "content": msg,
                        "options": [],
                        "phase": "AGENT",
                        "artifacts": {},
                    },
                }
            )
            return

        sid = await opencode_bridge.ensure_session(
            run_id, title=display[:80] or "Agent chat"
        )
        yield _sse({"type": "status", "status": "AGENT"})

        content = ""
        options: list[str] = []
        artifacts: dict[str, Any] = {}
        activity: list[str] = []
        try:
            async for ev in opencode_bridge.prompt_session_stream(sid, prompt):
                et = ev.get("type")
                if et == "token":
                    yield _sse({"type": "token", "delta": ev.get("delta") or ""})
                elif et == "status":
                    yield _sse({"type": "status", "status": ev.get("status") or "working"})
                elif et == "activity":
                    line = str(ev.get("line") or "")
                    if line:
                        activity.append(line)
                    yield _sse({"type": "activity", "line": line})
                elif et == "latency":
                    yield _sse({"type": "latency", "ttft_ms": ev.get("ttft_ms")})
                elif et == "artifacts":
                    live = ev.get("artifacts") or {}
                    opencode_bridge.persist_run_artifacts(run_id, live)
                    yield _sse({"type": "artifacts", "artifacts": live})
                elif et == "error":
                    yield _sse({"type": "error", "error": ev.get("error") or "error"})
                    store.update_run(run_id, status="error")
                    return
                elif et == "done":
                    # Bridge yields flat fields; tolerate nested result for compatibility.
                    result = ev.get("result") if isinstance(ev.get("result"), dict) else {}
                    content = str(
                        ev.get("content") or result.get("content") or content or ""
                    )
                    options = list(ev.get("options") or result.get("options") or [])
                    artifacts = dict(
                        ev.get("artifacts") or result.get("artifacts") or {}
                    )
        except Exception as exc:  # noqa: BLE001
            yield _sse({"type": "error", "error": str(exc)})
            store.update_run(run_id, status="error")
            return

        store.append_message(run_id, "assistant", content, meta={"options": options})
        opencode_bridge.persist_run_artifacts(run_id, artifacts)
        plan_md, checklist = opencode_bridge.persist_run_plan(
            run_id, content, artifacts=artifacts, activity_lines=activity
        )
        store.update_run(run_id, status="idle")
        yield _sse(
            {
                "type": "done",
                "result": {
                    "run_id": run_id,
                    "session_id": sid,
                    "content": content,
                    "options": options,
                    "phase": "AGENT",
                    "artifacts": artifacts,
                    "plan_markdown": plan_md,
                    "checklist": checklist,
                },
            }
        )

    return StreamingResponse(event_gen(), media_type="text/event-stream")
