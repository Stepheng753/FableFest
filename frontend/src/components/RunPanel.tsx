import { useEffect, useState } from 'react'
import { api } from '../api'
import { useStudio } from '../store'

export default function RunPanel() {
  const { run, project, startRun, dismissRun, cancelRun } = useStudio()
  const [min, setMin] = useState(false)
  useEffect(() => setMin(false), [run?.id])   // a new run opens expanded
  if (!run || !project || run.state === 'awaiting_approval') return null  // approvals show under the Run button
  const done = run.state === 'succeeded'
  const closable = ['succeeded', 'failed', 'cancelled'].includes(run.state)
  const videos = run.outputs.filter((o) => o.path.endsWith('.mp4') || o.kind === 'video')
  const video = videos.find((o) => o.path.includes('_film')) ?? videos[0]
  const active = ['queued', 'running'].includes(run.state)
  const pct = Math.round((done ? 1 : run.progress) * 100)
  if (min) return (   // just a slim progress bar, out of the way of the zoom and fullscreen buttons
    <div className="run-mini" title={run.message || run.state}>
      <div className={'bar' + (done ? ' done' : '')}><i style={{ width: `${pct}%` }} /></div>
      <span>{active ? `${pct}%` : run.state === 'succeeded' ? 'Done' : run.state}</span>
      {active && <button className="tab-x" title="Stop the run" aria-label="Stop" onClick={cancelRun}>■</button>}
      <button className="tab-x" title="Show details" aria-label="Show run details" onClick={() => setMin(false)}>▴</button>
      {closable && <button className="tab-x" title="Close" onClick={dismissRun}>✕</button>}
    </div>
  )
  return (
    <div className="panel-float run-panel">
      <div style={{ display: 'flex', justifyContent: 'space-between' }}>
        <b>Run {run.id.slice(0, 6)}</b>
        <span style={{ display: 'flex', gap: 8, alignItems: 'center' }}><span className="dim">{run.provider}</span>
          <button className="tab-x" title="Hide: keep only a small progress bar" aria-label="Hide" onClick={() => setMin(true)}>▾</button>
          {closable && <button className="tab-x" title="Close" onClick={dismissRun}>✕</button>}</span>
      </div>
      <div className={'bar' + (done ? ' done' : '')}><i style={{ width: `${Math.round((done ? 1 : run.progress) * 100)}%` }} /></div>
      <div style={{ color: run.state === 'failed' ? 'var(--err)' : undefined }}>{run.message || run.state}</div>
      {run.warnings.map((w, i) => <div key={i} className="warn warn" style={{ marginTop: 6 }}>{w}</div>)}
      {active && <div className="actions"><button className="pill danger-pill" onClick={cancelRun}>■ Stop</button></div>}
      {run.state === 'failed' && <div className="actions"><button className="pill white" onClick={() => startRun(false)}>Retry</button></div>}
      {done && video && <video className="out-thumb" controls src={api.fileUrl(project.id, video.path)} />}
      {done && <div className="dim" style={{ marginTop: 6 }}>{run.outputs.length} file(s) saved in the asset manager{video?.path.includes('_film') ? ' (film previewed above)' : ''}.</div>}
    </div>
  )
}
