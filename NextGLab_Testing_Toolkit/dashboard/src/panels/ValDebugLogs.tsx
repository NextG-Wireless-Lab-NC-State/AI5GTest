import { useCallback, useEffect, useState } from 'react'
import { Loader2, RefreshCw } from 'lucide-react'
import { api } from '../api'
import { useStore } from '../store'

export function ValDebugLogs() {
  const pushActivity = useStore((s) => s.pushActivity)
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
        limit: 80,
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
    const id = setInterval(refresh, 8000)
    return () => clearInterval(id)
  }, [refresh])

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
    <div className="flex h-full min-h-0 flex-col">
      <div className="flex items-center justify-between gap-2 border-b border-console-border px-3 py-2">
        <div>
          <div className="text-sm font-semibold text-slate-200">Val / Debug logs</div>
          <div className="text-[11px] text-slate-500">Live index from data/runs · poll 8s</div>
        </div>
        <div className="flex items-center gap-2">
          <select
            className="input py-1 text-xs"
            value={kind}
            onChange={(e) => setKind(e.target.value as typeof kind)}
          >
            <option value="all">All</option>
            <option value="validation">Val-LLM</option>
            <option value="debug">Debug-LLM</option>
          </select>
          <button className="btn-ghost" onClick={refresh} disabled={busy} title="Refresh">
            {busy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <RefreshCw className="h-3.5 w-3.5" />}
          </button>
        </div>
      </div>

      {error && <div className="px-3 py-1 text-xs text-status-err">{error}</div>}

      <div className="grid min-h-0 flex-1 grid-cols-1 md:grid-cols-2">
        <div className="min-h-0 overflow-y-auto border-r border-console-border">
          {items.length === 0 && (
            <p className="p-3 text-xs text-slate-600">
              No Val/Debug runs yet. Run Validate or Debug from Active Run.
            </p>
          )}
          {items.map((row) => {
            const id = String(row.id || '')
            const summary = (row.summary || {}) as Record<string, unknown>
            return (
              <button
                key={id}
                className={`block w-full border-b border-console-border/60 px-3 py-2 text-left hover:bg-console-panel ${
                  selected && String(selected.id) === id ? 'bg-sky-950/30' : ''
                }`}
                onClick={() => openLog(id)}
              >
                <div className="flex items-center justify-between gap-2">
                  <span
                    className={`chip ${
                      row.kind === 'debug'
                        ? 'border-amber-500/30 text-amber-300'
                        : 'border-emerald-500/30 text-emerald-300'
                    }`}
                  >
                    {String(row.kind)}
                  </span>
                  <span className="font-mono text-[10px] text-slate-500">
                    {String(row.ts || '').replace('T', ' ').slice(0, 19)}
                  </span>
                </div>
                <div className="mt-1 font-mono text-[10px] text-slate-500">
                  {id.slice(0, 8)} · case={String(row.case_id || '—')}
                </div>
                <div className="mt-0.5 text-[11px] text-slate-400">
                  {Object.entries(summary)
                    .map(([k, v]) => `${k}=${v}`)
                    .join(' · ') || '—'}
                </div>
              </button>
            )
          })}
        </div>

        <div className="min-h-0 overflow-y-auto p-3">
          {!selected && (
            <p className="text-xs text-slate-600">Select a Val or Debug run to inspect the body.</p>
          )}
          {selected && (
            <div className="space-y-2">
              <div className="text-xs font-semibold text-slate-300">
                {String(selected.kind)} · {String(selected.id).slice(0, 8)}
              </div>
              <div className="font-mono text-[10px] text-slate-500 break-all">
                {String(selected.path || '')}
              </div>
              <pre className="max-h-[70vh] overflow-auto rounded border border-console-border bg-console-bg p-2 text-[10px] text-slate-400">
                {JSON.stringify(selected.body ?? selected, null, 2)}
              </pre>
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
