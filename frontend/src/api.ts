import type { Assets, ChatMsg, CostSummary, Project, ProviderInfo, Run, WorkflowResp } from './types'

async function j<T>(r: Response): Promise<T> {
  if (r.status === 401 && r.url.includes('/api/') && !r.url.includes('/api/auth/')) window.dispatchEvent(new Event('ff-locked'))   // the password session ended: ask again
  if (!r.ok) {
    let msg = r.statusText
    try { const b = await r.json(); msg = b.detail || msg } catch { /* ignore */ }
    throw new Error(msg)
  }
  return r.json()
}
const json = (method: string, body?: unknown): RequestInit => ({ method, headers: { 'Content-Type': 'application/json' }, body: body === undefined ? undefined : JSON.stringify(body) })

export const api = {
  authStatus: () => fetch('/api/auth/status').then(j<{ authed: boolean; configured: boolean }>),
  login: (password: string) => fetch('/api/auth/login', json('POST', { password })).then(j<{ ok: boolean }>),
  logout: () => fetch('/api/auth/logout', { method: 'POST' }).then(j<{ ok: boolean }>),
  providers: () => fetch('/api/providers').then(j<{ default: string; providers: ProviderInfo[] }>),
  catalog: () => fetch('/api/catalog').then(j<any[]>),
  projects: () => fetch('/api/projects').then(j<Project[]>),
  createProject: (name?: string, template?: string) => fetch('/api/projects', json('POST', { name, template })).then(j<Project>),
  deleteProject: (id: string) => fetch(`/api/projects/${id}`, { method: 'DELETE' }).then(j<any>),
  project: (id: string) => fetch(`/api/projects/${id}`).then(j<Project>),
  patchProject: (id: string, body: object) => fetch(`/api/projects/${id}`, json('PATCH', body)).then(j<Project>),
  assets: (id: string) => fetch(`/api/projects/${id}/assets`).then(j<Assets>),
  upload: (id: string, files: FileList | File[], folder = '') => {
    const fd = new FormData(); fd.append('folder', folder); Array.from(files).forEach((f) => fd.append('files', f))
    return fetch(`/api/projects/${id}/assets`, { method: 'POST', body: fd }).then(j<any>)
  },
  newFolder: (id: string, path: string) => fetch(`/api/projects/${id}/folders`, json('POST', { path })).then(j<any>),
  history: (id: string) => fetch(`/api/projects/${id}/history`).then(j<any[]>),
  saveVersion: (id: string, label: string) => fetch(`/api/projects/${id}/history`, json('POST', { label })).then(j<any>),
  restoreVersion: (id: string, sid: string) => fetch(`/api/projects/${id}/history/${sid}/restore`, { method: 'POST' }).then(j<any>),
  deleteVersion: (id: string, sid: string) => fetch(`/api/projects/${id}/history/${sid}`, { method: 'DELETE' }).then(j<any>),
  delAsset: (id: string, path: string) => fetch(`/api/projects/${id}/assets?path=${encodeURIComponent(path)}`, { method: 'DELETE' }).then(j<any>),
  stitch: (id: string, paths: string[], name: string, music?: string) =>
    fetch(`/api/projects/${id}/stitch`, json('POST', { paths, name, music })).then(j<{ path: string }>),
  saveText: (id: string, path: string, text: string) => fetch(`/api/projects/${id}/text`, json('PUT', { path, text })).then(j<{ graph_changed: boolean }>),
  stitchFilm: (id: string) => fetch(`/api/projects/${id}/stitch-film`, json('POST', {})).then(j<{ path: string }>),
  regenerate: (id: string, path: string, prompt: string) => fetch(`/api/projects/${id}/regenerate`, json('POST', { path, prompt })).then(j<{ path: string }>),
  assetMeta: (id: string) => fetch(`/api/projects/${id}/asset-meta`).then(j<Record<string, { prompt?: string; model?: string; kind?: string; references?: string[]; node?: string; aspect?: string; size?: string }>>),
  previews: (id: string) => fetch(`/api/projects/${id}/previews`).then(j<Record<string, string>>),
  costs: (id: string) => fetch(`/api/projects/${id}/costs`).then(j<CostSummary>),
  importZip: (id: string, file: File) => { const fd = new FormData(); fd.append('file', file); return fetch(`/api/projects/${id}/import-zip`, { method: 'POST', body: fd }).then(j<{ imported: number }>) },
  fileUrl: (id: string, path: string) => `/api/projects/${id}/files/${path.split('/').map(encodeURIComponent).join('/')}`,
  memory: (id: string) => fetch(`/api/projects/${id}/memory`).then(j<{ text: string }>),
  saveMemory: (id: string, text: string) => fetch(`/api/projects/${id}/memory`, json('PUT', { text })).then(j<any>),
  workflow: (id: string) => fetch(`/api/projects/${id}/workflow`).then(j<WorkflowResp>),
  saveWorkflow: (id: string, body: object) => fetch(`/api/projects/${id}/workflow`, json('PUT', body)).then(j<any>),
  importWorkflow: (id: string, files: File[]) => { const fd = new FormData(); files.forEach((f) => fd.append('files', f)); return fetch(`/api/projects/${id}/import`, { method: 'POST', body: fd }).then(j<any>) },
  loadTemplate: (id: string, slug = 'wan22_i2v') => fetch(`/api/projects/${id}/load-template`, json('POST', { slug })).then(j<any>),
  startRun: (id: string, body: object) => fetch(`/api/projects/${id}/runs`, json('POST', body)).then(j<Run>),
  run: (id: string, rid: string) => fetch(`/api/projects/${id}/runs/${rid}`).then(j<Run>),
  approve: (id: string, rid: string) => fetch(`/api/projects/${id}/runs/${rid}/approve`, json('POST')).then(j<Run>),
  cancel: (id: string, rid: string) => fetch(`/api/projects/${id}/runs/${rid}/cancel`, json('POST')).then(j<Run>),
  chatHistory: (id: string) => fetch(`/api/projects/${id}/chat`).then(j<ChatMsg[]>),
  newScript: (id: string) => fetch(`/api/projects/${id}/new-script`, json('POST', {})).then(j<{ path: string; text: string }>),
  aiWrite: (id: string, body: { mode: string; instruction: string; graph: any; node_id?: string; apply?: boolean; chain?: boolean; script_only?: boolean }) =>
    fetch(`/api/projects/${id}/ai-write`, json('POST', body)).then(j<{ text: string; graph_changed: boolean }>),
  aiImage: (id: string, graph: any, node_id: string) => fetch(`/api/projects/${id}/ai-image`, json('POST', { graph, node_id })).then(j<{ graph: any; path: string }>),
  syncScript: (id: string, graph: any) => fetch(`/api/projects/${id}/sync-script`, json('POST', { graph })).then(j<{ graph: any }>),
  chat: (id: string, message: string, bound_folder: string, model: string) =>
    fetch(`/api/projects/${id}/chat`, json('POST', { message, bound_folder, model })).then(j<{ reply: string; actions: any[]; graph_changed: boolean; notice: string }>),
}

export const fmtSize = (n: number) => (n > 1e9 ? (n / 1e9).toFixed(1) + ' GB' : n > 1e6 ? (n / 1e6).toFixed(1) + ' MB' : n > 1e3 ? (n / 1e3).toFixed(1) + ' KB' : n + ' B')
