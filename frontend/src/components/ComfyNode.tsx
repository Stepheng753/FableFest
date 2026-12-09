import Md from './Md'
import { Handle, Position, type NodeProps } from '@xyflow/react'
import { useState } from 'react'
import { api } from '../api'
import { useStudio } from '../store'
import { NodeIcon, TYPE_LABEL } from './Icons'
import { portColor, type Field, type GNode, type Widget } from '../types'

export type NodeData = { node: GNode; level: string | null; onWidget: (nodeId: string, name: string, v: any) => void; onTitle?: (nodeId: string, title: string) => void; onEnter: (sgId: string) => void }

const isText = (w: Widget) => w.type === 'STRING' && (['text', 'prompt', 'negative_prompt'].includes(w.name) || String(w.value ?? '').length > 60)
const isCombo = (w: Widget) => w.type === 'COMBO' || /(_name|_model|model)$/.test(w.name)

function fieldFor(fields: Field[], n: GNode, w: Widget, level: string | null): Field | undefined {
  if (level) return undefined
  return fields.find((f) => f.path === `${n.id}.inputs.${w.name}` || (f.widget && f.widget.node === n.id && f.widget.name === w.name))
}

const UNITS: Record<string, string> = { width: 'px', height: 'px', duration: 's' }

function RoText({ text }: { text: string }) {
  const [open, setOpen] = useState(false)
  const long = text.length > 140
  return (
    <div className="ro-wrap">
      <div className={'ro-text nowheel' + (open ? ' open' : '')}>{text || '—'}</div>
      {long && <button className="ro-more nodrag" onClick={() => setOpen(!open)}>{open ? 'Show less ⌃' : 'Show more ⌄'}</button>}
    </div>
  )
}

export default function ComfyNode({ data, selected }: NodeProps) {
  const { node: n, level, onWidget, onTitle, onEnter } = data as unknown as NodeData
  const [editTitle, setEditTitle] = useState<string | null>(null)
  const { fields, inputs, project, assets, setInput, previews, startRun, run, provider, openAsset, meta, refreshAssets, setToast } = useStudio()
  const [stitching, setStitching] = useState(false)
  const [over, setOver] = useState(false)
  const [writing, setWriting] = useState('')
  const isSg = !!n.subgraph
  const isNote = n.note !== null && n.note !== undefined
  const isLoad = n.type === 'LoadImage'
  const imgW = n.widgets.find((w) => w.name === 'image')

  const val = (w: Widget) => {
    const f = fieldFor(fields, n, w, level)
    return f && inputs[f.key] !== undefined ? inputs[f.key] : w.value
  }
  const set = (w: Widget, v: any) => {
    const f = fieldFor(fields, n, w, level)
    if (f) setInput(f.key, v)
    onWidget(n.id, w.name, v)
  }
  const active = !!run && ['running', 'queued'].includes(run.state)
  const rs = active ? run?.nodes?.[n.id] : undefined
  const runCls = rs ? ` run-${rs}` : ''
  const wv = (name: string) => String(n.widgets.find((w) => w.name === name)?.value ?? '')
  const promptLinked = isLoad && n.inputs.some((p) => p.name === 'prompt' && p.linked)
  const runWriter = async (apply: boolean, scriptOnly = false) => {
    const st = useStudio.getState()
    if (!st.project) return
    setWriting(scriptOnly ? 'into' : apply ? 'build' : 'gen')
    try {
      const r = await api.aiWrite(st.project.id, { mode: wv('mode') || 'shot', instruction: wv('instruction'), graph: st.graph, node_id: n.id, apply, chain: wv('frames') === 'chain', script_only: scriptOnly })
      if (scriptOnly) { await st.reloadWorkflow(); st.refreshAssets(); st.setToast('Script written into the Script node') }
      else if (apply) { await st.reloadWorkflow(); st.refreshAssets(); st.setToast('Script written and the shots were built from it') }
      else {
        onWidget(n.id, 'result', r.text)
        const g = useStudio.getState().graph
        const lv = (nodes: GNode[]) => nodes.map((x) => (x.id === n.id ? { ...x, widgets: x.widgets.map((w) => (w.name === 'result' ? { ...w, value: r.text } : w)) } : x))
        try { const s2 = await api.syncScript(st.project.id, { ...g, nodes: level ? g.nodes : lv(g.nodes) }); useStudio.getState().setGraph(s2.graph, false) } catch { /* local only */ }
      }
    } catch (e: any) { st.setToast(e.message) }
    setWriting('')
  }
  const genImage = async () => {
    const st = useStudio.getState()
    if (!st.project) return
    setWriting('img')
    try { const r = await api.aiImage(st.project.id, st.graph, n.id); st.setGraph(r.graph, false); st.refreshAssets(); st.refreshCosts(); st.setToast(`Saved ${r.path}`) }
    catch (e: any) { st.setToast(e.message) }
    setWriting('')
  }
  const imgPath = isLoad && imgW ? String(val(imgW) ?? '') : ''
  const hasAsset = !!imgPath && assets.files.some((a) => a.path === imgPath)

  return (
    <div className={`cnode${runCls}${selected ? ' selected' : ''}${isSg ? ' sg' : ''}${isNote ? ' note' : ''}${n.type === 'ScriptNote' ? ' script' : ''}`} style={{ width: Math.min(Math.max(n.size[0], 240), isNote ? 820 : 560) }}>
      <div className={'hd t-' + n.type}>
        <span className="nicon" title={TYPE_LABEL[n.type] || n.type}>{isSg ? '◈' : <NodeIcon type={n.type} />}</span>
        {editTitle !== null ? (
          <input className="title-edit nodrag" autoFocus value={editTitle} onChange={(e) => setEditTitle(e.target.value)}
            onBlur={() => { if (editTitle.trim() && editTitle.trim() !== n.title) onTitle?.(n.id, editTitle.trim()); setEditTitle(null) }}
            onKeyDown={(e) => { if (e.key === 'Enter') (e.target as HTMLInputElement).blur(); if (e.key === 'Escape') setEditTitle(null) }} />
        ) : (
          <span className="title" title="Double-click to rename" onDoubleClick={() => onTitle && setEditTitle(n.title)}>{n.title}</span>
        )}
        {TYPE_LABEL[n.type] && <span className="tlabel">{TYPE_LABEL[n.type]}</span>}
      </div>
      {isNote && (n.outputs.length > 0 || n.inputs.length > 0) && (
        <div className="ports"><div>{n.inputs.map((p, i) => (
          <div key={i} className="prow"><Handle type="target" id={`in-${i}`} position={Position.Left} style={{ background: portColor(p.type) }} />{p.label || p.name}</div>
        ))}</div>{<div>{n.outputs.map((p, i) => (
          <div key={i} className="prow out">{p.name}<Handle type="source" id={`out-${i}`} position={Position.Right} style={{ background: portColor(p.type) }} /></div>
        ))}</div>}</div>
      )}
      {isNote && n.type === 'ScriptNote' && (n as any).source ? (
        <>
          <div className="md nodrag nowheel"><Md>{n.note ?? ''}</Md></div>
          <button className="shot-btn nodrag" onClick={() => openAsset((n as any).source)}>✎ Open &amp; edit script</button>
        </>
      ) : isNote ? <div className="md nodrag nowheel"><Md>{n.note ?? ''}</Md></div> : (
        <>
          {(n.inputs.length > 0 || n.outputs.length > 0) && (
            <div className="ports">
              <div>{n.inputs.map((p, i) => (!p.widget || p.linked) && (
                <div key={i} className="prow"><Handle type="target" id={`in-${i}`} position={Position.Left} style={{ background: portColor(p.type) }} />{p.label || p.name}</div>
              ))}</div>
              <div>{n.outputs.map((p, i) => (
                <div key={i} className="prow out">{p.name}<Handle type="source" id={`out-${i}`} position={Position.Right} style={{ background: portColor(p.type) }} /></div>
              ))}</div>
            </div>
          )}
          {isLoad && (
            <div className={'imgprev nodrag' + (over ? ' over' : '')} title={meta[imgPath]?.prompt || imgPath}
              onDragOver={(e) => { if (e.dataTransfer.types.includes('application/x-asset')) { e.preventDefault(); setOver(true) } }} onDragLeave={() => setOver(false)}
              onDrop={(e) => { e.preventDefault(); e.stopPropagation(); setOver(false); const p = e.dataTransfer.getData('application/x-asset'); if (!p || !imgW) return; if (assets.files.find((a) => a.path === p)?.kind !== 'image') { useStudio.getState().setToast('Load Image only takes images, not ' + (p.split('.').pop() || 'that file')); return } set(imgW, p) }}>
              {hasAsset && project ? <img src={api.fileUrl(project.id, imgPath)} alt="" /> : 'Drop an image asset here'}
            </div>
          )}
          {isLoad && !n.widgets.some((w) => w.name === 'prompt') && meta[imgPath]?.prompt && (
            <div className="w area"><label>prompt · reference</label><RoText text={meta[imgPath].prompt} /></div>
          )}
          {(n.type === 'Wan22ImageToVideo' || n.type === 'StitchFilm') && previews[n.id] && project && (
            <div className="imgprev vid nodrag"><video key={previews[n.id]} src={api.fileUrl(project.id, previews[n.id])} controls loop preload="metadata" /></div>
          )}
          {n.type === 'StitchFilm' && project && (
            <button className="shot-btn nodrag" disabled={stitching} title="Join each shot's newest clip into the film. No rendering, no cost."
              onClick={async () => {
                setStitching(true)
                try { await api.stitchFilm(project.id); await refreshAssets(); setToast('Film stitched.') } catch (e: any) { setToast('Could not stitch: ' + e.message) } finally { setStitching(false) }
              }}>{stitching ? 'Stitching…' : previews[n.id] ? '↻ Re-stitch existing clips (free)' : '🎞 Stitch existing clips (free)'}</button>
          )}
          {n.type === 'Wan22ImageToVideo' && (
            <button className="shot-btn nodrag" disabled={!!run && ['queued', 'running', 'awaiting_approval'].includes(run.state)}
              title="Render only this shot (the film is re-stitched from every shot's newest clip)" onClick={() => startRun(false, [n.id])}>
              {previews[n.id] ? '↻ Re-render this shot' : '▶ Render this shot'}</button>
          )}
          {n.type === 'AIWriter' && (
            <div className="body nodrag aiw">
              <div className="w"><label>writes</label>
                <select value={wv('mode') || 'shot'} onChange={(e) => onWidget(n.id, 'mode', e.target.value)}>
                  <option value="script">a script</option><option value="image">an image prompt</option><option value="shot">a video shot prompt</option>
                </select></div>
              <div className="w area"><label>idea / instructions</label>
                <textarea className="nowheel" value={wv('instruction')} placeholder={wv('mode') === 'script' ? 'e.g. a 4-shot story about two bears making up' : 'what should it write? (it also reads the wired-in text and the project script)'}
                  onChange={(e) => onWidget(n.id, 'instruction', e.target.value)} /></div>
              {wv('mode') === 'script' ? (
                <>
                  <div className="w"><label>pictures</label>
                    <select value={wv('frames') || 'single'} onChange={(e) => onWidget(n.id, 'frames', e.target.value)}>
                      <option value="single">one per shot</option><option value="chain">shared start and end (N+1)</option>
                    </select></div>
                  <button className="shot-btn" disabled={!!writing || !wv('instruction').trim()} title="Replaces the text of the Script node this feeds; the shots, pictures and wiring stay as they are"
                    onClick={() => runWriter(true, true)}>{writing === 'into' ? 'Writing…' : 'Write into the Script node'}</button>
                  <button className="shot-btn" disabled={!!writing || !wv('instruction').trim()} title="Writes the script, then builds one image prompt, picture and shot per '### Shot' section and wires them all up"
                    onClick={() => runWriter(true)}>{writing === 'build' ? 'Writing and building…' : 'Write script and rebuild all the shots'}</button>
                  <button className="shot-btn" disabled={!!writing || !wv('instruction').trim()} onClick={() => runWriter(false)}>{writing === 'gen' ? 'Writing…' : 'Preview the script only'}</button>
                </>
              ) : (
                <button className="shot-btn" disabled={!!writing} onClick={() => runWriter(false)}>{writing === 'gen' ? 'Writing…' : wv('result') ? 'Write again' : 'Write it'}</button>
              )}
              <div className="w area"><label>result · output</label><RoText text={wv('result') || 'Nothing written yet. Press the button, or it writes on the spot when you press Run.'} /></div>
            </div>
          )}
          {isLoad && promptLinked && (
            <button className="shot-btn nodrag" disabled={!!writing} title="Writes the prompt if needed, then generates this picture with your character sheets as references (image cost)"
              onClick={genImage}>{writing === 'img' ? 'Generating…' : hasAsset ? 'Regenerate this picture' : 'Generate this picture'}</button>
          )}
          <div className="body nodrag">
            {n.widgets.filter((w) => n.type !== 'AIWriter' && !(provider === 'gemini' && n.type === 'Wan22ImageToVideo' && ['enable_turbo_mode', 'noise_seed'].includes(w.name))).map((w) => {
              const v = val(w)
              if (n.type === 'LoadAudio' && w.name === 'audio') return (
                <div className="w" key={w.name}><label>track</label>
                  <select value={String(v ?? '')} onChange={(e) => set(w, e.target.value)}>
                    <option value="">(none)</option>
                    {assets.files.filter((a) => a.kind === 'audio').map((a) => <option key={a.path} value={a.path}>🎵 {a.name}</option>)}
                  </select></div>)
              if (w.type === 'BOOLEAN') return (
                <div className="w" key={w.name}><label>{w.name}</label><span style={{ flex: 1 }} />
                  <input type="checkbox" style={{ flex: 'none' }} checked={!!v} onChange={(e) => set(w, e.target.checked)} /></div>)
              const fromScript = n.type === 'Wan22ImageToVideo' && n.inputs.some((p) => p.name === 'prompt' && p.linked)
              if (w.name === 'prompt' && (n.type === 'LoadImage' || n.type === 'LoadAudio' || n.type === 'Wan22ImageToVideo')) return (
                <div className="w area" key={w.name}><label>prompt{n.type === 'Wan22ImageToVideo' ? (fromScript ? ' · from the script' : '') : ' · reference'}</label>
                  <RoText text={(n.type === 'LoadImage' && meta[imgPath]?.prompt) || String(v ?? '') || (n.type === 'Wan22ImageToVideo' ? 'Connect a script “Shot N” port to the prompt input.' : '—')} /></div>)
              if (isText(w)) return (
                <div className="w area" key={w.name}><label>{w.name}</label><textarea className="nowheel" value={String(v ?? '')} onChange={(e) => set(w, e.target.value)} /></div>)
              if (w.type === 'INT' || w.type === 'FLOAT') {
                const step = w.name === 'duration' ? 1 : (w.name === 'width' || w.name === 'height') ? 64 : w.type === 'INT' ? 1 : 0.1
                const bump = (d: number) => set(w, Math.max(0, Math.round(((Number(v) || 0) + d * step) * 100) / 100))
                return (
                  <div className="w" key={w.name}><label>{w.name}</label><span style={{ flex: 1 }} />
                    <button className="step" title={`− ${step}`} onClick={() => bump(-1)}>−</button>
                    <input className="num" type="number" value={v ?? 0} onChange={(e) => set(w, e.target.value === '' ? 0 : Number(e.target.value))} />
                    <button className="step" title={`+ ${step}`} onClick={() => bump(1)}>+</button>
                    {UNITS[w.name] && <span className="unit">{UNITS[w.name]}</span>}
                  </div>)
              }
              return (
                <div className="w" key={w.name}><label title={isCombo(w) ? 'model / option' : ''}>{w.name}</label>
                  <input type="text" value={String(v ?? '')} onChange={(e) => set(w, e.target.value)} /></div>)
            })}
          </div>
          {isSg && <div className="enter nodrag" onClick={() => onEnter(n.subgraph!)}>Enter subgraph ⤵</div>}
        </>
      )}
    </div>
  )
}
