import { useEffect, useState } from 'react'
import { api } from '../api'
import { useStudio } from '../store'

type Snap = { id: string; created: number; label: string; film: string; counts: { shots: number; clips: number } }
const when = (t: number) => new Date(t * 1000).toLocaleString([], { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' })

// saved versions of the workflow with what it produced: every run is stored automatically, so a new run never overwrites an old one
export default function HistoryPanel({ onClose }: { onClose: () => void }) {
  const { project, reloadWorkflow, refreshAssets, setToast, run, openAsset } = useStudio()
  const [snaps, setSnaps] = useState<Snap[]>([])
  const [label, setLabel] = useState('')
  const [busy, setBusy] = useState('')
  const load = () => project && api.history(project.id).then(setSnaps).catch(() => {})
  useEffect(() => { load() }, [project?.id, run?.state])
  if (!project) return null
  const act = async (key: string, fn: () => Promise<any>, ok: string) => {
    setBusy(key)
    try { await fn(); setToast(ok); await load() } catch (e: any) { setToast(e.message) }
    setBusy('')
  }
  return (
    <>
      <div className="ctx-overlay" onClick={onClose} />
      <div className="history-pop panel-float">
        <div className="history-head"><b>History</b><span className="dim">Every run is saved automatically</span></div>
        <div className="history-save">
          <input value={label} placeholder="Name this version, e.g. first cut" onChange={(e) => setLabel(e.target.value)} onKeyDown={(e) => e.key === 'Enter' && (document.getElementById('hist-save') as HTMLButtonElement)?.click()} />
          <button id="hist-save" className="pill white" disabled={busy === 'save'} onClick={() => act('save', async () => { await api.saveVersion(project.id, label || 'Saved version'); setLabel('') }, 'Version saved')}>Save version</button>
        </div>
        <div className="history-list">
          {snaps.length === 0 && <div className="dim" style={{ padding: 12 }}>No versions yet. One is saved when you press Run, and again when it finishes.</div>}
          {snaps.map((s) => (
            <div key={s.id} className="history-row">
              {s.film ? <video className="history-thumb" src={api.fileUrl(project.id, s.film) + '#t=0.5'} muted preload="metadata" title="Open the film" onClick={() => { openAsset(s.film); onClose() }} /> : <div className="history-nothumb">no film</div>}
              <div className="history-info">
                <div className="history-label" title={s.label}>{s.label}</div>
                <div className="dim">{when(s.created)} · {s.counts.shots} shots · {s.counts.clips} clips</div>
                <div className="history-actions">
                  <button className="pill" disabled={!!busy} title="Put this version back on the canvas. Your current one is saved first."
                    onClick={() => { if (!run || !['running', 'queued'].includes(run.state)) act(s.id, async () => { await api.restoreVersion(project.id, s.id); await reloadWorkflow(true); refreshAssets(); useStudio.getState().requestTidy() }, 'Version restored'); else setToast('Wait for the current run to finish.') }}>Restore</button>
                  <button className="tab-x" title="Delete this version (its files stay in the asset manager)" onClick={() => window.confirm('Delete this saved version? Its files stay in the asset manager.') && act(s.id, () => api.deleteVersion(project.id, s.id), 'Version deleted')}>✕</button>
                </div>
              </div>
            </div>
          ))}
        </div>
      </div>
    </>
  )
}
