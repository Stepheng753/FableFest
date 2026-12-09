import { useRef, useState, type MouseEvent as RMouse } from 'react'
import { useStudio } from '../store'
import { BaseEdge, getBezierPath, useReactFlow, type EdgeProps } from '@xyflow/react'

// a normal curve, plus a small ✕ at its middle (on hover or when selected) that deletes the link
export default function LinkEdge({ id, source, target, sourceX, sourceY, targetX, targetY, sourcePosition, targetPosition, style, selected, markerEnd }: EdgeProps) {
  const rf = useReactFlow()
  const flowing = useStudio((st) => st.run?.state === 'running' && st.run.nodes?.[source] === 'done' && st.run.nodes?.[target] === 'running')
  const [hover, setHover] = useState(false)
  const [path, lx, ly] = getBezierPath({ sourceX, sourceY, targetX, targetY, sourcePosition, targetPosition })
  const show = hover || selected
  const ref = useRef<SVGPathElement>(null)
  const [at, setAt] = useState<{ x: number; y: number } | null>(null)
  // the ✕ snaps to the point of the link nearest the cursor
  const follow = (e: RMouse) => {
    const el = ref.current, m = el?.getScreenCTM()
    if (!el || !m) return
    const c = new DOMPoint(e.clientX, e.clientY).matrixTransform(m.inverse())
    const len = el.getTotalLength()
    let best = { x: lx, y: ly }, bd = Infinity
    for (let i = 0; i <= 80; i++) { const p = el.getPointAtLength((len * i) / 80), d = (p.x - c.x) ** 2 + (p.y - c.y) ** 2; if (d < bd) { bd = d; best = { x: p.x, y: p.y } } }
    setAt(best)
  }
  return (
    <>
      <BaseEdge id={id} path={path} style={style} markerEnd={markerEnd} />
      {flowing && <><path d={path} className="edge-glow" pathLength={100} /><path d={path} className="edge-spark" pathLength={100} /></>}
      <path ref={ref} d={path} fill="none" stroke="none" />
      <path d={path} fill="none" stroke="transparent" strokeWidth={22} onMouseEnter={(e) => { setHover(true); follow(e) }} onMouseMove={follow} onMouseLeave={() => setHover(false)} style={{ pointerEvents: 'stroke' }} />
      {/* drawn inside the edge layer so nodes cover it, instead of floating over them */}
      <g transform={`translate(${at?.x ?? lx} ${at?.y ?? ly})`} className={'edge-x' + (show ? ' show' : '')} style={{ cursor: 'pointer', pointerEvents: show ? 'all' : 'none' }}
        onMouseEnter={() => setHover(true)} onMouseLeave={() => setHover(false)}
        onClick={(e) => { e.stopPropagation(); rf.deleteElements({ edges: [{ id }] }) }}>
        <title>Delete this link</title>
        <circle r="10" className="edge-x-bg" />
        <path d="M-3.2 -3.2L3.2 3.2M3.2 -3.2L-3.2 3.2" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" fill="none" />
      </g>
    </>
  )
}
