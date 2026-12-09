import { useMemo, useRef, useState } from 'react'
import { api, fmtSize } from '../api'
import { useStudio } from '../store'
import type { AssetFile } from '../types'

const ICON: Record<string, string> = { image: '🖼', video: '🎬', audio: '🎵', file: '📄' }

export type Preview = AssetFile | null

const FOLDERS = ['Audio', 'Characters', 'Episodes', 'Films', 'Scenes']

export default function AssetPanel({ onOpen }: { onOpen: (f: AssetFile, keep?: boolean) => void }) {
  const { project, assets, refreshAssets, setToast, meta } = useStudio()
  const [q, setQ] = useState('')
  const [open, setOpen] = useState<Record<string, boolean>>({})
  const [folder, setFolder] = useState('')
  const [kind, setKind] = useState<'all' | 'image' | 'video' | 'file'>('all')
  const [sel, setSel] = useState<Set<string>>(new Set())
  const [sub, setSub] = useState(true)
  const [over, setOver] = useState(false)
  const [stitching, setStitching] = useState(false)
  const fileInput = useRef<HTMLInputElement>(null)
  if (!project) return null

  const [upMenu, setUpMenu] = useState(false)
  const upTarget = useRef('')
  const upload = async (files: FileList | File[], into = folder) => {
    if (!files.length) return
    try { await api.upload(project.id, files, into); await refreshAssets(); setToast(`Uploaded ${files.length} file(s)`) } catch (e: any) { setToast(e.message) }
  }

  // selection order = clip order (ctrl/cmd-click in the order you want, or Select all for name order)
  const selVideos = [...sel].filter((p) => assets.files.find((f) => f.path === p)?.kind === 'video')
  const selMusic = [...sel].find((p) => assets.files.find((f) => f.path === p)?.kind === 'audio')
  const stitchSel = async () => {
    const name = prompt('Name for the finished film', 'film')
    if (!name) return
    setStitching(true)
    try {
      const r = await api.stitch(project.id, selVideos, name, selMusic)
      await refreshAssets(); setSel(new Set()); setToast(`Saved ${r.path}`)
      const f = (await api.assets(project.id)).files.find((x) => x.path === r.path)
      if (f) onOpen(f)
    } catch (e: any) { setToast('Stitch failed: ' + e.message) }
    setStitching(false)
  }

  const tree = useMemo(() => {
    const f = q.toLowerCase()
    const rows: { depth: number; path: string; name: string; isDir: boolean; size?: number; file?: AssetFile }[] = []
    const walk = (parent: string, depth: number) => {
      const dirs = assets.folders.filter((d) => (d.includes('/') ? d.slice(0, d.lastIndexOf('/')) : '') === parent)
      const files = assets.files.filter((x) => (x.path.includes('/') ? x.path.slice(0, x.path.lastIndexOf('/')) : '') === parent)
      dirs.forEach((d) => {
        rows.push({ depth, path: d, name: d.split('/').pop()!, isDir: true })
        if (open[d] !== false) walk(d, depth + 1)
      })
      files.filter((x) => !f || x.name.toLowerCase().includes(f)).forEach((x) => rows.push({ depth, path: x.path, name: x.name, isDir: false, size: x.size, file: x }))
    }
    walk('', 0)
    return rows
  }, [assets, q, open])

  const removeFiles = async (paths: string[]) => {
    if (!project || !paths.length) return
    const what = paths.length === 1 ? paths[0].split('/').pop() : `${paths.length} files`
    if (!window.confirm(`Delete ${what}? This cannot be undone.`)) return
    try { for (const p of paths) await api.delAsset(project.id, p); setSel(new Set()); refreshAssets() } catch (e: any) { setToast(e.message) }
  }

  const grid = assets.files.filter((x) => {
    const inFolder = !folder || (sub ? x.path.startsWith(folder + '/') : x.folder === folder)
    return inFolder && (kind === 'all' || x.kind === kind || (kind === 'file' && x.kind !== 'image' && x.kind !== 'video'))
  })

  return (
    <>
      <div className="pane-head">
        <input className="filter" placeholder="Filter files" value={q} onChange={(e) => setQ(e.target.value)} />
        <div style={{ position: 'relative' }}>
          <button className={'icon-btn' + (upMenu ? ' on' : '')} title="Upload files" aria-label="Upload files" onClick={() => setUpMenu(!upMenu)}>
            <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round"><path d="M12 15V4M7.5 8.5 12 4l4.5 4.5" /><path d="M4 14v4a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-4" /></svg>
          </button>
          {upMenu && <div className="ctx-overlay" onClick={() => setUpMenu(false)} onContextMenu={(e) => { e.preventDefault(); setUpMenu(false) }} />}
          {upMenu && (
            <div className="up-menu panel-float">
              <div className="dim" style={{ fontSize: 11, padding: '2px 8px 6px' }}>Upload into…</div>
              {FOLDERS.map((f) => <button key={f} onClick={() => { upTarget.current = f; setUpMenu(false); fileInput.current?.click() }}>{f}</button>)}
            </div>
          )}
        </div>
        <input ref={fileInput} type="file" multiple hidden onChange={(e) => { if (e.target.files) upload(e.target.files, upTarget.current); e.target.value = '' }} />
      </div>
      <div className={'tree' + (over ? ' upload-drop' : '')}
        onDragOver={(e) => { if (e.dataTransfer.types.includes('Files')) { e.preventDefault(); setOver(true) } }} onDragLeave={() => setOver(false)}
        onDrop={(e) => { setOver(false); if (e.dataTransfer.files.length) { e.preventDefault(); if (FOLDERS.includes(folder.split('/')[0])) upload(e.dataTransfer.files, folder.split('/')[0]); else setToast('Select a folder first (or use the upload button) so I know where to put it.') } }}>
        <div className={'trow' + (folder === '' ? ' sel' : '')} onClick={() => setFolder('')}><span>🗂</span><span className="nm">All files</span></div>
        {tree.map((r) => (
          <div key={r.path} className={'trow' + (folder === r.path && r.isDir ? ' sel' : '')} style={{ paddingLeft: 8 + r.depth * 14 }}
            draggable onDragStart={(e) => { if (r.file) e.dataTransfer.setData('application/x-asset', r.file.path); e.dataTransfer.setData('application/x-ctx', r.isDir ? r.path : r.file!.path) }}
            onClick={() => (r.isDir ? (setFolder(r.path), setOpen({ ...open, [r.path]: open[r.path] === false })) : r.file && onOpen(r.file))} onDoubleClick={() => r.file && onOpen(r.file, true)}>
            <span className="dim">{r.isDir ? (open[r.path] === false ? '▸' : '▾') : ICON[r.file!.kind]}</span>
            <span className="nm">{r.name}</span>{!r.isDir && <span className="sz">{fmtSize(r.size!)}</span>}
            {!r.isDir && r.file && <button className="row-x" title="Delete this file" aria-label="Delete file" onClick={(e) => { e.stopPropagation(); removeFiles([r.file!.path]) }}>
              <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round"><path d="M4 7h16M10 11v6M14 11v6M6 7l1 12a2 2 0 0 0 2 2h6a2 2 0 0 0 2-2l1-12M9 7V4h6v3" /></svg></button>}
          </div>
        ))}
        {assets.files.length === 0 && <div className="dim" style={{ padding: 14 }}>No files yet. Upload or drop files here, or ask the agent to generate some.</div>}
      </div>
      <div style={{ borderTop: '1px solid var(--line)', maxHeight: '46%', display: 'flex', flexDirection: 'column', minHeight: 140 }}>
        <div className="filters">
          {(['all', 'image', 'video', 'file'] as const).map((k) => <button key={k} className={'chip' + (kind === k ? ' on' : '')} onClick={() => setKind(k)}>{k === 'all' ? 'All' : k === 'image' ? 'Images' : k === 'video' ? 'Videos' : 'Files'}</button>)}
          <button className="chip" onClick={() => setSel(sel.size === grid.length ? new Set() : new Set(grid.map((g) => g.path)))}>Select all</button>
          <label className="dim" style={{ fontSize: 11 }}><input type="checkbox" checked={sub} onChange={(e) => setSub(e.target.checked)} /> Subfolders</label>
          {(selVideos.length >= 2 || (selVideos.length === 1 && selMusic)) && <button className="chip on" disabled={stitching} onClick={stitchSel}>{stitching ? 'Stitching…' : `🎞 Stitch ${selVideos.length} video${selVideos.length > 1 ? 's' : ''}${selMusic ? ' + music' : ''}`}</button>}
          {sel.size > 0 && <button className="chip" onClick={() => removeFiles([...sel])}>Delete {sel.size}</button>}
        </div>
        <div className="grid">
          {grid.map((f) => (
            <div key={f.path} className={'thumb' + (sel.has(f.path) ? ' sel' : '')} draggable title={(meta[f.path]?.prompt ? meta[f.path].prompt + '\n\n' : '') + f.path}
              onDragStart={(e) => { e.dataTransfer.setData('application/x-asset', f.path); e.dataTransfer.setData('application/x-ctx', f.path) }}
              onClick={(e) => { if (e.metaKey || e.ctrlKey || e.shiftKey) { const n = new Set(sel); n.has(f.path) ? n.delete(f.path) : n.add(f.path); setSel(n) } else onOpen(f) }} onDoubleClick={() => onOpen(f, true)}>
              {f.kind === 'image' ? <img src={api.fileUrl(project.id, f.path)} alt={f.name} loading="lazy" />
                : f.kind === 'video' ? <video src={api.fileUrl(project.id, f.path) + '#t=0.3'} muted preload="metadata" />
                : <div className="ficon">{ICON[f.kind]}</div>}
              <span className="badge">{f.kind === 'video' ? '▶' : f.name.split('.').pop()}</span>
              <div className="cap">{f.name}</div>
              <button className="thumb-x" title="Delete this file" aria-label="Delete file" onClick={(e) => { e.stopPropagation(); removeFiles([f.path]) }}>✕</button>
            </div>
          ))}
        </div>
      </div>
    </>
  )
}
