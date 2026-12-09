"""Convert PCAP / PCAPNG captures into Val-LLM JSON log windows.

Output shape matches the AI5GTest / PCAP_Analyzer convention: a list of
objects keyed by protocol layer name, each value a list of field lines.
JSON already in that shape (or a plain list) is passed through.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any


PROTOCOL_HINT = (
    "ngap || f1ap || e1ap || xnap || s1ap || nas-5gs || mac-nr || "
    "rrc || gtpu || sctp"
)


def is_pcap(path: Path) -> bool:
    return path.suffix.lower() in {".pcap", ".pcapng", ".cap"}


def load_or_convert(path: Path) -> list[dict[str, Any]]:
    """Load JSON windows, or convert a PCAP into windows."""
    if not path.is_file():
        raise FileNotFoundError(str(path))
    if path.suffix.lower() == ".json":
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, list):
            raise ValueError("JSON capture must be a list of log windows")
        return data
    if is_pcap(path):
        return convert_pcap(path)
    raise ValueError(f"Unsupported capture type: {path.suffix or path.name}")


def convert_pcap(path: Path) -> list[dict[str, Any]]:
    """Prefer tshark; fall back to pyshark when available."""
    tshark = shutil.which("tshark")
    if tshark:
        return _convert_with_tshark(path, tshark)
    try:
        return _convert_with_pyshark(path)
    except ImportError as exc:
        raise RuntimeError(
            "Cannot convert PCAP: install Wireshark (tshark on PATH) or pyshark, "
            "or upload a JSON log-window capture instead."
        ) from exc


def _convert_with_tshark(path: Path, tshark: str) -> list[dict[str, Any]]:
    """Use tshark verbose text (-V) and group layers per frame."""
    cmd = [
        tshark,
        "-r",
        str(path),
        "-Y",
        PROTOCOL_HINT,
        "-V",
        "-o",
        "nas-5gs.null_decipher:TRUE",
        "-o",
        "mac-nr.attempt_rrc_decode:TRUE",
        "-o",
        "mac-nr.attempt_to_dissect_srb_sdus:TRUE",
    ]
    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if proc.returncode != 0 and not proc.stdout.strip():
        err = (proc.stderr or "").strip() or f"tshark exit {proc.returncode}"
        raise RuntimeError(f"tshark failed: {err}")
    windows = _parse_tshark_verbose(proc.stdout)
    if not windows:
        # Retry without display filter — some lab dumps use user_dlts only.
        cmd_all = [tshark, "-r", str(path), "-V"]
        proc2 = subprocess.run(
            cmd_all,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        windows = _parse_tshark_verbose(proc2.stdout)
    if not windows:
        raise RuntimeError("tshark produced no protocol frames from this PCAP")
    return windows


def _parse_tshark_verbose(text: str) -> list[dict[str, Any]]:
    frames: list[dict[str, Any]] = []
    current: dict[str, list[str]] | None = None
    layer: str | None = None

    def flush() -> None:
        nonlocal current
        if current:
            frames.append(current)
        current = None

    for raw in text.splitlines():
        line = raw.rstrip()
        if not line.strip():
            continue
        if line.startswith("Frame ") and ":" in line.split(" ", 2)[-1]:
            flush()
            current = {}
            layer = None
            continue
        if current is None:
            continue
        # Layer headers in -V are left-aligned words, e.g. "NG Application Protocol"
        if line and not line.startswith(" ") and not line.startswith("\t"):
            name = line.split(":", 1)[0].strip().lower()
            # normalize common names
            aliases = {
                "ng application protocol": "ngap",
                "f1 application protocol": "f1ap",
                "e1 application protocol": "e1ap",
                "xn application protocol": "xnap",
                "s1 application protocol": "s1ap",
                "mac-nr": "mac-nr",
                "mac-nr protocol": "mac-nr",
                "rrc (nr)": "rrc",
                "nr radio resource control (rrc) protocol": "rrc",
                "non-access-stratum 5gs (nas)": "nas-5gs",
                "user 5 (dlt=152)": "user_dlt",
                "user 7 (dlt=154)": "user_dlt",
            }
            layer = aliases.get(name, name.replace(" ", "-")[:40])
            current.setdefault(layer, [])
            continue
        if layer:
            current.setdefault(layer, []).append(line.strip())
    flush()
    # Drop empty / framing-only windows
    return [w for w in frames if any(k not in {"frame", "eth", "ip", "ipv6", "udp", "sctp", "data"} and v for k, v in w.items())]


def _convert_with_pyshark(path: Path) -> list[dict[str, Any]]:
    import pyshark  # type: ignore

    escape = str.maketrans({"\n": "", "\t": ""})
    cap = pyshark.FileCapture(
        str(path),
        custom_parameters=[
            "-o",
            'uat:user_dlts:"User 5 (DLT=152)","ngap","0","","0",""',
            "-o",
            'uat:user_dlts:"User 7 (DLT=154)","f1ap","0","","0",""',
            "-o",
            'uat:user_dlts:"User 2 (DLT=149)","udp","0","","0",""',
            "-o",
            "nas-5gs.null_decipher:TRUE",
            "-o",
            "mac-nr.attempt_rrc_decode:TRUE",
            "-o",
            "mac-nr.attempt_to_dissect_srb_sdus:TRUE",
            "-o",
            "mac-nr.lcid_to_drb_mapping_source:From configuration protocol",
            "--enable-heuristic",
            "mac_nr_udp",
        ],
    )
    windows: list[dict[str, Any]] = []
    try:
        for packet in cap:
            packet_layers: dict[str, list[str]] = {}
            for layer in packet.layers:
                try:
                    fields = layer._get_all_field_lines()  # noqa: SLF001
                except Exception:  # noqa: BLE001
                    continue
                cleaned = [str(f).translate(escape) for f in fields]
                packet_layers[layer.layer_name] = cleaned
            if packet_layers:
                windows.append(packet_layers)
    finally:
        try:
            cap.close()
        except Exception:  # noqa: BLE001
            pass
    if not windows:
        raise RuntimeError("pyshark produced no protocol frames from this PCAP")
    return windows


def write_windows(windows: list[dict[str, Any]], dest: Path) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(windows, indent=2), encoding="utf-8")
    return dest


def ingest_upload(src: Path, dest_dir: Path, preferred_name: str | None = None) -> tuple[Path, int, dict[str, Any]]:
    """Save converted JSON under dest_dir. Returns (json_path, window_count, meta)."""
    dest_dir.mkdir(parents=True, exist_ok=True)
    stem = Path(preferred_name or src.name).stem
    out_name = f"{stem}.json"
    out_path = dest_dir / out_name
    if out_path.exists():
        with tempfile.NamedTemporaryFile(
            prefix=f"{stem}_", suffix=".json", dir=dest_dir, delete=False
        ) as tmp:
            out_path = Path(tmp.name)

    windows = load_or_convert(src)
    write_windows(windows, out_path)
    meta = {
        "windows": len(windows),
        "source_name": src.name,
        "converted_from_pcap": is_pcap(src),
    }
    return out_path, len(windows), meta
