import { useCallback, useEffect, useState } from 'react'
import { Loader2, RefreshCw, Save } from 'lucide-react'
import { api } from '../api'
import { useStore } from '../store'

/**
 * Agent / operator Files workspace — scripts, converted captures, notes.
 * Separate from SUT (lab stack). Agent should write here so humans can edit.
 */
export function FilesPanel() {
  const pushActivity = useStore((s) => s.pushActivity)
  const [info, setInfo] = useState<Record<string, unknown> | null>(null)
  const [tree, setTree] = useState<{ path: string; size: number; editable: boolean }[]>([])
  const [path, setPath] = useState('')
  const [content, setContent] = useState('')
  const [busy, setBusy] = useState<string | null>(null)
  const [error, setError] = useState('')

  const refresh = useCallback(async () => {
    setBusy('refresh')
    setError('')
    try {
      const [i, t] = await Promise.all([api.getWorkspace(), api.getWorkspaceTree(400)])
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

  async function openFile(rel: string) {
    setBusy('open')
    setError('')
    try {
      const res = await api.getWorkspaceFile(rel)
      setPath(res.path)
      setContent(res.content)
    } catch (e: any) {
      setError(e?.message || String(e))
    } finally {
      setBusy(null)
    }
  }

  async function save() {
    if (!path) return
    setBusy('save')
    setError('')
    try {
      await api.putWorkspaceFile({ path, content, reason: 'operator edit' })
      pushActivity(`Saved workspace/${path}`)
      await refresh()
    } catch (e: any) {
      setError(e?.message || String(e))
    } finally {
      setBusy(null)
    }
  }

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="border-b border-console-border px-3 py-2 space-y-1">
        <div className="flex items-center justify-between gap-2">
          <div>
            <div className="text-sm font-semibold text-slate-200">Files</div>
            <p className="text-[11px] text-slate-500">
              Agent-created scripts, converted PCAPs, and notes under{' '}
              <span className="font-mono text-slate-400">workspace/</span>. Edit like a small
              lab IDE — separate from the SUT stack.
            </p>
          </div>
          <button className="btn-ghost text-xs" onClick={refresh} disabled={!!busy}>
            {busy === 'refresh' ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <RefreshCw className="h-3.5 w-3.5" />
            )}
            Refresh
          </button>
        </div>
        {info?.root ? (
          <div className="font-mono text-[10px] text-slate-600 truncate" title={String(info.root)}>
            {String(info.root)}
          </div>
        ) : null}
        {error ? <p className="text-[11px] text-rose-400">{error}</p> : null}
      </div>

      <div className="grid min-h-0 flex-1 grid-cols-1 md:grid-cols-[240px_1fr]">
        <div className="min-h-0 overflow-y-auto border-r border-console-border">
          {tree.map((f) => (
            <button
              key={f.path}
              className={`block w-full truncate border-b border-console-border/40 px-2 py-1.5 text-left font-mono text-[10px] hover:bg-console-panel ${
                path === f.path ? 'bg-sky-950/40 text-sky-300' : 'text-slate-400'
              }`}
              onClick={() => openFile(f.path)}
              title={f.editable ? 'editable' : 'read-only in UI'}
            >
              {f.path}
            </button>
          ))}
          {!tree.length && (
            <p className="p-3 text-xs text-slate-600">
              Empty. Ask the agent to convert a PCAP or write a helper script into{' '}
              <span className="font-mono">workspace/</span>.
            </p>
          )}
        </div>
        <div className="flex min-h-0 flex-col">
          <div className="flex items-center gap-2 border-b border-console-border px-2 py-1.5">
            <span className="truncate font-mono text-[11px] text-slate-400">
              {path || 'No file selected'}
            </span>
            <button
              className="btn-ghost ml-auto text-xs"
              onClick={save}
              disabled={!path || !!busy}
            >
              {busy === 'save' ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Save className="h-3.5 w-3.5" />}
              Save
            </button>
          </div>
          <textarea
            className="input min-h-0 flex-1 resize-none rounded-none border-0 font-mono text-[11px]"
            value={content}
            onChange={(e) => setContent(e.target.value)}
            disabled={!path}
            spellCheck={false}
            placeholder="Select a file from the left…"
          />
        </div>
      </div>
    </div>
  )
}
