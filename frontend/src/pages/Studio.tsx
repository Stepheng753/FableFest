import { unlock } from '../components/AccessGate'
import ProjectMenu from '../components/ProjectMenu'
import SaveMark from '../components/SaveMark'
import HistoryPanel from '../components/HistoryPanel'
import { useEffect, useRef, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { api, fmtSize } from '../api'
import AssetPanel from '../components/AssetPanel'
import Canvas from '../components/Canvas'
import Md from '../components/Md'
import ChatPanel from '../components/ChatPanel'
import CostPanel from '../components/CostPanel'
import ImportDialog from '../components/ImportDialog'
import { useStudio } from '../store'
import type { AssetFile } from '../types'
import { SHOW_IMPORT } from '../features'
import { THEMES, applyTheme, getTheme } from '../theme'

function FolderGrid({ folder, onOpen }: { folder: string; onOpen: (f: AssetFile, keep?: boolean) => void }) {
  const { assets, project, meta } = useStudio()
  const files = assets.files.filter((f) => f.path.startsWith(folder + '/'))
  if (!project) return null
  return (
    <div className="preview">
      <h3 style={{ margin: '0 0 10px' }}>{folder} <span className="dim" style={{ fontWeight: 400 }}>· {files.length} files</span></h3>
      {files.length === 0 && <div className="dim">Nothing here yet. Run the workflow or upload files.</div>}
      <div className="grid" style={{ gridTemplateColumns: 'repeat(auto-fill, minmax(170px, 1fr))', padding: 0 }}>
        {files.map((f) => (
          <div key={f.path} className="thumb" title={(meta[f.path]?.prompt ? meta[f.path].prompt + '\n\n' : '') + f.path} style={{ aspectRatio: '16/10' }} onClick={() => onOpen(f)} onDoubleClick={() => onOpen(f, true)} draggable onDragStart={(e) => e.dataTransfer.setData('application/x-asset', f.path)}>
            {f.kind === 'image' ? <img src={api.fileUrl(project.id, f.path)} alt="" /> : f.kind === 'video' ? <video src={api.fileUrl(project.id, f.path) + '#t=0.3'} muted preload="metadata" /> : <div className="ficon">📄</div>}
            <div className="cap">{f.name} · {fmtSize(f.size)}</div>
          </div>
        ))}
      </div>
    </div>
  )
}

function FilePreview({ file }: { file: AssetFile }) {
  const { project, meta, graph, refreshAssets, reloadWorkflow, setToast, locked } = useStudio()
  const [editing, setEditing] = useState(false)
  const [buf, setBuf] = useState('')
  const [text, setText] = useState('')
  const [draft, setDraft] = useState('')
  const [busy, setBusy] = useState(false)
  const [ver, setVer] = useState(0)
  const [raw, setRaw] = useState(false)
  const url = project ? api.fileUrl(project.id, file.path) + (ver ? `?v=${ver}` : '') : ''
  const isMd = /\.(md|markdown)$/i.test(file.name)
  useEffect(() => { setText(''); setRaw(false); setEditing(false); if (file.kind === 'file' && file.size < 400_000) fetch(url).then((r) => r.text()).then(setText).catch(() => {}) }, [url])
  const m = meta[file.path]
  const shotNode = m?.node != null ? graph.nodes.find((n) => n.id === m.node) : undefined
  const prompt = m?.prompt || (shotNode?.widgets.find((w) => w.name === 'prompt')?.value as string | undefined)
  useEffect(() => setDraft(prompt || ''), [file.path, prompt])
  const canRegen = !!project && !locked && (m?.kind === 'image' || m?.kind === 'music')
  const saveMd = async () => {
    if (!project) return
    try {
      const r = await api.saveText(project.id, file.path, buf)
      setText(buf); setEditing(false); await refreshAssets(); if (r.graph_changed) await reloadWorkflow(); setToast('Saved.')
    } catch (e: any) { setToast('Could not save: ' + e.message) }
  }
  const regen = async () => {
    if (!project || !window.confirm(`Regenerate this ${m?.kind} from the prompt below? It replaces the file and costs about ${m?.kind === 'music' ? '$0.04' : '$0.03'} on your Google key.`)) return
    setBusy(true)
    try { await api.regenerate(project.id, file.path, draft); setVer(Date.now()); await refreshAssets(); setToast('Regenerated.') } catch (e: any) { setToast('Could not regenerate: ' + e.message) } finally { setBusy(false) }
  }
  const [more, setMore] = useState(false)
  const [edit, setEdit] = useState(false)
  useEffect(() => { setMore(false); setEdit(false) }, [file.path])
  const cost = m?.kind === 'music' ? '$0.04' : '$0.03'
  const media = file.kind !== 'file'
  return (
    <div className="preview">
      <div className={media ? 'pv-col' : editing ? 'pv-wide' : ''}>
        <div className="dim" style={{ marginBottom: 8, display: 'flex', gap: 10, alignItems: 'center' }}>
          <span>{file.path} · {fmtSize(file.size)}</span>
          {isMd && !editing && <button className="pill" style={{ padding: '2px 10px' }} onClick={() => setRaw(!raw)}>{raw ? 'Show rendered' : 'Show raw'}</button>}
          {isMd && !editing && !locked && <button className="pill" style={{ padding: '2px 10px' }} disabled={!text && file.size > 0} onClick={() => { setBuf(text); setEditing(true) }}>✎ Edit</button>}
          {isMd && editing && <><button className="pill white" style={{ padding: '2px 12px' }} onClick={saveMd}>Save</button><button className="pill" style={{ padding: '2px 10px' }} onClick={() => setEditing(false)}>Cancel</button><span className="dim">Ctrl/Cmd+S saves</span></>}
        </div>
        {file.kind === 'image' && <div className="pv-media"><img src={url} alt="" /></div>}
        {file.kind === 'video' && <div className="pv-media"><video src={url} controls autoPlay loop /></div>}
        {file.kind === 'audio' && <div className="pv-media audio"><audio src={url} controls /></div>}
        {file.kind === 'file' && (isMd && editing
          ? <div className="md-edit">
              <textarea value={buf} autoFocus spellCheck onChange={(e) => setBuf(e.target.value)}
                onKeyDown={(e) => { if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 's') { e.preventDefault(); saveMd() } }} />
              <div className="md-live"><Md>{buf || '*(empty)*'}</Md></div>
            </div>
          : isMd && !raw ? <Md>{text || '(empty)'}</Md> : <pre>{text || '(no preview)'}</pre>)}
        {media && m?.kind !== 'film' && (
          <div className="pv-prompt">
            {prompt ? (edit && canRegen
              ? <textarea value={draft} onChange={(e) => setDraft(e.target.value)} autoFocus />
              : <>
                  <div className={'ptxt' + (more ? '' : ' clamp')}>{prompt}</div>
                  {prompt.length > 180 && <button className="more" onClick={() => setMore(!more)}>{more ? 'Show less ⌃' : 'Show more ⌄'}</button>}
                </>)
              : <div className="dim">No prompt saved (uploaded or created before prompts were recorded).</div>}
            <div className="pv-foot">
              <span className="meta">{m?.model || shotNode ? <><i className="dot" />{m?.model || 'Shot prompt'}</> : null}{m?.aspect ? <span className="dim"> · aspect ratio <b>{m.aspect}</b></span> : null}</span>
              <span className="acts">
                {prompt && <button className="icon-btn" title="Copy prompt" onClick={() => navigator.clipboard.writeText(canRegen ? draft : prompt)}>⧉</button>}
                {canRegen && <button className="pill" style={{ padding: '3px 12px' }} onClick={() => setEdit(!edit)}>{edit ? 'Done' : 'Edit'}</button>}
                {canRegen && <button className="pill regen" disabled={busy || !draft.trim()} onClick={regen} title={`Costs about ${cost}`}>{busy ? 'Regenerating…' : '↻ Regenerate'}</button>}
              </span>
            </div>
            {m?.references && m.references.length > 0 && <div className="dim refs">References: {m.references.join(', ')}</div>}
          </div>
        )}
      </div>
    </div>
  )
}

function MemoryDialog({ id, onClose }: { id: string; onClose: () => void }) {
  const [t, setT] = useState('')
  const locked = useStudio((s) => s.locked)
  useEffect(() => { api.memory(id).then((r) => setT(r.text)) }, [id])
  return (
    <div className="modal-back" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="modal"><h2>Project memory</h2><div className="sub">The agent reads this file on every message. Keep style notes, characters and decisions here.</div>
        <textarea readOnly={locked} value={t} onChange={(e) => setT(e.target.value)} />
        <div className="actions"><button className="pill" onClick={onClose}>Close</button>{!locked && <button className="pill white" onClick={async () => { await api.saveMemory(id, t); onClose() }}>Save</button>}</div>
      </div>
    </div>
  )
}

export default function Studio() {
  const { projectId } = useParams()
  const nav = useNavigate()
  const { project, load, toast, setToast, refreshAssets, reloadWorkflow, costs, openPath, assets, provider, setProvider, providers, locked, setLocked } = useStudio()
  const [tab, setTab] = useState<string>('canvas')
  const [files, setFiles] = useState<AssetFile[]>([])   // open file tabs
  const [dlg, setDlg] = useState<'memory' | 'import' | 'cost' | null>(null)
  const [histOpen, setHistOpen] = useState(false)
  const [err, setErr] = useState('')
  const [tabMenu, setTabMenu] = useState<{ x: number; y: number; path: string } | null>(null)

  // VS Code style: one click opens a preview tab (italic) that the next click replaces; a double click keeps it
  const [preview, setPreview] = useState('')
  const open = (f: AssetFile, keep = false) => {
    setFiles((x) => {
      if (x.some((y) => y.path === f.path)) return x
      const base = preview && !keep ? x.filter((y) => y.path !== preview) : x
      return [...base, f]
    })
    if (!files.some((y) => y.path === f.path)) setPreview(keep ? preview : f.path)
    else if (keep && preview === f.path) setPreview('')
    setTab('file:' + f.path)
  }
  const [pinned, setPinned] = useState<string[]>(() => { try { return JSON.parse(localStorage.getItem('ff-tab-folders') || '') } catch { return ['Films', 'Scenes', 'Episodes'] } })
  const [tabSet, setTabSet] = useState(false)
  const [theme, setThemeState] = useState(getTheme())
  const setPins = (p: string[]) => { setPinned(p); localStorage.setItem('ff-tab-folders', JSON.stringify(p)); if (tab.startsWith('folder:') && !p.includes(tab.slice(7))) setTab('canvas') }
  const closeFile = (path: string) => {
    if (preview === path) setPreview('')
    const i = files.findIndex((f) => f.path === path), rest = files.filter((f) => f.path !== path)
    setFiles(rest)
    if (tab === 'file:' + path) setTab(rest.length ? 'file:' + (rest[Math.min(i, rest.length - 1)].path) : 'canvas')
  }
  const [widths, setWidths] = useState<{ left: number; right: number }>(() => {
    try { return { left: 290, right: 380, ...JSON.parse(localStorage.getItem('ff-pane-widths') || '{}') } } catch { return { left: 290, right: 380 } }
  })
  useEffect(() => { localStorage.setItem('ff-pane-widths', JSON.stringify(widths)) }, [widths])
  const drag = (side: 'left' | 'right') => (e: React.PointerEvent) => {
    e.preventDefault()
    const x0 = e.clientX, w0 = widths[side]
    const move = (ev: PointerEvent) => {
      const d = side === 'right' ? x0 - ev.clientX : ev.clientX - x0
      setWidths((w) => ({ ...w, [side]: Math.round(Math.min(720, Math.max(side === 'right' ? 300 : 200, w0 + d))) }))
    }
    const up = () => { window.removeEventListener('pointermove', move); window.removeEventListener('pointerup', up); document.body.classList.remove('resizing') }
    document.body.classList.add('resizing')
    window.addEventListener('pointermove', move); window.addEventListener('pointerup', up)
  }
  useEffect(() => {
    const k = (e: KeyboardEvent) => { if (e.key === 'Escape' && tab.startsWith('file:') && !(e.target instanceof HTMLInputElement || e.target instanceof HTMLTextAreaElement)) closeFile(tab.slice(5)) }
    window.addEventListener('keydown', k); return () => window.removeEventListener('keydown', k)
  }, [tab, files])
  useEffect(() => {
    if (!openPath) return
    const f = assets.files.find((a) => a.path === openPath)
    if (f) open(f, true)
    useStudio.setState({ openPath: '' })
  }, [openPath])
  useEffect(() => { if (projectId) load(projectId).catch((e) => setErr(e.message)) }, [projectId])
  useEffect(() => {
    const lock = () => setLocked(true), open = () => setLocked(false)
    window.addEventListener('ff-locked', lock); window.addEventListener('ff-unlocked', open)
    return () => { window.removeEventListener('ff-locked', lock); window.removeEventListener('ff-unlocked', open) }
  }, [])
  if (err) return <div style={{ padding: 40 }}>Could not open project: {err} <button className="pill" onClick={() => nav('/')}>Home</button></div>
  if (!project || project.id !== projectId) return <div style={{ padding: 40 }} className="dim">Loading…</div>


  const ALL_FOLDERS = ['Audio', 'Characters', 'Episodes', 'Films', 'Scenes']
  const folderTabs = ALL_FOLDERS.filter((f) => pinned.includes(f))

  return (
    <div className={'studio' + (locked ? ' locked' : '')}>
      <div className="topbar">
        <button className="icon-btn" onClick={() => nav('/')} title="Home">←</button>
        <ProjectMenu current={project.id} canEdit={!locked} onError={setToast} />
        <input className="title" readOnly={locked} value={project.name} onChange={(e) => useStudio.setState({ project: { ...project, name: e.target.value } })} onBlur={(e) => !locked && api.patchProject(project.id, { name: e.target.value })} />
        {!locked && <SaveMark />}<span className="meta">{project.file_count} files · {project.folder_count} folders · {fmtSize(project.total_size)}</span>
        <span className="sp" />
        <select className="sel-sm" value={theme} title="Theme" aria-label="Theme" onChange={(e) => { setThemeState(e.target.value); applyTheme(e.target.value) }}>
          {THEMES.map((t) => <option key={t.id} value={t.id}>{t.label}</option>)}
        </select>
        {!locked && <select className="sel-sm" value={provider} onChange={(e) => setProvider(e.target.value)} title="Video model / provider">
          {providers.map((p) => <option key={p.name} value={p.name}>{p.name === 'gemini' ? 'Gemini · Omni 1.2 Flash' : p.label}{p.available ? '' : ' (unavailable)'}</option>)}
        </select>}
        {!locked && <div style={{ position: 'relative' }}>
          <button className={'pill' + (histOpen ? ' on' : '')} onClick={() => setHistOpen(!histOpen)} title="Saved versions: every run is kept so a new run never overwrites the last one">History</button>
          {histOpen && <HistoryPanel onClose={() => setHistOpen(false)} />}
        </div>}
        <button className="pill" onClick={() => setDlg('memory')}>Project memory</button>
        {SHOW_IMPORT && !locked && <button className="pill" onClick={() => setDlg('import')}>Import workflow</button>}
        {!locked && <button className="icon-btn" title="Delete this project" aria-label="Delete project" onClick={async () => {
          if (!window.confirm(`Delete “${project.name}” and all of its files? This cannot be undone.`)) return
          try { await api.deleteProject(project.id); nav('/') } catch (e: any) { setToast(e.message) }
        }}>
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round"><path d="M4 7h16M10 11v6M14 11v6M6 7l1 12a2 2 0 0 0 2 2h6a2 2 0 0 0 2-2l1-12M9 7V4h6v3" /></svg>
        </button>}
        {locked ? <button className="pill accent unlock-btn" onClick={async () => { if (await unlock()) setLocked(false) }} title="Enter the password to edit and use the AI tools">
          <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><rect x="5" y="11" width="14" height="9" rx="2.2" /><path d="M8 11V8a4 4 0 0 1 8 0v3" /></svg> Unlock</button>
        : <button className="credits" style={{ background: 'none', color: 'inherit', cursor: 'pointer' }} title="Estimated API spend for this project. Click for the per-layer breakdown." onClick={() => setDlg('cost')}>
          💲 {costs ? (costs.total_usd < 0.1 ? costs.total_usd.toFixed(3) : costs.total_usd.toFixed(2)) : '0.00'}{costs?.budget_usd != null ? ` / ${costs.budget_usd.toFixed(2)}` : ''}</button>}
        {!locked && <button className="pill unlock-btn" title="Lock the editing and AI tools again" onClick={async () => {
          try { await api.logout(); setLocked(true) } catch (e: any) { setToast('Could not lock: ' + e.message) }
        }}>
          <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><rect x="5" y="11" width="14" height="9" rx="2.2" /><path d="M8 11V8a4 4 0 0 1 8 0v3" /></svg> Lock</button>}
      </div>
      <div className="panes" style={{ ['--left' as any]: widths.left + 'px', ['--right' as any]: widths.right + 'px' }}>
        <div className="pane left"><AssetPanel onOpen={open} /><div className="resizer r" onPointerDown={drag('left')} onDoubleClick={() => setWidths((w) => ({ ...w, left: 290 }))} title="Drag to resize" /></div>
        <div className="pane">
          <div className="center-tabs">
            <button className={'tab' + (tab === 'canvas' ? ' on' : '')} onClick={() => setTab('canvas')}>Workflow</button>
            {folderTabs.map((f) => <button key={f} className={'tab' + (tab === 'folder:' + f ? ' on' : '')} onClick={() => setTab('folder:' + f)}>{f}</button>)}
            {files.map((f) => <span key={f.path} className={'tab file-tab' + (tab === 'file:' + f.path ? ' on' : '') + (preview === f.path ? ' is-preview' : '')} title={f.path + (preview === f.path ? ' (preview: double-click to keep)' : '')} onClick={() => setTab('file:' + f.path)} onDoubleClick={() => preview === f.path && setPreview('')} onContextMenu={(e) => { e.preventDefault(); setTabMenu({ x: e.clientX, y: e.clientY, path: f.path }) }}>{f.name}<button className="tab-x" title="Close (Esc)" onClick={(e) => { e.stopPropagation(); closeFile(f.path) }}>✕</button></span>)}
            <span className="sp" />
            <div style={{ position: 'relative' }}>
              <button className={'icon-btn' + (tabSet ? ' on' : '')} title="Choose which folders show as tabs" aria-label="Tab settings" onClick={() => setTabSet(!tabSet)}>
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round"><path d="M4 7h10M18 7h2M4 17h2M10 17h10" /><circle cx="16" cy="7" r="2" /><circle cx="8" cy="17" r="2" /></svg>
              </button>
              {tabSet && <div className="ctx-overlay" onClick={() => setTabSet(false)} />}
              {tabSet && (
                <div className="tab-menu panel-float" style={{ position: 'absolute', right: 0, top: 'calc(100% + 6px)', left: 'auto' }}>
                  <div className="dim" style={{ fontSize: 11, padding: '2px 8px 6px' }}>Show as tabs</div>
                  {ALL_FOLDERS.map((f) => <label key={f} className="chk"><input type="checkbox" checked={pinned.includes(f)} onChange={() => setPins(pinned.includes(f) ? pinned.filter((x) => x !== f) : [...pinned, f])} /> {f}</label>)}
                </div>
              )}
            </div>
          </div>
          <div className="center">
            {/* Canvas stays mounted so state and viewport survive tab switches */}
            <div style={{ display: tab === 'canvas' ? 'block' : 'none', position: 'absolute', inset: 0 }}><Canvas /></div>
            {tab.startsWith('folder:') && <FolderGrid folder={tab.slice(7)} onOpen={open} />}
            {files.map((f) => tab === 'file:' + f.path && <FilePreview key={f.path} file={f} />)}
          </div>
        </div>
        <div className="pane right"><div className="resizer l" onPointerDown={drag('right')} onDoubleClick={() => setWidths((w) => ({ ...w, right: 380 }))} title="Drag to resize (double-click to reset)" /><ChatPanel /></div>
      </div>
      {dlg === 'cost' && <CostPanel onClose={() => setDlg(null)} />}
      {dlg === 'memory' && <MemoryDialog id={project.id} onClose={() => setDlg(null)} />}
      {tabMenu && (
        <div className="ctx-overlay" onClick={() => setTabMenu(null)} onContextMenu={(e) => { e.preventDefault(); setTabMenu(null) }}>
          <div className="tab-menu panel-float" style={{ left: tabMenu.x, top: tabMenu.y }}>
            <button onClick={() => closeFile(tabMenu.path)}>Close</button>
            <button disabled={files.length < 2} onClick={() => { setFiles((x) => x.filter((f) => f.path === tabMenu.path)); setTab('file:' + tabMenu.path) }}>Close others</button>
            <button onClick={() => { setFiles([]); setTab('canvas') }}>Close all</button>
          </div>
        </div>
      )}
      {dlg === 'import' && <ImportDialog projectId={project.id} onClose={() => setDlg(null)} onDone={async () => { setDlg(null); await reloadWorkflow(); refreshAssets(); setTab('canvas') }} />}
      {toast && <div className="toast">{toast}</div>}
    </div>
  )
}
