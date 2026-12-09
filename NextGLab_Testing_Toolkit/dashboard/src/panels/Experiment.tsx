import { useCallback, useEffect, useMemo, useState } from 'react'
import { ArrowLeft, Loader2, Pause, X } from 'lucide-react'
import { api } from '../api'
import { ProgressChart } from '../components/ProgressChart'
import { parseProcedure } from '../procedure'
import { stepsToText, useStore } from '../store'
import { LogsDrawer } from './LogsDrawer'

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

/**
 * One experiment block for a selected case: setup → Start → Pause/Cancel,
 * live chart, and prior experiments (locked while live).
 */
export function Experiment() {
  const {
    activeCaseId,
    testcases,
    stepsText,
    draftSteps,
    docs,
    query,
    valResults,
    anomalies,
    proposedFixes,
    logArtifactId,
    logFileName,
    logPath,
    validationId,
    runId,
    set,
    pushActivity,
    valLiveRunning,
    valStatusText,
    valLivePoints,
    valLastExplanation,
    resetValLive,
    pauseValidation,
    cancelValidation,
    logsDrawerOpen,
    experimentStatus,
    backToLibrary,
    finalizeDraftSteps,
    llmSettings,
    faissSettings,
    valAbortReason,
  } = useStore()
  const [busy, setBusy] = useState<string | null>(null)
  const [prior, setPrior] = useState<Record<string, unknown>[]>([])
  const [priorError, setPriorError] = useState('')

  const active = testcases.find((t) => t.id === activeCaseId)
  const steps = useMemo(() => parseSteps(stepsText), [stepsText])
  const hops = useMemo(() => parseProcedure(steps), [steps])
  const hasLog = Boolean(logArtifactId || logPath.trim())
  /** Debug is the heavier follow-up — only after a validation run exists. */
  const canDebug = Boolean(validationId || valResults.length)
  const canAutofix = canDebug && anomalies.length > 0
  const stepsTotal = Math.max(steps.length, draftSteps.length, 1)
  const needsGen = Boolean(active && !(active.steps?.length) && !steps.length)
  const priorLocked = valLiveRunning
  const logsHint = Math.max(
    ...valLivePoints.map((p) => p.log_index + 1),
    valResults.length ? Math.max(...valResults.map((r) => Number(r.log_window ?? 0) + 1)) : 1,
    1,
  )

  const refreshPrior = useCallback(async () => {
    if (!activeCaseId) {
      setPrior([])
      return
    }
    try {
      const res = await api.listRuns({ limit: 80, kind: 'validation' })
      const items = (res.items || []).filter((r) => {
        const meta = (r.meta || {}) as Record<string, unknown>
        return String(r.case_id || meta.case_id || '') === activeCaseId
      })
      setPrior(items)
      setPriorError('')
    } catch (e: any) {
      setPriorError(e?.message || String(e))
      setPrior([])
    }
  }, [activeCaseId])

  useEffect(() => {
    refreshPrior()
    const id = setInterval(refreshPrior, 8000)
    return () => clearInterval(id)
  }, [refreshPrior])

  function stepState(n: number): 'obtained' | 'pending' | 'missed' {
    if (anomalies.some((a) => Number(a.step) === n)) return 'missed'
    const yes = valResults.some(
      (r) => Number(r.step) === n && String(r.label).toUpperCase() === 'YES',
    )
    if (yes) return 'obtained'
    const miss = valResults.some(
      (r) => Number(r.step) === n && String(r.label).toUpperCase() === 'NOT FOUND',
    )
    if (miss) return 'missed'
    return 'pending'
  }

  async function onUpload(file: File | null) {
    if (!file) return
    try {
      const res = await api.uploadArtifact('logs', file)
      const art = (res.artifact || {}) as Record<string, string>
      set({ logArtifactId: art.id || null, logFileName: art.name || file.name, logPath: '' })
      pushActivity(`Protocol log attached: ${art.name || file.name}`)
    } catch (e: any) {
      pushActivity(`Upload failed: ${e?.message || e}`)
    }
  }

  async function generate() {
    setBusy('generate')
    try {
      const body: Record<string, unknown> = {}
      if (faissSettings?.device) body.device = faissSettings.device
      if (faissSettings?.hf_repo) body.hf_repo = faissSettings.hf_repo
      if (faissSettings?.embedding_model) body.embedding_model = faissSettings.embedding_model
      if (faissSettings?.reranker_model) body.reranker_model = faissSettings.reranker_model
      if (faissSettings?.retrieve_k) body.retrieve_k = faissSettings.retrieve_k
      await api.postGenLoad(body)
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
      set({ docs: (res.docs as any) || [], draftSteps: (res.steps as string[]) || [] })
      pushActivity(`Gen-LLM: ${(res.docs as any)?.length || 0} chunks · ${(res.steps as any)?.length || 0} draft steps`)
    } catch (e: any) {
      pushActivity(`Gen-LLM failed: ${e?.message || e}`)
    } finally {
      setBusy(null)
    }
  }

  async function ensureExperimentRecord(): Promise<string | null> {
    try {
      const created = await api.createRun({
        case_id: activeCaseId || undefined,
        case_title: active?.title,
        title: active?.title || 'Experiment',
        steps,
        log_artifact_id: logArtifactId || undefined,
        log_file: logPath.trim() || undefined,
        log_name: logFileName || undefined,
        kind: 'validation',
      })
      const id = String(created.id || '')
      if (id) {
        localStorage.setItem('nextglab_run_id', id)
        set({ runId: id })
      }
      return id || null
    } catch (e: any) {
      pushActivity(`Create experiment failed: ${e?.message || e}`)
      return runId
    }
  }

  async function startValidate() {
    if (!steps.length) {
      alert('Finalize or load steps first')
      return
    }
    if (!hasLog) {
      alert('Attach a protocol log before starting')
      return
    }
    if (valLiveRunning) return

    setBusy('validate')
    resetValLive()
    const ac = new AbortController()
    set({
      valAbort: ac,
      valAbortReason: null,
      valLiveRunning: true,
      experimentStatus: 'running',
      valStatusText: 'Starting Val-LLM…',
      runStages: { ...useStore.getState().runStages, validate: 'running' },
      runStage: 'validate',
    })

    const rid = (await ensureExperimentRecord()) || runId
    try {
      if (rid) await api.patchRun(rid, { status: 'validating' }).catch(() => null)

      const body: Record<string, unknown> = {
        steps,
        case_id: activeCaseId || undefined,
        run_id: rid || undefined,
      }
      if (logArtifactId) body.log_artifact_id = logArtifactId
      else body.log_file = logPath.trim()

      let finalResults: Record<string, unknown>[] = []
      let validation_id = ''
      for await (const ev of api.postValRunStream(body, ac.signal)) {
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
            set({ valLastExplanation: String(ev.explanation).slice(0, 1200) })
          }
          if ((type === 'found' || String(label).toUpperCase() !== 'YES') && ev.result) {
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
            experimentStatus: 'completed',
            valStatusText: String(ev.status || 'complete'),
            valAbort: null,
          })
        }
        if (type === 'error') throw new Error(String(ev.error || 'val stream error'))
      }
      const yes = finalResults.filter((r) => String(r.label).toUpperCase() === 'YES').length
      if (useStore.getState().experimentStatus === 'completed') {
        set({ runStages: { ...useStore.getState().runStages, validate: 'done' } })
        pushActivity(`Experiment complete: ${yes} YES · ${finalResults.length} results`)
        if (rid) {
          await api
            .patchRun(rid, {
              status: 'completed',
              meta: {
                validation_id,
                val_results: finalResults,
                val_live_points: useStore.getState().valLivePoints,
              },
            })
            .catch(() => null)
        }
        await refreshPrior()
      }
    } catch (e: any) {
      const reason = useStore.getState().valAbortReason
      const aborted =
        e?.name === 'AbortError' || String(e?.message || '').toLowerCase().includes('abort')
      if (aborted || reason) {
        if (rid) {
          await api
            .patchRun(rid, {
              status: reason === 'pause' ? 'paused' : 'stopped',
              meta: {
                val_results: useStore.getState().valResults,
                val_live_points: useStore.getState().valLivePoints,
                stop_reason: reason || 'abort',
              },
            })
            .catch(() => null)
        }
        await refreshPrior()
      } else {
        set({
          valLiveRunning: false,
          experimentStatus: 'failed',
          valStatusText: `Failed: ${e?.message || e}`,
          valAbort: null,
          runStages: { ...useStore.getState().runStages, validate: 'failed' },
        })
        pushActivity(`Validate failed: ${e?.message || e}`)
        if (rid) {
          await api.patchRun(rid, { status: 'failed', meta: { error: String(e?.message || e) } }).catch(() => null)
        }
      }
    } finally {
      setBusy(null)
      const st = useStore.getState().experimentStatus
      set({
        valAbort: null,
        valAbortReason: null,
        valLiveRunning: false,
        // Preserve pause/cancel/completed; only clear "running" leftovers
        experimentStatus: st === 'running' ? 'setup' : st,
      })
    }
  }

  async function onPause() {
    pauseValidation()
    if (runId) {
      await api
        .patchRun(runId, {
          status: 'paused',
          meta: {
            val_results: useStore.getState().valResults,
            val_live_points: useStore.getState().valLivePoints,
          },
        })
        .catch(() => null)
    }
  }

  async function onCancel() {
    cancelValidation()
    if (runId) await api.stopRun(runId, 'operator cancel').catch(() => null)
  }

  async function debug() {
    if (!hasLog) {
      alert('Attach a protocol log first')
      return
    }
    if (!canDebug) {
      alert('Run Validate first. Debug is the heavier follow-up on validation results.')
      return
    }
    setBusy('debug')
    set({ runStage: 'debug', runStages: { ...useStore.getState().runStages, debug: 'running' } })
    try {
      const body: Record<string, unknown> = {
        steps,
        case_id: activeCaseId || undefined,
        run_id: runId || undefined,
        validation_id: validationId || undefined,
      }
      if (logArtifactId) body.log_artifact_id = logArtifactId
      else body.log_file = logPath.trim()
      const res = await api.postDebugRun(body)
      set({
        debugMatches: (res.matches as any) || [],
        anomalies: (res.anomalies as any) || [],
        debugId: String(res.debug_id || res.id || ''),
        runStages: { ...useStore.getState().runStages, debug: 'done' },
        logsDrawerOpen: true,
      })
      pushActivity(`Debug: ${(res.anomalies as any)?.length || 0} anomalies`)
    } catch (e: any) {
      set({ runStages: { ...useStore.getState().runStages, debug: 'failed' } })
      pushActivity(`Debug failed: ${e?.message || e}`)
    } finally {
      setBusy(null)
    }
  }

  async function autofix() {
    setBusy('autofix')
    set({ runStage: 'autofix', runStages: { ...useStore.getState().runStages, autofix: 'running' } })
    try {
      const res = await api.postAutofix({
        steps,
        anomalies,
        run_id: useStore.getState().runId,
      })
      const proposed = (res.proposed as any) || []
      set({
        proposedFixes: proposed,
        runStages: { ...useStore.getState().runStages, autofix: 'done' },
      })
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
      set({ runStages: { ...useStore.getState().runStages, autofix: 'failed' } })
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
      stepsText: stepsToText(next),
      runStages: { ...useStore.getState().runStages, reverify: 'pending' },
      runStage: 'reverify',
    })
    pushActivity('Applied proposed fixes into steps')
  }

  async function loadPrior(id: string) {
    if (priorLocked) {
      pushActivity('Pause or Cancel before opening a prior experiment')
      return
    }
    setBusy('prior')
    try {
      const row = await api.getRun(id)
      const meta = (row.meta || {}) as Record<string, unknown>
      const priorSteps = (row.steps as string[]) || (meta.steps as string[]) || []
      const logArtifact = (row.artifacts as any)?.log_artifact_id || meta.log_artifact_id || null
      const logFile = String((row.artifacts as any)?.log_file || meta.log_file || '')
      const logName = String((row.artifacts as any)?.log_name || meta.log_name || '')
      const status = String(row.status || 'completed')
      const expStatus =
        status === 'paused'
          ? 'paused'
          : status === 'stopped'
            ? 'stopped'
            : status === 'failed'
              ? 'failed'
              : status === 'validating' || status === 'running'
                ? 'setup'
                : 'completed'

      localStorage.setItem('nextglab_run_id', id)
      set({
        runId: id,
        stepsText: priorSteps.length ? stepsToText(priorSteps) : stepsText,
        logArtifactId: logArtifact ? String(logArtifact) : null,
        logPath: logFile,
        logFileName: logName || (logFile ? logFile.split(/[/\\]/).pop() || '' : ''),
        valResults: (row.val_results as any) || (meta.val_results as any) || [],
        valLivePoints: (row.val_live_points as any) || (meta.val_live_points as any) || [],
        anomalies: (row.anomalies as any) || (meta.anomalies as any) || [],
        validationId: String(meta.validation_id || '') || null,
        debugId: String(meta.debug_id || '') || null,
        experimentStatus: expStatus as any,
        valStatusText: status,
        valLiveRunning: false,
        logsDrawerOpen: false,
      })
      pushActivity(`Loaded prior experiment ${id.slice(0, 8)} · ${status}`)
    } catch (e: any) {
      pushActivity(`Open prior failed: ${e?.message || e}`)
    } finally {
      setBusy(null)
    }
  }

  const statusLabel = valLiveRunning
    ? 'running'
    : experimentStatus === 'setup'
      ? 'setup'
      : experimentStatus

  return (
    <div className="relative h-full min-h-0 overflow-y-auto p-3 space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <button
            type="button"
            className="mb-1 flex items-center gap-1 text-[11px] text-slate-500 hover:text-sky-300"
            onClick={() => backToLibrary()}
          >
            <ArrowLeft className="h-3 w-3" />
            Library
          </button>
          <div className="text-sm font-semibold text-slate-200">
            Experiment · {active?.title || 'Untitled case'}
          </div>
          <div className="mt-0.5 flex flex-wrap gap-2 text-[11px] font-mono text-slate-500">
            <span className="chip">{statusLabel}</span>
            <span className="chip">log={logFileName || logPath || 'none'}</span>
            {runId ? <span className="chip">exp={runId.slice(0, 8)}</span> : null}
            {valLiveRunning ? (
              <span className="chip text-sky-300 border-sky-500/40">{valStatusText || 'validating…'}</span>
            ) : valStatusText ? (
              <span className="chip">{valStatusText}</span>
            ) : null}
          </div>
        </div>
        <div className="flex flex-wrap gap-1.5">
          {valLiveRunning ? (
            <>
              <button className="btn-ghost text-xs" onClick={onPause}>
                <Pause className="h-3.5 w-3.5" />
                Pause
              </button>
              <button className="btn text-xs border-status-err/50 text-status-err" onClick={onCancel}>
                <X className="h-3.5 w-3.5" />
                Cancel
              </button>
            </>
          ) : (
            <button
              className="btn text-xs"
              onClick={startValidate}
              disabled={!!busy || !steps.length || !hasLog}
            >
              {busy === 'validate' ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
              Start validate
            </button>
          )}
          <button
            className="btn-ghost text-xs"
            onClick={debug}
            disabled={!!busy || valLiveRunning || !steps.length || !canDebug}
            title={
              canDebug
                ? 'Debug unmatched steps (heavier than Validate)'
                : 'Run Validate first — Debug needs validation results'
            }
          >
            {busy === 'debug' ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
            Debug
          </button>
          <button
            className="btn-ghost text-xs"
            onClick={autofix}
            disabled={!!busy || valLiveRunning || !canAutofix}
            title={
              canAutofix
                ? 'Propose step/SUT fixes from Debug anomalies'
                : 'Validate then Debug before AutoFix'
            }
          >
            {busy === 'autofix' ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
            AutoFix + SUT
          </button>
          <button className="btn-ghost text-xs" onClick={() => set({ logsDrawerOpen: true })}>
            Val/Debug logs
          </button>
        </div>
      </div>

      <section className="space-y-2 rounded border border-console-border bg-console-bg p-3">
        <div className="text-xs font-semibold uppercase tracking-wider text-slate-500">
          Protocol log
        </div>
        <p className="text-[11px] text-slate-500">
          Exercise the case on the SUT, then attach the packet JSON (or import from the SUT tab).
        </p>
        <input
          type="file"
          accept=".json,application/json"
          className="text-xs text-slate-400"
          disabled={valLiveRunning}
          onChange={(e) => onUpload(e.target.files?.[0] || null)}
        />
        {(logFileName || logPath) && (
          <div className="font-mono text-[10px] text-sky-400">
            attached · {logFileName || logPath}
          </div>
        )}
        <input
          className="input text-xs"
          value={logPath}
          disabled={valLiveRunning}
          onChange={(e) =>
            set({
              logPath: e.target.value,
              logArtifactId: null,
              logFileName: e.target.value ? '' : logFileName,
            })
          }
          placeholder="or relative path under the connected SUT (e.g. captures/ngap_window.json)"
        />
      </section>

      {needsGen && (
        <section className="space-y-2 rounded border border-amber-500/30 bg-amber-950/20 p-3">
          <div className="text-xs font-semibold text-amber-200">Draft — Gen-LLM</div>
          <textarea
            className="input min-h-[64px]"
            value={query}
            onChange={(e) => set({ query: e.target.value })}
            placeholder="Describe the procedure to draft from specs…"
          />
          <button className="btn text-xs" onClick={generate} disabled={!!busy || !query.trim()}>
            {busy === 'generate' ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
            Gen-LLM draft
          </button>
          {docs.length > 0 && (
            <div className="max-h-24 overflow-auto space-y-1">
              {docs.map((d) => (
                <div key={d.rank} className="text-[10px] text-slate-500">
                  #{d.rank} · {d.source} · {d.content.slice(0, 140)}
                </div>
              ))}
            </div>
          )}
          {draftSteps.length > 0 && (
            <>
              <ol className="list-decimal pl-4 text-[11px] text-slate-300 space-y-1 max-h-28 overflow-auto">
                {draftSteps.map((s, i) => (
                  <li key={i}>{s}</li>
                ))}
              </ol>
              <button className="btn text-xs" onClick={() => finalizeDraftSteps()}>
                Finalize procedure
              </button>
            </>
          )}
        </section>
      )}

      <div className="grid gap-3 lg:grid-cols-2">
        <section>
          <div className="text-xs font-semibold uppercase tracking-wider text-slate-500 mb-2">
            Steps vs capture
          </div>
          <div className="space-y-1.5 max-h-[22rem] overflow-auto">
            {(steps.length ? steps : draftSteps).map((s, i) => {
              const n = i + 1
              const st = steps.length ? stepState(n) : 'pending'
              const color =
                st === 'obtained'
                  ? 'border-status-ok/40 text-status-ok'
                  : st === 'missed'
                    ? 'border-status-err/40 text-status-err'
                    : 'border-console-border text-slate-400'
              return (
                <div key={n} className={`rounded border ${color} bg-console-bg px-2 py-1.5 text-[11px]`}>
                  <div className="font-semibold">
                    {st === 'obtained' ? '✓' : st === 'missed' ? '✗' : '○'} Step {n}
                    {steps.length
                      ? st === 'obtained'
                        ? ': Obtained'
                        : st === 'missed'
                          ? ': Missed'
                          : ': Pending'
                      : ''}
                  </div>
                  <div className="mt-0.5 text-slate-400">{s}</div>
                  {hops[i] && (
                    <div className="mt-0.5 font-mono text-[10px] text-slate-500">
                      {hops[i].from} → {hops[i].message} → {hops[i].to}
                    </div>
                  )}
                </div>
              )
            })}
            {!steps.length && !draftSteps.length && (
              <p className="text-xs text-slate-600">No steps yet.</p>
            )}
          </div>
        </section>

        <section className="space-y-2">
          <div className="text-xs font-semibold uppercase tracking-wider text-slate-500">
            Live progress
          </div>
          <ProgressChart points={valLivePoints} stepsTotal={stepsTotal} logsHint={logsHint} />
          <div className="rounded border border-console-border bg-console-bg p-2 min-h-[64px]">
            <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-500 mb-1">
              Current explanation
            </div>
            <p className="text-[11px] text-slate-300 whitespace-pre-wrap">
              {experimentStatus === 'setup' && !valStatusText
                ? 'Setup — attach a protocol log, Start validate, then Debug if needed (Debug is the heavier step).'
                : valStatusText || '—'}
            </p>
            {valLastExplanation && (
              <pre className="mt-2 max-h-24 overflow-auto text-[10px] text-slate-500 whitespace-pre-wrap">
                {valLastExplanation}
              </pre>
            )}
          </div>

          {proposedFixes.length > 0 && (
            <div>
              <div className="flex items-center justify-between mb-1">
                <div className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                  Proposed fixes ({proposedFixes.length})
                </div>
                <button className="btn-ghost text-xs" onClick={applyFixes}>
                  Apply all
                </button>
              </div>
              {proposedFixes.map((f, i) => (
                <div key={i} className="mb-2 rounded border border-console-border bg-console-bg p-2 text-xs">
                  <div className="font-mono text-slate-500">step {f.step}</div>
                  <div className="text-slate-400 line-through">{f.original}</div>
                  <div className="text-sky-300">{f.proposed}</div>
                </div>
              ))}
            </div>
          )}
        </section>
      </div>

      <section
        className={`rounded border p-3 space-y-2 ${
          priorLocked
            ? 'border-console-border/60 bg-console-bg/40 opacity-70'
            : 'border-console-border bg-console-bg'
        }`}
      >
        <div className="flex items-center justify-between gap-2">
          <div className="text-xs font-semibold uppercase tracking-wider text-slate-500">
            Prior experiments
          </div>
          {priorLocked && (
            <span className="text-[10px] text-amber-200/90">
              Pause or Cancel to open a prior experiment
            </span>
          )}
        </div>
        {priorError && <div className="text-xs text-status-err">{priorError}</div>}
        {!prior.length && (
          <p className="text-[11px] text-slate-600">No prior experiments for this case yet.</p>
        )}
        <div className="space-y-1.5 max-h-40 overflow-auto">
          {prior.map((r) => {
            const id = String(r.id || '')
            const meta = (r.meta || {}) as Record<string, unknown>
            const status = String(r.status || 'unknown')
            return (
              <button
                key={id}
                type="button"
                disabled={priorLocked || !!busy}
                onClick={() => loadPrior(id)}
                className="flex w-full items-center justify-between gap-2 rounded border border-console-border/60 px-2 py-1.5 text-left text-[11px] hover:border-sky-500/40 disabled:cursor-not-allowed disabled:hover:border-console-border/60"
              >
                <span className="font-mono text-slate-400">
                  {id.slice(0, 8)} · <span className="chip">{status}</span>
                  {meta.log_name ? ` · ${String(meta.log_name)}` : ''}
                </span>
                <span className="text-[10px] text-slate-600">
                  {String(r.updated_at || r.created_at || '').slice(0, 19)}
                </span>
              </button>
            )
          })}
        </div>
      </section>

      {logsDrawerOpen && <LogsDrawer onClose={() => set({ logsDrawerOpen: false })} />}
    </div>
  )
}
