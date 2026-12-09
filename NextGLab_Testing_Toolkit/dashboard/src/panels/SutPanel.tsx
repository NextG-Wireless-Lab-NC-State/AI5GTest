import { useCallback, useEffect, useState, type DragEvent } from 'react'
import { GripVertical, Loader2, RefreshCw, Save } from 'lucide-react'
import { api } from '../api'
import { useStore } from '../store'

/** Drag payload for SUT captures → Agent chat (must match Conversation drop handler). */
export const SUT_CAPTURE_DRAG_TYPE = 'application/x-nextglab-sut-capture'

function isNoiseFile(path: string): boolean {
  const base = path.split(/[/\\]/).pop()?.toLowerCase() || ''
  return base === 'readme.md' || base.startsWith('.')
}

/**
 * SUT = the lab stack you are testing (CU/DU/gNB configs + packet dumps).
 * Captures are listed here only — drag one onto Agent chat to ask / validate.
 */
export function SutPanel() {
  const { anomalies, stepsText, pushActivity, set, experimentOpen, activeCaseId } = useStore()
  const [info, setInfo] = useState<Record<string, unknown> | null>(null)
  const [tree, setTree] = useState<{ path: string; size: number; editable: boolean }[]>([])
  const [captures, setCaptures] = useState<{ path: string; size: number; name: string }[]>([])
  const [rootDraft, setRootDraft] = useState('')
  const [path, setPath] = useState('')
  const [content, setContent] = useState('')
  const [proposals, setProposals] = useState<Record<string, unknown>[]>([])
  const [busy, setBusy] = useState<string | null>(null)
  const [error, setError] = useState('')
  const [dragHint, setDragHint] = useState('')

  const refresh = useCallback(async () => {
    setBusy('refresh')
    setError('')
    try {
      const [i, t, c] = await Promise.all([
        api.getSut(),
        api.getSutTree(400).catch(() => ({ items: [], count: 0 })),
        api.listSutCaptures(100).catch(() => ({ items: [], count: 0 })),
      ])
      setInfo(i)
      setRootDraft(String(i.root_configured || i.root || ''))
      setTree((t.items || []).filter((f) => !isNoiseFile(f.path)))
      setCaptures(c.items || [])
    } catch (e: any) {
      setError(e?.message || String(e))
    } finally {
      setBusy(null)
    }
  }, [])

  useEffect(() => {
    refresh()
  }, [refresh])

  async function connect() {
    const root = rootDraft.trim()
    if (!root) {
      setError('Enter a path to your stack directory')
      return
    }
    setBusy('connect')
    setError('')
    try {
      const res = await api.putSutConnect({ root, enabled: true })
      setInfo(res)
      setRootDraft(String(res.root_configured || res.root || root))
      pushActivity(`SUT connected · ${res.root}`)
      await refresh()
    } catch (e: any) {
      setError(e?.message || String(e))
    } finally {
      setBusy(null)
    }
  }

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

  /** Optional: attach to an already-open experiment (does not invent a case). */
  async function importCaptureToExperiment(rel: string) {
    if (!experimentOpen || !activeCaseId) {
      setError('Open a library case (or ask the Agent) before importing a capture into Experiment')
      return
    }
    setBusy('capture')
    setError('')
    try {
      const res = await api.importSutCapture({ path: rel })
      const art = (res.artifact || {}) as Record<string, string>
      set({
        logArtifactId: art.id || null,
        logFileName: String(res.log_name || art.name || ''),
        logPath: String(res.log_file || ''),
        workspaceTab: 'library',
        experimentOpen: true,
      })
      pushActivity(
        `Packet capture attached to experiment · ${res.log_name || ''} · ${res.windows || 0} windows`,
      )
    } catch (e: any) {
      setError(e?.message || String(e))
    } finally {
      setBusy(null)
    }
  }

  function onCaptureDragStart(
    e: DragEvent,
    c: { path: string; size: number; name: string },
  ) {
    const payload = JSON.stringify({ path: c.path, name: c.name, size: c.size })
    e.dataTransfer.setData(SUT_CAPTURE_DRAG_TYPE, payload)
    e.dataTransfer.setData('text/plain', c.name)
    e.dataTransfer.effectAllowed = 'copy'
    setDragHint(`Dragging ${c.name} — drop on Agent chat`)
  }

  function onCaptureDragEnd() {
    setDragHint('')
  }

  async function proposeFromAnomalies() {
    if (!anomalies.length) {
      setError('Run Debug on an experiment first — then propose config fixes from unmatched steps')
      return
    }
    const steps = stepsText
      .split('\n')
      .map((l) => l.trim())
      .filter(Boolean)
      .map((l) => {
        const m = l.match(/^\s*\d+[\.\)\-:]\s*(.+)$/)
        return m ? m[1].trim() : l
      })
    setBusy('remediate')
    setError('')
    try {
      const res = await api.postSutRemediate({ steps, anomalies })
      setProposals((res.proposals as any) || [])
      pushActivity(`Proposed ${res.count || 0} SUT config fixes from Debug anomalies`)
      const firstPath = ((res.proposals as any) || []).find((p: any) => p.path)?.path
      if (firstPath) await openFile(String(firstPath))
    } catch (e: any) {
      setError(e?.message || String(e))
    } finally {
      setBusy(null)
    }
  }

  const connected = info?.connected === true
  const rootLabel = String(info?.root || info?.root_configured || '')

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="border-b border-console-border px-3 py-2 space-y-2">
        <div className="flex items-start justify-between gap-2">
          <div>
            <div className="text-sm font-semibold text-slate-200">System under test</div>
            <p className="mt-0.5 text-[11px] text-slate-500 max-w-xl">
              Connect the folder for the stack you are testing (CU/DU/gNB configs + packet captures). Nothing
              below appears until that path exists and Connect succeeds.
            </p>
          </div>
          <button className="btn-ghost shrink-0 p-1.5" onClick={refresh} disabled={!!busy} title="Refresh">
            {busy === 'refresh' ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <RefreshCw className="h-3.5 w-3.5" />
            )}
          </button>
        </div>

        <div className="rounded border border-console-border bg-console-bg p-2.5 space-y-2">
          <div className="flex flex-wrap items-center gap-2 text-[11px] font-mono text-slate-500">
            <span className={`chip ${connected ? 'text-status-ok border-status-ok/30' : 'text-slate-500'}`}>
              {connected ? 'connected' : 'not connected'}
            </span>
            {rootLabel ? (
              <span className="truncate max-w-[min(100%,28rem)]" title={rootLabel}>
                {rootLabel}
              </span>
            ) : (
              <span>set a directory path, then Connect</span>
            )}
          </div>
          <label className="block space-y-1">
            <span className="text-[10px] uppercase tracking-wider text-slate-500">
              Stack directory path
            </span>
            <div className="flex gap-2">
              <input
                className="input font-mono text-xs"
                value={rootDraft}
                onChange={(e) => setRootDraft(e.target.value)}
                placeholder="e.g. ./sut  or  /path/to/your/oran-stack"
              />
              <button className="btn text-xs shrink-0" onClick={connect} disabled={!!busy || !rootDraft.trim()}>
                {busy === 'connect' ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : null}
                Connect
              </button>
            </div>
          </label>
          <p className="text-[10px] text-slate-600">
            Point this at the folder that holds your stack configs (yaml/conf/scripts). Packet dumps for Val go
            under that tree (or a <span className="font-mono">captures/</span> subfolder) as JSON windows
            (ngap / f1ap / …).
          </p>
        </div>
      </div>

      {error && <div className="px-3 py-1 text-xs text-status-err">{error}</div>}

      {!connected ? (
        <div className="flex-1 p-4 text-sm text-slate-500">
          Connect a stack directory to browse packet captures and config files.
        </div>
      ) : (
        <>
          <div className="border-b border-console-border px-3 py-2 space-y-2">
            <div className="text-xs font-semibold text-slate-300">
              Packet captures
              {captures.length > 0 ? (
                <span className="ml-1.5 font-normal text-slate-500">({captures.length})</span>
              ) : null}
            </div>
            <p className="text-[11px] text-slate-500">
              Listed from the connected stack. <span className="text-slate-300">Drag</span> a capture onto
              the Agent chat to ask questions or run a test case — clicking does not pick a case.
            </p>
            {dragHint ? (
              <p className="text-[11px] text-sky-400/90 font-mono">{dragHint}</p>
            ) : null}
            {captures.length > 0 ? (
              <div
                className="flex max-h-[156px] flex-col gap-1 overflow-y-auto pr-1"
                aria-label={`Packet captures (${captures.length})`}
              >
                {captures.map((c) => (
                  <div
                    key={c.path}
                    draggable={!busy}
                    onDragStart={(e) => onCaptureDragStart(e, c)}
                    onDragEnd={onCaptureDragEnd}
                    className="flex h-7 shrink-0 items-center gap-1 rounded border border-console-border/60 bg-console-bg px-1.5 text-[10px] font-mono text-slate-300 cursor-grab active:cursor-grabbing hover:border-sky-700/50"
                    title={`${c.path}\nDrag to Agent chat`}
                  >
                    <GripVertical className="h-3 w-3 shrink-0 text-slate-600" aria-hidden />
                    <span className="min-w-0 flex-1 truncate">{c.name}</span>
                    {experimentOpen && activeCaseId ? (
                      <button
                        type="button"
                        className="btn-ghost shrink-0 px-1.5 py-0.5 text-[9px] text-slate-500 hover:text-sky-300"
                        disabled={!!busy}
                        onClick={() => importCaptureToExperiment(c.path)}
                        title="Attach to the open experiment only"
                      >
                        {busy === 'capture' ? (
                          <Loader2 className="h-3 w-3 animate-spin" />
                        ) : (
                          'to exp'
                        )}
                      </button>
                    ) : null}
                  </div>
                ))}
              </div>
            ) : (
              <p className="text-[11px] text-slate-600">
                No captures found yet. Drop protocol JSON under the connected stack path, then refresh.
              </p>
            )}
          </div>

          <div className="flex items-center justify-between gap-2 border-b border-console-border px-3 py-1.5">
            <div className="text-xs font-semibold text-slate-300">Stack files</div>
            <button
              className="btn-ghost text-[10px]"
              onClick={proposeFromAnomalies}
              disabled={!!busy || !anomalies.length}
              title={
                anomalies.length
                  ? 'Suggest config edits from Debug unmatched steps'
                  : 'Run Debug on an experiment first'
              }
            >
              {busy === 'remediate' ? <Loader2 className="h-3 w-3 animate-spin" /> : null}
              Propose fixes from Debug
              {anomalies.length ? ` (${anomalies.length})` : ''}
            </button>
          </div>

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
              {!tree.length && (
                <p className="p-2 text-xs text-slate-600">No editable stack files yet under this path.</p>
              )}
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
                  placeholder="Config path under the connected stack…"
                />
                <button className="btn text-xs" onClick={saveFile} disabled={!path || !!busy}>
                  {busy === 'save' ? (
                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  ) : (
                    <Save className="h-3.5 w-3.5" />
                  )}
                  Save
                </button>
              </div>
              <textarea
                className="input min-h-0 flex-1 font-mono text-[11px]"
                value={content}
                onChange={(e) => setContent(e.target.value)}
                placeholder="Select a stack config file to view or edit…"
              />
            </div>
          </div>
        </>
      )}
    </div>
  )
}
