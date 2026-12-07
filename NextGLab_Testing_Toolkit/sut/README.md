# System under test (SUT)

Point `config/toolkit.yaml` → `sut.root` at this directory (default) or at your real stack/config tree.

The NextGLab agent uses Val-LLM / Debug-LLM anomalies to propose and apply edits under this root
(subject to `editable_globs` / `deny_globs`). Place protocol configs, harness scripts, or stack
settings you want the agent to remediate here.
