import { create } from 'zustand'
import type { TestCase } from './types'

export type ChatMsg = {
  id: string
  role: 'user' | 'assistant' | 'system'
  content: string
  options?: string[]
  activity?: string[]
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

/** FAISS / encoder settings (device lives here, not under LLM). */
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

export type TestbedNode = { status: string; detail: string }

export type ProposedFix = {
  step: number
  original: string
  proposed: string
  rationale: string
}

/** One Val-LLM compare point for the live progress chart (demo-style). */
export type ValLivePoint = {
  step: number
  log_index: number
  label: string
  confidence_score?: number
}

export type WorkspaceTab = 'library' | 'run' | 'trace' | 'logs' | 'sut' | 'settings'

type State = {
  runId: string | null
  messages: ChatMsg[]
  streaming: boolean
  statusLine: string
  checklist: ChecklistItem[]
  planMarkdown: string
  workspaceTab: WorkspaceTab
  testcases: TestCase[]
  activeCaseId: string | null
  apiOnline: boolean
  productName: string
  query: string
  stepsText: string
  /** Draft steps from Gen-LLM before operator finalizes into the procedure. */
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
  testbed: { nodes: Record<string, TestbedNode>; counts?: Record<string, number> } | null
  activity: string[]
  set: (p: Partial<State>) => void
  appendMessage: (m: ChatMsg) => void
  patchLastAssistant: (content: string) => void
  loadCase: (id: string) => void
  pushActivity: (line: string) => void
  finalizeDraftSteps: () => void
  resetValLive: () => void
  appendValLivePoint: (p: ValLivePoint) => void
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
  messages: [],
  streaming: false,
  statusLine: 'idle',
  checklist: [],
  planMarkdown: '',
  workspaceTab: 'library',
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
  testbed: null,
  activity: [],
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
    const stages = defaultStages()
    stages.author = 'done'
    // Library cases already have the procedure — Gen-LLM is not used.
    if (tc.steps.length) {
      stages.generate = 'done'
    }
    set({
      activeCaseId: id,
      query: tc.query,
      stepsText: stepsToText(tc.steps),
      draftSteps: [],
      workspaceTab: 'run',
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
    })
    get().pushActivity(
      tc.steps.length
        ? `Loaded library procedure: ${tc.title} (${tc.steps.length} steps)`
        : `Opened draft case: ${tc.title} — use Gen-LLM to author steps`,
    )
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
      workspaceTab: 'trace',
    })
    get().pushActivity(`Procedure finalized · ${draft.length} steps`)
  },
  resetValLive: () =>
    set({
      valLivePoints: [],
      valStatusText: '',
      valLastExplanation: '',
      valLiveRunning: false,
      valResults: [],
    }),
  appendValLivePoint: (p) =>
    set((s) => ({ valLivePoints: [...s.valLivePoints, p] })),
}))

export { uid, stepsToText, defaultStages }
