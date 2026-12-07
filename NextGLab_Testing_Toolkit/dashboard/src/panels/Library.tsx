import { useState } from 'react'
import { api } from '../api'
import { useStore } from '../store'
import type { TestCase } from '../types'

export function Library() {
  const { testcases, activeCaseId, loadCase, set, pushActivity, apiOnline } = useStore()
  const [adding, setAdding] = useState(false)
  const [title, setTitle] = useState('')
  const [category, setCategory] = useState('General')
  const [query, setQuery] = useState('')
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
    const body = {
      title: title.trim(),
      category,
      query,
      steps: [],
      tags: [],
      status: 'draft',
    }
    try {
      const created = await api.createTestcase(body)
      await refresh()
      const id = String(created.id || '')
      pushActivity(`New draft case (Gen-LLM): ${title.trim()}`)
      setAdding(false)
      setTitle('')
      setQuery('')
      if (id) {
        // Empty library entry → Active Run Gen-LLM authoring path
        useStore.getState().loadCase(id)
      }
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
          <div className="text-sm font-semibold text-slate-200">Test case library</div>
          <div className="text-xs text-slate-500">
            Open an existing case to show its procedure. Add a draft to author with Gen-LLM.
            {' · '}
            {testcases.length} cases
            {!apiOnline && ' · API offline'}
          </div>
        </div>
        <div className="flex gap-1.5">
          <button className="btn-ghost text-xs" onClick={() => refresh()}>
            Refresh
          </button>
          <button className="btn text-xs" onClick={() => setAdding((v) => !v)} disabled={!apiOnline}>
            Add case
          </button>
        </div>
      </div>

      {error && <div className="text-xs text-status-err">{error}</div>}

      {adding && (
        <div className="rounded border border-console-border bg-console-bg p-3 space-y-2">
          <input
            className="input"
            placeholder="Title"
            value={title}
            onChange={(e) => setTitle(e.target.value)}
          />
          <input
            className="input"
            placeholder="Category"
            value={category}
            onChange={(e) => setCategory(e.target.value)}
          />
          <textarea
            className="input min-h-[70px]"
            placeholder="Generation query for the agent"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
          <button className="btn" onClick={create} disabled={!title.trim()}>
            Create
          </button>
        </div>
      )}

      <div className="space-y-2">
        {!testcases.length && (
          <p className="text-xs text-slate-600">
            No cases loaded. Start the API and click Refresh, or add cases under data/testcases.
          </p>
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
              <div className="min-w-0">
                <div className="text-sm font-medium text-slate-200 truncate">{tc.title}</div>
                <div className="mt-0.5 flex flex-wrap gap-1.5 text-[10px] font-mono text-slate-500">
                  <span className="chip">{tc.category}</span>
                  <span className="chip">{tc.status}</span>
                  <span>{tc.steps?.length || 0} steps</span>
                  {tc.tags?.slice(0, 3).map((t) => (
                    <span key={t} className="text-slate-600">
                      #{t}
                    </span>
                  ))}
                </div>
              </div>
              <div className="flex gap-1 shrink-0">
                <button className="btn-ghost text-xs" onClick={() => clone(tc.id)} disabled={!apiOnline}>
                  Clone
                </button>
                <button className="btn text-xs" onClick={() => loadCase(tc.id)}>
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
