/** Compact SVG scatter: x = log window, y = step (AI5GTest-Demo chart). */

export function ProgressChart({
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
          <line key={`g${s}`} x1={pad} x2={w - pad} y1={y} y2={y} stroke="#1e2936" strokeWidth={1} />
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
