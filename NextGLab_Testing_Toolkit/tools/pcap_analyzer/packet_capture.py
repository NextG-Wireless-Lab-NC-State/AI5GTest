#############################################################
# Copyright 2025 North Carolina State University
# Authored by Pranshav Gajjar, Abiodun Ganiyu, and Vijay K. Shah
# NextG Wireless Lab, North Carolina State University
# Adapted for NextGLab Testing Toolkit (library + CLI, no import-time argparse).
#############################################################

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Sequence


class PacketCapture:
    """Merge and decode one or more PCAPs into Val-style JSON log windows."""

    def __init__(
        self,
        *,
        pcap_files: Sequence[str | Path],
        output_file: str | Path,
        work_dir: str | Path | None = None,
    ) -> None:
        self.pcap_files = [str(p) for p in pcap_files if p]
        if not self.pcap_files:
            raise ValueError("At least one PCAP path is required")
        self.output_file = Path(output_file)
        self.work_dir = Path(work_dir) if work_dir else self.output_file.parent
        self.work_dir.mkdir(parents=True, exist_ok=True)

    def process_pcap(self) -> list[dict[str, Any]]:
        for p in self.pcap_files:
            if not Path(p).is_file():
                raise FileNotFoundError(p)

        stem = self.output_file.stem
        merged = self.work_dir / f"merged_{stem}.pcapng"
        mergecap = shutil.which("mergecap")
        if not mergecap:
            raise RuntimeError(
                "mergecap not on PATH — install Wireshark CLI tools to merge/process PCAPs"
            )

        result = subprocess.run(
            [mergecap, "-w", str(merged), *self.pcap_files],
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode != 0:
            err = (result.stderr or result.stdout or "").strip()
            raise RuntimeError(f"mergecap failed: {err or result.returncode}")

        try:
            import pyshark  # type: ignore
        except ImportError as exc:
            raise RuntimeError(
                "pyshark is required for PCAP analyzer decoding — pip install -e '.[pcap]'"
            ) from exc

        cap = pyshark.FileCapture(
            str(merged),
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
                    cleaned = [str(f).replace("\n", "").replace("\t", "") for f in fields]
                    packet_layers[layer.layer_name] = cleaned
                if packet_layers:
                    windows.append(packet_layers)
        finally:
            try:
                cap.close()
            except Exception:  # noqa: BLE001
                pass

        if not windows:
            raise RuntimeError("PCAP analyzer produced no protocol frames")

        out = self.output_file
        if out.suffix.lower() != ".json":
            out = out.with_suffix(".json")
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(windows, indent=2), encoding="utf-8")
        return windows


def process_pcaps(
    pcap_files: Sequence[str | Path],
    output_file: str | Path,
    *,
    work_dir: str | Path | None = None,
) -> tuple[Path, int]:
    """Process PCAPs → JSON. Returns (json_path, window_count)."""
    pc = PacketCapture(pcap_files=pcap_files, output_file=output_file, work_dir=work_dir)
    windows = pc.process_pcap()
    out = Path(output_file)
    if out.suffix.lower() != ".json":
        out = out.with_suffix(".json")
    return out, len(windows)
