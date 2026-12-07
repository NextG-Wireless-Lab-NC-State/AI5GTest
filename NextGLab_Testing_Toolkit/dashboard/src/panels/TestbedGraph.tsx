import { useMemo } from 'react'
import {
  ReactFlow,
  Background,
  Controls,
  Handle,
  Position,
  type Node,
  type Edge,
} from '@xyflow/react'
import '@xyflow/react/dist/style.css'
import { useStore } from '../store'

const NODE_META: { id: string; label: string; x: number; y: number }[] = [
  { id: 'faiss', label: 'FAISS', x: 20, y: 40 },
  { id: 'gen', label: 'Gen-LLM', x: 220, y: 40 },
  { id: 'val', label: 'Val-LLM', x: 380, y: 40 },
  { id: 'generator', label: 'Generate', x: 120, y: 140 },
  { id: 'library', label: 'Test Library', x: 20, y: 250 },
  { id: 'logs', label: 'Log Store', x: 220, y: 250 },
  { id: 'validator', label: 'Validate', x: 120, y: 360 },
  { id: 'debugger', label: 'Debug', x: 20, y: 470 },
  { id: 'autofix', label: 'AutoFix', x: 220, y: 470 },
  { id: 'sut', label: 'System Under Test', x: 320, y: 580 },
  { id: 'agent', label: 'Agent', x: 480, y: 250 },
]

const STATUS_COLOR: Record<string, string> = {
  ok: '#34d399',
  degraded: '#fbbf24',
  down: '#f87171',
  unknown: '#64748b',
}

function HealthNode({
  data,
}: {
  data: { label: string; status: string; detail?: string }
}) {
  const color = STATUS_COLOR[data.status] || STATUS_COLOR.unknown
  return (
    <div
      className="rounded border bg-console-bg px-2.5 py-1.5 font-mono text-[10px] text-slate-200 min-w-[110px]"
      style={{ borderColor: color, boxShadow: `0 0 10px ${color}22` }}
    >
      <Handle type="target" position={Position.Top} className="!bg-slate-500 !w-1.5 !h-1.5" />
      <div className="text-[8px] uppercase tracking-wider" style={{ color }}>
        {data.status}
      </div>
      <div className="font-semibold text-[11px]">{data.label}</div>
      {data.detail && (
        <div className="mt-0.5 text-[8px] text-slate-500 truncate max-w-[140px]">{data.detail}</div>
      )}
      <Handle type="source" position={Position.Bottom} className="!bg-slate-500 !w-1.5 !h-1.5" />
    </div>
  )
}

const nodeTypes = { health: HealthNode }

export function TestbedGraph() {
  const testbed = useStore((s) => s.testbed)
  const nodesMap = testbed?.nodes || {}

  const { nodes, edges } = useMemo(() => {
    const nodes: Node[] = NODE_META.map((n) => ({
      id: n.id,
      type: 'health',
      position: { x: n.x, y: n.y },
      data: {
        label: n.label,
        status: nodesMap[n.id]?.status || 'unknown',
        detail: nodesMap[n.id]?.detail || '',
      },
      sourcePosition: Position.Bottom,
      targetPosition: Position.Top,
    }))

    const edgeList: Edge[] = [
      { id: 'e1', source: 'faiss', target: 'generator', animated: true },
      { id: 'e2', source: 'gen', target: 'generator' },
      { id: 'e3', source: 'generator', target: 'library' },
      { id: 'e4', source: 'library', target: 'validator' },
      { id: 'e5', source: 'logs', target: 'validator' },
      { id: 'e6', source: 'val', target: 'validator' },
      { id: 'e7', source: 'validator', target: 'debugger', animated: true },
      { id: 'e8', source: 'debugger', target: 'autofix' },
      { id: 'e9', source: 'autofix', target: 'library' },
      { id: 'e10', source: 'debugger', target: 'sut', animated: true },
      { id: 'e11', source: 'autofix', target: 'sut' },
      { id: 'e12', source: 'agent', target: 'generator', style: { stroke: '#0ea5e9' } },
      { id: 'e13', source: 'agent', target: 'validator', style: { stroke: '#0ea5e9' } },
      { id: 'e14', source: 'agent', target: 'autofix', style: { stroke: '#0ea5e9' } },
      { id: 'e15', source: 'agent', target: 'sut', style: { stroke: '#0ea5e9' } },
      { id: 'e16', source: 'val', target: 'debugger' },
    ]
    return { nodes, edges: edgeList }
  }, [nodesMap])

  return (
    <div className="h-full w-full bg-[#0b0f14]">
      <ReactFlow
        nodes={nodes}
        edges={edges}
        nodeTypes={nodeTypes}
        fitView
        proOptions={{ hideAttribution: true }}
        nodesDraggable={false}
        nodesConnectable={false}
        elementsSelectable={false}
        minZoom={0.5}
        maxZoom={1.4}
      >
        <Background color="#1e2936" gap={18} />
        <Controls showInteractive={false} className="!bg-console-panel !border-console-border" />
      </ReactFlow>
    </div>
  )
}
