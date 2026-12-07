import { useCallback, useEffect, useState } from 'react'
import { Loader2, RefreshCw, Save } from 'lucide-react'
import { api } from '../api'
import { useStore } from '../store'

export function SutPanel() {
  const { anomalies, stepsText, pushActivity } = useStore()
  const [info, setInfo] = useState<Record<string, unknown> | null>(null)
  const [tree, setTree] = useState<{ path: string; size: number; editable: boolean }[]>([])
  const [path, setPath] = useState('')
  const [content, setContent] = useState('')
  const [proposals, setProposals] = useState<Record<string, unknown>[]>([])
  const [busy, setBusy] = useState<string | null>(null)
  const [error, setError] = useState('')

  const refresh = useCallback(async () => {
    setBusy('refresh')
    setError('')
    try {
      const [i, t] = await Promise.all([api.getSut(), api.getSutTree(400)])
      setInfo(i)
      setTree(t.items || [])
    } catch (e: any) {
      setError(e?.message || String(e))
    } finally {
      setBusy(null)
    }
  }, [])

  useEffect(() => {
    refresh()
  }, [refresh])

  async function openFile(p: string) {
    setBusy('read')
    setError('')
    try {
      const f = await api.getSutFile(p)
      setPath(f.path)
      setContent(f.content)
      pushActivity(`Opened SUT file ${f.path}`)
    } catch (e: any) {
      setError(e?.message || String(e))
    } finally {
      setBusy(null)
    }
  }

  async function saveFile() {
    if (!path) return
    setBusy('save')
    try {
      await api.putSutFile({ path, content, reason: 'operator edit from NextGLab console' })
      pushActivity(`Saved SUT ${path}`)
      await refresh()
    } catch (e: any) {
      setError(e?.message || String(e))
    } finally {
      setBusy(null)
    }
  }

  async function remediate() {
    const steps = stepsText
      .split('\n')
      .map((l) => l.trim())
      .filter(Boolean)
      .map((l) => {
        const m = l.match(/^\s*\d+[\.\)\-:]\s*(.+)$/)
        return m ? m[1].trim() : l
      })
    setBusy('remediate')
    try {
      const res = await api.postSutRemediate({ steps, anomalies })
      setProposals((res.proposals as any) || [])
      pushActivity(`SUT remediate: ${res.count || 0} proposals`)
      const firstPath = ((res.proposals as any) || []).find((p: any) => p.path)?.path
      if (firstPath) await openFile(String(firstPath))
    } catch (e: any) {
      setError(e?.message || String(e))
    } finally {
      setBusy(null)
    }
  }

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="flex items-center justify-between gap-2 border-b border-console-border px-3 py-2">
        <div>
          <div className="text-sm font-semibold text-slate-200">System under test</div>
          <div className="text-[11px] text-slate-500 truncate max-w-[360px]">
            {String(info?.root || '…')} · {info?.enabled === false ? 'disabled' : 'enabled'}
          </div>
        </div>
        <div className="flex gap-1.5">
          <button className="btn-ghost text-xs" onClick={remediate} disabled={!!busy}>
            From anomalies
          </button>
          <button className="btn-ghost" onClick={refresh} disabled={!!busy}>
            {busy === 'refresh' ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <RefreshCw className="h-3.5 w-3.5" />
            )}
          </button>
        </div>
      </div>

      {error && <div className="px-3 py-1 text-xs text-status-err">{error}</div>}

      <div className="grid min-h-0 flex-1 grid-cols-1 md:grid-cols-[220px_1fr]">
        <div className="min-h-0 overflow-y-auto border-r border-console-border">
          {tree.map((f) => (
            <button
              key={f.path}
              className={`block w-full truncate border-b border-console-border/40 px-2 py-1.5 text-left font-mono text-[10px] hover:bg-console-panel ${
                path === f.path ? 'bg-sky-950/40 text-sky-300' : 'text-slate-400'
              }`}
              onClick={() => openFile(f.path)}
              title={f.editable ? 'editable' : 'read-only'}
            >
              {f.editable ? '' : '🔒 '}
              {f.path}
            </button>
          ))}
          {!tree.length && <p className="p-2 text-xs text-slate-600">Empty SUT tree</p>}
        </div>

        <div className="flex min-h-0 flex-col p-2 gap-2">
          {proposals.length > 0 && (
            <div className="max-h-28 overflow-auto rounded border border-console-border bg-console-bg p-2 text-[11px] space-y-1">
              {proposals.map((p, i) => (
                <div key={i} className="text-slate-400">
                  <span className="text-sky-400">{String(p.action)}</span> {String(p.path || '')} —{' '}
                  {String(p.rationale || '').slice(0, 160)}
                </div>
              ))}
            </div>
          )}
          <div className="flex items-center gap-2">
            <input
              className="input flex-1 font-mono text-xs"
              value={path}
              onChange={(e) => setPath(e.target.value)}
              placeholder="relative path under SUT root"
            />
            <button className="btn text-xs" onClick={saveFile} disabled={!path || !!busy}>
              {busy === 'save' ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Save className="h-3.5 w-3.5" />}
              Save
            </button>
          </div>
          <textarea
            className="input min-h-0 flex-1 font-mono text-[11px]"
            value={content}
            onChange={(e) => setContent(e.target.value)}
            placeholder="Select a SUT file to edit remediations…"
          />
        </div>
      </div>
    </div>
  )
}
