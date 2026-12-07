# Debug anomalies

After validation, call `run_debug` with `validation_id`. Review anomalies via `get_val_debug_log`.
Then `sut_remediate` and apply `sut_patch` / `sut_write` to the system under test.
Optionally `propose_autofix` for step wording, then re-validate.
