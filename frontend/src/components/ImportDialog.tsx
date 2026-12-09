import { useRef, useState } from 'react'
import { api } from '../api'
import type { Warning } from '../types'

/** Import a ComfyUI workflow (UI and/or API format JSON). Creates a project when none is given. */
export default function ImportDialog({ projectId, onClose, onDone }: { projectId?: string; onClose: () => void; onDone: (id: string) => void }) {
  const [files, setFiles] = useState<File[]>([])
  const [over, setOver] = useState(false)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const [result, setResult] = useState<{ id: string; warnings: Warning[]; format: string; name: string; has_api: boolean } | null>(null)
  const input = useRef<HTMLInputElement>(null)

  const add = (list: FileList | File[]) => setFiles((f) => [...f, ...Array.from(list).filter((x) => x.name.endsWith('.json'))])

  const go = async () => {
    setBusy(true); setErr('')
    try {
      const all = [...files]
      if (!all.length) throw new Error('Choose at least one .json file')
      const id = projectId ?? (await api.createProject('Imported workflow')).id
      const r = await api.importWorkflow(id, all)
      setResult({ id, warnings: r.warnings, format: r.format, name: r.name, has_api: r.has_api })
    } catch (e: any) { setErr(e.message) }
    setBusy(false)
  }

  return (
    <div className="modal-back" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="modal">
        <h2>Import a ComfyUI workflow</h2>
        <div className="sub">Drop the UI-format JSON (draws the canvas) and the API-format JSON (runs it). One file works too.</div>
        {!result ? (
          <>
            <div className={'drop' + (over ? ' over' : '')} onClick={() => input.current?.click()}
              onDragOver={(e) => { e.preventDefault(); setOver(true) }} onDragLeave={() => setOver(false)}
              onDrop={(e) => { e.preventDefault(); setOver(false); add(e.dataTransfer.files) }}>
              {files.length ? files.map((f) => f.name).join(', ') : 'Drop .json files here or click to browse'}
              <input ref={input} type="file" accept=".json" multiple hidden onChange={(e) => e.target.files && add(e.target.files)} />
            </div>
            {err && <div className="warn warn" style={{ marginTop: 10 }}>{err}</div>}
            <div className="actions"><button className="pill" onClick={onClose}>Cancel</button><button className="pill white" disabled={busy} onClick={go}>{busy ? 'Parsing…' : 'Import'}</button></div>
          </>
        ) : (
          <>
            <p><b>{result.name}</b> parsed as <b>{result.format}</b> format{result.has_api ? ', ready to run.' : ', display only until you add the API export.'}</p>
            <div className="warn-list">
              {result.warnings.length === 0 && <div className="warn info">No warnings.</div>}
              {result.warnings.map((w, i) => <div key={i} className={'warn ' + w.level}>{w.message}</div>)}
            </div>
            <div className="actions"><button className="pill white" onClick={() => onDone(result.id)}>Open in studio</button></div>
          </>
        )}
      </div>
    </div>
  )
}
