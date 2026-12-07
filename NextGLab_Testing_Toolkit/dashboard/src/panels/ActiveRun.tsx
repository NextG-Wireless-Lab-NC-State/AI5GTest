import { useMemo, useState } from 'react'
import { Loader2 } from 'lucide-react'
import { api } from '../api'
import { parseProcedure } from '../procedure'
import { useStore, type RunStage } from '../store'

const STAGES: { id: RunStage; label: string }[] = [
  { id: 'author', label: 'Author' },
  { id: 'generate', label: 'Gen-LLM' },
  { id: 'validate', label: 'Validate' },
  { id: 'debug', label: 'Debug' },
  { id: 'autofix', label: 'AutoFix' },
  { id: 'reverify', label: 'ReVerify' },
]

function parseSteps(text: string): string[] {
  return text
    .split('\n')
    .map((l) => l.trim())
    .filter(Boolean)
    .map((l) => {
      const m = l.match(/^\s*\d+[\.\)\-:]\s*(.+)$/)
      return m ? m[1].trim() : l
    })
}

export function ActiveRun() {
  const {
    activeCaseId,
    testcases,
    query,
    stepsText,
    runStages,
    runStage,
    valResults,
    anomalies,
    proposedFixes,
    logArtifactId,
    logFileName,
    logPath,
    validationId,
    llmSettings,
    faissSettings,
    runId,
    set,
    pushActivity,
  } = useStore()
  const [busy, setBusy] = useState<string | null>(null)
  const [forceGen, setForceGen] = useState(false)

  const active = testcases.find((t) => t.id === activeCaseId)
  const steps = useMemo(() => parseSteps(stepsText), [stepsText])
  const procedure = useMemo(() => parseProcedure(steps), [steps])

  /** Library case with stored procedure — Gen-LLM is not the path. */
  const fromLibrary = Boolean(activeCaseId && active && (active.steps?.length || 0) > 0)
  const needsGen =
    forceGen ||
    !activeCaseId ||
    !active ||
    !(active.steps?.length) ||
    (active.status === 'draft' && steps.length === 0)

  function mark(stage: RunStage, status: 'pending' | 'running' | 'done' | 'failed') {
    set({
      runStage: stage,
      runStages: { ...useStore.getState().runStages, [stage]: status },
    })
  }

  async function loadIndex() {
    setBusy('load')
    try {
      // Prefer saved FAISS settings (incl. device); empty body falls back to toolkit.yaml.
      const body: Record<string, unknown> = {}
      if (faissSettings?.device) body.device = faissSettings.device
      if (faissSettings?.hf_repo) body.hf_repo = faissSettings.hf_repo
      if (faissSettings?.embedding_model) body.embedding_model = faissSettings.embedding_model
      if (faissSettings?.reranker_model) body.reranker_model = faissSettings.reranker_model
      if (faissSettings?.retrieve_k) body.retrieve_k = faissSettings.retrieve_k
      const res = await api.postGenLoad(body)
      pushActivity(
        `FAISS load: ${res.ok === false ? res.error || 'failed' : 'ok'}` +
          (faissSettings?.device ? ` · device=${faissSettings.device}` : ''),
      )
    } catch (e: any) {
      pushActivity(`FAISS load failed: ${e?.message || e}`)
    } finally {
      setBusy(null)
    }
  }

  async function generate() {
    if (!needsGen) {
      pushActivity('Gen-LLM skipped — case already in library; showing stored procedure')
      return
    }
    setBusy('generate')
    mark('generate', 'running')
    try {
      const genModel =
        String(llmSettings?.effective?.gen || '').trim() ||
        String((llmSettings?.generator as any)?.model || '').trim() ||
        ''
      const res = await api.postGenSearch({
        query: query || active?.query || '',
        top_n: 5,
        draft_with_llm: true,
        llm_model: genModel,
      })
      const next = (res.steps as string[]) || []
      const docs = (res.docs as any) || []
      // Chunks land in Live Trace first; procedure stays draft until Finalize.
      set({
        docs,
        draftSteps: next,
        workspaceTab: 'trace',
      })
      mark('generate', next.length ? 'done' : 'failed')
      pushActivity(`Gen-LLM: ${docs.length} chunks · ${next.length} draft steps — review & Finalize on Live Trace`)
      if (res.draft_error) pushActivity(`Gen-LLM draft error: ${res.draft_error}`)
    } catch (e: any) {
      mark('generate', 'failed')
      pushActivity(`Gen-LLM failed: ${e?.message || e}`)
    } finally {
      setBusy(null)
    }
  }

  async function saveToLibrary() {
    if (!activeCaseId || !steps.length) return
    setBusy('save')
    try {
      await api.updateTestcase(activeCaseId, {
        title: active?.title,
        category: active?.category,
        query,
        steps,
        tags: active?.tags || [],
        status: 'ready',
      })
      const res = await api.getTestcases()
      set({ testcases: (res.items || []) as any })
      setForceGen(false)
      pushActivity(`Saved procedure to library: ${activeCaseId}`)
    } catch (e: any) {
      pushActivity(`Save failed: ${e?.message || e}`)
    } finally {
      setBusy(null)
    }
  }

  async function validate() {
    if (!steps.length) {
      alert(fromLibrary ? 'Library case has no steps' : 'Finalize or add steps first')
      return
    }
    if (!logArtifactId && !logPath.trim()) {
      alert('Upload a log artifact or set a log path under data/logs')
      return
    }
    setBusy('validate')
    mark('validate', 'running')
    useStore.getState().resetValLive()
    set({
      valLiveRunning: true,
      valStatusText: 'Starting Val-LLM…',
      workspaceTab: 'trace',
    })
    try {
      const body: Record<string, unknown> = {
        steps,
        case_id: activeCaseId || undefined,
        run_id: runId || undefined,
      }
      if (logArtifactId) body.log_artifact_id = logArtifactId
      else body.log_file = logPath.trim()

      let finalResults: Record<string, unknown>[] = []
      let validation_id = ''
      for await (const ev of api.postValRunStream(body)) {
        const type = String(ev.type || '')
        if (ev.status) set({ valStatusText: String(ev.status) })
        if (type === 'compare' || type === 'found') {
          const step = Number(ev.step)
          const log_index = Number(ev.log_index)
          const label = String(ev.label || '')
          useStore.getState().appendValLivePoint({
            step,
            log_index,
            label,
            confidence_score: Number(ev.confidence_score || 0),
          })
          if (ev.explanation) {
            set({
              valLastExplanation: String(ev.explanation).slice(0, 1200),
            })
          }
          if (type === 'found' && ev.result) {
            set({
              valResults: [...useStore.getState().valResults, ev.result as Record<string, unknown>],
            })
          } else if (type === 'compare' && String(label).toUpperCase() !== 'YES' && ev.result) {
            set({
              valResults: [...useStore.getState().valResults, ev.result as Record<string, unknown>],
            })
          }
        }
        if (type === 'miss' && ev.result) {
          set({
            valResults: [...useStore.getState().valResults, ev.result as Record<string, unknown>],
          })
        }
        if (type === 'done') {
          finalResults = (ev.results as any) || []
          validation_id = String(ev.validation_id || '')
          set({
            valResults: finalResults,
            validationId: validation_id,
            valLiveRunning: false,
            valStatusText: String(ev.status || 'complete'),
          })
        }
        if (type === 'error') throw new Error(String(ev.error || 'val stream error'))
      }
      const yes = finalResults.filter((r) => String(r.label).toUpperCase() === 'YES').length
      mark('validate', 'done')
      pushActivity(`Validate live: ${yes} YES · Live Trace updated`)
    } catch (e: any) {
      mark('validate', 'failed')
      set({ valLiveRunning: false, valStatusText: `Failed: ${e?.message || e}` })
      pushActivity(`Validate failed: ${e?.message || e}`)
    } finally {
      setBusy(null)
    }
  }

  async function debug() {
    if (!logArtifactId && !logPath.trim()) {
      alert('Upload a log artifact or set a log path under data/logs')
      return
    }
    setBusy('debug')
    mark('debug', 'running')
    try {
      const body: Record<string, unknown> = {
        steps,
        case_id: activeCaseId || undefined,
        run_id: runId || undefined,
      }
      if (validationId) body.validation_id = validationId
      if (logArtifactId) body.log_artifact_id = logArtifactId
      else body.log_file = logPath.trim()
      const res = await api.postDebugRun(body)
      set({
        debugMatches: (res.matches as any) || [],
        anomalies: (res.anomalies as any) || [],
        debugId: String(res.debug_id || res.id || ''),
        workspaceTab: 'trace',
      })
      mark('debug', 'done')
      pushActivity(`Debug: ${(res.anomalies as any)?.length || 0} anomalies · Live Trace updated`)
    } catch (e: any) {
      mark('debug', 'failed')
      pushActivity(`Debug failed: ${e?.message || e}`)
    } finally {
      setBusy(null)
    }
  }

  async function autofix() {
    setBusy('autofix')
    mark('autofix', 'running')
    try {
      const res = await api.postAutofix({
        steps,
        anomalies,
        run_id: useStore.getState().runId,
      })
      const proposed = (res.proposed as any) || []
      set({ proposedFixes: proposed })
      mark('autofix', 'done')
      pushActivity(`AutoFix: ${proposed.length} proposals`)
      if (anomalies.length) {
        try {
          await api.postSutRemediate({ steps, anomalies })
          pushActivity('SUT remediations proposed — open SUT tab')
        } catch {
          /* optional */
        }
      }
    } catch (e: any) {
      mark('autofix', 'failed')
      pushActivity(`AutoFix failed: ${e?.message || e}`)
    } finally {
      setBusy(null)
    }
  }

  function applyFixes() {
    const next = [...steps]
    for (const f of proposedFixes) {
      if (f.step >= 1 && f.step <= next.length && f.proposed) {
        next[f.step - 1] = f.proposed
      }
    }
    set({
      stepsText: next.map((s, i) => `${i + 1}. ${s}`).join('\n'),
      runStages: { ...runStages, reverify: 'pending' },
      runStage: 'reverify',
    })
    pushActivity('Applied proposed fixes into steps')
  }

  async function onUpload(file: File | null) {
    if (!file) return
    try {
      const res = await api.uploadArtifact('logs', file)
      const art = (res.artifact || {}) as Record<string, string>
      set({ logArtifactId: art.id || null, logFileName: art.name || file.name, logPath: '' })
      pushActivity(`Uploaded logs: ${art.name || file.name}`)
    } catch (e: any) {
      pushActivity(`Upload failed: ${e?.message || e}`)
    }
  }

  return (
    <div className="h-full overflow-y-auto p-3 space-y-4">
      <div>
        <div className="text-sm font-semibold text-slate-200">
          Active run · {active?.title || (needsGen ? 'New case (Gen-LLM)' : 'No case selected')}
        </div>
        <div className="text-xs text-slate-500">
          {fromLibrary && !forceGen
            ? 'Library case — procedure loaded as steps. Gen-LLM is only for cases not in the library.'
            : 'New / empty case — use Gen-LLM to draft the procedure, then save to the library.'}
        </div>
      </div>

      <div className="flex flex-wrap gap-1.5">
        {STAGES.map((s) => {
          const st = runStages[s.id]
          const activeStage = runStage === s.id
          const skipGen = s.id === 'generate' && fromLibrary && !forceGen
          const color = skipGen
            ? 'border-console-border text-slate-600 line-through'
            : st === 'done'
              ? 'border-status-ok/40 text-status-ok'
              : st === 'running'
                ? 'border-sky-400/50 text-sky-300'
                : st === 'failed'
                  ? 'border-status-err/40 text-status-err'
                  : 'border-console-border text-slate-500'
          return (
            <button
              key={s.id}
              className={`chip ${color} ${activeStage ? 'ring-1 ring-sky-500/40' : ''}`}
              onClick={() => set({ runStage: s.id })}
              title={skipGen ? 'Skipped — procedure from library' : undefined}
            >
              {s.label}
              {skipGen ? ' · library' : st === 'running' ? '…' : st === 'done' ? ' ✓' : ''}
            </button>
          )
        })}
      </div>

      {procedure.length > 0 && (
        <div className="rounded border border-console-border bg-console-bg overflow-hidden">
          <div className="flex items-center justify-between px-2 py-1.5 border-b border-console-border">
            <div className="text-xs font-semibold uppercase tracking-wider text-slate-500">
              Procedure · {procedure.length} hops
              {fromLibrary && !forceGen ? ' · from library' : ''}
            </div>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-[11px] font-mono">
              <thead className="text-slate-500 border-b border-console-border">
                <tr>
                  <th className="px-2 py-1 w-8">#</th>
                  <th className="px-2 py-1">From</th>
                  <th className="px-2 py-1">Message</th>
                  <th className="px-2 py-1">To</th>
                  <th className="px-2 py-1">Iface</th>
                </tr>
              </thead>
              <tbody>
                {procedure.map((h) => (
                  <tr key={h.step} className="border-b border-console-border/50 hover:bg-console-panel/60">
                    <td className="px-2 py-1 text-slate-500">{h.step}</td>
                    <td className="px-2 py-1 text-sky-300/90">{h.from}</td>
                    <td className="px-2 py-1 text-slate-200">{h.message}</td>
                    <td className="px-2 py-1 text-emerald-300/90">{h.to}</td>
                    <td className="px-2 py-1 text-slate-500">{h.iface}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {needsGen && (
        <label className="block space-y-1">
          <span className="text-xs text-slate-500">Gen-LLM query (new cases only)</span>
          <textarea
            className="input min-h-[64px]"
            value={query}
            onChange={(e) => set({ query: e.target.value })}
            placeholder="Describe the procedure to draft from specs…"
          />
        </label>
      )}

      <details className="rounded border border-console-border bg-console-bg" open={needsGen}>
        <summary className="cursor-pointer px-2 py-1.5 text-xs text-slate-500">
          Raw step text {fromLibrary && !forceGen ? '(library source)' : ''}
        </summary>
        <textarea
          className="input min-h-[120px] font-mono text-xs border-0 rounded-none"
          value={stepsText}
          onChange={(e) => set({ stepsText: e.target.value })}
        />
      </details>

      <div className="grid grid-cols-2 gap-2">
        {needsGen ? (
          <>
            <button className="btn-ghost" onClick={loadIndex} disabled={!!busy}>
              {busy === 'load' ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
              Load FAISS
            </button>
            <button className="btn" onClick={generate} disabled={!!busy || !query.trim()}>
              {busy === 'generate' ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
              Gen-LLM draft
            </button>
            {activeCaseId && steps.length > 0 && (
              <button className="btn-ghost col-span-2" onClick={saveToLibrary} disabled={!!busy}>
                {busy === 'save' ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
                Save procedure to library
              </button>
            )}
          </>
        ) : (
          <button
            className="btn-ghost col-span-2 text-xs"
            onClick={() => {
              setForceGen(true)
              set({ runStage: 'generate', query: active?.query || query })
              pushActivity('Forced Gen-LLM override — regenerating is for new cases; use only if intentional')
            }}
          >
            Override: draft with Gen-LLM (not needed for library cases)
          </button>
        )}
        <button className="btn" onClick={validate} disabled={!!busy || !steps.length}>
          {busy === 'validate' ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
          Validate
        </button>
        <button className="btn-ghost" onClick={debug} disabled={!!busy || !steps.length}>
          {busy === 'debug' ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
          Debug
        </button>
        <button className="btn-ghost col-span-2" onClick={autofix} disabled={!!busy}>
          {busy === 'autofix' ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
          AutoFix + SUT remediations
        </button>
      </div>

      <div className="space-y-2 rounded border border-console-border bg-console-bg p-2">
        <div className="text-xs font-semibold uppercase tracking-wider text-slate-500">Protocol logs</div>
        <input
          type="file"
          accept=".json,application/json"
          className="text-xs text-slate-400"
          onChange={(e) => onUpload(e.target.files?.[0] || null)}
        />
        {logFileName && (
          <div className="font-mono text-[10px] text-sky-400">uploaded · {logFileName}</div>
        )}
        <input
          className="input"
          value={logPath}
          onChange={(e) => set({ logPath: e.target.value, logArtifactId: null, logFileName: '' })}
          placeholder="or relative path e.g. data/logs/your_capture.json"
        />
      </div>

      <div>
        <div className="text-xs font-semibold uppercase tracking-wider text-slate-500 mb-1">
          Validation ({valResults.length})
        </div>
        <div className="max-h-36 overflow-auto text-xs font-mono">
          {valResults.slice(0, 40).map((r, i) => (
            <div key={i} className="flex gap-2 border-b border-console-border/40 py-0.5">
              <span>s{String(r.step)}</span>
              <span>w{String(r.log_window ?? '—')}</span>
              <span
                className={
                  String(r.label).toUpperCase() === 'YES' ? 'text-status-ok' : 'text-status-err'
                }
              >
                {String(r.label)}
              </span>
            </div>
          ))}
        </div>
      </div>

      <div>
        <div className="text-xs font-semibold uppercase tracking-wider text-slate-500 mb-1">
          Anomalies ({anomalies.length})
        </div>
        {anomalies.map((a, i) => (
          <div key={i} className="text-xs text-status-err">
            Step {String(a.step)} unmatched
          </div>
        ))}
      </div>

      <div>
        <div className="flex items-center justify-between mb-1">
          <div className="text-xs font-semibold uppercase tracking-wider text-slate-500">
            Proposed fixes ({proposedFixes.length})
          </div>
          {proposedFixes.length > 0 && (
            <button className="btn-ghost text-xs" onClick={applyFixes}>
              Apply all
            </button>
          )}
        </div>
        {proposedFixes.map((f, i) => (
          <div key={i} className="mb-2 rounded border border-console-border bg-console-bg p-2 text-xs">
            <div className="font-mono text-slate-500">step {f.step}</div>
            <div className="text-slate-400 line-through">{f.original}</div>
            <div className="text-sky-300">{f.proposed}</div>
            <div className="text-slate-600 mt-1">{f.rationale}</div>
          </div>
        ))}
      </div>
    </div>
  )
}
