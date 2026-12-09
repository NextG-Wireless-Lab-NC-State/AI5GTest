# PCAP analyzer (toolkit)

Processes lab `.pcap` / `.pcapng` files into Val-LLM JSON log windows (same shape as the original NextG Lab PCAP Analyzer).

## Requirements

- Wireshark **`mergecap`** and **`tshark`** on PATH
- Python **`pyshark`** (`pip install -e ".[pcap]"` from the toolkit root)

## CLI

From the toolkit root:

```bash
python -m tools.pcap_analyzer --file_1 path/to/capture.pcap --output_file workspace/decoded.json
```

Up to three inputs: `--file_1` `--file_2` `--file_3`.

## Agent / API

- MCP: `process_pcap`
- HTTP: `POST /api/artifacts/process-pcap`
- Prefer writing outputs under `workspace/` so they show in the **Files** tab.
