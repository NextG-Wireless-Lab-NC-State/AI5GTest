# Testing SUT

Bundled system-under-test tree for **testing mode** (`scripts/start_testing.*`).

- `config/oran_stack.yaml` — remediable sample stack
- `captures/` — protocol JSON windows mapped to library test cases (from repo `processed_pcap_files/`)

See `captures/MANIFEST.md` for case ↔ file mapping. Import a capture in the SUT tab or via the Agent (`list_sut_captures` / `import_sut_capture`).
