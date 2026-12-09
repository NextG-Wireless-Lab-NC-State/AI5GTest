"""Load NextGLab toolkit.yaml — single source of product/SUT/LLM path config."""

from __future__ import annotations

import json
import os
from functools import lru_cache
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parents[2]


def repo_root() -> Path:
    return _REPO_ROOT


def toolkit_yaml_path() -> Path:
    """Active toolkit.yaml. Override with NGL_TOOLKIT_CONFIG (testing mode)."""
    override = (
        os.environ.get("NGL_TOOLKIT_CONFIG")
        or os.environ.get("NEXTGLAB_TOOLKIT_CONFIG")
        or ""
    ).strip()
    if override:
        p = Path(override)
        if not p.is_absolute():
            p = (_REPO_ROOT / p).resolve()
        return p
    return (_REPO_ROOT / "config" / "toolkit.yaml").resolve()


def _deep_merge(base: dict[str, Any], overlay: dict[str, Any]) -> dict[str, Any]:
    out = dict(base)
    for k, v in (overlay or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def _load_yaml(path: Path) -> dict[str, Any]:
    text = path.read_text(encoding="utf-8")
    try:
        import yaml  # type: ignore

        data = yaml.safe_load(text) or {}
    except Exception:
        # Minimal fallback if PyYAML missing: JSON-compatible subset not expected;
        # require YAML for toolkit config.
        raise RuntimeError(
            f"Cannot parse {path}. Install PyYAML (pip install pyyaml) or fix the file."
        ) from None
    if not isinstance(data, dict):
        raise ValueError(f"{path} must be a mapping")
    return data


@lru_cache
def load_toolkit() -> dict[str, Any]:
    example = _REPO_ROOT / "config" / "toolkit.example.yaml"
    active = toolkit_yaml_path()
    base: dict[str, Any] = {}
    if example.is_file():
        base = _load_yaml(example)
    if active.is_file():
        base = _deep_merge(base, _load_yaml(active))
    return base


def clear_toolkit_cache() -> None:
    load_toolkit.cache_clear()


def resolve_path(value: str | Path | None, default: Path) -> Path:
    if value is None or str(value).strip() == "":
        return default
    p = Path(str(value))
    if not p.is_absolute():
        p = (_REPO_ROOT / p).resolve()
    return p


def product_name() -> str:
    return str((load_toolkit().get("product") or {}).get("name") or "NextGLab Testing Toolkit")


def sut_config() -> dict[str, Any]:
    return dict(load_toolkit().get("sut") or {})


def update_sut_root(root: str, *, enabled: bool | None = None) -> dict[str, Any]:
    """Persist sut.root (and optional enabled) into the active toolkit.yaml."""
    active = toolkit_yaml_path()
    if not active.is_file():
        raise FileNotFoundError(f"Missing {active}")
    try:
        import yaml  # type: ignore
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError("PyYAML required to update toolkit.yaml") from exc

    data = _load_yaml(active)
    sut = dict(data.get("sut") or {})
    sut["root"] = root.strip()
    sut["linked"] = True  # operator explicitly Connected from the UI
    if enabled is not None:
        sut["enabled"] = bool(enabled)
    else:
        sut["enabled"] = True
    data["sut"] = sut
    active.write_text(
        yaml.safe_dump(data, default_flow_style=False, sort_keys=False),
        encoding="utf-8",
    )
    clear_toolkit_cache()
    return sut_config()


def starters() -> list[str]:
    path = _REPO_ROOT / "data" / "starters.json"
    if path.is_file():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, list):
                return [str(x) for x in data if str(x).strip()]
        except json.JSONDecodeError:
            pass
    return []
