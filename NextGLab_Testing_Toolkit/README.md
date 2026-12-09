# NextGLab Testing Toolkit

Product console for **AI-RAN / O-RAN procedural testing**. The intended loop is **Agent-first**: you name a test case (or attach a capture), the agent is connected to the library, SUT, Gen/Val/Debug, and capture tools, it collects or ingests logs, runs validation, and the **Experiment** pane shows the result.

You can also drive Library → Experiment by hand; that is the same backend, not a separate product mode.

## Prerequisites (required to run the product)

Someone cloning this repo must install **all** of the following. The agent cannot “collect logs and run a named test case” unless these pieces are up and wired together. Bootstrap installs Python extras; **doctor** fails if required tools are missing.

| Requirement | Why it is required | Typical install |
|---|---|---|
| **Python 3.10+** (3.11 recommended) | API + Gen/Val/Debug + PCAP ingest | [python.org](https://www.python.org/downloads/) or OS package manager |
| **Node.js 20+** and **npm** or **pnpm** | Operator dashboard (Agent + Experiment UI) | [nodejs.org](https://nodejs.org/) |
| **Git** | Clone this repo | OS / Xcode CLT / Git for Windows |
| **LLM gateway** (LiteLLM or OpenAI-compatible) | Every Gen / Val / Debug / Agent model call | Set `LITELLM_BASE_URL`, `LITELLM_API_KEY`, model id in `.env` and `config/litellm-config.json` |
| **Agent runtime** (OpenCode CLI + service on the URL in `.env`) | Agent chat, MCP tools to library / SUT / Val | Installed by `ensure_deps` when missing; set `OPENCODE_*` (see `.env.example`). The toolkit MCP server is launched by `scripts/run_ngl_mcp.mjs` (Node, cross-platform Python lookup) |
| **Wireshark `tshark` on PATH** (preferred) **and** Python **`pyshark`** via `pip install -e ".[pcap]"` | Agent/chat PCAP ingest and conversion to Val windows | [wireshark.org](https://www.wireshark.org/) — enable CLI/`tshark` on PATH. Bootstrap installs the `[pcap]` extra. |
| **Connected SUT directory** | Agent finds lab captures/configs and remediates | Point `sut.root` in `config/toolkit.yaml`, **Connect** in the SUT tab (stack configs + `captures/`) |

Core Python deps live in `pyproject.toml` (`pip install -e ".[pcap]"`). First Gen-LLM use downloads Hugging Face models from `toolkit.yaml` (network + disk).

**Only optional:** GPU (`cuda` / `mps`) for faster Gen embeddings — default is `cpu`.

**JSON log windows** are still a valid capture format under the SUT or as a chat upload, but they do **not** replace installing `tshark`/`pyshark`. The product expects PCAP-capable ingest so the agent can take real lab dumps.

### Quick verify

```powershell
.\scripts\bootstrap.ps1   # installs Python venv, dashboard, OpenCode, tries tshark
# edit .env (LLM / DEEPSEEK_API_KEY) — secrets stay local
.\scripts\start_stack.ps1 # also re-ensures deps by default before starting
```

```bash
./scripts/bootstrap.sh    # installs Python venv, dashboard, OpenCode, tries tshark
# edit .env (LLM / DEEPSEEK_API_KEY) — secrets stay local
./scripts/start_stack.sh  # also re-ensures deps by default before starting
```

`scripts/ensure_deps.*` is the shared installer used by bootstrap and start. Doctor still reports anything that could not be auto-installed.

### Testing mode (opt-in)

For a shared API preset (DeepSeek Chat) plus a bundled SUT with sample protocol JSON captures, use **testing mode** instead of `start_stack`. It does not change the default lab start path.

1. Put your DeepSeek key in `.env` as `DEEPSEEK_API_KEY=…` (gitignored — never commit).
2. Run `./scripts/start_testing.sh` (or `.\scripts\start_testing.ps1`).

The script re-runs `ensure_deps`, uses `deepseek/deepseek-chat` for Gen/Val (LiteLLM) and the Agent (OpenCode), links the SUT to `sut/testing`, and waits up to 30 s for the Agent's toolkit tools to connect — it stops with an error rather than starting an Agent without tools.

Details: `config/testing/README.md`. The committed preset has **no** API key; only the model / SUT wiring is in git.

## How to use it

### 1. Set up once

1. Clone this repository and `cd` into it.
2. Run bootstrap — venv, `pip install -e ".[pcap]"`, example configs, dashboard packages.
3. Edit `.env` (LLM + **agent** URL/password/model), `config/litellm-config.json`, and `config/toolkit.yaml` (`sut.root`).
4. Install/start the **agent runtime** so it can reach the toolkit API and MCP tools.
5. `doctor` must pass, then `start_stack`, then open the dashboard URL the script prints.
6. **Connect** the SUT in the UI to the lab stack that holds configs and captures.

### 2. Agent loop (primary)

1. Open **Agent**.
2. Ask by name, e.g. “Collect logs and run **TC-06 F1 Setup**” or “Validate **TC-07 UE Initial Access** with the latest SUT capture.”
3. The agent should:
   - resolve the case from the library (`list_testcases` / `get_testcase`);
   - ensure SUT is connected (`sut_info`), list/import captures (`list_sut_captures` / `import_sut_capture`) or ingest an attached/path PCAP (`ingest_capture`);
   - `create_run` + `run_validation`;
   - summarize results so the console opens the **Experiment** pane.
4. Or **attach a PCAP / JSON** in the chat composer — or **drag a capture from the SUT tab** onto the chat — and name the case (e.g. “run this for tc 05”). Same path, no second confirmation needed.

While a turn runs:

- Agent text streams in; tool calls and provider retries show in the activity list.
- Your message shows a chip for each attached capture (name · window count), also after reopening the chat.
- The **Experiment** pane opens as soon as the agent creates the run, and **Live Progress** plots each step against the log window it was compared with, updating every few seconds until pass/fail.
- The top bar **Tools** pill shows whether the Agent's toolkit tools (MCP server `nextglab-testing`) are connected. If it is not *connected*, the agent cannot reach the library or Val — restart the stack and run `doctor`.

### 3. Connect the system under test

1. Open the **SUT** tab → path to lab stack → **Connect**.
2. Captures (JSON windows and/or PCAPs the agent can ingest) live under that tree, often `captures/`.
3. **Packet captures** lists them (five rows visible, scroll for more). Drag one onto the Agent chat to attach it; clicking a row does not pick a case. With an Experiment open, **to exp** attaches it to that experiment only.
4. Without a connected SUT, the agent cannot collect lab logs or remediate configs.

### 4. Manual Library → Experiment (same APIs)

1. **Library** → open a case → **Experiment**.
2. Attach a capture → **Start validate** → watch **Live Progress** (step × log window) → pause/cancel as needed.
3. On failure: Debug / logs, then SUT remediations (or ask the Agent).

### 5. Author a new procedure

1. Add a draft in **Library** (or ask the Agent).
2. Gen-LLM drafts steps only for cases **not** already in the library; then save and validate.

### 6. Tune models

**Settings** for shared LLM / FAISS. Gen retrieval models stay in `toolkit.yaml`.

## What each piece is for

| Piece | Role in the product |
|---|---|
| **Agent** | Primary operator interface — library, captures, Val/Debug, SUT |
| **Library** | Procedural test cases (from → message → to) |
| **Experiment** | Validate first, then Debug (heavier); prior runs |
| **SUT** | Lab stack connection; captures + remediations |
| **Files** | Agent-created scripts / converted PCAPs / notes (`workspace/`) |
| **Settings** | LLM / FAISS wiring for Gen, Val, Debug, Agent |
| **Gen / Val / Debug** | Draft; validate; debug only after Val |
| **PCAP analyzer** | `tools/pcap_analyzer` + MCP `process_pcap` → Val JSON |

## Layout

```
backend/ngl/     API, Gen/Val/Debug, agent bridge, SUT, PCAP ingest
dashboard/       Agent + Library + Experiment + SUT + Settings
config/          toolkit + LLM examples
data/            testcases, runs, logs, FAISS cache
sut/             Default SUT workspace (point toolkit.yaml at your lab)
scripts/         bootstrap, doctor, start helpers
AGENTS.md        Agent / MCP contracts
pyproject.toml   Python package + required [pcap] extra
```
