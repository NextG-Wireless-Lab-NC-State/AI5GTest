import { useEffect, useState } from 'react'
import { Loader2 } from 'lucide-react'
import { api } from '../api'
import { useStore } from '../store'

type RoleForm = {
  model: string
  api_base: string
  api_key: string
  temperature: string
  top_p: string
  max_tokens: string
}

const emptyRole = (): RoleForm => ({
  model: '',
  api_base: '',
  api_key: '',
  temperature: '',
  top_p: '',
  max_tokens: '',
})

function roleFromSettings(r: Record<string, unknown> | undefined): RoleForm {
  return {
    model: String(r?.model || ''),
    api_base: String(r?.api_base || ''),
    api_key: '',
    temperature: r?.temperature != null && r.temperature !== '' ? String(r.temperature) : '',
    top_p: r?.top_p != null && r.top_p !== '' ? String(r.top_p) : '',
    max_tokens: r?.max_tokens != null && r.max_tokens !== '' ? String(r.max_tokens) : '',
  }
}

function rolePayload(form: RoleForm) {
  const out: Record<string, unknown> = {}
  if (form.model.trim()) out.model = form.model.trim()
  if (form.api_base.trim()) out.api_base = form.api_base.trim()
  if (form.api_key.trim()) out.api_key = form.api_key.trim()
  if (form.temperature !== '') out.temperature = Number(form.temperature)
  if (form.top_p !== '') out.top_p = Number(form.top_p)
  if (form.max_tokens !== '') out.max_tokens = Number(form.max_tokens)
  return out
}

function RoleEditor({
  title,
  hint,
  form,
  onChange,
  keySet,
  keyMasked,
}: {
  title: string
  hint: string
  form: RoleForm
  onChange: (next: RoleForm) => void
  keySet?: boolean
  keyMasked?: string | null
}) {
  return (
    <div className="rounded border border-console-border bg-console-bg p-2 space-y-2">
      <div>
        <div className="text-xs font-semibold text-slate-300">{title}</div>
        <div className="text-[10px] text-slate-600">{hint}</div>
      </div>
      <label className="block space-y-1 text-xs text-slate-500">
        Model
        <input
          className="input"
          value={form.model}
          onChange={(e) => onChange({ ...form, model: e.target.value })}
          placeholder="provider/model-id"
        />
      </label>
      <label className="block space-y-1 text-xs text-slate-500">
        API base
        <input
          className="input"
          value={form.api_base}
          onChange={(e) => onChange({ ...form, api_base: e.target.value })}
          placeholder="https://…/v1"
        />
      </label>
      <label className="block space-y-1 text-xs text-slate-500">
        API key {keySet ? `(on file: ${keyMasked || '********'})` : '(optional)'}
        <input
          className="input"
          type="password"
          value={form.api_key}
          onChange={(e) => onChange({ ...form, api_key: e.target.value })}
          placeholder={keySet ? 'leave blank to keep' : ''}
        />
      </label>
      <div className="grid grid-cols-3 gap-2">
        <label className="block space-y-1 text-xs text-slate-500">
          Temp
          <input
            className="input"
            value={form.temperature}
            onChange={(e) => onChange({ ...form, temperature: e.target.value })}
            placeholder="0.2"
          />
        </label>
        <label className="block space-y-1 text-xs text-slate-500">
          Top P
          <input
            className="input"
            value={form.top_p}
            onChange={(e) => onChange({ ...form, top_p: e.target.value })}
            placeholder="0.7"
          />
        </label>
        <label className="block space-y-1 text-xs text-slate-500">
          Max tok
          <input
            className="input"
            value={form.max_tokens}
            onChange={(e) => onChange({ ...form, max_tokens: e.target.value })}
            placeholder="4000"
          />
        </label>
      </div>
    </div>
  )
}

export function LlmSettings() {
  const { llmSettings, faissSettings, set, pushActivity, apiOnline } = useStore()
  const [section, setSection] = useState<'llm' | 'faiss'>('llm')

  const [model, setModel] = useState('')
  const [apiBase, setApiBase] = useState('')
  const [apiKey, setApiKey] = useState('')
  const [temperature, setTemperature] = useState(0.2)
  const [topP, setTopP] = useState(0.7)
  const [maxTokens, setMaxTokens] = useState(4000)
  const [useShared, setUseShared] = useState(true)
  const [gen, setGen] = useState<RoleForm>(emptyRole())
  const [val, setVal] = useState<RoleForm>(emptyRole())
  const [agent, setAgent] = useState<RoleForm>(emptyRole())
  const [savingLlm, setSavingLlm] = useState(false)

  const [hfRepo, setHfRepo] = useState('')
  const [embedding, setEmbedding] = useState('')
  const [reranker, setReranker] = useState('')
  const [retrieveK, setRetrieveK] = useState(100)
  const [device, setDevice] = useState('cpu')
  const [faissMeta, setFaissMeta] = useState<Record<string, unknown> | null>(null)
  const [savingFaiss, setSavingFaiss] = useState(false)
  const [loadingFaiss, setLoadingFaiss] = useState(false)

  useEffect(() => {
    if (!llmSettings) return
    setModel(llmSettings.model || '')
    setApiBase(llmSettings.api_base || '')
    setTemperature(llmSettings.temperature ?? 0.2)
    setTopP(llmSettings.top_p ?? 0.7)
    setMaxTokens(llmSettings.max_tokens ?? 4000)
    setUseShared(Boolean((llmSettings as any).use_shared_for_all ?? true))
    setGen(roleFromSettings(llmSettings.generator as any))
    setVal(roleFromSettings(llmSettings.validator as any))
    setAgent(roleFromSettings((llmSettings as any).agent))
  }, [llmSettings])

  useEffect(() => {
    const apply = (r: Record<string, unknown>) => {
      setFaissMeta(r)
      setHfRepo(String(r.hf_repo || ''))
      setEmbedding(String(r.embedding_model || ''))
      setReranker(String(r.reranker_model || ''))
      setRetrieveK(Number(r.retrieve_k || 100))
      setDevice(String(r.device || 'cpu'))
    }
    if (faissSettings) {
      apply(faissSettings as unknown as Record<string, unknown>)
      return
    }
    api
      .getFaissSettings()
      .then((r) => {
        apply(r)
        set({ faissSettings: r as any })
      })
      .catch(() => setFaissMeta(null))
  }, [faissSettings, set])

  async function saveLlm() {
    setSavingLlm(true)
    try {
      const res = await api.putLlmSettings({
        model,
        api_base: apiBase || null,
        api_key: apiKey || null,
        temperature,
        top_p: topP,
        max_tokens: maxTokens,
        use_shared_for_all: useShared,
        generator: useShared ? {} : rolePayload(gen),
        validator: useShared ? {} : rolePayload(val),
        agent: useShared ? {} : rolePayload(agent),
        fixer: {},
      })
      set({ llmSettings: res.settings as any, apiOnline: true })
      setApiKey('')
      setGen((g) => ({ ...g, api_key: '' }))
      setVal((v) => ({ ...v, api_key: '' }))
      setAgent((a) => ({ ...a, api_key: '' }))
      const eff = (res.settings as any)?.effective || {}
      pushActivity(
        useShared
          ? `LLM saved · shared ${model || '—'}`
          : `LLM saved · Gen/Val/Agent configured independently`,
      )
      if (!useShared) {
        pushActivity(`effective Gen=${eff.gen || '—'} Val=${eff.val || '—'} Agent=${eff.agent || '—'}`)
      }
    } catch (e: any) {
      pushActivity(`LLM save failed: ${e?.message || e}`)
      alert(e?.message || e)
    } finally {
      setSavingLlm(false)
    }
  }

  async function saveFaiss() {
    setSavingFaiss(true)
    try {
      const res = await api.putFaissSettings({
        hf_repo: hfRepo,
        embedding_model: embedding,
        reranker_model: reranker,
        retrieve_k: retrieveK,
        device,
      })
      setFaissMeta(res.settings as any)
      set({ faissSettings: res.settings as any })
      pushActivity(`FAISS settings saved · device=${device}`)
    } catch (e: any) {
      pushActivity(`FAISS save failed: ${e?.message || e}`)
      alert(e?.message || e)
    } finally {
      setSavingFaiss(false)
    }
  }

  async function loadFaiss() {
    setLoadingFaiss(true)
    try {
      await api.postGenLoad({
        device,
        hf_repo: hfRepo || undefined,
        embedding_model: embedding || undefined,
        reranker_model: reranker || undefined,
        retrieve_k: retrieveK || undefined,
      })
      const r = await api.getFaissSettings()
      setFaissMeta(r)
      set({ faissSettings: r as any })
      pushActivity(`FAISS load: ${r.ready ? 'ready' : r.detail || 'done'} · device=${device}`)
    } catch (e: any) {
      pushActivity(`FAISS load failed: ${e?.message || e}`)
      alert(e?.message || e)
    } finally {
      setLoadingFaiss(false)
    }
  }

  const canSaveShared = Boolean(model.trim())
  const canSaveSplit = Boolean(
    gen.model.trim() || val.model.trim() || agent.model.trim() || model.trim(),
  )

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="flex border-b border-console-border bg-console-panel">
        {(
          [
            ['llm', 'LLM settings'],
            ['faiss', 'FAISS settings'],
          ] as const
        ).map(([id, label]) => (
          <button
            key={id}
            className={`px-3 py-2 text-xs font-semibold uppercase tracking-wide ${
              section === id
                ? 'text-sky-300 border-b-2 border-sky-400'
                : 'text-slate-500 hover:text-slate-300'
            }`}
            onClick={() => setSection(id)}
          >
            {label}
          </button>
        ))}
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto p-3 space-y-3">
        {section === 'llm' && (
          <>
            <div className="text-xs text-slate-500">
              Shared gateway for Gen, Val, and Agent — or configure each fully yourself.
              {!apiOnline && ' · API offline'}
            </div>

            <label className="flex items-center gap-2 text-xs text-slate-300">
              <input
                type="checkbox"
                checked={useShared}
                onChange={(e) => setUseShared(e.target.checked)}
              />
              Use one shared model / API for Gen, Val, and Agent
            </label>

            {useShared ? (
              <div className="space-y-2">
                {llmSettings?.api_key_set && (
                  <div className="text-xs text-slate-500">
                    API key on file:{' '}
                    <span className="font-mono text-sky-400">{llmSettings.api_key_masked}</span>
                  </div>
                )}
                <label className="block space-y-1 text-xs text-slate-500">
                  Shared model
                  <input
                    className="input"
                    value={model}
                    onChange={(e) => setModel(e.target.value)}
                    placeholder="provider/model-id"
                  />
                </label>
                <label className="block space-y-1 text-xs text-slate-500">
                  API base
                  <input
                    className="input"
                    value={apiBase}
                    onChange={(e) => setApiBase(e.target.value)}
                    placeholder="https://…/v1"
                  />
                </label>
                <label className="block space-y-1 text-xs text-slate-500">
                  API key (leave blank to keep)
                  <input
                    className="input"
                    type="password"
                    value={apiKey}
                    onChange={(e) => setApiKey(e.target.value)}
                  />
                </label>
                <div className="grid grid-cols-3 gap-2">
                  <label className="block space-y-1 text-xs text-slate-500">
                    Temperature
                    <input
                      className="input"
                      type="number"
                      step="0.05"
                      min={0}
                      max={2}
                      value={temperature}
                      onChange={(e) => setTemperature(Number(e.target.value))}
                    />
                  </label>
                  <label className="block space-y-1 text-xs text-slate-500">
                    Top P
                    <input
                      className="input"
                      type="number"
                      step="0.05"
                      min={0}
                      max={1}
                      value={topP}
                      onChange={(e) => setTopP(Number(e.target.value))}
                    />
                  </label>
                  <label className="block space-y-1 text-xs text-slate-500">
                    Max tokens
                    <input
                      className="input"
                      type="number"
                      step={100}
                      min={256}
                      value={maxTokens}
                      onChange={(e) => setMaxTokens(Number(e.target.value))}
                    />
                  </label>
                </div>
              </div>
            ) : (
              <div className="space-y-3">
                <p className="text-[11px] text-slate-500">
                  Each role has its own model, API base, key, and sampling. Optional shared fields
                  below are fallbacks only when a role field is blank.
                </p>
                <details className="rounded border border-console-border bg-console-bg p-2">
                  <summary className="cursor-pointer text-xs text-slate-500">
                    Optional shared fallbacks
                  </summary>
                  <div className="mt-2 space-y-2">
                    <input
                      className="input"
                      value={model}
                      onChange={(e) => setModel(e.target.value)}
                      placeholder="fallback model"
                    />
                    <input
                      className="input"
                      value={apiBase}
                      onChange={(e) => setApiBase(e.target.value)}
                      placeholder="fallback API base"
                    />
                    <input
                      className="input"
                      type="password"
                      value={apiKey}
                      onChange={(e) => setApiKey(e.target.value)}
                      placeholder="fallback API key"
                    />
                  </div>
                </details>
                <RoleEditor
                  title="Gen-LLM"
                  hint="New test cases only (not in library)"
                  form={gen}
                  onChange={setGen}
                  keySet={Boolean((llmSettings?.generator as any)?.api_key_set)}
                  keyMasked={(llmSettings?.generator as any)?.api_key_masked}
                />
                <RoleEditor
                  title="Val-LLM"
                  hint="Validation + Debug"
                  form={val}
                  onChange={setVal}
                  keySet={Boolean((llmSettings?.validator as any)?.api_key_set)}
                  keyMasked={(llmSettings?.validator as any)?.api_key_masked}
                />
                <RoleEditor
                  title="Agent"
                  hint="OpenCode conversational agent"
                  form={agent}
                  onChange={setAgent}
                  keySet={Boolean((llmSettings as any)?.agent?.api_key_set)}
                  keyMasked={(llmSettings as any)?.agent?.api_key_masked}
                />
              </div>
            )}

            <button
              className="btn w-full"
              onClick={saveLlm}
              disabled={savingLlm || (useShared ? !canSaveShared : !canSaveSplit)}
            >
              {savingLlm ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
              Save LLM settings
            </button>
          </>
        )}

        {section === 'faiss' && (
          <>
            <div className="text-xs text-slate-500">
              Specs index + encoder/reranker. Device is where embeddings/FAISS run (cpu / cuda / mps).
            </div>
            {faissMeta && (
              <div className="font-mono text-[10px] text-slate-500">
                status={String(faissMeta.status)} · {String(faissMeta.detail || '')}
                <br />
                dir={String(faissMeta.faiss_dir || '')}
              </div>
            )}
            <label className="block space-y-1 text-xs text-slate-500">
              Device
              <select
                className="input"
                value={device}
                onChange={(e) => setDevice(e.target.value)}
              >
                <option value="cpu">cpu</option>
                <option value="cuda">cuda</option>
                <option value="cuda:0">cuda:0</option>
                <option value="mps">mps</option>
              </select>
            </label>
            <label className="block space-y-1 text-xs text-slate-500">
              HF FAISS repo
              <input className="input" value={hfRepo} onChange={(e) => setHfRepo(e.target.value)} />
            </label>
            <label className="block space-y-1 text-xs text-slate-500">
              Embedding model
              <input
                className="input"
                value={embedding}
                onChange={(e) => setEmbedding(e.target.value)}
              />
            </label>
            <label className="block space-y-1 text-xs text-slate-500">
              Reranker model
              <input
                className="input"
                value={reranker}
                onChange={(e) => setReranker(e.target.value)}
              />
            </label>
            <label className="block space-y-1 text-xs text-slate-500">
              Retrieve K
              <input
                className="input"
                type="number"
                min={1}
                value={retrieveK}
                onChange={(e) => setRetrieveK(Number(e.target.value))}
              />
            </label>
            <div className="grid grid-cols-2 gap-2">
              <button
                className="btn"
                onClick={saveFaiss}
                disabled={savingFaiss || !hfRepo.trim() || !embedding.trim() || !reranker.trim()}
              >
                {savingFaiss ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
                Save FAISS
              </button>
              <button className="btn-ghost" onClick={loadFaiss} disabled={loadingFaiss}>
                {loadingFaiss ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
                Load index
              </button>
            </div>
          </>
        )}
      </div>
    </div>
  )
}
