# Testing mode

Opt-in only. Normal `./scripts/start_stack.sh` is unchanged and does **not** use this preset.

## What is committed

| Path | Purpose |
|---|---|
| `litellm-config.preset.json` | Shared LLM model (`deepseek/deepseek-chat`) — **no API key** |
| `toolkit.yaml` | Points SUT at `sut/testing` (pre-linked sample captures) |
| `../../sut/testing/` | Sample stack config + protocol JSON captures for library cases |

## What stays local (never GitHub)

Put your DeepSeek API key in **`.env`** (gitignored):

```bash
DEEPSEEK_API_KEY=your-key-here
# optional aliases also work:
# LITELLM_API_KEY=...
# LLM_API_KEY=...
```

`start_testing` copies the preset → `litellm-config.local.json` (gitignored) and starts the stack with:

- `NGL_TOOLKIT_CONFIG=config/testing/toolkit.yaml`
- `LITELLM_CONFIG_PATH=config/testing/litellm-config.local.json`
- `DEFAULT_LLM_MODEL=deepseek/deepseek-chat` (LiteLLM Val/Gen)
- `OPENCODE_MODEL=deepseek/deepseek-chat` (OpenCode Agent)
- `DEEPSEEK_API_KEY` exported for both LiteLLM and OpenCode
- Installs OpenCode CLI if missing (required for Agent chat)
- Waits up to 30 s for OpenCode to report the `nextglab-testing` MCP server as connected, and exits with an error if it does not (the dashboard **Tools** pill shows the same status)

## Run

```bash
# once
./scripts/bootstrap.sh
# edit .env — set DEEPSEEK_API_KEY

./scripts/start_testing.sh
```

```powershell
.\scripts\bootstrap.ps1
# edit .env — set DEEPSEEK_API_KEY

.\scripts\start_testing.ps1
```

Open the dashboard URL printed by the script. SUT is already linked to `sut/testing`. Drag a capture from **SUT → Packet captures** onto the Agent chat and ask, for example, “run this for tc 05” — the Experiment opens mid-turn and Live Progress fills in as Val compares each step.

Sample prompts that work against the bundled captures: “what test cases can we run”, “validate UE Initial Access” (TC-07), “run this for tc 05” with `tc-05-gnb-du-initiated-ue-context-release.json` attached.
