"""CLI: python -m tools.pcap_analyzer --file_1 a.pcap --output_file out.json"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

# Allow `python -m tools.pcap_analyzer` from repo root
_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from tools.pcap_analyzer.packet_capture import process_pcaps


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Process one or more PCAPs into Val JSON log windows (NextGLab PCAP analyzer)."
    )
    parser.add_argument("--file_1", required=True, help="Input PCAP 1")
    parser.add_argument("--file_2", default="", help="Input PCAP 2 (optional)")
    parser.add_argument("--file_3", default="", help="Input PCAP 3 (optional)")
    parser.add_argument(
        "--output_file",
        default="decoded.json",
        help="Output JSON path (Val log windows)",
    )
    parser.add_argument(
        "--work_dir",
        default="",
        help="Temp/merge directory (default: alongside output)",
    )
    args = parser.parse_args()
    files = [p for p in (args.file_1, args.file_2, args.file_3) if p]
    try:
        out, n = process_pcaps(
            files,
            args.output_file,
            work_dir=args.work_dir or None,
        )
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    print(f"Wrote {n} windows → {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
