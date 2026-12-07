import { useCallback, useEffect, useState } from 'react'
import { Loader2, RefreshCw, X } from 'lucide-react'
import { api } from '../api'
import { useStore } from '../store'

/** Pop-over for Val/Debug run logs — not a workspace tab. */
export function LogsDrawer({ onClose }: { onClose: () => void }) {
  const pushActivity = useStore((s) => s.pushActivity)
  const validationId = useStore((s) => s.validationId)
  const debugId = useStore((s) => s.debugId)
  const [kind, setKind] = useState<'all' | 'validation' | 'debug'>('all')
  const [items, setItems] = useState<Record<string, unknown>[]>([])
  const [selected, setSelected] = useState<Record<string, unknown> | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  const refresh = useCallback(async () => {
    setBusy(true)
    setError('')
    try {
      const res = await api.listLogs({
        kind: kind === 'all' ? undefined : kind,
        limit: 60,
      })
      setItems(res.items || [])
    } catch (e: any) {
      setError(e?.message || String(e))
      setItems([])
    } finally {
      setBusy(false)
    }
  }, [kind])

  useEffect(() => {
    refresh()
  }, [refresh])

  useEffect(() => {
    const prefer = debugId || validationId
    if (!prefer) return
    ;(async () => {
      try {
        const row = await api.getLog(prefer)
        setSelected(row)
      } catch {
        /* ignore */
      }
    })()
  }, [validationId, debugId])

  async function openLog(id: string) {
    setBusy(true)
    try {
      const row = await api.getLog(id)
      setSelected(row)
      pushActivity(`Opened ${String(row.kind)} log ${id.slice(0, 8)}`)
    } catch (e: any) {
      setError(e?.message || String(e))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="absolute inset-0 z-20 flex justify-end bg-black/50">
      <div className="flex h-full w-full max-w-xl flex-col border-l border-console-border bg-console-panel shadow-xl">
        <div className="flex items-center justify-between gap-2 border-b border-console-border px-3 py-2">
          <div>
            <div className="text-sm font-semibold text-slate-200">Val / Debug logs</div>
            <div className="text-[11px] text-slate-500">Attached to this workspace · not a separate page</div>
          </div>
          <div className="flex items-center gap-1.5">
            <select
              className="input py-1 text-xs"
              value={kind}
              onChange={(e) => setKind(e.target.value as typeof kind)}
            >
              <option value="all">All</option>
              <option value="validation">Val-LLM</option>
              <option value="debug">Debug-LLM</option>
            </select>
            <button className="btn-ghost" onClick={refresh} disabled={busy}>
              {busy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <RefreshCw className="h-3.5 w-3.5" />}
            </button>
            <button className="btn-ghost" onClick={onClose} title="Close">
              <X className="h-4 w-4" />
            </button>
          </div>
        </div>

        {error && <div className="px-3 py-1 text-xs text-status-err">{error}</div>}

        <div className="grid min-h-0 flex-1 grid-rows-2">
          <div className="min-h-0 overflow-y-auto border-b border-console-border">
            {items.length === 0 && (
              <p className="p-3 text-xs text-slate-600">No Val/Debug records yet. Run Validate or Debug.</p>
            )}
            {items.map((it) => {
              const id = String(it.id || '')
              return (
                <button
                  key={id}
                  type="button"
                  className="flex w-full items-start justify-between gap-2 border-b border-console-border/50 px-3 py-2 text-left hover:bg-console-bg"
                  onClick={() => openLog(id)}
                >
                  <div className="min-w-0">
                    <div className="font-mono text-[11px] text-sky-300">{String(it.kind)}</div>
                    <div className="truncate text-[10px] text-slate-500">{id}</div>
                  </div>
                  <div className="shrink-0 text-[10px] text-slate-600">{String(it.created_at || '').slice(0, 19)}</div>
                </button>
              )
            })}
          </div>
          <div className="min-h-0 overflow-auto p-3">
            {!selected ? (
              <p className="text-xs text-slate-600">Select a log to inspect JSON results.</p>
            ) : (
              <pre className="whitespace-pre-wrap break-all font-mono text-[10px] text-slate-400">
                {JSON.stringify(selected, null, 2)}
              </pre>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}
