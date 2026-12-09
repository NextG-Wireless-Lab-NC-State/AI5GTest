import { useStore } from '../store'

function Pill({
  label,
  status,
  detail,
}: {
  label: string
  status: string
  detail?: string
}) {
  const color =
    status === 'ok'
      ? 'text-status-ok border-status-ok/30'
      : status === 'degraded'
        ? 'text-status-warn border-status-warn/30'
        : status === 'down'
          ? 'text-status-err border-status-err/30'
          : 'text-slate-500'
  const first = (detail || '').split('·')[0]?.trim()
  const short =
    first && first !== '(unset)' && !first.startsWith('http') && first !== 'not loaded'
      ? first.split('/').pop()
      : status
  return (
    <span className={`chip ${color}`} title={detail || status}>
      {label} · {short || status}
    </span>
  )
}

export function TopBar() {
  const { runId, llmSettings, stack, apiOnline, activeCaseId, productName } = useStore()
  const nodes = stack?.nodes || {}
  const eff = (llmSettings as any)?.effective || {}

  const faiss = nodes.faiss || nodes.specs
  const gen = nodes.gen || nodes.generator
  const val = nodes.val || nodes.validator
  const agent = nodes.agent
  const tools = nodes.agent_tools

  return (
    <header className="flex items-center justify-between gap-3 border-b border-console-border px-4 py-2.5 bg-[linear-gradient(90deg,#070b10_0%,#12181f_50%,#070b10_100%)]">
      <div className="min-w-0">
        <div className="flex items-baseline gap-3">
          <h1 className="text-lg font-bold tracking-tight text-white">
            {productName || 'NextGLab Testing Toolkit'}
          </h1>
          <span className="hidden sm:inline text-xs text-slate-500">FAISS · Gen · Val · Agent</span>
        </div>
        <div className="mt-0.5 flex flex-wrap gap-2 text-[11px] font-mono text-slate-500">
          {runId ? <span>exp={runId.slice(0, 8)}</span> : null}
          <span>case={activeCaseId || '—'}</span>
          <span>api={apiOnline ? 'up' : 'offline'}</span>
        </div>
      </div>
      <div className="flex flex-wrap items-center justify-end gap-1.5">
        <Pill label="FAISS" status={faiss?.status || 'unknown'} detail={faiss?.detail} />
        <Pill
          label="Gen"
          status={gen?.status || 'unknown'}
          detail={gen?.detail || String(eff.gen || '')}
        />
        <Pill
          label="Val"
          status={val?.status || 'unknown'}
          detail={val?.detail || String(eff.val || '')}
        />
        <Pill
          label="Agent"
          status={agent?.status || 'unknown'}
          detail={agent?.detail || String(eff.agent || '')}
        />
        <Pill label="Tools" status={tools?.status || 'unknown'} detail={tools?.detail} />
      </div>
    </header>
  )
}
