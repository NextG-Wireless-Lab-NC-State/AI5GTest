import { useEffect } from 'react'
import { Panel, PanelGroup, PanelResizeHandle } from 'react-resizable-panels'
import { api } from './api'
import { TopBar } from './panels/TopBar'
import { StackGraph } from './panels/StackGraph'
import { Activity } from './panels/Activity'
import { CenterWorkspace } from './panels/CenterWorkspace'
import { Conversation } from './panels/Conversation'
import type { TestCase } from './types'
import { useStore } from './store'

function ColHandle() {
  return (
    <PanelResizeHandle className="relative w-1.5 bg-console-border/80 data-[resize-handle-active]:bg-sky-500/50">
      <div className="absolute inset-y-0 -left-1 w-3" />
    </PanelResizeHandle>
  )
}

function RowHandle() {
  return (
    <PanelResizeHandle className="relative h-1.5 bg-console-border/80 data-[resize-handle-active]:bg-sky-500/50">
      <div className="absolute inset-x-0 -top-1 h-3" />
    </PanelResizeHandle>
  )
}

function Fill({ children }: { children: React.ReactNode }) {
  return <div className="h-full min-h-0 overflow-hidden">{children}</div>
}

export default function App() {
  const set = useStore((s) => s.set)

  useEffect(() => {
    let alive = true
    const tick = async () => {
      try {
        const health = await api.getHealth()
        if (!alive) return
        set({
          apiOnline: true,
          productName: String(health.product || 'NextGLab Testing Toolkit'),
        })
        const [st, cases, llm, faiss] = await Promise.all([
          api.getStack().catch(() => null),
          api.getTestcases().catch(() => null),
          api.getLlmSettings().catch(() => null),
          api.getFaissSettings().catch(() => null),
        ])
        if (!alive) return
        if (st) {
          set({
            stack: {
              nodes: (st.nodes as any) || {},
              counts: (st.counts as any) || {},
            },
            productName: String(st.product || useStore.getState().productName),
            llmSettings: (llm as any) || (st.llm as any) || useStore.getState().llmSettings,
          })
        }
        if (llm) set({ llmSettings: llm as any })
        if (faiss) set({ faissSettings: faiss as any })
        if (cases?.items) {
          set({ testcases: cases.items as unknown as TestCase[] })
        }
      } catch {
        if (!alive) return
        set({
          apiOnline: false,
          stack: {
            nodes: {
              faiss: { status: 'unknown', detail: 'API offline' },
              specs: { status: 'unknown', detail: 'API offline' },
              gen: { status: 'unknown', detail: 'API offline' },
              val: { status: 'unknown', detail: 'API offline' },
              agent: { status: 'unknown', detail: 'API offline' },
              generator: { status: 'unknown', detail: 'API offline' },
              validator: { status: 'unknown', detail: 'API offline' },
              library: { status: 'unknown', detail: 'API offline' },
              logs: { status: 'unknown', detail: 'API offline' },
              sut: { status: 'unknown', detail: 'API offline' },
            },
          },
        })
      }
    }
    tick()
    const id = setInterval(tick, 5000)
    return () => {
      alive = false
      clearInterval(id)
    }
  }, [set])

  return (
    <div className="flex h-full flex-col bg-console-bg">
      <TopBar />
      <PanelGroup direction="horizontal" className="min-h-0 flex-1">
        <Panel defaultSize={28} minSize={18} className="min-w-0">
          <div className="flex h-full min-h-0 flex-col border-r border-console-border">
            <div className="panel-header text-sky-300/90">Stack</div>
            <PanelGroup direction="vertical" className="min-h-0 flex-1">
              <Panel defaultSize={62} minSize={30}>
                <Fill>
                  <StackGraph />
                </Fill>
              </Panel>
              <RowHandle />
              <Panel defaultSize={38} minSize={18}>
                <div className="flex h-full min-h-0 flex-col">
                  <div className="panel-header">Activity</div>
                  <Fill>
                    <Activity />
                  </Fill>
                </div>
              </Panel>
            </PanelGroup>
          </div>
        </Panel>

        <ColHandle />

        <Panel defaultSize={42} minSize={28} className="min-w-0">
          <div className="flex h-full min-h-0 flex-col border-r border-console-border">
            <div className="panel-header">Workspace</div>
            <div className="min-h-0 flex-1 overflow-hidden">
              <CenterWorkspace />
            </div>
          </div>
        </Panel>

        <ColHandle />

        <Panel defaultSize={30} minSize={22} className="min-w-0">
          <div className="flex h-full min-h-0 flex-col overflow-hidden">
            <Conversation />
          </div>
        </Panel>
      </PanelGroup>
    </div>
  )
}
