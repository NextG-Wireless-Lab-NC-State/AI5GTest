# Generate steps (new cases only)

Use Gen-LLM **only** when the procedure is **not** already in the library.

1. `list_testcases` / `get_testcase` — if `steps` is non-empty, **stop**. Present from → message → to from those steps.
2. For a new draft (empty steps): `gen_status` → if needed `gen_load` → `gen_search` with the authoring query.
3. `save_testcase` so the drafted procedure becomes a library case.
