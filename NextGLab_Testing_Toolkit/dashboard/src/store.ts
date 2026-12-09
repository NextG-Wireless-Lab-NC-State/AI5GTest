import { create } from 'zustand'
import type { TestCase } from './types'

export type ChatMsg = {
  id: string
  role: 'user' | 'assistant' | 'system'
  content: string
  options?: string[]
  activity?: string[]
  attachments?: { name: string; windows?: number }[]
}

export type RankedDoc = {
  rank: number
  score: number
  content: string
  source: string
}

export type ChecklistItem = {
  id: string
  label: string
  status: string
}

export type RunStage =
  | 'author'
  | 'generate'
  | 'validate'
  | 'debug'
  | 'autofix'
  | 'reverify'

export type LlmSettings = {
  model: string
  api_base: string | null
  api_key_set: boolean
  api_key_masked: string | null
  temperature: number
  top_p: number
  max_tokens: number
  use_shared_for_all?: boolean
  generator: Record<string, unknown>
  validator: Record<string, unknown>
  agent?: Record<string, unknown>
  fixer: Record<string, unknown>
  effective?: { gen?: string; val?: string; agent?: string; fixer?: string }
}

export type FaissSettings = {
  hf_repo: string
  embedding_model: string
  reranker_model: string
  retrieve_k: number
  device: string
  faiss_dir?: string
  status?: string
  detail?: string
  ready?: boolean
  loading?: boolean
}

export type StackNode = { status: string; detail: string }

export type ProposedFix = {
  step: number
  original: string
  proposed: string
  rationale: string
}

export type ValLivePoint = {
  step: number
  log_index: number
  label: string
  confidence_score?: number
}

/** Chart points from a stored run; older runs saved points without log_index, so fall back to results. */
export function livePointsFromRun(
  row: Record<string, unknown>,
  meta: Record<string, unknown>,
): ValLivePoint[] {
  const raw = ((row.val_live_points || meta.val_live_points) as Record<string, unknown>[]) || []
  const pts = raw
    .map((p) => ({
      step: Number(p.step),
      log_index: Number(p.log_index ?? p.log_window),
      label: String(p.label || ''),
      confidence_score: Number(p.confidence_score ?? p.confidence ?? 0),
    }))
    .filter((p) => p.step > 0 && Number.isFinite(p.log_index))
  if (pts.length) return pts
  const results = ((row.val_results || meta.val_results) as Record<string, unknown>[]) || []
  return results
    .filter((r) => r.log_window != null)
    .map((r) => ({
      step: Number(r.step),
      log_index: Number(r.log_window),
      label: String(r.label || ''),
      confidence_score: Number(r.confidence_score || 0),
    }))
}

/** Experiment lifecycle shown in the Experiment block (not a workspace tab). */
export type ExperimentStatus = 'setup' | 'running' | 'paused' | 'stopped' | 'completed' | 'failed'

/** Top-level workspace tabs only — Experiment opens from a library case. */
export type WorkspaceTab = 'library' | 'sut' | 'files' | 'settings'

type State = {
  /** Validation experiment id (case + protocol log). */
  runId: string | null
  /** Agent chat session id (separate from experiments). */
  agentRunId: string | null
  messages: ChatMsg[]
  streaming: boolean
  statusLine: string
  checklist: ChecklistItem[]
  planMarkdown: string
  workspaceTab: WorkspaceTab
  /** When true and on library tab, center shows Experiment for activeCaseId. */
  experimentOpen: boolean
  experimentStatus: ExperimentStatus
  testcases: TestCase[]
  activeCaseId: string | null
  apiOnline: boolean
  productName: string
  query: string
  stepsText: string
  draftSteps: string[]
  docs: RankedDoc[]
  runStage: RunStage
  runStages: Record<RunStage, 'pending' | 'running' | 'done' | 'failed'>
  logFileName: string
  logArtifactId: string | null
  logPath: string
  valResults: Record<string, unknown>[]
  validationId: string | null
  valLiveRunning: boolean
  valStatusText: string
  valLivePoints: ValLivePoint[]
  valLastExplanation: string
  debugMatches: Record<string, unknown>[]
  anomalies: Record<string, unknown>[]
  debugId: string | null
  proposedFixes: ProposedFix[]
  llmSettings: LlmSettings | null
  faissSettings: FaissSettings | null
  stack: { nodes: Record<string, StackNode>; counts?: Record<string, number> } | null
  activity: string[]
  logsDrawerOpen: boolean
  valAbort: AbortController | null
  /** 'pause' | 'cancel' — how the current abort was requested */
  valAbortReason: 'pause' | 'cancel' | null
  set: (p: Partial<State>) => void
  appendMessage: (m: ChatMsg) => void
  patchLastAssistant: (content: string) => void
  /** Open a library case and enter the Experiment block in setup. */
  loadCase: (id: string) => void
  /** Return to library list (closes experiment view). */
  backToLibrary: () => void
  pushActivity: (line: string) => void
  finalizeDraftSteps: () => void
  resetValLive: () => void
  appendValLivePoint: (p: ValLivePoint) => void
  pauseValidation: () => void
  cancelValidation: () => void
  setAgentRunId: (id: string | null) => void
  clearAgentChat: () => void
}

const uid = () => Math.random().toString(36).slice(2)

const defaultStages = (): State['runStages'] => ({
  author: 'pending',
  generate: 'pending',
  validate: 'pending',
  debug: 'pending',
  autofix: 'pending',
  reverify: 'pending',
})

function stepsToText(steps: string[]): string {
  return steps.map((s, i) => `${i + 1}. ${s}`).join('\n')
}

export const useStore = create<State>((set, get) => ({
  runId: localStorage.getItem('nextglab_run_id') || localStorage.getItem('ngl_run_id'),
  agentRunId: localStorage.getItem('nextglab_agent_run_id'),
  messages: [],
  streaming: false,
  statusLine: 'idle',
  checklist: [],
  planMarkdown: '',
  workspaceTab: 'library',
  experimentOpen: false,
  experimentStatus: 'setup',
  testcases: [],
  activeCaseId: null,
  apiOnline: false,
  productName: 'NextGLab Testing Toolkit',
  query: '',
  stepsText: '',
  draftSteps: [],
  docs: [],
  runStage: 'author',
  runStages: defaultStages(),
  logFileName: '',
  logArtifactId: null,
  logPath: '',
  valResults: [],
  validationId: null,
  valLiveRunning: false,
  valStatusText: '',
  valLivePoints: [],
  valLastExplanation: '',
  debugMatches: [],
  anomalies: [],
  debugId: null,
  proposedFixes: [],
  llmSettings: null,
  faissSettings: null,
  stack: null,
  activity: [],
  logsDrawerOpen: false,
  valAbort: null,
  valAbortReason: null,
  set: (p) => set(p),
  appendMessage: (m) => set((s) => ({ messages: [...s.messages, m] })),
  patchLastAssistant: (content) =>
    set((s) => {
      const msgs = [...s.messages]
      for (let i = msgs.length - 1; i >= 0; i--) {
        if (msgs[i].role === 'assistant') {
          msgs[i] = { ...msgs[i], content }
          break
        }
      }
      return { messages: msgs }
    }),
  loadCase: (id) => {
    const tc = get().testcases.find((c) => c.id === id)
    if (!tc) return
    if (get().valLiveRunning) {
      get().pushActivity('Pause or Cancel the live experiment before opening another case')
      return
    }
    const stages = defaultStages()
    stages.author = 'done'
    if (tc.steps.length) stages.generate = 'done'
    set({
      activeCaseId: id,
      query: tc.query,
      stepsText: stepsToText(tc.steps),
      draftSteps: [],
      workspaceTab: 'library',
      experimentOpen: true,
      experimentStatus: 'setup',
      runStage: tc.steps.length ? 'validate' : 'generate',
      runStages: stages,
      valResults: [],
      anomalies: [],
      proposedFixes: [],
      docs: [],
      valLivePoints: [],
      valStatusText: '',
      valLastExplanation: '',
      valLiveRunning: false,
      logsDrawerOpen: false,
      logArtifactId: null,
      logFileName: '',
      logPath: '',
      validationId: null,
      debugId: null,
      runId: null,
    })
    get().pushActivity(
      tc.steps.length
        ? `Experiment setup · ${tc.title} (${tc.steps.length} steps)`
        : `Experiment draft · ${tc.title} — Gen-LLM to author steps`,
    )
  },
  backToLibrary: () => {
    if (get().valLiveRunning) {
      get().pushActivity('Pause or Cancel before leaving the experiment')
      return
    }
    set({
      experimentOpen: false,
      workspaceTab: 'library',
      logsDrawerOpen: false,
    })
  },
  pushActivity: (line) =>
    set((s) => ({
      activity: [`${new Date().toLocaleTimeString()}  ${line}`, ...s.activity].slice(0, 80),
    })),
  finalizeDraftSteps: () => {
    const draft = get().draftSteps
    if (!draft.length) return
    set({
      stepsText: stepsToText(draft),
      draftSteps: [],
      runStage: 'validate',
      runStages: { ...get().runStages, generate: 'done', author: 'done' },
      experimentOpen: true,
      experimentStatus: 'setup',
      workspaceTab: 'library',
    })
    get().pushActivity(`Procedure finalized · ${draft.length} steps — attach a protocol log, then Start`)
  },
  resetValLive: () =>
    set({
      valLivePoints: [],
      valStatusText: '',
      valLastExplanation: '',
      valLiveRunning: false,
      valResults: [],
    }),
  appendValLivePoint: (p) => set((s) => ({ valLivePoints: [...s.valLivePoints, p] })),
  pauseValidation: () => {
    const ac = get().valAbort
    set({ valAbortReason: 'pause' })
    if (ac) {
      try {
        ac.abort()
      } catch {
        /* ignore */
      }
    }
    set({
      valAbort: null,
      valLiveRunning: false,
      experimentStatus: 'paused',
      valStatusText: 'Paused',
      runStages: { ...get().runStages, validate: 'pending' },
    })
    get().pushActivity('Experiment paused — prior experiments unlocked')
  },
  cancelValidation: () => {
    const ac = get().valAbort
    set({ valAbortReason: 'cancel' })
    if (ac) {
      try {
        ac.abort()
      } catch {
        /* ignore */
      }
    }
    set({
      valAbort: null,
      valLiveRunning: false,
      experimentStatus: 'stopped',
      valStatusText: 'Cancelled',
      runStages: { ...get().runStages, validate: 'failed' },
    })
    get().pushActivity('Experiment cancelled')
  },
  setAgentRunId: (id) => {
    if (id) localStorage.setItem('nextglab_agent_run_id', id)
    else localStorage.removeItem('nextglab_agent_run_id')
    set({ agentRunId: id })
  },
  clearAgentChat: () => {
    localStorage.removeItem('nextglab_agent_run_id')
    set({
      agentRunId: null,
      messages: [],
      checklist: [],
      planMarkdown: '',
      statusLine: 'idle',
      streaming: false,
    })
  },
}))

export { uid, stepsToText, defaultStages }
