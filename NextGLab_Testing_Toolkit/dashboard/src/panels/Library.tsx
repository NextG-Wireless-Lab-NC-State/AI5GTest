import { useState } from 'react'
import { api } from '../api'
import { useStore } from '../store'
import type { TestCase } from '../types'

/** Case catalog only — opening a case enters the Experiment block. */
export function Library() {
  const { testcases, activeCaseId, loadCase, set, pushActivity, apiOnline, valLiveRunning } =
    useStore()
  const [adding, setAdding] = useState(false)
  const [title, setTitle] = useState('')
  const [category, setCategory] = useState('General')
  const [newQuery, setNewQuery] = useState('')
  const [error, setError] = useState('')

  async function refresh() {
    setError('')
    try {
      const res = await api.getTestcases()
      set({ testcases: (res.items || []) as unknown as TestCase[], apiOnline: true })
    } catch (e: any) {
      setError(e?.message || String(e))
      set({ apiOnline: false })
    }
  }

  async function create() {
    if (!title.trim()) return
    try {
      const created = await api.createTestcase({
        title: title.trim(),
        category,
        query: newQuery,
        steps: [],
        tags: [],
        status: 'draft',
      })
      await refresh()
      const id = String(created.id || '')
      pushActivity(`New draft case: ${title.trim()}`)
      setAdding(false)
      setTitle('')
      setNewQuery('')
      if (id) loadCase(id)
    } catch (e: any) {
      alert(e?.message || e)
    }
  }

  async function clone(id: string) {
    try {
      await api.cloneTestcase(id)
      await refresh()
      pushActivity(`Cloned test case: ${id}`)
    } catch (e: any) {
      alert(e?.message || e)
    }
  }

  return (
    <div className="h-full overflow-y-auto p-3 space-y-3">
      <div className="flex items-center justify-between gap-2">
        <div>
          <div className="text-sm font-semibold text-slate-200">Test cases</div>
          <div className="text-xs text-slate-500">
            Open a case to start an experiment · {testcases.length} in library
            {!apiOnline && ' · API offline'}
          </div>
        </div>
        <div className="flex gap-1.5">
          <button className="btn-ghost text-xs" onClick={() => refresh()}>
            Refresh
          </button>
          <button className="btn text-xs" onClick={() => setAdding((v) => !v)} disabled={!apiOnline}>
            Add
          </button>
        </div>
      </div>

      {error && <div className="text-xs text-status-err">{error}</div>}
      {valLiveRunning && (
        <div className="rounded border border-amber-500/30 bg-amber-950/20 px-3 py-2 text-xs text-amber-100">
          An experiment is live — Pause or Cancel it before opening another case.
        </div>
      )}

      {adding && (
        <div className="rounded border border-console-border bg-console-bg p-3 space-y-2">
          <input className="input" placeholder="Title" value={title} onChange={(e) => setTitle(e.target.value)} />
          <input
            className="input"
            placeholder="Category"
            value={category}
            onChange={(e) => setCategory(e.target.value)}
          />
          <textarea
            className="input min-h-[60px]"
            placeholder="Gen-LLM query (drafts only)"
            value={newQuery}
            onChange={(e) => setNewQuery(e.target.value)}
          />
          <button className="btn" onClick={create} disabled={!title.trim()}>
            Create draft
          </button>
        </div>
      )}

      <div className="space-y-2">
        {!testcases.length && (
          <p className="text-xs text-slate-600">No cases yet. Add a draft or drop JSON under data/testcases.</p>
        )}
        {testcases.map((tc) => (
          <div
            key={tc.id}
            className={`rounded border px-3 py-2 ${
              activeCaseId === tc.id
                ? 'border-sky-500/50 bg-sky-950/20'
                : 'border-console-border bg-console-bg'
            }`}
          >
            <div className="flex items-start justify-between gap-2">
              <button
                type="button"
                className="min-w-0 flex-1 text-left"
                onClick={() => loadCase(tc.id)}
                disabled={valLiveRunning}
              >
                <div className="text-sm font-medium text-slate-200 truncate">{tc.title}</div>
                <div className="mt-0.5 flex flex-wrap gap-1.5 text-[10px] font-mono text-slate-500">
                  <span className="chip">{tc.category}</span>
                  <span className="chip">{tc.status}</span>
                  <span>{tc.steps?.length || 0} steps</span>
                </div>
              </button>
              <div className="flex gap-1 shrink-0">
                <button
                  className="btn-ghost text-xs"
                  onClick={() => clone(tc.id)}
                  disabled={!apiOnline || valLiveRunning}
                >
                  Clone
                </button>
                <button
                  className="btn text-xs"
                  onClick={() => loadCase(tc.id)}
                  disabled={valLiveRunning}
                >
                  Open
                </button>
              </div>
            </div>
          </div>
        ))}
      </div>
    </div>
  )
}
