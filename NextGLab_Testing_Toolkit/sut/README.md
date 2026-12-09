# System under test (SUT)

Point `config/toolkit.yaml` → `sut.root` at this directory (default) or at your real stack tree, then **Connect** from the dashboard.

Put under that root:

- Stack / node configs the agent may remediate (`*.yaml`, `*.conf`, scripts, …)
- Protocol capture JSON used for Val (often a `captures/` subfolder)

Edits respect `editable_globs` / `deny_globs` in `toolkit.yaml`. Secrets (`.env`, keys, PEMs) are never written.
