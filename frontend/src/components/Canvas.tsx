import { Background, BackgroundVariant, Controls, MiniMap, ReactFlow, SelectionMode, ReactFlowProvider, useReactFlow, applyNodeChanges, applyEdgeChanges, type Connection, type Edge, type Node, type NodeChange, type EdgeChange } from '@xyflow/react'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { api } from '../api'
import { useStudio } from '../store'
import { portColor, type GLink, type GNode, type Graph } from '../types'
import ComfyNode from './ComfyNode'
import LinkEdge from './LinkEdge'
import RunPanel from './RunPanel'
import { AddIcon, FocusIcon, RedoIcon, TidyIcon, UndoIcon } from './Icons'
import { tidy } from '../layout'

const nodeTypes = { comfy: ComfyNode }
const edgeTypes = { link: LinkEdge }

function Inner() {
  const { project, graph, setGraph, subgraphPath, setSubgraph, warnings, run, startRun, approveRun, cancelRun, runOpts, setRunOpts, undo, redo, canUndo, canRedo, locked } = useStudio()
  const [focusId, setFocusId] = useState<string | null>(null)
  const [focusOn, setFocusOn] = useState(false)
  const [panel, setPanel] = useState<'add' | 'warn' | null>(null)
  const [catalog, setCatalog] = useState<any[]>([])
  const [rfNodes, setRfNodes] = useState<Node[]>([])
  const [rfEdges, setRfEdges] = useState<Edge[]>([])
  const rf = useReactFlow()
  useEffect(() => {
    const k = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement
      if (t instanceof HTMLInputElement || t instanceof HTMLTextAreaElement || t instanceof HTMLSelectElement) return
      if (!(e.ctrlKey || e.metaKey) || e.altKey) return
      const key = e.key.toLowerCase()
      if (key === 'z' && !e.shiftKey) { e.preventDefault(); undo() }
      else if ((key === 'z' && e.shiftKey) || key === 'y') { e.preventDefault(); redo() }
    }
    window.addEventListener('keydown', k); return () => window.removeEventListener('keydown', k)
  }, [undo, redo])
  useEffect(() => { api.catalog().then(setCatalog).catch(() => {}) }, [])

  const sg = subgraphPath ? graph.subgraphs[subgraphPath] : null
  const levelNodes: GNode[] = sg ? sg.nodes : graph.nodes
  const levelLinks: GLink[] = sg ? sg.links : graph.links

  const dragging = useRef(false)
  const live = useRef({ nodes: levelNodes, links: levelLinks })   // the newest nodes and links, so several changes in one tick (deleting a selection) build on each other
  live.current = { nodes: levelNodes, links: levelLinks }
  const setLevel = useCallback((nodes: GNode[], links: GLink[], history = true) => {
    live.current = { nodes, links }
    const g: Graph = sg ? { ...graph, subgraphs: { ...graph.subgraphs, [sg.id]: { ...sg, nodes, links } } } : { ...graph, nodes, links }
    setGraph(g, true, history)
  }, [graph, sg, setGraph])

  const onWidget = useCallback((nodeId: string, name: string, v: any) => {
    setLevel(levelNodes.map((n) => (n.id === nodeId ? { ...n, widgets: (n.widgets.some((w) => w.name === name) ? n.widgets.map((w) => (w.name === name ? { ...w, value: v } : w)) : [...n.widgets, { name, type: 'STRING', value: v }]) } : n)), levelLinks)
  }, [levelNodes, levelLinks, setLevel])

  const onTitle = useCallback((nodeId: string, title: string) => {
    setLevel(levelNodes.map((n) => (n.id === nodeId ? { ...n, title } : n)), levelLinks)
  }, [levelNodes, levelLinks, setLevel])

  // graph -> react flow (rebuilt on structural changes; positions come from the graph)
  useEffect(() => {
    setRfNodes((prev) => levelNodes.map((n) => ({
      id: n.id, type: 'comfy', position: { x: n.pos[0], y: n.pos[1] }, selected: prev.find((p) => p.id === n.id)?.selected, measured: prev.find((p) => p.id === n.id)?.measured,
      data: { node: n, level: subgraphPath, onWidget, onTitle, onEnter: setSubgraph } as any,
    })))
    const byId = Object.fromEntries(levelNodes.map((n) => [n.id, n]))
    setRfEdges(levelLinks.filter((l) => byId[l.from] && byId[l.to]).map((l) => ({
      id: `l${l.id}`, type: 'link', source: l.from, target: l.to, sourceHandle: `out-${l.fromSlot}`, targetHandle: `in-${l.toSlot}`,
      style: { stroke: portColor(l.type), strokeWidth: 2 }, animated: false,
    })))
  }, [levelNodes, levelLinks, subgraphPath, onWidget, onTitle, setSubgraph])

  // focus: dim everything that is not the clicked node or directly wired to it
  const near = useMemo(() => {
    if (!focusOn || !focusId) return null
    // the whole path: everything upstream (feeds it) and downstream (it feeds), not just direct neighbours
    const ids = new Set([focusId])
    const walk = (from: 'from' | 'to', to: 'from' | 'to') => {
      const q = [focusId]
      while (q.length) { const c = q.pop()!; levelLinks.forEach((l) => { if (l[to] === c && !ids.has(l[from])) { ids.add(l[from]); q.push(l[from]) } }) }
    }
    walk('from', 'to'); walk('to', 'from')
    return ids
  }, [focusOn, focusId, levelLinks])
  const shownNodes = useMemo(() => (near ? rfNodes.map((n) => ({ ...n, style: { ...n.style, opacity: near.has(n.id) ? 1 : 0.22, transition: 'opacity .15s' } })) : rfNodes), [rfNodes, near])
  const shownEdges = useMemo(() => (near ? rfEdges.map((e) => ({ ...e, style: { ...e.style, opacity: near.has(e.source) && near.has(e.target) ? 1 : 0.12 } })) : rfEdges), [rfEdges, near, focusId])

  // when a project (or a subgraph) opens, frame all of its nodes instead of wherever the saved viewport happened to be
  const fitted = useRef('')
  useEffect(() => {
    const key = `${project?.id}:${subgraphPath ?? ''}`
    if (!project || fitted.current === key || rfNodes.length === 0 || rfNodes.some((n) => !n.measured?.width)) return
    fitted.current = key
    setTimeout(() => rf.fitView({ padding: 0.12, duration: 0 }), 150)   // after the no-overlap pass has settled
  }, [rfNodes, project, subgraphPath, rf])

  // never let nodes sit on top of each other: when one grows (a video loads, "Show more", a prompt changes) push whatever it now covers down
  useEffect(() => {
    if (dragging.current || rfNodes.length < 2 || rfNodes.some((n) => !n.measured?.width || !n.measured?.height)) return
    const GAP = 28, GAPX = 14, TOL = 3   // TOL: positions are saved rounded but sizes are fractional, so ignore sub-3px overlaps or it creeps forever
    const placed: { x: number; y: number; w: number; h: number }[] = []
    const newY: Record<string, number> = {}
    for (const n of [...rfNodes].sort((a, b) => a.position.y - b.position.y || a.position.x - b.position.x)) {
      const w = n.measured!.width!, h = n.measured!.height!, x = n.position.x
      let y = n.position.y, moved = true
      while (moved) {
        moved = false
        for (const p of placed) {
          if (x < p.x + p.w + GAPX && x + w + GAPX > p.x && y < p.y + p.h + GAP - TOL && y + h + GAP - TOL > p.y) { y = Math.ceil(p.y + p.h + GAP); moved = true }
        }
      }
      if (Math.abs(y - n.position.y) > 1) newY[n.id] = y
      placed.push({ x, y, w, h })
    }
    if (!Object.keys(newY).length) return
    // read the live graph (not this render's closure) so we never overwrite a position the user just set
    const st = useStudio.getState(), g0 = st.graph
    const cur = sg ? g0.subgraphs?.[sg.id] : null
    const nodes0 = cur ? cur.nodes : g0.nodes
    const upd = nodes0.map((n) => (newY[n.id] !== undefined ? { ...n, pos: [n.pos[0], Math.round(newY[n.id])] as [number, number] } : n))
    setRfNodes((prev) => prev.map((n) => (newY[n.id] !== undefined ? { ...n, position: { ...n.position, y: Math.round(newY[n.id]) } } : n)))
    st.setGraph(cur ? { ...g0, subgraphs: { ...g0.subgraphs, [sg!.id]: { ...cur, nodes: upd } } } : { ...g0, nodes: upd }, true, false)
  }, [rfNodes])

  const onNodesChange = useCallback((ch: NodeChange[]) => {
    setRfNodes((n) => applyNodeChanges(ch, n))
    const removed = ch.filter((c) => c.type === 'remove').map((c: any) => c.id)
    if (removed.length) setLevel(live.current.nodes.filter((n) => !removed.includes(n.id)), live.current.links.filter((l) => !removed.includes(l.from) && !removed.includes(l.to)))
  }, [setLevel])
  const onEdgesChange = useCallback((ch: EdgeChange[]) => {
    setRfEdges((e) => applyEdgeChanges(ch, e))
    const removed = ch.filter((c) => c.type === 'remove').map((c: any) => Number(String(c.id).slice(1)))
    if (removed.length) setLevel(live.current.nodes, live.current.links.filter((l) => !removed.includes(l.id)))
  }, [setLevel])
  const onDragStop = useCallback((_: any, node: Node) => {
    setLevel(levelNodes.map((n) => (n.id === node.id ? { ...n, pos: [Math.round(node.position.x), Math.round(node.position.y)] } : n)), levelLinks)
  }, [levelNodes, levelLinks, setLevel])

  const onConnect = useCallback((c: Connection) => {
    if (!c.source || !c.target) return
    const fs = Number(c.sourceHandle?.split('-')[1] ?? 0), ts = Number(c.targetHandle?.split('-')[1] ?? 0)
    const src = levelNodes.find((n) => n.id === c.source)!
    const id = Math.max(0, ...levelLinks.map((l) => l.id)) + 1
    const links = levelLinks.filter((l) => !(l.to === c.target && l.toSlot === ts))
    links.push({ id, from: c.source, fromSlot: fs, to: c.target, toSlot: ts, type: src.outputs[fs]?.type ?? '*' })
    setLevel(levelNodes.map((n) => (n.id === c.target ? { ...n, inputs: n.inputs.map((p, i) => (i === ts ? { ...p, linked: true } : p)) } : n)), links)
    if (!sg && src.type === 'ScriptNote') {   // a Script 'Shot N' port was wired in: pull that shot's text into the node right away
      setTimeout(async () => {
        const st = useStudio.getState()
        if (!st.project) return
        try { const r = await api.syncScript(st.project.id, st.graph); st.setGraph(r.graph, false) } catch { /* keep local */ }
      }, 0)
    }
  }, [levelNodes, levelLinks, setLevel, sg])

  const tidyTick = useStudio((s) => s.tidyTick)
  const tidyRef = useRef<() => void>(() => {})
  useEffect(() => {   // after the AI builds a workflow, arrange it once the new nodes have been measured
    if (!tidyTick) return
    const t = setTimeout(() => tidyRef.current(), 700)
    return () => clearTimeout(t)
  }, [tidyTick])

  const tidyUp = () => {
    const size = (n: GNode): [number, number] => {
      const el = document.querySelector(`.react-flow__node[data-id="${CSS.escape(n.id)}"]`) as HTMLElement | null
      return [el?.offsetWidth || n.size[0], el?.offsetHeight || n.size[1]]
    }
    setLevel(tidy(levelNodes, levelLinks, size), levelLinks)
    setTimeout(() => rf.fitView({ padding: 0.15, duration: 300 }), 60)
  }
  tidyRef.current = tidyUp

  const addNode = async (t: any) => {
    const id = String(Math.max(0, ...levelNodes.map((n) => Number(n.id) || 0)) + 1)
    const defaults: Record<string, any[]> = {
      LoadImage: [{ name: 'image', type: 'STRING', value: '' }, { name: 'prompt', type: 'STRING', value: '' }],
      Wan22ImageToVideo: [{ name: 'prompt', type: 'STRING', value: '' }, { name: 'width', type: 'INT', value: 640 }, { name: 'height', type: 'INT', value: 640 }, { name: 'duration', type: 'FLOAT', value: 5 }, { name: 'noise_seed', type: 'INT', value: 0 }, { name: 'enable_turbo_mode', type: 'BOOLEAN', value: true }],
      SaveVideo: [{ name: 'filename_prefix', type: 'STRING', value: 'video/Shot' }],
      LoadAudio: [{ name: 'audio', type: 'STRING', value: '' }],
      AIWriter: [{ name: 'mode', type: 'STRING', value: 'shot' }, { name: 'instruction', type: 'STRING', value: '' }, { name: 'result', type: 'STRING', value: '' }],
      StitchFilm: [{ name: 'name', type: 'STRING', value: 'film' }],
    }
    const isNote = t.type === 'MarkdownNote' || t.type === 'ScriptNote'
    let script: { path: string; text: string } | null = null
    if (t.type === 'ScriptNote') { const pr = useStudio.getState().project; if (pr) { try { script = await api.newScript(pr.id); useStudio.getState().refreshAssets() } catch { /* falls back to a plain note */ } } }
    // drop it in the middle of what the user is looking at, not at some fixed far-away spot
    const box = document.querySelector('.rf-wrap')?.getBoundingClientRect()
    const c = box ? rf.screenToFlowPosition({ x: box.left + box.width / 2, y: box.top + box.height / 2 }) : { x: 100, y: 100 }
    const at: [number, number] = [Math.round(c.x - 160), Math.round(c.y - 120)]
    const n: GNode = { id, type: t.type, title: t.title, pos: at, size: [320, 200], mode: 0,
      inputs: t.inputs.map((p: any) => ({ ...p, label: null, linked: false, widget: false })), outputs: t.outputs, widgets: defaults[t.type] ?? [],
      subgraph: null, note: script ? script.text : isNote ? 'Write notes in the agent chat.' : null, promoted: [] }
    if (script) (n as any).source = script.path
    setLevel([...levelNodes, n], levelLinks)
    if (script) setTimeout(() => useStudio.getState().openAsset(script!.path), 120)   // open it so it can be written straight away
    setPanel(null)
    setTimeout(() => {   // select it so it is highlighted, and bring it into view
      setRfNodes((prev) => prev.map((x) => ({ ...x, selected: x.id === id })))
      rf.setCenter(at[0] + 160, at[1] + 120, { zoom: Math.max(rf.getZoom(), 0.8), duration: 350 })
    }, 80)
  }

  const shotCount = levelNodes.filter((n) => n.type === 'Wan22ImageToVideo').length
  const [optsOpen, setOptsOpen] = useState(false)
  const running = !!run && ['queued', 'running'].includes(run.state)

  return (
    <div className="rf-wrap">
      <ReactFlow nodes={shownNodes} edges={shownEdges} onNodeClick={(_, n) => setFocusId(n.id)} onPaneClick={() => setFocusId(null)} nodeTypes={nodeTypes} edgeTypes={edgeTypes} onNodesChange={onNodesChange} onEdgesChange={onEdgesChange} onConnect={onConnect}
        onNodeDragStart={() => { dragging.current = true }} onNodeDragStop={(e, n) => { dragging.current = false; onDragStop(e, n) }} fitView fitViewOptions={{ padding: 0.15 }} selectionOnDrag panOnDrag={[1, 2]} selectionMode={SelectionMode.Partial} multiSelectionKeyCode={['Control', 'Meta', 'Shift']} minZoom={0.08} maxZoom={2} colorMode="dark" deleteKeyCode={locked ? null : ['Backspace', 'Delete']} nodesConnectable={!locked}
        proOptions={{ hideAttribution: true }}>
        <Background variant={BackgroundVariant.Dots} gap={22} size={1.2} color="#2c2d30" />
        <Controls position="bottom-left" showInteractive={false} />
        <MiniMap position="bottom-right" pannable zoomable nodeColor={(n: any) => (n.data?.node?.subgraph ? '#3b82c4' : n.data?.node?.note ? '#6b6a2e' : '#4a8fd0')} maskColor="rgba(0,0,0,.5)" />
      </ReactFlow>

      <div className="canvas-top">
        {sg && (
          <div className="crumb">
            <button onClick={() => setSubgraph(null)}>◀ Back</button><span className="dim">›</span><span>{sg.name}</span>
          </div>
        )}
        <button className="pill icon-pill" onClick={undo} disabled={!canUndo} title="Undo (Ctrl/Cmd+Z)" aria-label="Undo"><UndoIcon /></button>
        <button className="pill icon-pill" onClick={redo} disabled={!canRedo} title="Redo (Ctrl/Cmd+Shift+Z)" aria-label="Redo"><RedoIcon /></button>
        <button className={'pill icon-pill' + (focusOn ? ' on' : '')} onClick={() => { setFocusOn(!focusOn); setFocusId(null) }} title={focusOn ? 'Focus mode is on: click a node to fade everything it is not connected to (click to turn off)' : 'Focus mode is off (click to turn on)'} aria-label="Focus mode"><FocusIcon /></button>
        <button className="pill icon-pill" onClick={tidyUp} title="Tidy up: arrange nodes into clean left-to-right columns" aria-label="Tidy up"><TidyIcon /></button>
        {!sg && !locked && <button className={'pill icon-pill' + (panel === 'add' ? ' on' : '')} onClick={() => setPanel(panel === 'add' ? null : 'add')} title="Add a node" aria-label="Add node"><AddIcon /></button>}
        {!locked && rfNodes.filter((n) => n.selected).length > 1 && <button className="pill danger-pill" onClick={() => rf.deleteElements({ nodes: rfNodes.filter((n) => n.selected).map((n) => ({ id: n.id })) })} title="Delete every selected node (or press Delete)">Delete {rfNodes.filter((n) => n.selected).length} selected</button>}
        {warnings.length > 0 && <button className="pill" onClick={() => setPanel(panel === 'warn' ? null : 'warn')}>⚠ {warnings.filter((w) => w.level === 'warn').length || warnings.length} notice(s)</button>}
      </div>
      {!locked && <div className="runbar">
        <div className="run-wrap">
          {running
            ? <button className="run-btn stop" onClick={cancelRun} title="Stop the run. Steps already sent to the AI finish and are billed, but nothing new starts.">■ Stop</button>
            : <div className="run-split">
                <button className="run-btn" disabled={levelNodes.length === 0} onClick={() => startRun(false)}>▶ Run</button>
                <button className={'run-caret' + (runOpts.text || runOpts.pictures ? ' on' : '')} aria-label="Run options" title="Run options: choose what to redo" onClick={() => setOptsOpen(!optsOpen)}>▾</button>
              </div>}
          {optsOpen && !running && (
            <>
              <div className="ctx-overlay" onClick={() => setOptsOpen(false)} />
              <div className="approve-pop panel-float run-opts">
                <div className="caret" />
                <b>What should Run redo?</b>
                <div className="dim" style={{ margin: '4px 0 8px', lineHeight: 1.45 }}>Run always fills in anything that is empty and renders the videos. Tick these to redo work that already exists. Your current version is saved to History first.</div>
                <label className="run-opt"><input type="checkbox" checked={runOpts.text} onChange={(e) => setRunOpts({ text: e.target.checked })} /><span><b>Rewrite the script and prompts</b><br /><span className="dim">AI Writers write again (text, a fraction of a cent each)</span></span></label>
                <label className="run-opt"><input type="checkbox" checked={runOpts.pictures} onChange={(e) => setRunOpts({ pictures: e.target.checked })} /><span><b>Regenerate the pictures</b><br /><span className="dim">New images from each picture's prompt (image cost)</span></span></label>
                <label className="run-opt"><input type="checkbox" checked disabled /><span><b>Render the videos</b><br /><span className="dim">Always, then stitch with the music</span></span></label>
              </div>
            </>
          )}
          {run?.state === 'awaiting_approval' && (
            <div className="approve-pop panel-float">
              <div className="caret" />
              <div style={{ lineHeight: 1.5 }}>{run.message}</div>
              {run.warnings.map((w, i) => <div key={i} className="warn warn" style={{ marginTop: 6 }}>{w}</div>)}
              <div className="actions"><button className="pill" onClick={cancelRun}>Cancel</button><button className="pill accent" onClick={approveRun}>Approve and render</button></div>
            </div>
          )}
        </div>
      </div>}

      {panel === 'add' && (
        <div className="panel-float add-panel">
          <div className="dim" style={{ marginBottom: 6 }}>Add a node</div>
          {catalog.map((t) => <button key={t.type} className="trow" style={{ width: '100%', background: 'none', border: 0 }} onClick={() => addNode(t)}>{t.title}</button>)}
        </div>
      )}
      {panel === 'warn' && (
        <div className="panel-float add-panel" style={{ width: 380 }}>
          <div className="warn-list" style={{ marginTop: 0 }}>{warnings.map((w, i) => <div key={i} className={'warn ' + w.level}>{w.message}</div>)}</div>
        </div>
      )}
      <RunPanel />
    </div>
  )
}

export default function Canvas() { return <ReactFlowProvider><Inner /></ReactFlowProvider> }
