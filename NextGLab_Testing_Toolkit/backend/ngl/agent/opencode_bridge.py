"""Bridge NGL dashboard chat ↔ agent serve sessions (HTTP API, no GPU required)."""

from __future__ import annotations

import asyncio
import json
import re
import time
from typing import Any, AsyncIterator

import httpx
import structlog

from ngl.config import get_settings

logger = structlog.get_logger(__name__)


def opencode_base() -> str:
    return get_settings().opencode_base_url.rstrip("/")


def _auth() -> tuple[str, str] | None:
    pw = (get_settings().opencode_password or "").strip()
    if not pw:
        return None
    return ("opencode", pw)


def _client(**kwargs: Any) -> httpx.AsyncClient:
    auth = _auth()
    timeout = kwargs.pop("timeout", 60.0)
    return httpx.AsyncClient(timeout=timeout, auth=auth, **kwargs)


def _unwrap(data: Any) -> Any:
    if isinstance(data, dict) and "data" in data:
        return data["data"]
    return data


async def opencode_reachable(*, timeout_s: float = 2.0) -> bool:
    try:
        async with _client(timeout=timeout_s) as client:
            r = await client.get(f"{opencode_base()}/api/session")
            return r.status_code == 200
    except Exception:  # noqa: BLE001
        return False


TOOLKIT_MCP_NAME = "nextglab-testing"


async def toolkit_mcp_status(*, timeout_s: float = 2.0) -> dict[str, Any]:
    """Status of the toolkit MCP server inside the agent runtime."""
    try:
        async with _client(timeout=timeout_s) as client:
            r = await client.get(f"{opencode_base()}/api/mcp")
            r.raise_for_status()
            servers = _unwrap(r.json())
    except Exception as exc:  # noqa: BLE001
        return {"status": "unknown", "error": str(exc)}
    if not servers:
        return {"status": "unknown", "error": "agent runtime still starting MCP servers"}
    for srv in servers if isinstance(servers, list) else []:
        if isinstance(srv, dict) and srv.get("name") == TOOLKIT_MCP_NAME:
            st = srv.get("status") if isinstance(srv.get("status"), dict) else {}
            return {
                "status": str(st.get("status") or "unknown"),
                "error": str(st.get("error") or ""),
            }
    return {"status": "missing", "error": f"{TOOLKIT_MCP_NAME} not configured"}


async def _create_session(client: httpx.AsyncClient, *, title: str) -> str:
    settings = get_settings()
    body: dict[str, Any] = {"title": title[:120]}
    if settings.opencode_directory:
        body["directory"] = str(settings.opencode_directory)
    r = await client.post(f"{opencode_base()}/api/session", json=body)
    r.raise_for_status()
    data = _unwrap(r.json())
    if isinstance(data, dict) and data.get("id"):
        return str(data["id"])
    raise RuntimeError(f"opencode session create failed: {data!r}")


async def ensure_session(
    run_id: str | None,
    *,
    title: str,
    force_new: bool = False,
) -> str:
    """Map an NGL run_id to an agent session id (stored in run meta)."""
    from ngl import store

    settings = get_settings()
    async with _client(timeout=60.0) as client:
        if run_id and not force_new:
            row = store.get_run(run_id)
            meta = (row or {}).get("meta") or {}
            existing = meta.get("opencode_session_id")
            if existing:
                return str(existing)

        sid = await _create_session(client, title=title)
        if run_id:
            try:
                store.update_run(
                    run_id,
                    meta={"opencode_session_id": sid, "agent_backend": "opencode"},
                )
            except Exception as exc:  # noqa: BLE001
                logger.debug("opencode.meta_store_failed", error=str(exc))
        logger.info(
            "opencode.session",
            session_id=sid,
            run_id=run_id,
            force_new=force_new,
            dir=str(settings.opencode_directory),
        )
        return sid


_CHIP_HEADER_RE = re.compile(
    r"(?im)^(?:#{1,6}\s*)?(?:\*{0,2})(?:suggested(?: replies)?|chips|options)(?:\*{0,2})?\s*:\s*(.*)$"
)
_CHIP_BULLET_RE = re.compile(
    r"(?im)^\s*[-*•]\s+(?:`([^`]+)`|([^—\-\n]{2,80}))"
)
_SUGGEST_BLOCK_RE = re.compile(
    r"(?is)(?:\n|^)\s*(?:#{1,6}\s*)?(?:\*{0,2})suggested replies(?:\*{0,2})?\s*:?\s*\n"
    r"(?:\s*[-*•].+\n?)+"
)


def _clean_chip(raw: str) -> str:
    t = (raw or "").strip(" \t-•*`\"'")
    for sep in (" — ", " – ", " - ", " —", " –"):
        if sep in t:
            t = t.split(sep, 1)[0].strip(" \t*`\"'")
            break
    return t.strip("`")


def extract_chips(text: str) -> list[str]:
    """Only parse an explicit Suggested replies / chips / options block."""
    chips: list[str] = []
    in_suggest = False
    for ln in (text or "").splitlines():
        header = _CHIP_HEADER_RE.match(ln)
        if header:
            in_suggest = True
            after = (header.group(1) or "").strip()
            if after and not after.startswith(("-", "*", "•")):
                for p in re.split(r"[|;•·]|(?:\s+/\s+)", after):
                    t = _clean_chip(p)
                    if 2 <= len(t) <= 80 and t not in chips:
                        chips.append(t)
            continue
        if not in_suggest:
            continue
        if not ln.strip():
            if chips:
                break
            continue
        m = _CHIP_BULLET_RE.match(ln)
        if m:
            t = _clean_chip(m.group(1) or m.group(2) or "")
            if 2 <= len(t) <= 80 and t not in chips:
                chips.append(t)
            continue
        if ln.strip().startswith(("-", "*", "•")):
            t = _clean_chip(ln.strip()[1:])
            if 2 <= len(t) <= 80 and t not in chips:
                chips.append(t)
            continue
        break
    return chips[:4]


_INTERNAL_TAG_RE = re.compile(
    r"(?is)</?(?:todowrite|todoWrite|think|thinking|tool_call|tool_result|minimax:[^>\s]+)[^>]*>"
)
_TODOWRITE_BLOCK_RE = re.compile(
    r"(?is)<todowrite\b[^>]*>.*?</todowrite>"
    r"|<todoWrite\b[^>]*>.*?</todoWrite>"
)


def _todowrite_to_markdown(block: str) -> str:
    """Turn leaked <todowrite>…</todowrite> into a visible checklist."""
    body = re.sub(r"(?is)</?todowrite[^>]*>|</?todoWrite[^>]*>", "", block)
    items: list[str] = []
    for raw in re.split(r"\s*-\s+", body):
        raw = raw.strip()
        if not raw:
            continue
        status = "pending"
        m = re.search(r"`(pending|in_progress|completed|cancelled)`", raw, re.I)
        if m:
            status = m.group(1).lower()
            raw = (raw[: m.start()] + raw[m.end() :]).strip(" -")
        mark = {
            "completed": "[x]",
            "in_progress": "[~]",
            "cancelled": "[-]",
            "pending": "[ ]",
        }.get(status, "[ ]")
        items.append(f"- {mark} {raw}")
    if not items:
        return ""
    return "## Task progress\n" + "\n".join(items)


def extract_plan_from_text(content: str) -> tuple[str, list[dict[str, Any]]]:
    """Build plan markdown + checklist from an assistant reply (opencode path)."""
    text = sanitize_assistant_content(content or "")
    if not text.strip():
        return "", []

    lines_out: list[str] = ["# Run plan", ""]
    checklist: list[dict[str, Any]] = []

    # Locked decisions block (supports "**Locked:** …" inline)
    locked: list[str] = []
    in_locked = False
    for ln in text.splitlines():
        low = ln.lower().strip()
        m_lock = re.match(
            r"(?i)^(?:#{1,3}\s*)?(?:\*{0,2})locked(?:\s+decisions)?(?:\*{0,2})\s*:?\s*(.*)$",
            ln.strip(),
        )
        if m_lock or "locked decisions" in low:
            in_locked = True
            rest = (m_lock.group(1) if m_lock else "").strip().strip("*")
            if rest:
                locked.append(rest)
            continue
        if in_locked:
            if re.search(r"(?i)^#{1,3}\s*(task|progress|checklist|next|current)", ln.strip()):
                break
            if not ln.strip():
                if locked:
                    break
                continue
            if ln.strip().startswith(("-", "*", "•")) or re.match(
                r"(?i)^\*\*[^*]+\*\*\s*:", ln.strip()
            ):
                locked.append(re.sub(r"^[-*•]\s*", "", ln.strip()))
            elif locked:
                break
    if locked:
        lines_out.append("## Locked decisions")
        for item in locked:
            lines_out.append(f"- {item}")
        lines_out.append("")

    # Task progress / checklist
    in_tasks = False
    for ln in text.splitlines():
        if re.search(r"(?i)^#{0,3}\s*task progress|^#{0,3}\s*progress|^#{0,3}\s*checklist", ln.strip()):
            in_tasks = True
            continue
        if in_tasks:
            if not ln.strip() or (ln.strip().startswith("#") and "task" not in ln.lower()):
                if checklist:
                    break
                continue
            m = re.match(
                r"(?i)^\s*[-*]\s*(?:\[([ x~X-])\]\s*)?(.+?)(?:\s*`?(pending|in_progress|completed|cancelled)`?)?\s*$",
                ln,
            )
            if not m:
                if checklist:
                    break
                continue
            mark, label, status_word = m.group(1), m.group(2).strip(), (m.group(3) or "").lower()
            if status_word:
                status = status_word
            elif mark in {"x", "X"}:
                status = "done"
            elif mark == "~":
                status = "running"
            else:
                status = "pending"
            # normalize
            if status in {"completed", "done"}:
                status = "done"
            elif status in {"in_progress", "active", "running"}:
                status = "running"
            elif status in {"cancelled", "failed"}:
                status = "failed" if status == "failed" else "failed"
            else:
                status = "pending"
            checklist.append({"id": f"step-{len(checklist)+1}", "label": label, "status": status})
    if checklist:
        lines_out.append("## Checklist")
        for it in checklist:
            box = {"done": "[x]", "running": "[~]", "failed": "[-]"}.get(it["status"], "[ ]")
            lines_out.append(f"- {box} {it['label']}")
        lines_out.append("")

    # Proposed Fix / Next steps as sequential checkbox items when no checklist yet.
    if not checklist:
        in_steps = False
        for ln in text.splitlines():
            if re.search(
                r"(?i)^(?:#{1,3}\s*)?(?:\*{0,2})(?:proposed fix|next steps?|changes to|required next steps?)(?:\*{0,2})\s*:?\s*$",
                ln.strip(),
            ):
                in_steps = True
                continue
            if not in_steps:
                continue
            if re.match(r"(?i)^#{1,3}\s+", ln.strip()) and checklist:
                break
            m = re.match(
                r"(?i)^\s*(?:[-*•]|\d+[.)])\s+(?:\[([ x~X-])\]\s*)?(.+)$",
                ln,
            )
            if not m:
                if ln.strip() and checklist:
                    # Non-list prose after steps → stop
                    if not ln.strip().startswith(("-", "*", "•")) and not re.match(
                        r"^\d+[.)]", ln.strip()
                    ):
                        break
                continue
            mark, label = m.group(1), m.group(2).strip().rstrip(".")
            if len(label) < 3 or len(label) > 160:
                continue
            if mark in {"x", "X"}:
                status = "done"
            elif mark == "~":
                status = "running"
            else:
                status = "pending"
            checklist.append(
                {"id": f"step-{len(checklist)+1}", "label": label, "status": status}
            )
        if checklist:
            # First pending becomes running
            for it in checklist:
                if it["status"] == "pending":
                    it["status"] = "running"
                    break
            lines_out.append("## Checklist")
            for it in checklist:
                box = {"done": "[x]", "running": "[~]", "failed": "[-]"}.get(
                    it["status"], "[ ]"
                )
                lines_out.append(f"- {box} {it['label']}")
            lines_out.append("")

    # No checklist and no locked decisions → empty plan (never dump agent prose).
    if len(lines_out) <= 2 and not checklist:
        return "", []

    return "\n".join(lines_out).strip() + "\n", checklist


def plan_from_run_messages(run_id: str) -> tuple[str, list[dict[str, Any]]]:
    """Rebuild plan from the latest substantive assistant messages in a run."""
    from ngl import store

    try:
        msgs = store.list_messages(run_id, limit=80)
    except Exception:  # noqa: BLE001
        return "", []
    best_md, best_cl, best_score = "", [], -1
    for m in msgs:
        if m.get("role") != "assistant":
            continue
        content = str(m.get("content") or "")
        md, cl = extract_plan_from_text(content)
        if not md:
            continue
        score = len(cl) * 10
        low = content.lower()
        if "locked" in low:
            score += 5
        if "task progress" in low or "checklist" in low:
            score += 3
        if "status update" in low:
            score += 2
        # Prefer structured plans over long code dumps
        if "## Locked decisions" in md or "## Checklist" in md:
            score += 8
        if score >= best_score:
            best_md, best_cl, best_score = md, cl, score
    return best_md, best_cl


def _merge_checklists(
    previous: list[dict[str, Any]],
    new: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Merge by normalized label; new statuses win when present."""
    if not new:
        return list(previous or [])
    if not previous:
        return list(new)

    def _key(label: str) -> str:
        return re.sub(r"\s+", " ", (label or "").strip().lower())

    by_key: dict[str, dict[str, Any]] = {}
    order: list[str] = []
    for it in previous:
        if not isinstance(it, dict):
            continue
        k = _key(str(it.get("label") or ""))
        if not k:
            continue
        by_key[k] = dict(it)
        order.append(k)
    for it in new:
        if not isinstance(it, dict):
            continue
        k = _key(str(it.get("label") or ""))
        if not k:
            continue
        if k in by_key:
            merged = {**by_key[k], **it}
            by_key[k] = merged
        else:
            by_key[k] = dict(it)
            order.append(k)
    out: list[dict[str, Any]] = []
    for i, k in enumerate(order):
        row = dict(by_key[k])
        row["id"] = row.get("id") or f"step-{i+1}"
        out.append(row)
    return out


_TOOL_STEP_HINTS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("generate", re.compile(r"generat|retrieve|draft|faiss|search", re.I)),
    ("export", re.compile(r"export|steps\.json|save steps", re.I)),
    ("validate", re.compile(r"validat|val-llm|val_llm", re.I)),
    ("debug", re.compile(r"debug|anomal", re.I)),
)


def advance_checklist_from_tools(
    checklist: list[dict[str, Any]],
    artifacts: dict[str, Any] | None,
    activity_lines: list[str] | None = None,
) -> list[dict[str, Any]]:
    """Mark matching steps done when tools/artifacts completed; advance next to running."""
    if not checklist:
        return checklist
    items = [dict(it) for it in checklist if isinstance(it, dict)]
    blob = " ".join(activity_lines or []).lower()
    art = artifacts or {}
    completed_kinds: set[str] = set()
    if art.get("steps_path") or re.search(r"(?:gen_search|export_steps)\s*→\s*ok", blob):
        completed_kinds.add("generate")
        completed_kinds.add("export")
    if art.get("validation_id") or re.search(r"run_validation\s*→\s*ok", blob):
        completed_kinds.add("validate")
    if art.get("debug_id") or re.search(r"run_debug\s*→\s*ok", blob):
        completed_kinds.add("debug")

    if not completed_kinds:
        return items

    for it in items:
        if it.get("status") == "done":
            continue
        label = str(it.get("label") or "")
        for kind, pat in _TOOL_STEP_HINTS:
            if kind in completed_kinds and pat.search(label):
                it["status"] = "done"
                break

    saw_running = False
    for it in items:
        st = str(it.get("status") or "pending")
        if st == "done" or st == "failed":
            continue
        if not saw_running:
            it["status"] = "running"
            saw_running = True
        else:
            it["status"] = "pending"
    return items


def persist_run_plan(
    run_id: str,
    content: str,
    *,
    artifacts: dict[str, Any] | None = None,
    activity_lines: list[str] | None = None,
) -> tuple[str, list[dict[str, Any]]]:
    """Extract plan from assistant content and store on the run meta.

    Never wipes an existing checklist with an empty extraction / reply dump.
    """
    from ngl import store

    prev_checklist: list[dict[str, Any]] = []
    prev_md = ""
    try:
        row = store.get_run(run_id) or {}
        meta = row.get("meta") or {}
        if isinstance(meta.get("checklist"), list):
            prev_checklist = [c for c in meta["checklist"] if isinstance(c, dict)]
        prev_md = str(meta.get("plan_markdown") or "")
    except Exception:  # noqa: BLE001
        pass

    md, checklist = extract_plan_from_text(content)
    if not checklist:
        # Prefer prior checklist over rebuilding from older prose dumps.
        checklist = list(prev_checklist)
        if not checklist:
            _md2, cl2 = plan_from_run_messages(run_id)
            checklist = cl2
            if _md2 and not md:
                md = _md2
    else:
        checklist = _merge_checklists(prev_checklist, checklist)

    checklist = advance_checklist_from_tools(checklist, artifacts, activity_lines)

    if not md and checklist:
        lines = ["# Run plan", "", "## Checklist"]
        for it in checklist:
            box = {"done": "[x]", "running": "[~]", "failed": "[-]"}.get(
                str(it.get("status")), "[ ]"
            )
            lines.append(f"- {box} {it.get('label')}")
        md = "\n".join(lines) + "\n"
    if not md:
        md = prev_md
    if not md and not checklist:
        return "", list(prev_checklist)

    try:
        store.update_run(
            run_id,
            meta={
                "plan_markdown": md,
                "checklist": checklist,
                "agent_backend": "opencode",
            },
        )
    except Exception as exc:  # noqa: BLE001
        logger.debug("opencode.plan_persist_failed", error=str(exc))
    return md, checklist


async def interrupt_session(session_id: str) -> None:
    """Ask OpenCode to interrupt the current turn."""
    async with _client(timeout=15.0) as client:
        r = await client.post(
            f"{opencode_base()}/api/session/{session_id}/interrupt",
            json={},
        )
        # 404/409 are fine if already idle
        if r.status_code >= 500:
            r.raise_for_status()


def sanitize_assistant_content(text: str) -> str:
    """Remove internal agent XML; keep operator-visible markdown."""
    raw = text or ""
    # Convert todo blocks first so progress stays visible.
    raw = _TODOWRITE_BLOCK_RE.sub(lambda m: "\n" + _todowrite_to_markdown(m.group(0)) + "\n", raw)
    raw = _INTERNAL_TAG_RE.sub("", raw)
    # Drop orphaned tool XML lines
    raw = re.sub(r"(?m)^\s*</?(?:tool|function|invoke)[^>]*>\s*$", "", raw)
    raw = re.sub(r"\n{3,}", "\n\n", raw)
    # Close a dangling fence so the UI can parse the code block
    if raw.count("```") % 2 == 1:
        raw = raw.rstrip() + "\n```\n"
    return raw.strip()


def split_content_and_chips(text: str) -> tuple[str, list[str]]:
    """Display markdown with Suggested replies removed + tap chips."""
    raw = sanitize_assistant_content(text or "")
    chips = extract_chips(raw)
    cleaned = _SUGGEST_BLOCK_RE.sub("\n", raw)
    cleaned = re.sub(
        r"(?is)\n*(?:#{1,6}\s*)?(?:\*{0,2})suggested replies(?:\*{0,2})?\s*:?\s*$",
        "",
        cleaned,
    ).strip()
    return cleaned, chips


def _message_parts(msg: dict[str, Any]) -> list[Any]:
    """OpenCode may store parts under `parts` or `content`."""
    parts = msg.get("parts")
    if parts is None:
        parts = msg.get("content")
    if parts is None:
        parts = msg.get("payload")
    if isinstance(parts, str):
        return [{"type": "text", "text": parts}]
    if isinstance(parts, dict):
        return [parts]
    if isinstance(parts, list):
        return parts
    return []


def _text_parts_from_message(msg: dict[str, Any]) -> str:
    """Extract visible assistant text (skip reasoning parts)."""
    if isinstance(msg.get("text"), str) and msg.get("type") in {"assistant", "synthetic"}:
        # Rare top-level text; prefer structured parts when present.
        top = str(msg["text"]).strip()
    else:
        top = ""
    texts: list[str] = []
    for part in _message_parts(msg):
        if not isinstance(part, dict):
            continue
        ptype = str(part.get("type") or "")
        if ptype in {"text", "output_text", "message"} and part.get("text"):
            texts.append(str(part["text"]))
    joined = "\n\n".join(t for t in texts if t).strip()
    return joined or top


def messages_for_current_turn(messages: list[Any]) -> list[dict[str, Any]]:
    """Newest-first messages belonging to the current turn (stop at latest user)."""
    out: list[dict[str, Any]] = []
    if not isinstance(messages, list):
        return out
    for msg in messages:
        if not isinstance(msg, dict):
            continue
        if msg.get("type") == "user":
            break
        out.append(msg)
    return out


def turn_overflowed(messages: list[Any]) -> bool:
    """True when this turn hit finish=length and produced no visible text."""
    has_length = False
    has_text = False
    for msg in messages_for_current_turn(messages):
        if msg.get("type") != "assistant":
            continue
        if str(msg.get("finish") or "") == "length":
            has_length = True
        if _text_parts_from_message(msg):
            has_text = True
    return has_length and not has_text


def assistant_text_for_turn(messages: list[Any]) -> str:
    """Only assistant text from the current turn — never fall back to older replies."""
    turn = messages_for_current_turn(messages)

    def _pick(*, skip_tool_calls: bool) -> str:
        chunks: list[str] = []
        for msg in turn:
            if msg.get("type") != "assistant":
                continue
            finish = str(msg.get("finish") or "")
            if skip_tool_calls and finish in {"tool-calls", "tool_calls"}:
                continue
            text = _text_parts_from_message(msg)
            if text:
                chunks.append(text)
        # Newest-first: return the newest non-empty assistant text.
        return chunks[0] if chunks else ""

    return _pick(skip_tool_calls=True) or _pick(skip_tool_calls=False)


def _latest_assistant_text(messages: list[Any]) -> str:
    """Backward-compatible name → current-turn text only."""
    return assistant_text_for_turn(messages)


_NO_TEXT_ERROR = (
    "Agent produced no text (context full / output limit) — compacted, tap Continue"
)


def _tool_output_text(state: dict[str, Any]) -> str:
    content = state.get("content")
    if content is None:
        content = state.get("output")
    if isinstance(content, list):
        bits: list[str] = []
        for item in content:
            if isinstance(item, dict) and item.get("text") is not None:
                bits.append(str(item["text"]))
            elif isinstance(item, str):
                bits.append(item)
        return "\n".join(bits)
    if content is None:
        return ""
    return str(content)


def _parse_jsonish(raw: str) -> Any:
    text = (raw or "").strip()
    if not text:
        return None
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    # Sometimes wrapped in markdown fences or leading prose.
    m = re.search(r"\{[\s\S]*\}|\[[\s\S]*\]", text)
    if not m:
        return None
    try:
        return json.loads(m.group(0))
    except json.JSONDecodeError:
        return None


_TOOL_PREFIXES = ("nextglab-testing_", "nextglab-testing.", "nextglab_testing_", "ngl-testing_")


def short_tool_name(name: str) -> str:
    """MCP tools arrive as `<server>_<tool>`; artifact rules key on the bare tool name."""
    for prefix in _TOOL_PREFIXES:
        if name.startswith(prefix):
            return name[len(prefix):]
    return name


_OPEN_KEYS = ("case_id", "experiment_id", "validation_id")


def tool_result_artifacts(name: str, inp: Any, content: Any) -> dict[str, Any]:
    """Artifacts from one finished tool call (used mid-stream on session.tool.success)."""
    part = {
        "type": "tool",
        "name": name,
        "state": {"input": inp if isinstance(inp, dict) else {}, "content": content},
    }
    return extract_artifacts([{"type": "assistant", "content": [part]}])


def has_open_target(artifacts: dict[str, Any] | None) -> bool:
    return bool(artifacts) and any(artifacts.get(k) for k in _OPEN_KEYS)


def extract_artifacts(messages: list[Any]) -> dict[str, Any]:
    """Pull case / experiment / validation / log ids from tool parts of the turn."""
    steps_path: str | None = None
    validation_id: str | None = None
    debug_id: str | None = None
    case_id: str | None = None
    experiment_id: str | None = None
    log_artifact_id: str | None = None
    val_summary: dict[str, Any] | None = None
    files_edited: list[str] = []

    def _consider(obj: Any, *, tool_name: str = "") -> None:
        nonlocal steps_path, validation_id, debug_id, case_id, experiment_id
        nonlocal log_artifact_id, val_summary
        if not isinstance(obj, dict):
            return
        meta = obj.get("meta") if isinstance(obj.get("meta"), dict) else {}
        if not steps_path and (obj.get("steps_path") or obj.get("path")):
            p = obj.get("steps_path") or obj.get("path")
            if p and ("export" in str(p).lower() or str(p).endswith(".json")):
                steps_path = str(p)
        if not validation_id and obj.get("validation_id"):
            validation_id = str(obj["validation_id"])
        # create_run returns kind=validation too, but its id is the experiment run.
        if (
            not validation_id
            and obj.get("id")
            and tool_name.lower() in {"run_validation", "val_run"}
        ):
            validation_id = str(obj["id"])
        if not debug_id and obj.get("debug_id"):
            debug_id = str(obj["debug_id"])
        if not debug_id and obj.get("id") and obj.get("kind") == "debug":
            debug_id = str(obj["id"])
        if not case_id and (obj.get("case_id") or meta.get("case_id")):
            case_id = str(obj.get("case_id") or meta.get("case_id"))
        if not log_artifact_id and (
            obj.get("log_artifact_id") or meta.get("log_artifact_id")
        ):
            log_artifact_id = str(obj.get("log_artifact_id") or meta.get("log_artifact_id"))
        if not experiment_id and obj.get("experiment_id"):
            experiment_id = str(obj["experiment_id"])
        # Experiment / workspace run id from create_run
        low = tool_name.lower()
        if not experiment_id and low in {"create_run", "create-run"} and obj.get("id"):
            experiment_id = str(obj["id"])
        if not experiment_id and obj.get("run_id") and low in {
            "run_validation",
            "create_run",
            "run_debug",
        }:
            experiment_id = str(obj["run_id"])
        if not experiment_id and meta.get("kind") == "validation" and obj.get("id"):
            experiment_id = str(obj["id"])
        if isinstance(obj.get("summary"), dict):
            val_summary = obj["summary"]
        if obj.get("results") and isinstance(obj["results"], list) and not val_summary:
            yes = sum(
                1
                for r in obj["results"]
                if str((r or {}).get("label", "")).upper() == "YES"
            )
            val_summary = {"total_rows": len(obj["results"]), "yes": yes}

    for msg in messages:
        if not isinstance(msg, dict):
            continue
        for part in _message_parts(msg):
            if not isinstance(part, dict):
                continue
            if str(part.get("type") or "") != "tool":
                continue
            name = short_tool_name(str(part.get("name") or ""))
            state = part.get("state") if isinstance(part.get("state"), dict) else {}
            inp = state.get("input") if isinstance(state.get("input"), dict) else {}
            out_text = _tool_output_text(state)
            parsed = _parse_jsonish(out_text)
            if parsed is None and out_text:
                # Large results (run_validation) are truncated by the agent runtime.
                ids = {
                    k: m.group(1)
                    for k in ("validation_id", "experiment_id", "case_id", "log_artifact_id")
                    if (m := re.search(rf'"{k}"\s*:\s*"([^"]+)"', out_text))
                }
                if ids:
                    parsed = ids
            if isinstance(parsed, dict):
                _consider(parsed, tool_name=name)
            elif isinstance(parsed, list):
                for item in parsed:
                    _consider(item, tool_name=name)

            if isinstance(inp, dict):
                if inp.get("filename") and not steps_path:
                    steps_path = str(inp.get("filename"))
                if inp.get("case_id") and not case_id:
                    case_id = str(inp["case_id"])
                if inp.get("log_artifact_id") and not log_artifact_id:
                    log_artifact_id = str(inp["log_artifact_id"])
                if inp.get("run_id") and not experiment_id:
                    experiment_id = str(inp["run_id"])
                path = str(inp.get("path") or "")
                if path and name in {"write", "edit"} and path not in files_edited:
                    files_edited.append(path)

            low = name.lower()
            if "export" in low and isinstance(parsed, dict) and parsed.get("path"):
                steps_path = str(parsed["path"])
            if "validation" in low and isinstance(parsed, dict):
                if parsed.get("validation_id"):
                    validation_id = str(parsed["validation_id"])
                elif parsed.get("id"):
                    validation_id = str(parsed["id"])
            if "debug" in low and isinstance(parsed, dict) and parsed.get("id"):
                debug_id = str(parsed["id"])

    open_hint: dict[str, str] = {}
    if steps_path:
        open_hint["steps_path"] = steps_path
    if validation_id:
        open_hint["validation_id"] = validation_id
    if debug_id:
        open_hint["debug_id"] = debug_id
    if case_id:
        open_hint["case_id"] = case_id
    if experiment_id:
        open_hint["experiment_id"] = experiment_id
    if log_artifact_id:
        open_hint["log_artifact_id"] = log_artifact_id

    out = {
        "steps_path": steps_path,
        "validation_id": validation_id,
        "debug_id": debug_id,
        "case_id": case_id,
        "experiment_id": experiment_id,
        "run_id_validation": experiment_id,
        "log_artifact_id": log_artifact_id,
        "val_summary": val_summary,
        "files_edited": files_edited,
        "open": open_hint or None,
    }
    return {k: v for k, v in out.items() if v}


def persist_run_artifacts(run_id: str, artifacts: dict[str, Any]) -> None:
    """Save artifact ids extracted from tool calls onto run meta."""
    if not run_id or not artifacts:
        return
    from ngl import store

    patch: dict[str, Any] = {}
    for key in (
        "steps_path",
        "validation_id",
        "debug_id",
        "case_id",
        "experiment_id",
        "log_artifact_id",
        "val_summary",
    ):
        if artifacts.get(key):
            patch[key] = artifacts[key]
    if artifacts.get("experiment_id"):
        patch["linked_experiment_id"] = artifacts["experiment_id"]
    if not patch:
        return
    try:
        store.update_run(run_id, meta=patch)
    except Exception as exc:  # noqa: BLE001
        logger.debug("opencode.artifacts_persist_failed", error=str(exc))


async def compact_session(
    client: httpx.AsyncClient,
    session_id: str,
    *,
    wait: bool = True,
) -> None:
    """Ask OpenCode to compact the session (summarize older turns)."""
    r = await client.post(
        f"{opencode_base()}/api/session/{session_id}/compact",
        json={},
    )
    r.raise_for_status()
    if not wait:
        return
    # Wait until the session is idle again so the summary lands.
    try:
        wr = await client.post(
            f"{opencode_base()}/api/experimental/session/{session_id}/wait",
            json={},
        )
        wr.raise_for_status()
    except Exception as exc:  # noqa: BLE001
        logger.debug("opencode.compact_wait_failed", error=str(exc))


def _format_tool_activity(
    *,
    phase: str,
    name: str,
    inp: Any = None,
    out: Any = None,
    error: str | None = None,
) -> str:
    """Compact one-line tool activity for the chat bubble (UI-only)."""
    short = short_tool_name(name)
    detail = ""
    if phase == "started":
        if isinstance(inp, dict):
            path = (
                inp.get("path")
                or inp.get("steps_path")
                or inp.get("validation_id")
                or inp.get("debug_id")
            )
            if path:
                detail = f" {path}"
        return f"tool: {short}…{detail}"
    if error:
        return f"tool: {short} → error: {error[:120]}"
    snip = ""
    if isinstance(out, dict):
        bits = []
        for key in (
            "steps_path",
            "validation_id",
            "debug_id",
            "name",
            "path",
            "rows",
            "count",
            "status",
        ):
            if out.get(key) is not None:
                bits.append(f"{key}={out[key]}")
        snip = ", ".join(str(b) for b in bits[:4])
    elif isinstance(out, str) and out.strip():
        snip = out.strip().replace("\n", " ")[:120]
    return f"tool: {short} → ok" + (f", {snip}" if snip else "")


def _session_id_from_event(ev: dict[str, Any]) -> str | None:
    data = ev.get("data")
    if isinstance(data, dict) and data.get("sessionID"):
        return str(data["sessionID"])
    loc = ev.get("location")
    if isinstance(loc, dict) and loc.get("sessionID"):
        return str(loc["sessionID"])
    return None


def _prompt_body(text: str, agent: str) -> dict[str, Any]:
    settings = get_settings()
    body: dict[str, Any] = {"text": text, "agent": agent}
    oc_model = settings.resolved_agent_model()
    if oc_model and "/" in oc_model:
        provider, model = oc_model.split("/", 1)
        body["model"] = {"providerID": provider, "modelID": model}
    return body


async def prompt_session(
    session_id: str,
    text: str,
    *,
    agent: str | None = None,
) -> dict[str, Any]:
    """Send text, wait for idle, return current-turn assistant content + chips."""
    settings = get_settings()
    agent = agent or settings.opencode_agent
    t0 = time.perf_counter()
    overflow_retried = False

    async with _client(timeout=600.0) as client:
        for attempt in range(2):
            r = await client.post(
                f"{opencode_base()}/api/session/{session_id}/prompt",
                json=_prompt_body(text, agent),
            )
            r.raise_for_status()
            await client.post(
                f"{opencode_base()}/api/experimental/session/{session_id}/wait",
                json={},
            )
            mr = await client.get(f"{opencode_base()}/api/session/{session_id}/message")
            mr.raise_for_status()
            messages = _unwrap(mr.json())
            if not isinstance(messages, list):
                messages = []

            raw_content = assistant_text_for_turn(messages)
            if raw_content.strip():
                break
            if attempt == 0 and turn_overflowed(messages):
                overflow_retried = True
                logger.info("opencode.compact_retry", session_id=session_id)
                await compact_session(client, session_id)
                continue
            break

    turn = messages_for_current_turn(messages)
    artifacts = extract_artifacts(turn)
    if not raw_content.strip():
        raw_content = _NO_TEXT_ERROR if (overflow_retried or turn_overflowed(messages)) else ""
    content, options = split_content_and_chips(raw_content)
    total_ms = int((time.perf_counter() - t0) * 1000)

    return {
        "session_id": session_id,
        "content": content or _NO_TEXT_ERROR,
        "options": options,
        "artifacts": artifacts,
        "latency": {"total_ms": total_ms, "ttft_ms": None},
        "raw": {"messages": messages[:4], "overflow_retried": overflow_retried},
    }


async def prompt_session_stream(
    session_id: str,
    text: str,
    *,
    agent: str | None = None,
) -> AsyncIterator[dict[str, Any]]:
    """Stream agent text deltas; strip chip blocks from the final reply.

    On finish=length with no text: compact once and retry the same prompt.
    Never returns an older turn's assistant text.
    """
    settings = get_settings()
    agent = agent or settings.opencode_agent
    body = _prompt_body(text, agent)
    base = opencode_base()
    t0 = time.perf_counter()
    ttft_ms: int | None = None
    overflow_retried = False

    try:
        async with _client(timeout=None) as event_client:
            async with _client(timeout=600.0) as api:
                async with event_client.stream("GET", f"{base}/api/event") as ev_resp:
                    ev_resp.raise_for_status()
                    line_iter = ev_resp.aiter_lines()

                    async for line in line_iter:
                        if not line.startswith("data:"):
                            continue
                        raw = line[5:].strip()
                        if not raw:
                            continue
                        try:
                            hello = json.loads(raw)
                        except json.JSONDecodeError:
                            continue
                        if hello.get("type") == "server.connected":
                            break

                    # Timing out a bare anext() cancels it, which finalizes the async
                    # generator and silently ends the stream during long tool calls.
                    # A pump task keeps the SSE read alive; we time out on the queue.
                    line_q: asyncio.Queue[str | None] = asyncio.Queue()

                    async def _pump() -> None:
                        try:
                            async for item in line_iter:
                                await line_q.put(item)
                        except Exception as exc:  # noqa: BLE001
                            logger.debug("opencode.event_stream_closed", error=str(exc))
                        finally:
                            await line_q.put(None)

                    pump_task = asyncio.create_task(_pump())  # noqa: F841

                    t0 = time.perf_counter()
                    yield {
                        "type": "status",
                        "status": "Agent started — waiting for first update…",
                    }

                    messages: list[Any] = []
                    streamed: list[str] = []
                    ended_text = ""
                    saw_success = False
                    saw_failure: str | None = None
                    tool_names: dict[str, str] = {}
                    tool_inputs: dict[str, dict[str, Any]] = {}
                    live_artifacts: dict[str, Any] = {}

                    for attempt in range(2):
                        streamed = []
                        ended_text = ""
                        saw_success = False
                        saw_failure = None

                        pr = await api.post(
                            f"{base}/api/session/{session_id}/prompt",
                            json=body,
                        )
                        pr.raise_for_status()

                        while True:
                            try:
                                line = await asyncio.wait_for(line_q.get(), timeout=8.0)
                            except TimeoutError:
                                elapsed_s = int(time.perf_counter() - t0)
                                yield {
                                    "type": "status",
                                    "status": (
                                        f"Still working… {elapsed_s}s "
                                        "(agent busy — tap Continue later if you need to pause)"
                                    ),
                                }
                                continue
                            if line is None:
                                break

                            if not line.startswith("data:"):
                                continue
                            raw = line[5:].strip()
                            if not raw:
                                continue
                            try:
                                ev = json.loads(raw)
                            except json.JSONDecodeError:
                                continue
                            if not isinstance(ev, dict):
                                continue

                            etype = str(ev.get("type") or "")
                            sid = _session_id_from_event(ev)
                            if sid and sid != session_id:
                                continue
                            data = (
                                ev.get("data")
                                if isinstance(ev.get("data"), dict)
                                else {}
                            )

                            if etype in {
                                "session.step.first-token",
                                "session.text.delta",
                            }:
                                if ttft_ms is None:
                                    ttft_ms = int((time.perf_counter() - t0) * 1000)
                                    yield {"type": "latency", "ttft_ms": ttft_ms}

                            if etype == "session.text.delta":
                                delta = str(data.get("delta") or "")
                                if delta:
                                    streamed.append(delta)
                                    yield {"type": "token", "delta": delta}
                            elif etype == "session.text.ended":
                                ended_text = str(data.get("text") or ended_text)
                            elif etype == "session.tool.input.started":
                                call_id = str(data.get("id") or "")
                                tool = str(data.get("name") or "tool")
                                if call_id:
                                    tool_names[call_id] = tool
                                yield {
                                    "type": "status",
                                    "status": f"tool: {short_tool_name(tool)}…",
                                }
                            elif etype == "session.tool.called":
                                call_id = str(data.get("id") or "")
                                tool = tool_names.get(call_id) or str(
                                    data.get("name") or "tool"
                                )
                                inp = data.get("input")
                                if call_id and isinstance(inp, dict):
                                    tool_inputs[call_id] = inp
                                line_txt = _format_tool_activity(
                                    phase="started", name=tool, inp=inp
                                )
                                yield {"type": "activity", "line": line_txt}
                                yield {"type": "status", "status": line_txt}
                            elif etype == "session.tool.success":
                                call_id = str(data.get("id") or "")
                                tool = tool_names.get(call_id) or "tool"
                                content = data.get("content")
                                out: Any = _tool_output_text({"content": content})
                                parsed = _parse_jsonish(out)
                                if parsed is not None:
                                    out = parsed
                                line_txt = _format_tool_activity(
                                    phase="completed", name=tool, out=out
                                )
                                yield {"type": "activity", "line": line_txt}
                                yield {"type": "status", "status": line_txt}
                                found = tool_result_artifacts(
                                    tool, tool_inputs.get(call_id), content
                                )
                                fresh = {
                                    k: v
                                    for k, v in found.items()
                                    if k != "open" and v and live_artifacts.get(k) != v
                                }
                                if fresh:
                                    live_artifacts.update(fresh)
                                    if has_open_target(live_artifacts):
                                        yield {
                                            "type": "artifacts",
                                            "artifacts": dict(live_artifacts),
                                        }
                            elif etype == "session.tool.failed":
                                call_id = str(data.get("id") or "")
                                tool = tool_names.get(call_id) or "tool"
                                err_obj = data.get("error")
                                if isinstance(err_obj, dict):
                                    err = str(
                                        err_obj.get("message")
                                        or err_obj.get("name")
                                        or err_obj
                                    )
                                else:
                                    err = str(
                                        err_obj
                                        or _tool_output_text(
                                            {"content": data.get("content")}
                                        )
                                        or "failed"
                                    )
                                line_txt = _format_tool_activity(
                                    phase="failed", name=tool, error=err
                                )
                                yield {"type": "activity", "line": line_txt}
                                yield {"type": "status", "status": line_txt}
                            elif etype == "session.retry.scheduled":
                                err = data.get("error")
                                if isinstance(err, dict):
                                    msg = str(
                                        err.get("message")
                                        or err.get("name")
                                        or "provider error"
                                    )
                                else:
                                    msg = str(err or "provider error")
                                wait_hint = ""
                                at = data.get("at")
                                if isinstance(at, (int, float)):
                                    secs = max(0, int(at / 1000 - time.time()))
                                    wait_hint = f" (retry in {secs}s)"
                                attempt_no = data.get("attempt")
                                if attempt_no:
                                    wait_hint += f" · attempt {attempt_no}"
                                yield {
                                    "type": "status",
                                    "status": f"Provider error — {msg}{wait_hint}"[:240],
                                }
                                yield {
                                    "type": "activity",
                                    "line": f"provider: retry scheduled{wait_hint}",
                                }
                            elif etype in {
                                "session.step.started",
                                "session.execution.started",
                            }:
                                yield {
                                    "type": "status",
                                    "status": f"Step {etype.rsplit('.', 1)[-1]}…",
                                }
                            elif etype in {
                                "session.step.completed",
                                "session.step.ended",
                            }:
                                yield {
                                    "type": "status",
                                    "status": "Finished step",
                                }
                            elif etype == "session.execution.succeeded":
                                saw_success = True
                                try:
                                    peek = await api.get(
                                        f"{base}/api/session/{session_id}/message"
                                    )
                                    peek.raise_for_status()
                                    peek_msgs = _unwrap(peek.json())
                                    if not isinstance(peek_msgs, list):
                                        peek_msgs = []
                                    peek_text = assistant_text_for_turn(peek_msgs)
                                except Exception:  # noqa: BLE001
                                    peek_text = ""
                                if peek_text and (
                                    streamed or ended_text or peek_text.strip()
                                ):
                                    ended_text = ended_text or peek_text
                                yield {
                                    "type": "status",
                                    "status": "Waiting for final reply…",
                                }
                                try:
                                    wait_task = asyncio.create_task(
                                        api.post(
                                            f"{base}/api/experimental/session/{session_id}/wait",
                                            json={},
                                        )
                                    )
                                    while not wait_task.done():
                                        try:
                                            await asyncio.wait_for(
                                                asyncio.shield(wait_task),
                                                timeout=8.0,
                                            )
                                        except TimeoutError:
                                            elapsed_s = int(
                                                time.perf_counter() - t0
                                            )
                                            yield {
                                                "type": "status",
                                                "status": (
                                                    f"Still working… {elapsed_s}s "
                                                    "(waiting for final reply)"
                                                ),
                                            }
                                    wr = wait_task.result()
                                    if wr is not None:
                                        wr.raise_for_status()
                                except Exception as exc:  # noqa: BLE001
                                    logger.debug(
                                        "opencode.wait_after_success",
                                        error=str(exc),
                                    )
                                break
                            elif etype == "session.idle":
                                saw_success = True
                                break
                            elif etype in {
                                "session.execution.failed",
                                "session.execution.error",
                                "session.error",
                            }:
                                err = data.get("error")
                                if isinstance(err, dict):
                                    saw_failure = str(
                                        err.get("message") or err.get("name") or err
                                    )
                                else:
                                    saw_failure = str(
                                        err or data.get("message") or etype
                                    )
                                break

                        mr = await api.get(
                            f"{base}/api/session/{session_id}/message"
                        )
                        mr.raise_for_status()
                        messages = _unwrap(mr.json())
                        if not isinstance(messages, list):
                            messages = []

                        # Streamed deltas are from this attempt only — prefer them,
                        # then current-turn assistant text (never older turns).
                        raw_content = (
                            "".join(streamed).strip()
                            or ended_text.strip()
                            or assistant_text_for_turn(messages)
                        )

                        if (
                            not raw_content.strip()
                            and not saw_failure
                            and attempt == 0
                            and turn_overflowed(messages)
                        ):
                            overflow_retried = True
                            yield {
                                "type": "status",
                                "status": "Context full — compacting session and retrying…",
                            }
                            yield {
                                "type": "activity",
                                "line": "session: compacting context…",
                            }
                            logger.info(
                                "opencode.compact_retry",
                                session_id=session_id,
                            )
                            try:
                                await compact_session(api, session_id, wait=False)
                                wait_task = asyncio.create_task(
                                    api.post(
                                        f"{base}/api/experimental/session/{session_id}/wait",
                                        json={},
                                    )
                                )
                                while not wait_task.done():
                                    try:
                                        await asyncio.wait_for(
                                            asyncio.shield(wait_task),
                                            timeout=8.0,
                                        )
                                    except TimeoutError:
                                        elapsed_s = int(time.perf_counter() - t0)
                                        yield {
                                            "type": "status",
                                            "status": (
                                                f"Compacting… {elapsed_s}s"
                                            ),
                                        }
                                wr = wait_task.result()
                                if wr is not None:
                                    wr.raise_for_status()
                            except Exception as exc:  # noqa: BLE001
                                logger.warning(
                                    "opencode.compact_failed", error=str(exc)
                                )
                                yield {
                                    "type": "activity",
                                    "line": f"session: compact failed ({exc})",
                                }
                            yield {
                                "type": "status",
                                "status": "Retrying after compaction…",
                            }
                            continue

                        if not raw_content.strip() and not saw_failure:
                            yield {
                                "type": "status",
                                "status": "Retrying final message fetch…",
                            }
                            try:
                                await api.post(
                                    f"{base}/api/experimental/session/{session_id}/wait",
                                    json={},
                                )
                                mr = await api.get(
                                    f"{base}/api/session/{session_id}/message"
                                )
                                mr.raise_for_status()
                                messages = _unwrap(mr.json())
                                if not isinstance(messages, list):
                                    messages = []
                                raw_content = (
                                    "".join(streamed).strip()
                                    or ended_text.strip()
                                    or assistant_text_for_turn(messages)
                                )
                            except Exception as exc:  # noqa: BLE001
                                logger.debug(
                                    "opencode.refetch_failed", error=str(exc)
                                )
                        break

                    turn = messages_for_current_turn(messages)
                    artifacts = {**live_artifacts, **extract_artifacts(turn)}
                    if not raw_content.strip():
                        if saw_failure:
                            yield {"type": "error", "error": saw_failure}
                            return
                        raw_content = _NO_TEXT_ERROR

                    content, options = split_content_and_chips(raw_content)
                    total_ms = int((time.perf_counter() - t0) * 1000)

                    if content and not streamed:
                        step = max(12, len(content) // 30 or 12)
                        for i in range(0, len(content), step):
                            yield {
                                "type": "token",
                                "delta": content[i : i + step],
                            }

                    yield {
                        "type": "done",
                        "content": content or _NO_TEXT_ERROR,
                        "options": options,
                        "session_id": session_id,
                        "artifacts": artifacts,
                        "latency": {
                            "ttft_ms": ttft_ms,
                            "total_ms": total_ms,
                        },
                        "raw": {
                            "streamed_chars": sum(len(s) for s in streamed),
                            "success": saw_success,
                            "overflow_retried": overflow_retried,
                            "messages": messages[:4],
                        },
                    }
    except Exception as exc:  # noqa: BLE001
        logger.warning("opencode.prompt_failed", error=str(exc))
        yield {"type": "error", "error": str(exc)}
