import { useStore } from '../store'

export function Activity() {
  const activity = useStore((s) => s.activity)
  return (
    <div className="h-full overflow-y-auto px-2 py-2 font-mono text-[11px] text-slate-500 space-y-1">
      {activity.length === 0 && (
        <div className="text-slate-600">Activity from agent runs and workspace actions appears here.</div>
      )}
      {activity.map((line, i) => (
        <div key={`${i}-${line}`} className="border-b border-console-border/40 pb-1">
          {line}
        </div>
      ))}
    </div>
  )
}
