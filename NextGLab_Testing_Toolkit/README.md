# NextGLab Testing Toolkit

Enterprise console for **AI-RAN / O-RAN** procedural testing: Gen-LLM (RAG steps), Val-LLM, Debug-LLM, live Val/Debug logs, LLM configuration, test-case library, and an **OpenCode agent** that remediates the **system under test** from validation failures.

| Surface | Default | Role |
|---------|---------|------|
| Dashboard | http://127.0.0.1:5173 | Testbed, library, active run, Val/Debug logs, SUT, settings, agent |
| API | http://127.0.0.1:8000 | Control plane |
| OpenCode | http://127.0.0.1:4096 | Agent + MCP |

## Configure (required)

1. Copy env and toolkit configs:

```bash
cp .env.example .env
cp config/toolkit.example.yaml config/toolkit.yaml   # already present in repo
cp config/litellm-config.example.json config/litellm-config.json
```

2. Set in `.env` / `config/litellm-config.json`:
   - `LITELLM_BASE_URL`, `LITELLM_API_KEY` (or provider key)
   - `llm.model` (e.g. your LiteLLM model id)
   - `OPENCODE_MODEL`, `OPENCODE_PASSWORD` for the agent

3. Point `config/toolkit.yaml` → `sut.root` at your stack/config tree (default `./sut`).

4. Gen models (`gen.hf_repo`, encoder, reranker) are set in `toolkit.yaml` — not hardcoded in UI.

## Run

```powershell
cd NextGLab_Testing_Toolkit
.\scripts\bootstrap.ps1
# edit .env + litellm-config.json
.\scripts\start_stack.ps1
```

Linux/macOS: `./scripts/bootstrap.sh` then `./scripts/start_stack.sh`.

## Operator loop

1. **Library** — open an existing case to **show its procedure** (from → message → to), or **Add** a draft for Gen-LLM  
2. **Active Run** — library cases skip Gen-LLM; new cases use Gen-LLM → save → then validate / debug / autofix  
3. **Val/Debug Logs** — inspect every Val/Debug run body  
4. **SUT** — browse and apply remediations the agent proposes from anomalies  
5. **Agent** — conversational control with MCP access to the entire API  

**Gen-LLM** drafts procedures that are **not** in the library. Existing library cases are shown as stored steps, not regenerated.

## Layout

```
backend/ngl/     FastAPI + pipelines + OpenCode bridge + SUT adapter
dashboard/       Operator console
config/          toolkit.yaml + LiteLLM
data/            testcases, logs, runs, faiss, starters.json
sut/             Default system-under-test workspace
scripts/         bootstrap, start_stack, OpenCode, MCP
AGENTS.md        Agent contracts
```
