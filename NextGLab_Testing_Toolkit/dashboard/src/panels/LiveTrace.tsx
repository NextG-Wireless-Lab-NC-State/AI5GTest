import { useMemo } from 'react'
import { parseProcedure } from '../procedure'
import { useStore } from '../store'

function parseSteps(text: string): string[] {
  return text
    .split('\n')
    .map((l) => l.trim())
    .filter(Boolean)
    .map((l) => {
      const m = l.match(/^\s*\d+[\.\)\-:]\s*(.+)$/)
      return m ? m[1].trim() : l
    })
}

/** Compact SVG scatter: x = log window, y = step (AI5GTest-Demo chart metaphor). */
function ProgressChart({
  points,
  stepsTotal,
  logsHint,
}: {
  points: { step: number; log_index: number; label: string }[]
  stepsTotal: number
  logsHint: number
}) {
  const w = 420
  const h = 220
  const pad = 28
  const maxX = Math.max(logsHint - 1, ...points.map((p) => p.log_index), 1)
  const maxY = Math.max(stepsTotal, ...points.map((p) => p.step), 1)
  const xScale = (i: number) => pad + (i / maxX) * (w - pad * 2)
  const yScale = (s: number) => h - pad - ((s - 1) / Math.max(maxY - 1, 1)) * (h - pad * 2)

  return (
    <svg viewBox={`0 0 ${w} ${h}`} className="w-full max-w-xl rounded border border-console-border bg-[#0b0f14]">
      <text x={pad} y={14} className="fill-slate-500" fontSize={9}>
        step ↑
      </text>
      <text x={w - pad - 40} y={h - 8} className="fill-slate-500" fontSize={9}>
        log window →
      </text>
      {[...Array(maxY)].map((_, i) => {
        const s = i + 1
        const y = yScale(s)
        return (
          <line
            key={`g${s}`}
            x1={pad}
            x2={w - pad}
            y1={y}
            y2={y}
            stroke="#1e2936"
            strokeWidth={1}
          />
        )
      })}
      {points.map((p, idx) => {
        const yes = p.label.toUpperCase() === 'YES'
        return (
          <circle
            key={idx}
            cx={xScale(p.log_index)}
            cy={yScale(p.step)}
            r={yes ? 5 : 3.5}
            fill={yes ? '#34d399' : '#f87171'}
            opacity={0.9}
          >
            <title>{`step ${p.step} · log ${p.log_index + 1} · ${p.label}`}</title>
          </circle>
        )
      })}
    </svg>
  )
}

export function LiveTrace() {
  const {
    stepsText,
    draftSteps,
    valResults,
    anomalies,
    docs,
    logFileName,
    validationId,
    runStage,
    activeCaseId,
    testcases,
    valLiveRunning,
    valStatusText,
    valLivePoints,
    valLastExplanation,
    finalizeDraftSteps,
  } = useStore()

  const steps = useMemo(() => parseSteps(stepsText), [stepsText])
  const hops = useMemo(() => parseProcedure(steps), [steps])
  const active = testcases.find((t) => t.id === activeCaseId)
  const stepsTotal = Math.max(steps.length, draftSteps.length, 1)
  const logsHint = Math.max(
    ...valLivePoints.map((p) => p.log_index + 1),
    valResults.length ? Math.max(...valResults.map((r) => Number(r.log_window ?? 0) + 1)) : 1,
    1,
  )

  function stepState(n: number): 'obtained' | 'pending' | 'missed' {
    if (anomalies.some((a) => Number(a.step) === n)) return 'missed'
    const yes = valResults.some(
      (r) => Number(r.step) === n && String(r.label).toUpperCase() === 'YES',
    )
    if (yes) return 'obtained'
    const miss = valResults.some(
      (r) => Number(r.step) === n && String(r.label).toUpperCase() === 'NOT FOUND',
    )
    if (miss) return 'missed'
    return 'pending'
  }

  return (
    <div className="h-full overflow-y-auto p-3 space-y-4">
      <div>
        <div className="text-sm font-semibold text-slate-200">Live trace</div>
        <div className="text-xs text-slate-500">
          Watch Gen chunks and Val-LLM progress as each log window is scored against the next
          expected hop — same live loop as AI5GTest-Demo.
        </div>
      </div>

      <div className="flex flex-wrap gap-2 text-[11px] font-mono text-slate-500">
        <span className="chip">{active?.title || 'no case'}</span>
        <span className="chip">stage={runStage}</span>
        <span className={`chip ${valLiveRunning ? 'text-sky-300 border-sky-500/40' : ''}`}>
          {valLiveRunning ? 'Val running…' : valStatusText || 'idle'}
        </span>
        <span className="chip">logs={logFileName || '—'}</span>
        <span className="chip">val={validationId ? validationId.slice(0, 8) : '—'}</span>
      </div>

      {draftSteps.length > 0 && (
        <section className="rounded border border-amber-500/30 bg-amber-950/20 p-3 space-y-2">
          <div className="text-xs font-semibold text-amber-200">
            Draft procedure ({draftSteps.length} steps) — not finalized
          </div>
          <ol className="list-decimal pl-4 text-[11px] text-slate-300 space-y-1 max-h-36 overflow-auto">
            {draftSteps.map((s, i) => (
              <li key={i}>{s}</li>
            ))}
          </ol>
          <button className="btn text-xs" onClick={() => finalizeDraftSteps()}>
            Finalize procedure
          </button>
        </section>
      )}

      {docs.length > 0 && (
        <section>
          <div className="text-xs font-semibold uppercase tracking-wider text-slate-500 mb-1">
            Retrieved chunks ({docs.length})
          </div>
          <div className="max-h-40 overflow-auto space-y-2">
            {docs.map((d) => (
              <div
                key={d.rank}
                className="rounded border border-console-border bg-console-bg px-2 py-1.5 text-[10px]"
              >
                <div className="font-mono text-slate-500">
                  #{d.rank} · score {d.score.toFixed(3)} · {d.source}
                </div>
                <pre className="mt-0.5 whitespace-pre-wrap text-slate-400">{d.content.slice(0, 500)}</pre>
              </div>
            ))}
          </div>
        </section>
      )}

      <div className="grid gap-3 lg:grid-cols-2">
        <section>
          <div className="text-xs font-semibold uppercase tracking-wider text-slate-500 mb-2">
            Procedural steps
          </div>
          <div className="space-y-1.5 max-h-72 overflow-auto">
            {(steps.length ? steps : draftSteps).map((s, i) => {
              const n = i + 1
              const st = steps.length ? stepState(n) : 'pending'
              const color =
                st === 'obtained'
                  ? 'border-status-ok/40 text-status-ok'
                  : st === 'missed'
                    ? 'border-status-err/40 text-status-err'
                    : 'border-console-border text-slate-400'
              return (
                <div key={n} className={`rounded border ${color} bg-console-bg px-2 py-1.5 text-[11px]`}>
                  <div className="font-semibold">
                    {st === 'obtained' ? '✓' : st === 'missed' ? '✗' : '○'} Step {n}
                    {st === 'obtained' ? ': Obtained' : st === 'missed' ? ': Missed' : ': Pending'}
                  </div>
                  <div className="mt-0.5 text-slate-400">{s}</div>
                  {hops[i] && (
                    <div className="mt-0.5 font-mono text-[10px] text-slate-500">
                      {hops[i].from} → {hops[i].message} → {hops[i].to}
                    </div>
                  )}
                </div>
              )
            })}
            {!steps.length && !draftSteps.length && (
              <p className="text-xs text-slate-600">
                Open a library case or Gen-LLM a draft — steps appear here and update live during Val.
              </p>
            )}
          </div>
        </section>

        <section className="space-y-2">
          <div className="text-xs font-semibold uppercase tracking-wider text-slate-500">
            Val progress chart
          </div>
          <ProgressChart
            points={valLivePoints}
            stepsTotal={stepsTotal}
            logsHint={logsHint}
          />
          <div className="rounded border border-console-border bg-console-bg p-2 min-h-[72px]">
            <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-500 mb-1">
              Current explanation
            </div>
            <p className="text-[11px] text-slate-300 whitespace-pre-wrap">
              {valStatusText || 'Waiting to start validation…'}
            </p>
            {valLastExplanation && (
              <pre className="mt-2 max-h-28 overflow-auto text-[10px] text-slate-500 whitespace-pre-wrap">
                {valLastExplanation}
              </pre>
            )}
          </div>
        </section>
      </div>
    </div>
  )
}
