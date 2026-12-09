import type { GLink, GNode } from './types'

/** Left-to-right layered layout. Nodes with no links (notes, scripts) become a header row on top.
 *  `size(id)` returns the node's rendered [w, h] so tall previews never overlap. */
const LANE: Record<string, number> = { ScriptNote: 0, LoadImage: 1, Wan22ImageToVideo: 2, StitchFilm: 3, LoadAudio: 3 }

/** Film graphs read chronologically in fixed columns: Script | Pictures | Shots | Stitch + Music (each column stacked in story order). */
function tidyFilm(nodes: GNode[], links: GLink[], size: (n: GNode) => [number, number]): GNode[] {
  const GAPX = 110, GAPY = 40
  const x0 = Math.min(...nodes.map((n) => n.pos[0])), y0 = Math.min(...nodes.map((n) => n.pos[1]))
  const byLane: GNode[][] = [[], [], [], []]
  const feedsScript = (n: GNode) => links.some((l) => l.from === n.id && nodes.find((m) => m.id === l.to)?.type === 'ScriptNote')
  const swriters = nodes.filter((n) => n.type === 'AIWriter' && feedsScript(n))   // the writer that writes the script sits left of it
  const writers = nodes.filter((n) => n.type === 'AIWriter' && !feedsScript(n))
  nodes.filter((n) => n.type !== 'AIWriter').forEach((n) => byLane[LANE[n.type] ?? 3].push(n))
  const num = (n: GNode) => Number((n.title.match(/(\d+)/) || [])[1] || 0)
  const shots = byLane[2].sort((a, b) => num(a) - num(b) || a.pos[1] - b.pos[1])
  // pictures in the order they are first used by a shot (start image, then its end image)
  const used: string[] = []
  shots.forEach((sh) => [0, 1].forEach((slot) => { const l = links.find((k) => k.to === sh.id && k.toSlot === slot); if (l && !used.includes(l.from)) used.push(l.from) }))
  const pics = [...byLane[1]].sort((a, b) => (used.indexOf(a.id) + 1 || 99) - (used.indexOf(b.id) + 1 || 99) || a.pos[1] - b.pos[1])
  const w = (lane: GNode[]) => Math.max(0, ...lane.map((n) => size(n)[0]))
  const sx = swriters.length ? Math.max(0, ...swriters.map((n) => size(n)[0])) + GAPX : 0
  const colX = [x0 + sx]
  const wcol = writers.length ? w(writers) + GAPX : 0   // an extra column for AI Writers, between the script and the pictures
  ;[0, 1, 2].forEach((i) => colX.push(colX[i] + w(i === 1 ? pics : byLane[i]) + GAPX + (i === 0 ? wcol : 0)))
  const pos: Record<string, [number, number]> = {}
  const stack = (lane: GNode[], x: number, y = y0) => lane.reduce((yy, n) => { pos[n.id] = [x, yy]; return yy + size(n)[1] + GAPY }, y)
  stack(pics, colX[1])
  writers.forEach((wr) => { const l = links.find((k) => k.from === wr.id && pics.some((p) => p.id === k.to)); pos[wr.id] = [colX[0] + w(byLane[0]) + GAPX, l ? pos[l.to]?.[1] ?? y0 : y0] })
  const mid = (ids: string[]) => { const ys = ids.map((id) => pos[id]).filter(Boolean).map((p) => p[1]); return ys.length ? ys.reduce((a, b) => a + b, 0) / ys.length : y0 }
  let y = y0
  shots.forEach((sh) => {  // a shot sits level with the pictures it connects
    const srcs = links.filter((l) => l.to === sh.id && pics.some((p) => p.id === l.from)).map((l) => l.from)
    const want = srcs.length ? mid(srcs) + (pics.find((p) => p.id === srcs[0]) ? 0 : 0) : y
    y = Math.max(y, want)
    pos[sh.id] = [colX[2], y]; y += size(sh)[1] + GAPY
  })
  // script: left column, level with the middle of the shots
  const sc = byLane[0]
  const sy0 = Math.max(y0, mid(shots.map((s) => s.id)) - (sc[0] ? size(sc[0])[1] / 2 : 0))
  stack(sc, colX[0], sy0)
  stack(swriters, x0, sy0)
  // stitch level with the middle of the shots; music below it
  const st = byLane[3].filter((n) => n.type === 'StitchFilm'), mu = byLane[3].filter((n) => n.type !== 'StitchFilm')
  const sy = Math.max(y0, mid(shots.map((s) => s.id)))
  const after = stack(st, colX[3], sy)
  stack(mu, colX[3], after)
  return nodes.map((n) => ({ ...n, pos: [Math.round(pos[n.id]?.[0] ?? n.pos[0]), Math.round(pos[n.id]?.[1] ?? n.pos[1])] as [number, number] }))
}

export function tidy(nodes: GNode[], links: GLink[], size: (n: GNode) => [number, number]): GNode[] {
  if (nodes.some((n) => n.type === 'Wan22ImageToVideo')) return tidyFilm(nodes, links, size)
  const ids = new Set(nodes.map((n) => n.id))
  const ls = links.filter((l) => ids.has(l.from) && ids.has(l.to) && l.from !== l.to)
  const linked = new Set(ls.flatMap((l) => [l.from, l.to]))
  const loose = nodes.filter((n) => !linked.has(n.id))
  const graphNodes = nodes.filter((n) => linked.has(n.id))

  const depth: Record<string, number> = {}
  const d = (id: string, seen: Set<string>): number => {
    if (depth[id] !== undefined) return depth[id]
    if (seen.has(id)) return 0 // cycle guard
    seen.add(id)
    const ins = ls.filter((l) => l.to === id)
    return (depth[id] = ins.length ? Math.max(...ins.map((l) => d(l.from, seen))) + 1 : 0)
  }
  graphNodes.forEach((n) => d(n.id, new Set()))

  const layers: GNode[][] = []
  graphNodes.forEach((n) => (layers[depth[n.id]] ||= []).push(n))
  const pos: Record<string, [number, number]> = {}
  const GAPX = 90, GAPY = 50
  const x0 = Math.min(...nodes.map((n) => n.pos[0]))
  let y0 = Math.min(...nodes.map((n) => n.pos[1]))

  // header: loose nodes in a row
  let hx = x0, hh = 0
  loose.forEach((n) => { const [w, h] = size(n); pos[n.id] = [hx, y0]; hx += w + GAPX; hh = Math.max(hh, h) })
  const top = loose.length ? y0 + hh + 70 : y0

  let x = x0
  const yOf: Record<string, number> = {}
  layers.forEach((layer) => {
    if (!layer) return
    // order by the average position of the nodes feeding this one (keeps wires from crossing), else current y
    const key = (n: GNode) => { const s = ls.filter((l) => l.to === n.id).map((l) => yOf[l.from]).filter((v) => v !== undefined); return s.length ? s.reduce((a, b) => a + b, 0) / s.length : n.pos[1] }
    // the Script is always first in its column and Music last, so neither ends up wedged between the pictures
    const rank = (n: GNode) => (n.type === 'ScriptNote' ? -1 : n.type === 'LoadAudio' ? 1 : 0)
    const ordered = [...layer].sort((a, b) => rank(a) - rank(b) || key(a) - key(b))
    let y = top, colW = 0
    ordered.forEach((n) => {
      const [w, h] = size(n)
      // a node fed by earlier nodes sits level with their middle when there's room
      const want = (() => { const s = ls.filter((l) => l.to === n.id).map((l) => yOf[l.from]).filter((v) => v !== undefined); return s.length ? s.reduce((a, b) => a + b, 0) / s.length - h / 2 : y })()
      y = Math.max(y, want)
      pos[n.id] = [x, y]; yOf[n.id] = y + h / 2
      y += h + GAPY; colW = Math.max(colW, w)
    })
    x += colW + GAPX
  })
  return nodes.map((n) => ({ ...n, pos: [Math.round(pos[n.id]?.[0] ?? n.pos[0]), Math.round(pos[n.id]?.[1] ?? n.pos[1])] as [number, number] }))
}
