# Changelog

Local notes (America/New_York).

## Starting point

- Toolkit existed with LLM/FAISS settings wired, but the console was hard to operate
- Workspace was Run / Runs / live trace / Val-Debug tabs — not one place per test case
- “Testbed” naming collided with lab SUT; OpenCode showed up in user-facing copy
- Agent had no clear prior-chat history; chat IDs and validation run IDs got mixed
- SUT connect was broken or confusing (405/404); sample dumps looked like real lab captures
- Library was stub cases (short F1/UE access, empty PDU/Xn) — not the demo procedures
- No path from “ask the agent / drop a PCAP” to a finished Experiment with results
- README and install story treated agent, PCAP tools, and SUT as optional extras

## 2026-12-07

### Workspace

- Rebuilt around **Experiment**: open a library case → setup, Start validate, Pause, Cancel, live progress, prior experiments for that case
- Top chrome cut to **Library / SUT / Settings**
- Renamed Testbed → **Stack**; Agent header is a single **Agent · status** row
- Persistent agent **chat history** + New chat; `agentRunId` vs validation `runId` (`kind=agent` | `kind=validation`)
- Stripped OpenCode / port noise from UI copy

### SUT

- Working **Connect** flow (`POST /api/sut/connect`); stack files and captures stay hidden until connected
- Clear “lab stack + captures” framing; Propose fixes from Debug; sample-dump UI removed

### Library

- Imported full procedural flows from AI5GTest-Demo:
  - TC-03 Registration Update, TC-05 UE Context Release, TC-06 F1 Setup
  - TC-07 UE Initial Access, TC-09 RRC Connected→Inactive, TC-11 UE-attach over E1-F1
  - Inter-gNB-DU Mobility, UE-Initiated Detach (E-UTRAN)
- Corrected TC-11 reconfiguration hops against Val results; dropped empty stubs

### Agent + captures

- Attach **PCAP / PCAPNG / JSON** in chat; convert to Val windows (`tshark` / `pyshark`)
- Agent resolves a **named test case**, collects/imports/ingests logs, runs Val, opens **Experiment** with results
- MCP `ingest_capture`; validation results stored on the experiment run

### Product / install

- Personal repo reduced to **toolkit-only** product tree
- README is how an operator uses the product (no localhost IP dump)
- **Required** wiring: Agent runtime, LLM gateway, tshark + pyshark, connected SUT, Python, Node
- `bootstrap` + `doctor` so a clone fails loud if the agent-first loop cannot run

## 2026-12-09 — Opt-in testing mode

- `scripts/start_testing.sh` / `.ps1` — DeepSeek Chat (`deepseek/deepseek-chat`) preset + `sut/testing` captures
- Committed: `config/testing/*` preset (no secrets), sample SUT JSON captures
- Local only: `DEEPSEEK_API_KEY` in `.env`; `config/testing/litellm-config.local.json` gitignored
- Default `start_stack` unchanged; `NGL_TOOLKIT_CONFIG` / `LITELLM_CONFIG_PATH` env overrides for testing
- Bootstrap / start scripts **install OpenCode** when missing (Agent is required); testing mode uses `OPENCODE_MODEL=deepseek/deepseek-chat`
- Agent chat stream: bridge surfaces provider rate-limit retries; `/api/chat/stream` forwards bridge `content` on `done`
- `scripts/ensure_deps.sh` / `.ps1` — shared default installer (venv + pip `[pcap]`, dashboard npm, OpenCode, tshark when apt/sudo allow); bootstrap and all start scripts call it before launching

### Agent ↔ toolkit tools

- MCP server launched via `scripts/run_ngl_mcp.mjs` (finds the venv / `python3` / `py` on any OS) — fixes `spawn python` failures
- `/api/stack` reports `agent_tools`; top bar **Tools** pill; `doctor` and `start_testing` check the MCP server is connected
- Agent instructions: call toolkit MCP tools directly; `run_validation` blocks and the same turn reports pass/fail
- Bridge keeps the event stream open through long tool calls, maps tool ids → names, and forwards run / validation ids mid-turn (`artifacts` stream event) so the Experiment opens while the agent works
- No more “Untitled case” Experiment when a turn produced no case / run ids

### Console

- SUT **Packet captures**: drag a capture onto Agent chat to attach it; list shows five rows and scrolls, with a count
- Chat: user messages show attachment chips (name · windows), restored when a chat is reopened
- **Live Progress** for agent-driven validation: `/api/val/run` writes partial points / results / status onto the run after every comparison; the console polls and plots step × log window
- Fixed stored `val_live_points` missing `log_index` (graph was empty for agent runs); older runs are re-plotted from `val_results`

## 2026-12-08 (evening) — Val→Debug, PCAP analyzer, Files workspace

### Validate → Debug

- Experiment: **Validate first**, then Debug / AutoFix (Debug is the heavier follow-up)
- UI disables Debug / AutoFix until a validation run exists
- API `/api/debug/run` requires `validation_id` or `used_indices`
- Agent docs / MCP: always `run_validation` before `run_debug`

### PCAP analyzer

- Lab PCAP Analyzer landed as `tools/pcap_analyzer` (mergecap + pyshark → Val JSON)
- API `POST /api/artifacts/process-pcap` and MCP `process_pcap`
- Prefer writing converted JSON under `workspace/` for the Files tab

### Files workspace

- `workspace/` for agent-created scripts, converted PCAPs, and notes (gitignored content)
- Dashboard **Files** tab: browse / open / edit / save (dev surface, separate from SUT)
- API `/api/workspace` (info, tree, read, write, patch)
- MCP `workspace_info`, `workspace_tree`, `workspace_read`, `workspace_write`, `workspace_patch`
- OpenCode can write custom code into `workspace/`; operators can see and edit it
