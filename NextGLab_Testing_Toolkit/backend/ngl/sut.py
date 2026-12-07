"""System-under-test workspace access for agent remediations."""

from __future__ import annotations

import fnmatch
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ngl.toolkit_config import resolve_path, sut_config


class SutError(Exception):
    pass


def sut_root() -> Path:
    cfg = sut_config()
    if not cfg.get("enabled", True):
        raise SutError("SUT is disabled in toolkit.yaml")
    root = resolve_path(cfg.get("root"), Path("sut"))
    root.mkdir(parents=True, exist_ok=True)
    return root.resolve()


def _globs(key: str) -> list[str]:
    cfg = sut_config()
    raw = cfg.get(key) or []
    return [str(x) for x in raw]


def _rel(path: Path) -> str:
    root = sut_root()
    try:
        return str(path.resolve().relative_to(root)).replace("\\", "/")
    except ValueError as exc:
        raise SutError(f"Path outside SUT root: {path}") from exc


def _match_any(rel: str, patterns: list[str]) -> bool:
    if not patterns:
        return False
    return any(fnmatch.fnmatch(rel, p) or fnmatch.fnmatch(Path(rel).name, p) for p in patterns)


def assert_editable(rel: str) -> None:
    deny = _globs("deny_globs")
    allow = _globs("editable_globs")
    if _match_any(rel, deny):
        raise SutError(f"Write denied by deny_globs: {rel}")
    if allow and not _match_any(rel, allow):
        raise SutError(f"Write not permitted by editable_globs: {rel}")


def list_tree(*, limit: int = 500) -> list[dict[str, Any]]:
    root = sut_root()
    items: list[dict[str, Any]] = []
    for path in sorted(root.rglob("*")):
        if path.is_dir():
            continue
        if ".nextglab_backups" in path.parts:
            continue
        rel = _rel(path)
        items.append(
            {
                "path": rel,
                "size": path.stat().st_size,
                "editable": not _match_any(rel, _globs("deny_globs"))
                and (not _globs("editable_globs") or _match_any(rel, _globs("editable_globs"))),
            }
        )
        if len(items) >= limit:
            break
    return items


def read_file(rel_path: str) -> dict[str, Any]:
    root = sut_root()
    path = (root / rel_path).resolve()
    _rel(path)  # ensure under root
    if not path.is_file():
        raise SutError(f"File not found: {rel_path}")
    text = path.read_text(encoding="utf-8", errors="replace")
    return {"path": rel_path.replace("\\", "/"), "content": text, "size": len(text)}


def write_file(rel_path: str, content: str, *, reason: str = "") -> dict[str, Any]:
    root = sut_root()
    rel = rel_path.replace("\\", "/").lstrip("/")
    assert_editable(rel)
    path = (root / rel).resolve()
    _rel(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    backup_dir = root / ".nextglab_backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    if path.is_file():
        bak = backup_dir / f"{rel.replace('/', '__')}.{stamp}.bak"
        bak.write_text(path.read_text(encoding="utf-8", errors="replace"), encoding="utf-8")
    path.write_text(content, encoding="utf-8")
    meta = {
        "path": rel,
        "bytes": len(content.encode("utf-8")),
        "reason": reason,
        "ts": datetime.now(timezone.utc).isoformat(),
    }
    log_path = backup_dir / "changes.jsonl"
    with log_path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(meta) + "\n")
    return meta


def apply_patch(rel_path: str, old: str, new: str, *, reason: str = "") -> dict[str, Any]:
    data = read_file(rel_path)
    content = data["content"]
    if old not in content:
        raise SutError(f"Patch context not found in {rel_path}")
    if content.count(old) > 1:
        raise SutError(f"Patch context not unique in {rel_path} ({content.count(old)} matches)")
    updated = content.replace(old, new, 1)
    return write_file(rel_path, updated, reason=reason or "agent patch")


_MSG_RE = re.compile(
    r"\b("
    r"(?:UL|DL)\s+RRC\s+MESSAGE\s+TRANSFER|"
    r"RRC(?:Setup(?:Request|Complete)?|Reconfiguration(?:Complete)?|Release)|"
    r"F1Setup(?:Request|Response)|"
    r"NGSetup(?:Request|Response)|"
    r"PDUSessionResource(?:Setup|Release)(?:Request|Response)?|"
    r"InitialContextSetup(?:Request|Response)|"
    r"UEContextRelease(?:Request|Command|Complete)|"
    r"BearerContextSetup(?:Request|Response)|"
    r"Xn(?:Setup|Handover)(?:Request|Response|Acknowledge)?"
    r")\b",
    re.IGNORECASE,
)


def _extract_messages(text: str) -> list[str]:
    found = []
    for m in _MSG_RE.finditer(text or ""):
        val = " ".join(m.group(1).split())
        if val not in found:
            found.append(val)
    return found


def propose_sut_fixes_from_anomalies(
    *,
    anomalies: list[dict[str, Any]],
    steps: list[str],
    val_explanations: list[str] | None = None,
) -> list[dict[str, Any]]:
    """Propose concrete SUT config edits from unmatched Val/Debug steps."""
    proposals: list[dict[str, Any]] = []
    stack_rel = "config/oran_stack.yaml"
    try:
        current = read_file(stack_rel)["content"]
    except SutError:
        return [
            {
                "action": "create",
                "path": stack_rel,
                "rationale": "SUT stack config missing; create and populate message_aliases from anomalies.",
                "anomaly_steps": [a.get("step") for a in anomalies],
                "suggested_content": (
                    "stack:\n  name: lab-oran\nmessage_aliases: {}\nentity_ids: {}\n"
                ),
            }
        ]

    proposals.append(
        {
            "action": "read",
            "path": stack_rel,
            "bytes": len(current),
            "rationale": "Current SUT stack config is the primary remediation surface.",
        }
    )

    alias_lines: list[str] = []
    for a in anomalies:
        step_n = a.get("step")
        if not isinstance(step_n, int) or not (1 <= step_n <= len(steps)):
            continue
        step = steps[step_n - 1]
        msgs = _extract_messages(step)
        for msg in msgs:
            compact = re.sub(r"\s+", "", msg)
            if compact.lower() == msg.replace(" ", "").lower() and " " in msg:
                # Suggest alias from compacted form (common in logs) → step spelling
                alias_lines.append(f"  {compact}: \"{msg}\"")
            proposals.append(
                {
                    "action": "review",
                    "path": stack_rel,
                    "step": step_n,
                    "step_text": step,
                    "message": msg,
                    "rationale": (
                        "Val/Debug could not match this step. Ensure the SUT emits this message "
                        "name (or add a message_aliases entry) and that entity_ids match the lab."
                    ),
                    "hint": f'Add under message_aliases if logs use a compact spelling: {compact}: "{msg}"',
                    "suggested_patch": {
                        "old": "message_aliases: {}",
                        "new": f"message_aliases:\n  {compact}: \"{msg}\"",
                    }
                    if "message_aliases: {}" in current
                    else None,
                }
            )

    if alias_lines and "message_aliases: {}" in current:
        unique = list(dict.fromkeys(alias_lines))
        block = "message_aliases:\n" + "\n".join(unique)
        proposals.insert(
            1,
            {
                "action": "patch",
                "path": stack_rel,
                "rationale": "Apply message_aliases for unmatched step messages (compact → canonical).",
                "old": "message_aliases: {}",
                "new": block,
                "apply_hint": "POST /api/sut/patch with old/new, or use MCP sut_patch",
            },
        )

    if val_explanations:
        proposals.append(
            {
                "action": "context",
                "path": stack_rel,
                "rationale": "Recent Val/Debug explanations attached for operator/agent review.",
                "explanations": val_explanations[:10],
            }
        )
    return proposals

def _looks_like_protocol_log(path: Path) -> bool:
    """Heuristic: JSON array of packet/window objects (AI5GTest-Demo style)."""
    if path.suffix.lower() != ".json":
        return False
    try:
        data = json.loads(path.read_text(encoding="utf-8", errors="replace"))
    except Exception:
        return False
    if not isinstance(data, list) or not data:
        return False
    first = data[0]
    if not isinstance(first, dict):
        return False
    keys = {k.lower() for k in first.keys()}
    markers = {
        "ngap",
        "f1ap",
        "e1ap",
        "xnapi",
        "xnap",
        "s1ap",
        "user_dlt",
        "protocol",
        "protocol_tree",
        "message_type",
        "frame_number",
    }
    return bool(keys & markers)


def list_protocol_captures(*, limit: int = 100) -> list[dict[str, Any]]:
    """List JSON protocol captures under the SUT root (packet dumps for Val)."""
    root = sut_root()
    out: list[dict[str, Any]] = []
    for path in sorted(root.rglob("*.json")):
        if ".nextglab_backups" in path.parts:
            continue
        if not _looks_like_protocol_log(path):
            continue
        rel = _rel(path)
        out.append(
            {
                "path": rel,
                "size": path.stat().st_size,
                "name": path.name,
            }
        )
        if len(out) >= limit:
            break
    return out


def import_protocol_capture(rel_path: str, *, dest_name: str | None = None) -> dict[str, Any]:
    """Copy a SUT protocol JSON into data/logs and register an artifact."""
    from ngl import store
    from ngl.config import get_settings

    root = sut_root()
    src = (root / rel_path).resolve()
    _rel(src)
    if not src.is_file():
        raise SutError(f"Capture not found: {rel_path}")
    if not _looks_like_protocol_log(src):
        raise SutError(f"Not a protocol log JSON: {rel_path}")

    settings = get_settings()
    settings.logs_dir.mkdir(parents=True, exist_ok=True)
    name = (dest_name or src.name).replace("\\", "/").split("/")[-1]
    if not name.endswith(".json"):
        name += ".json"
    dest = (settings.logs_dir / name).resolve()
    dest.write_bytes(src.read_bytes())

    # Peek window count for the operator
    try:
        windows = json.loads(dest.read_text(encoding="utf-8"))
        n = len(windows) if isinstance(windows, list) else 0
    except Exception:
        n = 0

    sut_rel = rel_path.replace("\\", "/")
    art = store.save_artifact(
        kind="logs",
        name=name,
        path=str(dest),
        meta={"source": "sut", "sut_path": sut_rel, "windows": n},
    )
    # Prefer a path Val/Debug can resolve via logs_dir / name
    try:
        log_file = str(dest.relative_to(settings.data_dir.parent)).replace("\\", "/")
    except ValueError:
        log_file = f"data/logs/{name}"
    return {
        "ok": True,
        "artifact": art,
        "log_file": log_file,
        "log_name": name,
        "windows": n,
        "sut_path": sut_rel,
    }
