import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api } from '../api'
import type { Project } from '../types'

type Props = { current?: string; canEdit: boolean; onError: (m: string) => void }

/** "Projects ▾" in the header: see every project and switch between them. Used on the landing page and in the studio. */
export default function ProjectMenu({ current, canEdit, onError }: Props) {
  const nav = useNavigate()
  const [open, setOpen] = useState(false)
  const [list, setList] = useState<Project[] | null>(null)
  const load = () => api.projects().then(setList).catch(() => onError('Could not load the projects.'))
  const toggle = () => { if (!open) load(); setOpen(!open) }
  const go = (id: string) => { setOpen(false); if (id !== current) nav(`/studio/${id}`) }
  return (
    <div className="proj">
      <button className={'proj-btn' + (open ? ' on' : '')} onClick={toggle} aria-expanded={open} title="See all projects and switch between them">
        <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinejoin="round" aria-hidden="true"><path d="M3 7a2 2 0 0 1 2-2h4l2 2.5h8a2 2 0 0 1 2 2V17a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z" /></svg>
        Projects <span aria-hidden="true" style={{ fontSize: 9 }}>▾</span>
      </button>
      {open && <div className="ctx-overlay" onClick={() => setOpen(false)} />}
      {open && (
        <div className="proj-menu panel-float">
          {!list && <div className="dim proj-note">Loading…</div>}
          {list?.length === 0 && <div className="dim proj-note">No projects yet.</div>}
          {list?.map((p) => (
            <div key={p.id} className={'proj-row' + (p.id === current ? ' here' : '')}>
              <button className="open" aria-current={p.id === current || undefined} onClick={() => go(p.id)}><b>{p.name}</b><span className="dim">{p.id === current ? 'Open now' : `${p.file_count} files`}</span></button>
              {canEdit && !current && <button className="icon-btn del" title="Delete project" aria-label={`Delete ${p.name}`} onClick={async () => {
                if (!window.confirm(`Delete “${p.name}” and all of its files? This cannot be undone.`)) return
                try { await api.deleteProject(p.id); load() } catch (e: any) { onError(e.message) }
              }}>✕</button>}
            </div>
          ))}
          {canEdit && current && <button className="proj-new" onClick={async () => {
            try { const p = await api.createProject('Untitled film'); go(p.id) } catch (e: any) { onError(e.message) }
          }}>+ New project</button>}
        </div>
      )}
    </div>
  )
}
