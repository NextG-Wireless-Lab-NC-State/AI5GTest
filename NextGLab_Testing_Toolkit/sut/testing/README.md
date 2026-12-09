# Testing SUT

Bundled system-under-test tree for **testing mode** (`scripts/start_testing.*`).

- `config/oran_stack.yaml` — remediable sample stack
- `captures/` — Val-ready protocol JSON windows (repo `processed_pcap_files/` + AI5GTest-Demo)
- `demo/` — original demo zip + Val result traces (not listed as captures)
- `demo-gen/` — Gen-LLM draft JSON from the demo (not Val logs)

See `captures/MANIFEST.md` for case ↔ file mapping. Import a capture in the SUT tab or via the Agent (`list_sut_captures` / `import_sut_capture`).
