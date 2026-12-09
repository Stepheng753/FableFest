export type Port = { name: string; label?: string | null; type: string; linked?: boolean; widget?: boolean }
export type Widget = { name: string; value: any; type: string }
export type GNode = {
  id: string; type: string; title: string; pos: [number, number]; size: [number, number]; mode: number
  inputs: Port[]; outputs: Port[]; widgets: Widget[]; subgraph: string | null; note: string | null; promoted: string[]
}
export type GLink = { id: number; from: string; fromSlot: number; to: string; toSlot: number; type: string }
export type Subgraph = { id: string; name: string; nodes: GNode[]; links: GLink[]; inputs: any[]; outputs: any[] }
export type Graph = { nodes: GNode[]; links: GLink[]; subgraphs: Record<string, Subgraph> }
export type Field = {
  key: string; label: string; type: string; path: string | null; default: any; upload?: boolean
  hidden?: boolean; randomize?: boolean; widget?: { node: string; name: string }; node?: string
}
export type Warning = { level: 'info' | 'warn'; code: string; message: string }
export type Project = { id: string; name: string; file_count: number; folder_count: number; total_size: number; provider: string; inputs: Record<string, any>; updated?: number }
export type AssetFile = { path: string; name: string; folder: string; size: number; kind: 'image' | 'video' | 'audio' | 'file'; modified: number }
export type Assets = { folders: string[]; files: AssetFile[] }
export type Run = {
  id: string; state: string; progress: number; message: string; provider: string; requested_provider: string
  warnings: string[]; outputs: { path: string; name: string; kind: string }[]; credit_error?: boolean; nodes?: Record<string, 'waiting' | 'running' | 'done' | 'failed'>; log?: { msg: string }[]
}
export type ChatMsg = { role: 'user' | 'assistant'; content: string; notice?: string; actions?: any[] }
export type ProviderInfo = { name: string; label: string; available: boolean; reason: string; expensive: boolean }
export type WorkflowResp = { graph: Graph; fields: Field[]; warnings: Warning[]; name: string; source: string | null; has_api: boolean; inputs: Record<string, any> }

export const PORT_COLORS: Record<string, string> = {
  IMAGE: '#64b5f6', VIDEO: '#ba68c8', LATENT: '#ff9cf9', CONDITIONING: '#ffa931', MODEL: '#b39ddb', CLIP: '#ffd500',
  VAE: '#ff6e6e', STRING: '#77c777', INT: '#6fa8dc', FLOAT: '#6fa8dc', BOOLEAN: '#c0c0c0', MASK: '#81c784', AUDIO: '#e6a15a', COMBO: '#9a9a9a',
}
export const portColor = (t: string) => PORT_COLORS[t] || '#9a9a9a'

export type CostLayer = { label: string; calls: number; cost_usd: number; units: Record<string, number>; unpriced: number }
export type CostEvent = { t: number; layer: string; provider: string; model: string; units: number; unit: string; cost_usd: number | null }
export type CostSummary = { total_usd: number; budget_usd: number | null; layers: Record<string, CostLayer>; events: CostEvent[]; note: string }
