const JSON_HEADERS = { 'Content-Type': 'application/json' }

async function handle<T>(res: Response): Promise<T> {
  if (!res.ok) {
    const text = await res.text().catch(() => res.statusText)
    throw new Error(`${res.status}: ${text}`)
  }
  return res.json() as Promise<T>
}

export type ChatStreamEvent =
  | { type: 'token'; delta: string }
  | { type: 'status'; status: string }
  | { type: 'activity'; line: string }
  | { type: 'latency'; ttft_ms?: number }
  | { type: 'artifacts'; artifacts: Record<string, unknown> }
  | { type: 'done'; result: Record<string, unknown> }
  | { type: 'error'; error: string }

export const api = {
  getHealth: () => fetch('/health').then(handle<Record<string, unknown>>),
  getEnvConnection: () =>
    fetch('/api/env/connection').then(handle<Record<string, unknown>>),
  getStack: () => fetch('/api/stack').then(handle<Record<string, unknown>>),
  getTestcases: () =>
    fetch('/api/testcases').then(
      handle<{ items: Record<string, unknown>[]; count: number }>,
    ),
  createTestcase: (body: Record<string, unknown>) =>
    fetch('/api/testcases', {
      method: 'POST',
      headers: JSON_HEADERS,
      body: JSON.stringify(body),
    }).then(handle<Record<string, unknown>>),
  updateTestcase: (id: string, body: Record<string, unknown>) =>
    fetch(`/api/testcases/${encodeURIComponent(id)}`, {
      method: 'PUT',
      headers: JSON_HEADERS,
      body: JSON.stringify(body),
    }).then(handle<Record<string, unknown>>),
  cloneTestcase: (id: string) =>
    fetch(`/api/testcases/${encodeURIComponent(id)}/clone`, { method: 'POST' }).then(
      handle<Record<string, unknown>>,
    ),
  getLlmSettings: () => fetch('/api/settings/llm').then(handle<Record<string, unknown>>),
  putLlmSettings: (body: Record<string, unknown>) =>
    fetch('/api/settings/llm', {
      method: 'PUT',
      headers: JSON_HEADERS,
      body: JSON.stringify(body),
    }).then(handle<Record<string, unknown>>),
  getFaissSettings: () => fetch('/api/settings/faiss').then(handle<Record<string, unknown>>),
  putFaissSettings: (body: Record<string, unknown>) =>
    fetch('/api/settings/faiss', {
      method: 'PUT',
      headers: JSON_HEADERS,
      body: JSON.stringify(body),
    }).then(handle<Record<string, unknown>>),
  getGenStatus: () => fetch('/api/gen/status').then(handle<Record<string, unknown>>),
  postGenLoad: (body: Record<string, unknown> = {}) =>
    fetch('/api/gen/load', {
      method: 'POST',
      headers: JSON_HEADERS,
      body: JSON.stringify(body),
    }).then(handle<Record<string, unknown>>),
  postGenSearch: (body: Record<string, unknown>) =>
    fetch('/api/gen/search', {
      method: 'POST',
      headers: JSON_HEADERS,
      body: JSON.stringify(body),
    }).then(handle<Record<string, unknown>>),
  postGenExport: (body: { steps: string[]; filename?: string }) =>
    fetch('/api/gen/export', {
      method: 'POST',
      headers: JSON_HEADERS,
      body: JSON.stringify(body),
    }).then(handle<Record<string, unknown>>),
  postValRun: (body: Record<string, unknown>) =>
    fetch('/api/val/run', {
      method: 'POST',
      headers: JSON_HEADERS,
      body: JSON.stringify(body),
    }).then(handle<Record<string, unknown>>),
  postValRunStream: async function* (
    body: Record<string, unknown>,
    signal?: AbortSignal,
  ): AsyncGenerator<Record<string, unknown>, void, unknown> {
    const res = await fetch('/api/val/run/stream', {
      method: 'POST',
      headers: JSON_HEADERS,
      body: JSON.stringify(body),
      signal,
    })
    if (!res.ok) {
      const text = await res.text().catch(() => res.statusText)
      throw new Error(`${res.status}: ${text}`)
    }
    if (!res.body) throw new Error('No response body for val stream')
    const reader = res.body.getReader()
    const decoder = new TextDecoder()
    let buf = ''
    while (true) {
      const { done, value } = await reader.read()
      if (done) break
      buf += decoder.decode(value, { stream: true })
      const parts = buf.split('\n')
      buf = parts.pop() || ''
      for (const line of parts) {
        const trimmed = line.trim()
        if (!trimmed.startsWith('data:')) continue
        const raw = trimmed.slice(5).trim()
        if (!raw || raw === '[DONE]') continue
        try {
          yield JSON.parse(raw) as Record<string, unknown>
        } catch {
          /* ignore */
        }
      }
    }
  },
  postDebugRun: (body: Record<string, unknown>) =>
    fetch('/api/debug/run', {
      method: 'POST',
      headers: JSON_HEADERS,
      body: JSON.stringify(body),
    }).then(handle<Record<string, unknown>>),
  postAutofix: (body: Record<string, unknown>) =>
    fetch('/api/runs/autofix', {
      method: 'POST',
      headers: JSON_HEADERS,
      body: JSON.stringify(body),
    }).then(handle<Record<string, unknown>>),
  listRuns: (params?: { limit?: number; status?: string; kind?: string }) => {
    const q = new URLSearchParams()
    if (params?.limit) q.set('limit', String(params.limit))
    if (params?.status) q.set('status', params.status)
    if (params?.kind) q.set('kind', params.kind)
    const qs = q.toString()
    return fetch(`/api/runs${qs ? `?${qs}` : ''}`).then(
      handle<{ items: Record<string, unknown>[]; count: number }>,
    )
  },
  createRun: (body: Record<string, unknown>) =>
    fetch('/api/runs', {
      method: 'POST',
      headers: JSON_HEADERS,
      body: JSON.stringify(body),
    }).then(handle<Record<string, unknown>>),
  getRun: (id: string) =>
    fetch(`/api/runs/${encodeURIComponent(id)}`).then(handle<Record<string, unknown>>),
  stopRun: (id: string, reason = 'operator stop') =>
    fetch(`/api/runs/${encodeURIComponent(id)}/stop`, {
      method: 'POST',
      headers: JSON_HEADERS,
      body: JSON.stringify({ reason }),
    }).then(handle<Record<string, unknown>>),
  patchRun: (id: string, body: { status?: string; meta?: Record<string, unknown> }) =>
    fetch(`/api/runs/${encodeURIComponent(id)}`, {
      method: 'PATCH',
      headers: JSON_HEADERS,
      body: JSON.stringify(body),
    }).then(handle<Record<string, unknown>>),
  listSutCaptures: (limit = 100) =>
    fetch(`/api/sut/captures?limit=${limit}`).then(
      handle<{ items: { path: string; size: number; name: string }[]; count: number }>,
    ),
  importSutCapture: (body: { path: string; dest_name?: string }) =>
    fetch('/api/sut/captures/import', {
      method: 'POST',
      headers: JSON_HEADERS,
      body: JSON.stringify(body),
    }).then(handle<Record<string, unknown>>),
  listLogs: (params?: { kind?: string; limit?: number }) => {
    const q = new URLSearchParams()
    if (params?.kind) q.set('kind', params.kind)
    if (params?.limit) q.set('limit', String(params.limit))
    const qs = q.toString()
    return fetch(`/api/logs${qs ? `?${qs}` : ''}`).then(
      handle<{ items: Record<string, unknown>[]; count: number }>,
    )
  },
  getLog: (id: string) =>
    fetch(`/api/logs/${encodeURIComponent(id)}`).then(handle<Record<string, unknown>>),
  getSut: () => fetch('/api/sut').then(handle<Record<string, unknown>>),
  putSutConnect: (body: { root: string; enabled?: boolean }) =>
    fetch('/api/sut/connect', {
      method: 'POST',
      headers: JSON_HEADERS,
      body: JSON.stringify(body),
    }).then(handle<Record<string, unknown>>),
  getSutTree: (limit = 500) =>
    fetch(`/api/sut/tree?limit=${limit}`).then(
      handle<{ items: { path: string; size: number; editable: boolean }[]; count: number }>,
    ),
  getSutFile: (path: string) =>
    fetch(`/api/sut/file?path=${encodeURIComponent(path)}`).then(
      handle<{ path: string; content: string; size: number }>,
    ),
  putSutFile: (body: { path: string; content: string; reason?: string }) =>
    fetch('/api/sut/file', {
      method: 'PUT',
      headers: JSON_HEADERS,
      body: JSON.stringify(body),
    }).then(handle<Record<string, unknown>>),
  postSutPatch: (body: { path: string; old: string; new: string; reason?: string }) =>
    fetch('/api/sut/patch', {
      method: 'POST',
      headers: JSON_HEADERS,
      body: JSON.stringify(body),
    }).then(handle<Record<string, unknown>>),
  postSutRemediate: (body: Record<string, unknown>) =>
    fetch('/api/sut/remediate', {
      method: 'POST',
      headers: JSON_HEADERS,
      body: JSON.stringify(body),
    }).then(handle<Record<string, unknown>>),
  getWorkspace: () => fetch('/api/workspace').then(handle<Record<string, unknown>>),
  getWorkspaceTree: (limit = 400) =>
    fetch(`/api/workspace/tree?limit=${limit}`).then(
      handle<{ items: { path: string; size: number; editable: boolean }[]; count: number }>,
    ),
  getWorkspaceFile: (path: string) =>
    fetch(`/api/workspace/file?path=${encodeURIComponent(path)}`).then(
      handle<{ path: string; content: string; size: number }>,
    ),
  putWorkspaceFile: (body: { path: string; content: string; reason?: string }) =>
    fetch('/api/workspace/file', {
      method: 'PUT',
      headers: JSON_HEADERS,
      body: JSON.stringify(body),
    }).then(handle<Record<string, unknown>>),
  postWorkspacePatch: (body: { path: string; old: string; new: string; reason?: string }) =>
    fetch('/api/workspace/patch', {
      method: 'POST',
      headers: JSON_HEADERS,
      body: JSON.stringify(body),
    }).then(handle<Record<string, unknown>>),
  processPcap: (body: {
    files: string[]
    output_name?: string
    register_as_logs?: boolean
    dest?: string
  }) =>
    fetch('/api/artifacts/process-pcap', {
      method: 'POST',
      headers: JSON_HEADERS,
      body: JSON.stringify(body),
    }).then(handle<Record<string, unknown>>),
  uploadArtifact: async (kind: string, file: File) => {
    const fd = new FormData()
    fd.append('kind', kind)
    fd.append('file', file)
    return fetch('/api/artifacts/upload', { method: 'POST', body: fd }).then(
      handle<Record<string, unknown>>,
    )
  },
  /** Upload PCAP / PCAPNG / JSON capture; server converts PCAPs to Val windows. */
  uploadCapture: async (file: File) => {
    const fd = new FormData()
    fd.append('kind', 'capture')
    fd.append('file', file)
    return fetch('/api/artifacts/upload', { method: 'POST', body: fd }).then(
      handle<{
        ok?: boolean
        artifact?: { id?: string; name?: string; path?: string; meta?: Record<string, unknown> }
        log_artifact_id?: string
        windows?: number
        path?: string
        converted_from_pcap?: boolean
      }>,
    )
  },
  getChatStarters: () =>
    fetch('/api/chat/starters').then(
      handle<{ items: string[]; count: number; source?: string }>,
    ),
  interruptChat: (runId: string) =>
    fetch(`/api/chat/interrupt?run_id=${encodeURIComponent(runId)}`, {
      method: 'POST',
    }).then(handle<Record<string, unknown>>),
  postChatStream: async function* (
    body: {
      message: string
      run_id?: string
      new_run?: boolean
      attachments?: {
        log_artifact_id: string
        name?: string
        windows?: number
        path?: string
        converted_from_pcap?: boolean
      }[]
    },
    signal?: AbortSignal,
  ): AsyncGenerator<ChatStreamEvent, void, unknown> {
    const res = await fetch('/api/chat/stream', {
      method: 'POST',
      headers: JSON_HEADERS,
      body: JSON.stringify(body),
      signal,
    })
    if (!res.ok) {
      const text = await res.text().catch(() => res.statusText)
      throw new Error(`${res.status}: ${text}`)
    }
    if (!res.body) throw new Error('No response body for chat stream')
    const reader = res.body.getReader()
    const decoder = new TextDecoder()
    let buf = ''
    while (true) {
      const { done, value } = await reader.read()
      if (done) break
      buf += decoder.decode(value, { stream: true })
      const parts = buf.split('\n')
      buf = parts.pop() || ''
      for (const line of parts) {
        const trimmed = line.trim()
        if (!trimmed.startsWith('data:')) continue
        const raw = trimmed.slice(5).trim()
        if (!raw || raw === '[DONE]') continue
        try {
          const ev = JSON.parse(raw) as Record<string, unknown>
          const type = String(ev.type || '')
          if (type === 'token') yield { type: 'token', delta: String(ev.delta || '') }
          else if (type === 'status') yield { type: 'status', status: String(ev.status || 'working') }
          else if (type === 'activity') yield { type: 'activity', line: String(ev.line || '') }
          else if (type === 'latency') yield { type: 'latency', ttft_ms: ev.ttft_ms as number }
          else if (type === 'artifacts')
            yield {
              type: 'artifacts',
              artifacts: (ev.artifacts as Record<string, unknown>) || {},
            }
          else if (type === 'done')
            yield { type: 'done', result: (ev.result as Record<string, unknown>) || {} }
          else if (type === 'error') yield { type: 'error', error: String(ev.error || 'error') }
        } catch {
          /* ignore */
        }
      }
    }
  },
}
