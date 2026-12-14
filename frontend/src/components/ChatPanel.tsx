import Md from './Md'
import { unlock } from './AccessGate'
import { useEffect, useRef, useState } from 'react'
import { api, fmtSize } from '../api'
import { useStudio } from '../store'
import type { ChatMsg } from '../types'

const OPTIONS = [
  { k: 'A', t: 'Make a video from these files', d: 'Build a shot graph from your assets and run it', p: 'Make a 3-shot video from the files in this project' },
  { k: 'B', t: 'Write a story or script first', d: 'Draft a script into Episodes and add it to the canvas', p: 'Write a short script for a 5-shot microdrama' },
  { k: 'C', t: 'Generate images from them', d: 'Create reference images for each scene', p: 'Generate images from these files' },
  { k: 'D', t: 'Tell me what’s in here', d: 'Summarize the project files', p: 'Tell me what is in here' },
]

export default function ChatPanel() {
  const { project, assets, context, toggleContext, reloadWorkflow, refreshAssets, refreshCosts, run, setToast, provider, locked, setLocked } = useStudio()
  const [msgs, setMsgs] = useState<ChatMsg[]>([])
  const [text, setText] = useState('')
  const histIdx = useRef(-1)   // which earlier message the Up arrow is showing (-1 = the draft being typed)
  const draft = useRef('')
  const [busy, setBusy] = useState(false)
  const [drop, setDrop] = useState(false)
  const end = useRef<HTMLDivElement>(null)
  useEffect(() => { if (project && !locked) api.chatHistory(project.id).then(setMsgs).catch(() => {}); else setMsgs([]) }, [project?.id, locked])
  useEffect(() => { end.current?.scrollIntoView({ behavior: 'smooth' }) }, [msgs, busy])
  if (!project) return null

  const send = async (m: string) => {
    if (!m.trim() || busy) return
    setMsgs((x) => [...x, { role: 'user', content: m }]); setText(''); setBusy(true)
    try {
      const r = await api.chat(project.id, m, context.join(', '), provider)
      setMsgs((x) => [...x, { role: 'assistant', content: r.reply, actions: r.actions, notice: r.notice }])
      if (r.graph_changed) { await reloadWorkflow(); useStudio.getState().requestTidy() }
      await refreshAssets()
      refreshCosts()
    } catch (e: any) { setToast('Agent error: ' + e.message) }
    setBusy(false)
  }
  if (locked) return (
    <>
      <div className="pane-head"><span className="name"><span style={{ color: '#a78bfa' }}>✦</span> Agent</span></div>
      <div className="chat-locked">
        <b>The AI tools are locked</b>
        <p className="dim">You can browse the whole project. Unlock to chat with the agent, edit the workflow and render.</p>
        <button className="pill accent" onClick={async () => { if (await unlock()) setLocked(false) }}>Unlock</button>
      </div>
    </>
  )
  const imgs = assets.files.filter((f) => f.kind === 'image').length, vids = assets.files.filter((f) => f.kind === 'video').length

  return (
    <>
      <div className="pane-head"><span className="name"><span style={{ color: '#a78bfa' }}>✦</span> Agent</span><span style={{ flex: 1 }} />
        <button className="icon-btn" title="Clear view" onClick={() => setMsgs([])}>↺</button></div>
      <div className="chat-body">
        {msgs.length === 0 && (
          <div className="msg assistant">
            <div className="agent-lbl">FABLEFEST AGENT</div>
            <p>This project has <b>{assets.files.length}</b> files ({imgs} images, {vids} videos, {fmtSize(project.total_size)}) in {assets.folders.length} folders. {context.length ? `Context: ${context.join(', ')}.` : ''} I can write scripts, generate content, and build or edit the node graph for you. What would you like?</p>
            {OPTIONS.map((o) => <button key={o.k} className="opt" onClick={() => send(o.p)}><span className="letter">{o.k}</span><span><b>{o.t}</b><small>{o.d}</small></span></button>)}
          </div>
        )}
        {msgs.map((m, i) => (
          <div key={i} className={'msg ' + m.role}>
            {m.role === 'user' ? m.content : <Md>{m.content}</Md>}
            {m.notice && <div className="dim" style={{ marginTop: 4 }}>{m.notice}</div>}
            {m.actions?.map((a, j) => <span key={j} className="act">{a.tool}{a.result?.error ? ' ✕' : ' ✓'}</span>)}
          </div>
        ))}
        {busy && <div className="msg assistant dim">Thinking…</div>}
        {run?.state === 'awaiting_approval' && <div className="msg assistant warn warn">A render is waiting for your approval on the canvas.</div>}
        <div ref={end} />
      </div>
      <div className={'chat-foot' + (drop ? ' ctx-drop' : '')}
        onDragOver={(e) => { if (e.dataTransfer.types.includes('application/x-ctx')) { e.preventDefault(); setDrop(true) } }} onDragLeave={() => setDrop(false)}
        onDrop={(e) => { setDrop(false); const p = e.dataTransfer.getData('application/x-ctx'); if (p) { e.preventDefault(); if (!context.includes(p)) toggleContext(p) } }}>
        <textarea value={text} placeholder="Describe it, e.g. “make a 5-shot microdrama about a haunted noodle shop”" onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); histIdx.current = -1; send(text); return }
            const el = e.currentTarget, sent = msgs.filter((m) => m.role === 'user').map((m) => m.content)
            if (e.key === 'ArrowUp' && el.selectionStart === 0 && el.selectionEnd === 0 && histIdx.current < sent.length - 1) {   // like a terminal: Up brings back your earlier prompts
              e.preventDefault()
              if (histIdx.current === -1) draft.current = text
              histIdx.current += 1; setText(sent[sent.length - 1 - histIdx.current])
              setTimeout(() => el.setSelectionRange(0, 0), 0)
            } else if (e.key === 'ArrowDown' && histIdx.current >= 0 && el.selectionStart === text.length) {
              e.preventDefault()
              histIdx.current -= 1; setText(histIdx.current === -1 ? draft.current : sent[sent.length - 1 - histIdx.current])
            }
          }} />
        <div className="row ctx-row">
          {context.map((c) => <button key={c} className="chip on" title="Remove from context" onClick={() => toggleContext(c)}>{c.split('/').pop()} ✕</button>)}
          {['Audio', 'Characters', 'Episodes', 'Scenes', 'Films'].filter((f) => !context.includes(f)).map((f) => <button key={f} className="chip" title={`Add the ${f} folder to the chat's context`} onClick={() => toggleContext(f)}>{f} +</button>)}
        </div>
        <div className="row">
          <button className="send" disabled={busy || !text.trim()} onClick={() => send(text)}>↑</button>
        </div>
      </div>
    </>
  )
}
