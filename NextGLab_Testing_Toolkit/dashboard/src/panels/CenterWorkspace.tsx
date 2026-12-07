import { useStore, type WorkspaceTab } from '../store'
import { ActiveRun } from './ActiveRun'
import { LiveTrace } from './LiveTrace'
import { Library } from './Library'
import { LlmSettings } from './LlmSettings'
import { SutPanel } from './SutPanel'
import { ValDebugLogs } from './ValDebugLogs'

const TABS: { id: WorkspaceTab; label: string }[] = [
  { id: 'library', label: 'Library' },
  { id: 'run', label: 'Active Run' },
  { id: 'trace', label: 'Live Trace' },
  { id: 'logs', label: 'Val/Debug Logs' },
  { id: 'sut', label: 'SUT' },
  { id: 'settings', label: 'Settings' },
]

export function CenterWorkspace() {
  const { workspaceTab, set } = useStore()
  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="flex flex-wrap border-b border-console-border bg-console-panel">
        {TABS.map((t) => (
          <button
            key={t.id}
            className={`px-3 py-2 text-xs font-semibold uppercase tracking-wide ${
              workspaceTab === t.id
                ? 'text-sky-300 border-b-2 border-sky-400'
                : 'text-slate-500 hover:text-slate-300'
            }`}
            onClick={() => set({ workspaceTab: t.id })}
          >
            {t.label}
          </button>
        ))}
      </div>
      <div className="min-h-0 flex-1 overflow-hidden">
        {workspaceTab === 'library' && <Library />}
        {workspaceTab === 'run' && <ActiveRun />}
        {workspaceTab === 'trace' && <LiveTrace />}
        {workspaceTab === 'logs' && <ValDebugLogs />}
        {workspaceTab === 'sut' && <SutPanel />}
        {workspaceTab === 'settings' && <LlmSettings />}
      </div>
    </div>
  )
}
