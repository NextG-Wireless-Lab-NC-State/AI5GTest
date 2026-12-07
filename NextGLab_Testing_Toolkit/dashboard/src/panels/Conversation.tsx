import { useCallback, useEffect, useRef, useState } from 'react'
import { Square, Send } from 'lucide-react'
import { api } from '../api'
import { ChatMarkdown } from '../components/ChatMarkdown'
import { uid, useStore } from '../store'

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
  const bottomRef = useRef<HTMLDivElement>(null)
  const abortRef = useRef<AbortController | null>(null)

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
    // only on mount / when agentRunId appears with empty messages
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages, streamAct])

  function applyArtifacts(artifacts: Record<string, unknown>) {
    const caseId = String(artifacts.case_id || artifacts.caseId || '')
    const expId = String(
      artifacts.experiment_id || artifacts.validation_run_id || artifacts.run_id_validation || '',
    )
    const validationId = String(artifacts.validation_id || '')
    if (caseId && useStore.getState().testcases.some((t) => t.id === caseId)) {
      loadCase(caseId)
      pushActivity(`Agent opened experiment for case ${caseId}`)
    } else if (caseId) {
      set({ activeCaseId: caseId, experimentOpen: true, workspaceTab: 'library' })
    }
    if (expId) {
      localStorage.setItem('nextglab_run_id', expId)
      set({ runId: expId, experimentOpen: true, workspaceTab: 'library' })
    }
    if (validationId) {
      set({ validationId, experimentOpen: true, workspaceTab: 'library' })
    }
  }

  async function send(text: string) {
    const message = text.trim()
    if (!message || streaming) return

    setDraft('')
    appendMessage({ id: uid(), role: 'user', content: message })
    appendMessage({ id: uid(), role: 'assistant', content: '' })
    set({ streaming: true, statusLine: 'working' })
    setStreamAct([])
    pushActivity(`Agent ← ${message.slice(0, 80)}`)

    const ac = new AbortController()
    abortRef.current = ac
    let content = ''
    const startNew = forceNew || !agentRunId

    try {
      for await (const ev of api.postChatStream(
        {
          message,
          run_id: startNew ? undefined : agentRunId || undefined,
          new_run: startNew,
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
    pushActivity('New agent chat')
  }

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
      <div className="border-t border-console-border p-2 flex gap-2">
        <textarea
          className="input min-h-[44px] max-h-28 resize-y"
          placeholder="Message…"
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
          <button className="btn" onClick={() => send(draft)} disabled={!draft.trim()}>
            <Send className="h-4 w-4" />
          </button>
        )}
      </div>
    </div>
  )
}
