import { useEffect, useRef, useState } from 'react'
import { Square, Send } from 'lucide-react'
import { api } from '../api'
import { ChatMarkdown } from '../components/ChatMarkdown'
import { uid, useStore } from '../store'

export function Conversation() {
  const {
    runId,
    messages,
    streaming,
    statusLine,
    appendMessage,
    patchLastAssistant,
    set,
    pushActivity,
  } = useStore()
  const [draft, setDraft] = useState('')
  const [starters, setStarters] = useState<string[]>([])
  const [streamAct, setStreamAct] = useState<string[]>([])
  const bottomRef = useRef<HTMLDivElement>(null)
  const abortRef = useRef<AbortController | null>(null)

  useEffect(() => {
    api
      .getChatStarters()
      .then((r) => setStarters((r.items || []).slice(0, 2)))
      .catch(() => setStarters([]))
  }, [])

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages, streamAct])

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

    try {
      for await (const ev of api.postChatStream(
        { message, run_id: runId || undefined },
        ac.signal,
      )) {
        if (ev.type === 'token') {
          content += ev.delta
          patchLastAssistant(content)
        } else if (ev.type === 'status') {
          set({ statusLine: ev.status })
        } else if (ev.type === 'activity') {
          setStreamAct((prev) => [...prev, ev.line].slice(-8))
          pushActivity(ev.line)
        } else if (ev.type === 'error') {
          content = content || `Error: ${ev.error}`
          patchLastAssistant(content)
        } else if (ev.type === 'done') {
          const result = ev.result || {}
          const rid = String(result.run_id || runId || '')
          if (rid) {
            localStorage.setItem('nextglab_run_id', rid)
            set({ runId: rid })
          }
          content = String(result.content || content)
          if (!content) {
            content = 'No response. Check Agent status in the top bar and OpenCode on :4096.'
          }
          patchLastAssistant(content)
          set({
            checklist: (result.checklist as any) || useStore.getState().checklist,
            planMarkdown: String(result.plan_markdown || useStore.getState().planMarkdown),
          })
        }
      }
    } catch (e: any) {
      if (e?.name !== 'AbortError') {
        patchLastAssistant(
          content || 'Agent unreachable. Use Library / Active Run while Agent is down.',
        )
        pushActivity(`Agent error: ${e?.message || e}`)
      }
    } finally {
      set({ streaming: false, statusLine: 'idle' })
      abortRef.current = null
    }
  }

  async function interrupt() {
    if (runId) {
      try {
        await api.interruptChat(runId)
      } catch {
        /* ignore */
      }
    }
    abortRef.current?.abort()
    set({ streaming: false, statusLine: 'interrupted' })
  }

  return (
    <div className="flex h-full flex-col">
      <div className="flex items-center justify-between px-3 py-1.5 border-b border-console-border text-[10px] font-mono text-slate-500">
        <span>NextGLab agent</span>
        <span className="chip">{statusLine}</span>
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
