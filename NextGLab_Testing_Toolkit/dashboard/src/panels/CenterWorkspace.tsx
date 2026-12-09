import { useStore, type WorkspaceTab } from '../store'
import { Experiment } from './Experiment'
import { FilesPanel } from './FilesPanel'
import { Library } from './Library'
import { LlmSettings } from './LlmSettings'
import { SutPanel } from './SutPanel'

const TABS: { id: WorkspaceTab; label: string }[] = [
  { id: 'library', label: 'Library' },
  { id: 'sut', label: 'SUT' },
  { id: 'files', label: 'Files' },
  { id: 'settings', label: 'Settings' },
]

export function CenterWorkspace() {
  const { workspaceTab, set, experimentOpen, valLiveRunning } = useStore()
  const showExperiment = workspaceTab === 'library' && experimentOpen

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
            onClick={() => {
              if (t.id !== 'library' && valLiveRunning) {
                useStore.getState().pushActivity('Pause or Cancel the live experiment first')
                return
              }
              set({ workspaceTab: t.id })
            }}
          >
            {t.label}
            {t.id === 'library' && showExperiment && valLiveRunning ? ' · live' : ''}
            {t.id === 'library' && showExperiment && !valLiveRunning ? ' · experiment' : ''}
          </button>
        ))}
      </div>
      <div className="relative min-h-0 flex-1 overflow-hidden">
        {workspaceTab === 'library' && (showExperiment ? <Experiment /> : <Library />)}
        {workspaceTab === 'sut' && <SutPanel />}
        {workspaceTab === 'files' && <FilesPanel />}
        {workspaceTab === 'settings' && <LlmSettings />}
      </div>
    </div>
  )
}
