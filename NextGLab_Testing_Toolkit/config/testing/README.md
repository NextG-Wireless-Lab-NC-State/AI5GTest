# Testing mode

Opt-in only. Normal `./scripts/start_stack.sh` is unchanged and does **not** use this preset.

## What is committed

| Path | Purpose |
|---|---|
| `litellm-config.preset.json` | Shared LLM model (`gemini/gemma-4-26b-a4b-it`) — **no API key** |
| `toolkit.yaml` | Points SUT at `sut/testing` (pre-linked sample captures) |
| `../../sut/testing/` | Sample stack config + protocol JSON captures for library cases |

## What stays local (never GitHub)

Put your Google AI Studio key in **`.env`** (gitignored):

```bash
GEMINI_API_KEY=your-key-here
# optional aliases also work:
# LITELLM_API_KEY=...
# LLM_API_KEY=...
```

`start_testing` copies the preset → `litellm-config.local.json` (gitignored) and starts the stack with:

- `NGL_TOOLKIT_CONFIG=config/testing/toolkit.yaml`
- `LITELLM_CONFIG_PATH=config/testing/litellm-config.local.json`
- `DEFAULT_LLM_MODEL=gemini/gemma-4-26b-a4b-it` (LiteLLM Val/Gen)
- `OPENCODE_MODEL=google/gemma-4-26b-a4b-it` (OpenCode Agent catalog)
- Installs OpenCode CLI if missing (required for Agent chat)

## Run

```bash
# once
./scripts/bootstrap.sh
# edit .env — set GEMINI_API_KEY

./scripts/start_testing.sh
```

```powershell
.\scripts\bootstrap.ps1
# edit .env — set GEMINI_API_KEY

.\scripts\start_testing.ps1
```

Open the dashboard URL printed by the script. SUT is already linked to `sut/testing`; import a capture from the SUT tab (or ask the Agent) and try prompts.
