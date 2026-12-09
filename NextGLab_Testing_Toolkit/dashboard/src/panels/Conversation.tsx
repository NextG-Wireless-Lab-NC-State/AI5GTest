import { useCallback, useEffect, useRef, useState, type DragEvent } from 'react'
import { Paperclip, Square, Send, X } from 'lucide-react'
import { api } from '../api'
import { ChatMarkdown } from '../components/ChatMarkdown'
import { SUT_CAPTURE_DRAG_TYPE } from './SutPanel'
import { livePointsFromRun, uid, useStore } from '../store'

const ACTIVE_RUN_STATUSES = new Set(['pending', 'running', 'validating'])
const RUN_POLL_MS = 4000
const RUN_POLL_MAX_MS = 20 * 60 * 1000

type PendingCapture = {
  id: string
  fileName: string
  logArtifactId: string
  windows?: number
  path?: string
  convertedFromPcap?: boolean
}

export function Conversation() {
  const {
    agentRunId,
    messages,
    streaming,
    statusLine,
    appendMessage,
    patchLastAssistant,
    set,
    pushActivity,
    setAgentRunId,
    clearAgentChat,
    loadCase,
  } = useStore()
  const [draft, setDraft] = useState('')
  const [starters, setStarters] = useState<string[]>([])
  const [streamAct, setStreamAct] = useState<string[]>([])
  const [priors, setPriors] = useState<Record<string, unknown>[]>([])
  const [forceNew, setForceNew] = useState(false)
  const [pending, setPending] = useState<PendingCapture[]>([])
  const [uploading, setUploading] = useState(false)
  const [dropActive, setDropActive] = useState(false)
  const bottomRef = useRef<HTMLDivElement>(null)
  const abortRef = useRef<AbortController | null>(null)
  const fileRef = useRef<HTMLInputElement>(null)
  const runPollRef = useRef<ReturnType<typeof setTimeout> | null>(null)

  const refreshPriors = useCallback(async () => {
    try {
      const res = await api.listRuns({ limit: 40, kind: 'agent' })
      setPriors(res.items || [])
    } catch {
      setPriors([])
    }
  }, [])

  const hydrateThread = useCallback(
    async (id: string) => {
      try {
        const row = await api.getRun(id)
        const msgs = (row.messages as any[]) || []
        setAgentRunId(id)
        set({
          messages: msgs.map((m) => ({
            id: String(m.id || uid()),
            role: (m.role === 'assistant' || m.role === 'system' ? m.role : 'user') as
              | 'user'
              | 'assistant'
              | 'system',
            content: String(m.content || ''),
            attachments: Array.isArray(m.meta?.attachments)
              ? m.meta.attachments.map((a: any) => ({
                  name: String(a.name || a.path || 'capture'),
                  windows: typeof a.windows === 'number' ? a.windows : undefined,
                }))
              : undefined,
          })),
          checklist: (row.checklist as any) || [],
          planMarkdown: String(row.plan_markdown || ''),
          statusLine: String(row.status || 'idle'),
        })
        setForceNew(false)
      } catch (e: any) {
        pushActivity(`Could not load chat: ${e?.message || e}`)
      }
    },
    [pushActivity, set, setAgentRunId],
  )

  useEffect(() => {
    api
      .getChatStarters()
      .then((r) => setStarters((r.items || []).slice(0, 2)))
      .catch(() => setStarters([]))
    refreshPriors()
  }, [refreshPriors])

  useEffect(() => {
    if (agentRunId && messages.length === 0 && !streaming) {
      hydrateThread(agentRunId)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages, streamAct, pending])

  function stopRunPoll() {
    if (runPollRef.current) {
      clearTimeout(runPollRef.current)
      runPollRef.current = null
    }
  }

  useEffect(() => stopRunPoll, [])

  async function applyRunRow(expId: string, resolvedVal: string, resolvedLog: string) {
    const row = await api.getRun(expId)
    const meta = (row.meta || {}) as Record<string, unknown>
    const priorSteps = (row.steps as string[]) || (meta.steps as string[]) || []
    const status = String(row.status || 'completed')
    const inFlight = ACTIVE_RUN_STATUSES.has(status)
    const state = useStore.getState()
    set({
      runId: expId,
      experimentOpen: true,
      workspaceTab: 'library',
      stepsText: priorSteps.length
        ? priorSteps.map((s, i) => `${i + 1}. ${s}`).join('\n')
        : state.stepsText,
      logArtifactId: resolvedLog || String(meta.log_artifact_id || '') || null,
      logPath: String(meta.log_file || ''),
      logFileName: String(meta.log_name || state.logFileName || ''),
      valResults: (row.val_results as any) || (meta.val_results as any) || [],
      valLivePoints: livePointsFromRun(row, meta),
      valLastExplanation: String(meta.val_last_explanation || state.valLastExplanation || ''),
      anomalies: (row.anomalies as any) || (meta.anomalies as any) || [],
      validationId: resolvedVal || String(meta.validation_id || '') || null,
      experimentStatus: inFlight
        ? 'running'
        : status === 'failed'
          ? 'failed'
          : status === 'paused'
            ? 'paused'
            : status === 'stopped'
              ? 'stopped'
              : 'completed',
      valStatusText: inFlight ? String(meta.val_status || 'Agent is validating…') : status,
      valLiveRunning: false,
      runStage: 'validate',
      runStages: {
        ...state.runStages,
        validate: inFlight ? 'running' : status === 'failed' ? 'failed' : 'done',
      },
    })
    return { status, inFlight, caseId: String(meta.case_id || '') }
  }

  function pollRun(expId: string, resolvedVal: string, resolvedLog: string, startedAt: number) {
    stopRunPoll()
    runPollRef.current = setTimeout(async () => {
      if (useStore.getState().runId !== expId) return
      try {
        const { status, inFlight } = await applyRunRow(expId, resolvedVal, resolvedLog)
        if (inFlight && Date.now() - startedAt < RUN_POLL_MAX_MS) {
          pollRun(expId, resolvedVal, resolvedLog, startedAt)
        } else if (!inFlight) {
          pushActivity(`Experiment ${expId.slice(0, 8)} · ${status}`)
        }
      } catch {
        pollRun(expId, resolvedVal, resolvedLog, startedAt)
      }
    }, RUN_POLL_MS)
  }

  async function openExperimentFromArtifacts(artifacts: Record<string, unknown>) {
    const open = (artifacts.open as Record<string, unknown>) || {}
    const resolvedCase = String(artifacts.case_id || artifacts.caseId || open.case_id || '')
    const resolvedExp = String(
      artifacts.experiment_id ||
        artifacts.validation_run_id ||
        artifacts.run_id_validation ||
        artifacts.linked_experiment_id ||
        open.experiment_id ||
        '',
    )
    const resolvedVal = String(artifacts.validation_id || open.validation_id || '')
    const resolvedLog = String(artifacts.log_artifact_id || open.log_artifact_id || '')

    // Chat-only turns (listing cases, Q&A) must not open an empty Experiment.
    if (!resolvedCase && !resolvedExp && !resolvedVal) return

    const state = useStore.getState()
    const sameCase = state.experimentOpen && state.activeCaseId === resolvedCase
    if (resolvedCase && !sameCase) {
      if (state.testcases.some((t) => t.id === resolvedCase)) {
        loadCase(resolvedCase)
        pushActivity(`Agent opened experiment for case ${resolvedCase}`)
      } else {
        set({ activeCaseId: resolvedCase, experimentOpen: true, workspaceTab: 'library' })
      }
    }

    if (resolvedLog) {
      set({
        logArtifactId: resolvedLog,
        logFileName: String(
          (artifacts as any).log_name || pending[0]?.fileName || useStore.getState().logFileName || 'capture.json',
        ),
      })
    }

    if (resolvedExp) {
      localStorage.setItem('nextglab_run_id', resolvedExp)
      try {
        const { status, inFlight, caseId } = await applyRunRow(
          resolvedExp,
          resolvedVal,
          resolvedLog,
        )
        if (!resolvedCase && caseId && useStore.getState().activeCaseId !== caseId) {
          set({ activeCaseId: caseId })
        }
        if (inFlight) {
          pollRun(resolvedExp, resolvedVal, resolvedLog, Date.now())
        } else {
          stopRunPoll()
          pushActivity(`Experiment ${resolvedExp.slice(0, 8)} · ${status}`)
        }
        return
      } catch {
        set({ runId: resolvedExp, experimentOpen: true, workspaceTab: 'library' })
      }
    }

    if (resolvedVal) {
      set({ validationId: resolvedVal, experimentOpen: true, workspaceTab: 'library' })
      try {
        const log = await api.getLog(resolvedVal)
        const body = (log as any).body
        if (Array.isArray(body)) {
          set({
            valResults: body,
            experimentStatus: 'completed',
            valLiveRunning: false,
            runStage: 'validate',
            runStages: { ...useStore.getState().runStages, validate: 'done' },
          })
        }
      } catch {
        /* ignore */
      }
    }
  }

  function applyArtifacts(artifacts: Record<string, unknown>) {
    void openExperimentFromArtifacts(artifacts)
  }

  async function attachSutCapture(relPath: string, displayName?: string) {
    const res = await api.importSutCapture({ path: relPath })
    const art = (res.artifact || {}) as Record<string, unknown>
    const id = String(res.log_artifact_id || art.id || '')
    if (!id) throw new Error(`Import failed for ${displayName || relPath}`)
    const windows =
      typeof res.windows === 'number'
        ? res.windows
        : typeof (art.meta as any)?.windows === 'number'
          ? Number((art.meta as any).windows)
          : undefined
    const fileName = String(res.log_name || art.name || displayName || relPath)
    setPending((prev) => {
      if (prev.some((p) => p.logArtifactId === id)) return prev
      return [
        ...prev,
        {
          id: uid(),
          fileName,
          logArtifactId: id,
          windows,
          path: String(res.log_file || art.path || relPath),
          convertedFromPcap: false,
        },
      ]
    })
    pushActivity(
      `Attached SUT capture ${fileName}` + (windows != null ? ` · ${windows} windows` : ''),
    )
  }

  async function onPickFiles(files: FileList | null) {
    if (!files?.length || streaming) return
    setUploading(true)
    try {
      for (const file of Array.from(files)) {
        const lower = file.name.toLowerCase()
        if (
          !lower.endsWith('.pcap') &&
          !lower.endsWith('.pcapng') &&
          !lower.endsWith('.cap') &&
          !lower.endsWith('.json')
        ) {
          pushActivity(`Skip ${file.name}: use .pcap / .pcapng / .json`)
          continue
        }
        const res = await api.uploadCapture(file)
        const art = res.artifact || {}
        const id = String(res.log_artifact_id || art.id || '')
        if (!id) throw new Error(`Upload failed for ${file.name}`)
        const windows =
          typeof res.windows === 'number'
            ? res.windows
            : typeof (art.meta as any)?.windows === 'number'
              ? Number((art.meta as any).windows)
              : undefined
        setPending((prev) => [
          ...prev,
          {
            id: uid(),
            fileName: String(art.name || file.name),
            logArtifactId: id,
            windows,
            path: String(res.path || art.path || ''),
            convertedFromPcap: Boolean(res.converted_from_pcap),
          },
        ])
        pushActivity(
          `Attached ${file.name}` +
            (windows != null ? ` · ${windows} windows` : '') +
            (res.converted_from_pcap ? ' · converted from PCAP' : ''),
        )
      }
    } catch (e: any) {
      pushActivity(`Upload failed: ${e?.message || e}`)
    } finally {
      setUploading(false)
      if (fileRef.current) fileRef.current.value = ''
    }
  }

  function onComposerDragOver(e: DragEvent) {
    if (
      e.dataTransfer.types.includes(SUT_CAPTURE_DRAG_TYPE) ||
      e.dataTransfer.types.includes('Files')
    ) {
      e.preventDefault()
      e.dataTransfer.dropEffect = 'copy'
      setDropActive(true)
    }
  }

  function onComposerDragLeave(e: DragEvent) {
    // Only clear when leaving the composer region (not entering a child).
    const related = e.relatedTarget as Node | null
    if (related && (e.currentTarget as HTMLElement).contains(related)) return
    setDropActive(false)
  }

  async function onComposerDrop(e: DragEvent) {
    e.preventDefault()
    setDropActive(false)
    if (streaming || uploading) return

    const sutRaw = e.dataTransfer.getData(SUT_CAPTURE_DRAG_TYPE)
    if (sutRaw) {
      setUploading(true)
      try {
        const payload = JSON.parse(sutRaw) as { path?: string; name?: string }
        if (!payload.path) throw new Error('Missing capture path')
        await attachSutCapture(payload.path, payload.name)
      } catch (err: any) {
        pushActivity(`SUT drop failed: ${err?.message || err}`)
      } finally {
        setUploading(false)
      }
      return
    }

    if (e.dataTransfer.files?.length) {
      await onPickFiles(e.dataTransfer.files)
    }
  }

  async function send(text: string) {
    const message = text.trim()
    if ((!message && pending.length === 0) || streaming || uploading) return

    const attachments = pending.map((p) => ({
      log_artifact_id: p.logArtifactId,
      name: p.fileName,
      windows: p.windows,
      path: p.path,
      converted_from_pcap: p.convertedFromPcap,
    }))
    const display =
      message ||
      (attachments.length
        ? `Validate with attached capture${attachments.length > 1 ? 's' : ''}: ${attachments
            .map((a) => a.name)
            .join(', ')}`
        : '')

    setDraft('')
    setPending([])
    appendMessage({
      id: uid(),
      role: 'user',
      content: display,
      attachments: attachments.length
        ? attachments.map((a) => ({ name: a.name, windows: a.windows }))
        : undefined,
    })
    appendMessage({ id: uid(), role: 'assistant', content: '' })
    set({ streaming: true, statusLine: 'working' })
    setStreamAct([])
    pushActivity(`Agent ← ${display.slice(0, 80)}`)

    const ac = new AbortController()
    abortRef.current = ac
    let content = ''
    const startNew = forceNew || !agentRunId

    try {
      for await (const ev of api.postChatStream(
        {
          message: display,
          run_id: startNew ? undefined : agentRunId || undefined,
          new_run: startNew,
          attachments: attachments.length ? attachments : undefined,
        },
        ac.signal,
      )) {
        if (ev.type === 'token') {
          content += ev.delta
          patchLastAssistant(content)
        } else if (ev.type === 'status') {
          set({ statusLine: ev.status === 'AGENT' ? 'working' : ev.status })
        } else if (ev.type === 'activity') {
          setStreamAct((prev) => [...prev, ev.line].slice(-8))
          pushActivity(ev.line)
        } else if (ev.type === 'artifacts') {
          applyArtifacts(ev.artifacts)
        } else if (ev.type === 'error') {
          content = content || `Error: ${ev.error}`
          patchLastAssistant(content)
        } else if (ev.type === 'done') {
          const result = ev.result || {}
          const rid = String(result.run_id || agentRunId || '')
          if (rid) {
            setAgentRunId(rid)
            setForceNew(false)
          }
          content = String(result.content || content)
          if (!content) {
            content = 'No response. Check Agent status in the top bar.'
          }
          patchLastAssistant(content)
          set({
            checklist: (result.checklist as any) || useStore.getState().checklist,
            planMarkdown: String(result.plan_markdown || useStore.getState().planMarkdown),
          })
          const artifacts = (result.artifacts as Record<string, unknown>) || {}
          if (Object.keys(artifacts).length) applyArtifacts(artifacts)
          await refreshPriors()
        }
      }
    } catch (e: any) {
      if (e?.name !== 'AbortError') {
        patchLastAssistant(
          content || 'Agent is offline. Check Agent status in the top bar.',
        )
        pushActivity(`Agent error: ${e?.message || e}`)
      }
    } finally {
      set({ streaming: false, statusLine: 'idle' })
      abortRef.current = null
    }
  }

  async function interrupt() {
    if (agentRunId) {
      try {
        await api.interruptChat(agentRunId)
      } catch {
        /* ignore */
      }
    }
    abortRef.current?.abort()
    set({ streaming: false, statusLine: 'interrupted' })
  }

  function onNewChat() {
    if (streaming) return
    clearAgentChat()
    setForceNew(true)
    setStreamAct([])
    setPending([])
    pushActivity('New agent chat')
  }

  const canSend = Boolean(draft.trim() || pending.length) && !streaming && !uploading

  return (
    <div className="flex h-full flex-col">
      <div className="flex items-center gap-3 border-b border-console-border px-3 py-2">
        <div className="flex shrink-0 items-center gap-2">
          <span className="text-sm font-semibold text-slate-200">Agent</span>
          <span className="rounded border border-console-border bg-console-bg px-1.5 py-0.5 text-[10px] font-mono text-slate-400">
            {statusLine}
          </span>
        </div>
        <div className="ml-auto flex shrink-0 items-center gap-2">
          <select
            className="input w-[7.5rem] shrink-0 py-1 text-[11px] text-slate-300"
            value={agentRunId || ''}
            disabled={streaming}
            onChange={(e) => {
              const id = e.target.value
              if (!id) return
              hydrateThread(id)
            }}
            aria-label="Previous chats"
          >
            <option value="">{priors.length ? 'Chats…' : 'No chats yet'}</option>
            {priors.map((r) => {
              const id = String(r.id || '')
              const title = String(r.title || id).slice(0, 28)
              return (
                <option key={id} value={id}>
                  {title}
                </option>
              )
            })}
          </select>
          <button
            type="button"
            className="shrink-0 whitespace-nowrap text-[11px] text-sky-400/90 hover:text-sky-300 disabled:opacity-40"
            onClick={onNewChat}
            disabled={streaming}
          >
            New chat
          </button>
        </div>
      </div>

      <div className="flex-1 overflow-y-auto px-3 py-3 space-y-3">
        {messages.length === 0 && (
          <div className="flex flex-col gap-2">
            <p className="text-[11px] text-slate-500">
              Drag a capture from the SUT tab onto this chat (or attach a file), then ask — the agent
              can pick a library case, validate, and open Experiment when done.
            </p>
            {starters.map((s) => (
              <button
                key={s}
                className="btn-ghost text-left text-xs max-w-full"
                onClick={() => send(s)}
              >
                {s}
              </button>
            ))}
          </div>
        )}
        {messages.map((m) => (
          <div key={m.id} className={m.role === 'user' ? 'ml-6' : 'mr-2'}>
            <div
              className={
                m.role === 'user'
                  ? 'rounded-lg bg-sky-950/50 border border-sky-900/50 px-3 py-2 text-sm'
                  : 'rounded-lg bg-console-bg border border-console-border px-3 py-2 text-sm'
              }
            >
              {m.role === 'assistant' ? (
                <ChatMarkdown content={m.content || (streaming ? '…' : '')} />
              ) : (
                m.content
              )}
              {m.attachments?.length ? (
                <div className="mt-1.5 flex flex-wrap gap-1.5">
                  {m.attachments.map((a, i) => (
                    <span
                      key={`${a.name}-${i}`}
                      className="inline-flex items-center gap-1 rounded border border-sky-800/60 bg-console-bg px-2 py-0.5 text-[10px] font-mono text-sky-200"
                      title="Attached capture"
                    >
                      <Paperclip className="h-3 w-3" />
                      {a.name}
                      {a.windows != null ? ` · ${a.windows}w` : ''}
                    </span>
                  ))}
                </div>
              ) : null}
            </div>
          </div>
        ))}
        {streamAct.length > 0 && (
          <div className="rounded border border-console-border bg-console-bg/80 px-2 py-1.5 font-mono text-[11px] text-slate-500 space-y-0.5">
            {streamAct.map((line, i) => (
              <div key={`${i}-${line}`}>{line}</div>
            ))}
          </div>
        )}
        <div ref={bottomRef} />
      </div>
      <div
        className={`border-t border-console-border p-2 space-y-2 transition-colors ${
          dropActive ? 'bg-sky-950/40 ring-1 ring-inset ring-sky-600/50' : ''
        }`}
        onDragOver={onComposerDragOver}
        onDragEnter={onComposerDragOver}
        onDragLeave={onComposerDragLeave}
        onDrop={onComposerDrop}
      >
        {dropActive ? (
          <p className="text-[11px] text-sky-300">Drop capture here to attach to this chat</p>
        ) : null}
        {pending.length > 0 && (
          <div className="flex flex-wrap gap-1.5">
            {pending.map((p) => (
              <span
                key={p.id}
                className="inline-flex items-center gap-1 rounded border border-console-border bg-console-bg px-2 py-0.5 text-[10px] font-mono text-slate-300"
              >
                {p.fileName}
                {p.windows != null ? ` · ${p.windows}w` : ''}
                <button
                  type="button"
                  className="text-slate-500 hover:text-rose-300"
                  onClick={() => setPending((prev) => prev.filter((x) => x.id !== p.id))}
                  aria-label={`Remove ${p.fileName}`}
                >
                  <X className="h-3 w-3" />
                </button>
              </span>
            ))}
          </div>
        )}
        <div className="flex gap-2">
          <input
            ref={fileRef}
            type="file"
            accept=".pcap,.pcapng,.cap,.json,application/json"
            className="hidden"
            multiple
            onChange={(e) => onPickFiles(e.target.files)}
          />
          <button
            type="button"
            className="btn-ghost shrink-0"
            title="Attach PCAP or JSON capture"
            disabled={streaming || uploading}
            onClick={() => fileRef.current?.click()}
          >
            <Paperclip className={`h-4 w-4 ${uploading ? 'animate-pulse' : ''}`} />
          </button>
          <textarea
            className="input min-h-[44px] max-h-28 resize-y"
            placeholder={
              pending.length
                ? 'Ask a question or name a test case — send with attachment…'
                : 'Message… drag a SUT capture here, or attach a file'
            }
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && !e.shiftKey) {
                e.preventDefault()
                send(draft)
              }
            }}
            disabled={streaming}
          />
          {streaming ? (
            <button className="btn-ghost" onClick={interrupt} title="Stop">
              <Square className="h-4 w-4" />
            </button>
          ) : (
            <button className="btn" onClick={() => send(draft)} disabled={!canSend}>
              <Send className="h-4 w-4" />
            </button>
          )}
        </div>
      </div>
    </div>
  )
}
