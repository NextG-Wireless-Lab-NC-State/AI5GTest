"""Debug-LLM: re-scan steps for anomalies, optionally skipping Val matches."""

from __future__ import annotations

from typing import Any, Optional, Set

from ngl.pipelines.val_llm import ProgressCb, _Conversation, build_conversation, run_test


def used_indices_from_val_results(val_results: list[dict[str, Any]]) -> Set[int]:
    used: Set[int] = set()
    for res in val_results or []:
        if str(res.get("label", "")).upper() == "YES" and res.get("log_window") is not None:
            try:
                used.add(int(res["log_window"]))
            except (TypeError, ValueError):
                continue
    return used


def debug_steps(
    tc_steps: list[str],
    log_data: list,
    conversation: _Conversation,
    start_step: int = 1,
    used_indices: Set[int] | None = None,
    progress_cb: ProgressCb = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    if used_indices is None:
        used_indices = set()

    results: list[dict[str, Any]] = []
    anomalies: list[dict[str, Any]] = []

    for step_num in range(start_step, len(tc_steps) + 1):
        if progress_cb:
            progress_cb(f"Debugging step {step_num}/{len(tc_steps)}…")
        found = False
        for window_index, log_window in enumerate(log_data):
            if window_index in used_indices:
                continue
            result = run_test(tc_steps[step_num - 1], log_window, window_index, conversation)
            result["step"] = step_num
            result["log_index"] = window_index
            if result["label"].upper() == "YES":
                results.append(result)
                used_indices.add(window_index)
                found = True
                break
        if not found:
            anomalies.append({"step": step_num, "log_index": None})

    return results, anomalies


def run_debug(
    *,
    steps: list[str],
    log_data: list,
    config: dict,
    start_step: int = 1,
    used_indices: Set[int] | None = None,
    val_results: list[dict[str, Any]] | None = None,
    progress_cb: ProgressCb = None,
) -> dict[str, Any]:
    if used_indices is None and val_results is not None:
        used_indices = used_indices_from_val_results(val_results)
    conversation = build_conversation(config)
    matches, anomalies = debug_steps(
        steps,
        log_data,
        conversation,
        start_step=start_step,
        used_indices=used_indices,
        progress_cb=progress_cb,
    )
    return {
        "matches": matches,
        "anomalies": anomalies,
        "used_indices": sorted(used_indices or set()),
    }
