import { create } from 'zustand'
import { api } from './api'
import type { Assets, CostSummary, Field, Graph, Project, ProviderInfo, Run, Warning } from './types'

type S = {
  project: Project | null
  assets: Assets
  graph: Graph
  fields: Field[]
  inputs: Record<string, any>
  warnings: Warning[]
  workflowName: string
  hasApi: boolean
  run: Run | null
  providers: ProviderInfo[]
  provider: string
  bound: string
  context: string[]
  toggleContext: (p: string) => void
  previews: Record<string, string>
  openPath: string
  dismissRun: () => void
  openAsset: (path: string) => void
  meta: Record<string, { prompt?: string; model?: string; kind?: string; references?: string[]; node?: string; aspect?: string; size?: string }>
  stitch: boolean
  music: string
  costs: CostSummary | null
  toast: string
  locked: boolean   // visitor without the password: look, don't touch
  setLocked: (v: boolean) => void
  subgraphPath: string | null
  load: (id: string) => Promise<void>
  refreshAssets: () => Promise<void>
  reloadWorkflow: (quiet?: boolean) => Promise<void>
  tidyTick: number
  saveState: 'saved' | 'saving' | 'error'
  savedAt: number
  requestTidy: () => void
  setGraph: (g: Graph, persist?: boolean, history?: boolean) => void
  undo: () => void
  redo: () => void
  canUndo: boolean
  canRedo: boolean
  setInput: (key: string, v: any) => void
  setProvider: (p: string) => void
  setBound: (b: string) => void
  setStitch: (b: boolean) => void
  setMusic: (m: string) => void
  refreshCosts: () => Promise<void>
  setToast: (t: string) => void
  setSubgraph: (id: string | null) => void
  startRun: (approved?: boolean, only?: string[]) => Promise<void>
  runOpts: { text: boolean; pictures: boolean }
  setRunOpts: (o: Partial<{ text: boolean; pictures: boolean }>) => void
  approveRun: () => Promise<void>
  cancelRun: () => Promise<void>
}

let saveTimer: any
let past: Graph[] = [], future: Graph[] = [], lastPush = 0
const HIST = 60
function pushHistory(g: Graph, coalesceMs = 700) {  // typing in a field = one undo step, not one per keystroke
  const now = Date.now()
  if (now - lastPush > coalesceMs) { past.push(g); if (past.length > HIST) past.shift() }
  lastPush = now; future = []
}
let poll: any
/** save the workflow and keep the 'Saved · when' mark in the header up to date */
function persistWorkflow(pid: string, body: any) {
  if (useStudio.getState().locked) return Promise.resolve()   // a visitor's changes stay in their own browser
  useStudio.setState({ saveState: 'saving' })
  return api.saveWorkflow(pid, body).then(() => useStudio.setState({ saveState: 'saved', savedAt: Date.now() }), () => useStudio.setState({ saveState: 'error' }))
}

export const useStudio = create<S>((set, get) => ({
  project: null, assets: { folders: [], files: [] }, graph: { nodes: [], links: [], subgraphs: {} }, fields: [], inputs: {}, warnings: [],
  workflowName: 'Workflow', hasApi: false, run: null, providers: [], provider: 'gemini', bound: '', context: [], toggleContext: (p) => set((st) => ({ context: st.context.includes(p) ? st.context.filter((x) => x !== p) : [...st.context, p] })), previews: {}, openPath: '', dismissRun: () => set({ run: null }), openAsset: (path) => set({ openPath: path }), meta: {}, stitch: true, music: '', costs: null, toast: '', subgraphPath: null, locked: true,
  setLocked: (locked) => {
    if (locked === get().locked) return
    clearTimeout(saveTimer); set({ locked, costs: null, run: null })
    const p = get().project
    if (!locked && p) get().load(p.id)   // start again from the saved version, dropping anything moved while locked
  },
  load: async (id) => {
    try { set({ locked: !(await api.authStatus()).authed }) } catch { set({ locked: true }) }
    const [project, wf, prov] = await Promise.all([api.project(id), api.workflow(id), api.providers()])
    past = []; future = []; lastPush = 0
    set({ canUndo: false, canRedo: false, project, graph: wf.graph, fields: wf.fields, inputs: wf.inputs || {}, warnings: wf.warnings, workflowName: wf.name, hasApi: wf.has_api,
          providers: prov.providers, provider: prov.providers.some((x: any) => x.name === project.provider) ? project.provider : prov.default, subgraphPath: null, run: null })
    await get().refreshAssets()
    get().refreshCosts()
  },
  refreshAssets: async () => {
    const p = get().project; if (!p) return
    const [assets, project, previews, meta] = await Promise.all([api.assets(p.id), api.project(p.id), api.previews(p.id), api.assetMeta(p.id)])
    set({ assets, project, previews, meta })
  },
  runOpts: { text: false, pictures: false }, setRunOpts: (o) => set((st) => ({ runOpts: { ...st.runOpts, ...o } })),
  tidyTick: 0, saveState: 'saved', savedAt: 0,
  requestTidy: () => set((s) => ({ tidyTick: s.tidyTick + 1 })),
  reloadWorkflow: async (quiet = false) => {
    const p = get().project; if (!p) return
    const wf = await api.workflow(p.id)
    if (!quiet) { pushHistory(get().graph, 0); set({ canUndo: true, canRedo: false }) }
    set({ graph: wf.graph, fields: wf.fields, inputs: wf.inputs || {}, warnings: wf.warnings, workflowName: wf.name, hasApi: wf.has_api })
  },
  canUndo: false, canRedo: false,
  undo: () => {
    const p = get().project, g = past.pop(); if (!g || !p) return
    future.push(get().graph); lastPush = 0
    set({ graph: g, canUndo: past.length > 0, canRedo: true }); persistWorkflow(p.id, { graph: g })
  },
  redo: () => {
    const p = get().project, g = future.pop(); if (!g || !p) return
    past.push(get().graph); lastPush = 0
    set({ graph: g, canUndo: true, canRedo: future.length > 0 }); persistWorkflow(p.id, { graph: g })
  },
  setGraph: (graph, persist = true, history = true) => {
    if (persist && history) pushHistory(get().graph)
    set({ graph, canUndo: persist && history ? true : get().canUndo, canRedo: persist && history ? false : get().canRedo })
    const p = get().project
    if (persist && p) { clearTimeout(saveTimer); useStudio.setState({ saveState: 'saving' }); saveTimer = setTimeout(() => persistWorkflow(p.id, { graph }), 500) }
  },
  setInput: (key, v) => {
    const inputs = { ...get().inputs, [key]: v }
    set({ inputs })
    const p = get().project
    if (p) { clearTimeout(saveTimer); useStudio.setState({ saveState: 'saving' }); saveTimer = setTimeout(() => persistWorkflow(p.id, { inputs, graph: get().graph }), 500) }
  },
  setProvider: (provider) => { set({ provider }); const p = get().project; if (p && !get().locked) api.patchProject(p.id, { provider }) },
  setBound: (bound) => set({ bound }),
  setStitch: (stitch) => set({ stitch }),
  setMusic: (music) => set({ music }),
  refreshCosts: async () => { const p = get().project; if (!p || get().locked) return; try { set({ costs: await api.costs(p.id) }) } catch { /* ignore */ } },
  setToast: (toast) => { set({ toast }); if (toast) setTimeout(() => get().toast === toast && set({ toast: '' }), 5000) },
  setSubgraph: (subgraphPath) => set({ subgraphPath }),
  startRun: async (approved = false, only?: string[]) => {
    const { project, provider, inputs, graph, stitch, music, runOpts, locked } = get(); if (!project || locked) return
    await api.saveWorkflow(project.id, { graph, inputs })
    try {
      const run = await api.startRun(project.id, { provider, inputs, approved, stitch, music: music || undefined, only, regen: only ? undefined : runOpts })
      set({ run }); watch(run.id)
    } catch (e: any) { get().setToast('Could not start run: ' + e.message) }
  },
  approveRun: async () => { const { project, run } = get(); if (!project || !run) return; const r = await api.approve(project.id, run.id); set({ run: r }); watch(r.id) },
  cancelRun: async () => { const { project, run } = get(); if (!project || !run) return; set({ run: await api.cancel(project.id, run.id) }) },
}))

function watch(rid: string) {
  clearInterval(poll)
  poll = setInterval(async () => {
    const { project } = useStudio.getState(); if (!project) return clearInterval(poll)
    try {
      const run = await api.run(project.id, rid)
      const prevDone = Object.values(useStudio.getState().run?.nodes || {}).filter((x) => x === 'done').length
      useStudio.setState({ run })
      // each time another node finishes, pull in what it wrote (the script text, a prompt, a picture) so the field fills in live
      if (Object.values(run.nodes || {}).filter((x) => x === 'done').length > prevDone && run.state === 'running') { useStudio.getState().reloadWorkflow(true); useStudio.getState().refreshAssets() }
      if (['succeeded', 'failed', 'cancelled'].includes(run.state)) {
        clearInterval(poll)
        useStudio.getState().refreshAssets()
        useStudio.getState().refreshCosts()
        if (run.credit_error) useStudio.getState().setToast('Out of credits or billing problem on the selected provider. Nothing was rendered.')
      }
    } catch { clearInterval(poll) }
  }, 1000)
}
