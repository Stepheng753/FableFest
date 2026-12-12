import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api } from '../api'
import { unlock } from '../components/AccessGate'
import ImportDialog from '../components/ImportDialog'
import { THEMES, applyTheme, getTheme } from '../theme'
import { SHOW_IMPORT } from '../features'
import type { Project } from '../types'

// the four acts of a production, each one a stage of the canvas
const ACTS = [
  { n: 'I', role: 'Written by', t: 'Script', d: 'Tell the agent your idea, or write it yourself. One “Shot N” section per shot, with the style, the characters and the setting.' },
  { n: 'II', role: 'Cast and storyboarded by', t: 'Images', d: 'A reference image for every scene, anchored to your character sheets so the same bear is the same bear in every shot.' },
  { n: 'III', role: 'Shot by', t: 'Videos', d: 'Each shot is filmed from its start and end frames, with the prompt pulled straight from the script. Dialogue and sound included.' },
  { n: 'IV', role: 'Cut and scored by', t: 'Stitch + Music', d: 'Clips are joined in order with a music track under them. Change one shot and re-cut the film for free.' },
]

const CHAIR = [
  { i: '◫', t: 'Your shot list is a graph', d: 'Every step is a node you can see, rewire, add, delete and tidy. Nothing hides inside a black box.' },
  { i: '✎', t: 'Rewrite a line, the shot follows', d: 'Shot prompts are wired to the script. Edit the scene and the shot it feeds changes with it.' },
  { i: '✦', t: 'AI Writers on the set', d: 'Drop in a writer to draft the script, or the prompt for any picture or shot. It reads your characters and style.' },
  { i: '↻', t: 'Reshoot one shot', d: 'Not happy with shot 2? Redo only that one and re-cut. You pay only for what you reshoot.' },
  { i: '⏱', t: 'Every take is kept', d: 'Each run is saved to History with its film, so a new version never overwrites the last one.' },
  { i: '$', t: 'Know the budget', d: 'A live cost meter per API layer, and approval before anything expensive runs.' },
]

// the reel: stills from imaginary films, drawn with CSS
const REEL = [
  { c: ['#2a1b3d', '#f0803c', '#ffd27a'], cap: 'Golden hour · tracking shot', k: 'sun' },
  { c: ['#06121f', '#12476b', '#7fd0e6'], cap: 'Night swim · slow push-in', k: 'moon' },
  { c: ['#1c1230', '#d4436a', '#ffb3a0'], cap: 'Neon rain · low angle', k: 'neon' },
  { c: ['#0c1f1a', '#2e7d5b', '#d7f0c8'], cap: 'Forest mist · crane up', k: 'sun' },
  { c: ['#18202e', '#6e8fb8', '#eef3fa'], cap: 'First snow · orbit', k: 'moon' },
  { c: ['#2b1608', '#c0551d', '#ffd9a0'], cap: 'Desert road · wide', k: 'sun' },
  { c: ['#101a33', '#5a4fcf', '#b9b0ff'], cap: 'Starlight · handheld', k: 'moon' },
]

export default function Landing() {
  const nav = useNavigate()
  const [recent, setRecent] = useState<Project[]>([])
  const [authed, setAuthed] = useState(false)
  const [importing, setImporting] = useState(false)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const [theme, setTheme] = useState(getTheme())
  const [lit, setLit] = useState(-1)
  const [menu, setMenu] = useState(false)
  const [tc, setTc] = useState(0)
  const started = useRef(false)

  const loadProjects = () => api.projects().then((p) => { setRecent(p); setAuthed(true) }).catch(() => setErr('Backend not reachable. Run ./scripts/system.sh --start'))
  useEffect(() => {
    if (started.current) return
    started.current = true
    api.authStatus().then((s) => { setAuthed(s.authed); if (s.authed) loadProjects() }).catch(() => setErr('Backend not reachable. Run ./scripts/system.sh --start'))
  }, [])
  // the pipeline lights up stage by stage on a loop; the timecode in the hero ticks like a camera
  useEffect(() => { const t = setInterval(() => setLit((x) => (x + 1) % 5), 1400); return () => clearInterval(t) }, [])
  useEffect(() => { const t = setInterval(() => setTc((x) => x + 1), 80); return () => clearInterval(t) }, [])

  const create = async () => {
    if (!(await unlock())) return
    setBusy(true)
    try { const p = await api.createProject('Untitled film'); nav(`/studio/${p.id}`) }
    catch (e: any) { setErr(e.message); setBusy(false) }
  }
  const openProject = async (id: string) => { if (await unlock()) nav(`/studio/${id}`) }
  const showProjects = async () => {
    const next = !menu
    setMenu(next)
    if (next && !authed && (await unlock())) loadProjects()
  }
  const pick = (id: string) => { setTheme(id); applyTheme(id) }
  const frames = String(tc % 24).padStart(2, '0'), secs = String(Math.floor(tc / 12.5) % 60).padStart(2, '0'), mins = String(Math.floor(tc / 750) % 60).padStart(2, '0')

  return (
    <div className="lp fl">
      <nav className="lp-nav">
        <div className="logo"><ClapIcon /><span>Fable<b>Fest</b></span></div>
        <span className="sp" />
        <a href="#reel">The reel</a><a href="#acts">Four acts</a><a href="#chair">Director's chair</a>
        <div className="lp-proj">
          <button className={'pill' + (menu ? ' on' : '')} onClick={showProjects} aria-expanded={menu}>Projects{authed && recent.length ? ` (${recent.length})` : ''} <span style={{ fontSize: 9 }}>▾</span></button>
          {menu && <div className="ctx-overlay" onClick={() => setMenu(false)} />}
          {menu && (
            <div className="lp-menu panel-float">
              {!authed && <div className="dim" style={{ padding: 10 }}>Enter the studio password to see your projects.</div>}
              {authed && recent.length === 0 && <div className="dim" style={{ padding: 10 }}>No projects yet. Start a film to create one.</div>}
              {authed && recent.map((p) => (
                <div key={p.id} className="lp-prow">
                  <button className="open" onClick={() => openProject(p.id)}><b>{p.name}</b><span className="dim">{p.file_count} files</span></button>
                  <button className="icon-btn del" title="Delete project" aria-label={`Delete ${p.name}`} onClick={async () => {
                    if (!window.confirm(`Delete “${p.name}” and all of its files? This cannot be undone.`)) return
                    try { await api.deleteProject(p.id); setRecent((r) => r.filter((x) => x.id !== p.id)) } catch (e: any) { setErr(e.message) }
                  }}>✕</button>
                </div>
              ))}
            </div>
          )}
        </div>
        <select className="sel-sm" value={theme} aria-label="Theme" title="Theme" onChange={(e) => pick(e.target.value)}>{THEMES.map((t) => <option key={t.id} value={t.id}>{t.label}</option>)}</select>
        <button className="pill accent" disabled={busy} onClick={create}>Start a film</button>
      </nav>

      <header className="fl-hero">
        <div className="fl-beam" aria-hidden="true" /><div className="fl-grain" aria-hidden="true" />
        <div className="fl-vf" aria-hidden="true">
          <i className="c tl" /><i className="c tr" /><i className="c bl" /><i className="c br" />
          <div className="hud tl"><i className="rd" />REC<span>{mins}:{secs}:{frames}</span></div>
          <div className="hud tr">4K<span>24 FPS</span><span>f/1.8</span></div>
          <div className="hud bl"><span className="batt"><i /></span>AUTO<span>ISO 800</span></div>
          <div className="hud br">A·ROLL<span>SC 01 · TK 1</span></div>
          <div className="focus"><i /></div>
        </div>
        <div className="fl-title">
          <div className="fl-eyebrow">An AI film studio</div>
          <h1>Direct a film<br />with <em>words</em>.</h1>
          <p>Write the script. Cast the characters. Roll camera. FableFest turns your story into consistent images, animated shots with sound and a scored final cut, on a canvas where you stay the director.</p>
          <div className="lp-cta">
            <button className="pill accent big" disabled={busy} onClick={create}>Start a film</button>
            <a className="pill big ghost" href="#acts">See how it's made</a>
            {SHOW_IMPORT && <button className="pill big" disabled={busy} onClick={() => setImporting(true)}>Import a ComfyUI workflow</button>}
          </div>
          {err && <p className="lp-err">{err}</p>}
        </div>
              </header>

      <section id="reel" className="fl-reel" aria-label="Sample frames">
        <div className="fl-strip">
          {[...REEL, ...REEL].map((f, i) => (
            <figure key={i} className={'fr ' + f.k} style={{ ['--a' as any]: f.c[0], ['--b' as any]: f.c[1], ['--c' as any]: f.c[2] }}>
              <i className="orb" /><i className="hill h1" /><i className="hill h2" />
              <figcaption>{f.cap}</figcaption>
            </figure>
          ))}
        </div>
        <p className="fl-note">Frames above are illustrations. Yours come from your own script.</p>
      </section>

      <section className="lp-sec">
        <h2>From the first line to the final cut</h2>
        <p className="lp-sub">Watch a story travel through the studio. Every stage is a real node you can open, change and re-run.</p>
        <div className="lp-flow" aria-label="Script to images to videos to stitched film with music">
          <Stage k={0} lit={lit} title="Script" sub="Shot 1 · Shot 2">
            <div className="mini-script"><b>### Shot 1</b><u /><u className="s" /><b>### Shot 2</b><u /><u className="s" /></div>
          </Stage>
          <Pipe on={lit >= 1} />
          <Stage k={1} lit={lit} title="Images" sub="character-consistent">
            <div className="mini-tiles"><div className="t t1" /><div className="t t2" /></div>
          </Stage>
          <Pipe on={lit >= 2} />
          <Stage k={2} lit={lit} title="Videos" sub="native audio">
            <div className="mini-tiles"><div className="t t1 v"><span>▶</span><em /></div><div className="t t2 v"><span>▶</span><em /></div></div>
          </Stage>
          <Pipe on={lit >= 3} />
          <Stage k={3} lit={lit} title="Stitch + Music" sub="one film">
            <div className="mini-film"><div className="strip"><i /><i /><i /><i /></div><div className="wave">{Array.from({ length: 22 }, (_, i) => <i key={i} style={{ height: 6 + ((i * 7) % 13) + 'px' }} />)}</div></div>
          </Stage>
        </div>
      </section>

      <section id="acts" className="lp-sec">
        <h2>Four acts, one production</h2>
        <p className="lp-sub">A film crew in a canvas. Each act hands its work to the next.</p>
        <div className="fl-acts">
          {ACTS.map((a, i) => (
            <div key={a.n} className={'fl-act' + (lit === i ? ' on' : '')} onMouseEnter={() => setLit(i)}>
              <span className="num">ACT {a.n}</span>
              <span className="role">{a.role}</span>
              <h3>{a.t}</h3>
              <p>{a.d}</p>
            </div>
          ))}
        </div>
      </section>

      <section id="chair" className="lp-sec">
        <h2>The director's chair is yours</h2>
        <p className="lp-sub">It is a studio, not a vending machine. Change anything, at any step, and only redo what you changed.</p>
        <div className="lp-feats">
          {CHAIR.map((f) => <div key={f.t} className="lp-feat"><span className="ic">{f.i}</span><h3>{f.t}</h3><p>{f.d}</p></div>)}
          <div className="lp-feat themes">
            <span className="ic">◐</span><h3>Set the lighting</h3><p>Four looks for the studio. Try one right now.</p>
            <div className="swatches">{THEMES.map((t) => <button key={t.id} className={'sw sw-' + t.id + (theme === t.id ? ' on' : '')} onClick={() => pick(t.id)} title={t.label} aria-label={t.label}><i /><i /><i /></button>)}</div>
          </div>
        </div>
        <div className="fl-models">
          <span>Shot on Gemini</span><i /><span>Nano Banana images</span><i /><span>Omni video with native audio</span><i /><span>Lyria music</span>
        </div>
      </section>

      <section className="fl-cta">
        <Clapper />
        <h2>Got a story?<br />Roll camera.</h2>
        <button className="pill accent big" disabled={busy} onClick={create}>Start a film</button>
      </section>

      <footer className="fl-credits">
        <div className="roll"><span>Directed by you</span><span>Written by you and your agent</span><span>Cast: your characters</span><span>Music: your track, or a new one</span><span>Produced on your own API key</span></div>
        <div className="end">FableFest · script → images → videos → stitch</div>
      </footer>
      {importing && <ImportDialog onClose={() => setImporting(false)} onDone={(id) => nav(`/studio/${id}`)} />}
    </div>
  )
}

function ClapIcon() {
  return (
    <svg className="clap-ic" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M4 10h16v9a1.5 1.5 0 0 1-1.5 1.5h-13A1.5 1.5 0 0 1 4 19z" /><path d="m4 10-.9-4.2 15.4-3.3.9 4.2M7.5 5.8l2.7 3.5M12.2 4.8l2.7 3.5" />
    </svg>
  )
}

function Clapper() {
  return (
    <div className="fl-clapper" aria-hidden="true">
      <div className="arm"><i /><i /><i /><i /><i /><i /></div>
      <div className="slate"><div className="row"><b>PROD.</b><span>FABLEFEST</span></div><div className="row"><b>SCENE</b><span>01</span></div><div className="row"><b>TAKE</b><span>1</span></div></div>
    </div>
  )
}

function Stage({ k, lit, title, sub, children }: { k: number; lit: number; title: string; sub: string; children: React.ReactNode }) {
  return (
    <div className={'lp-stage' + (lit >= k && lit >= 0 ? ' on' : '') + (lit === k ? ' now' : '')}>
      <div className="hd"><span className="dot" />{title}</div>
      <div className="body">{children}</div>
      <div className="sub">{sub}</div>
    </div>
  )
}

function Pipe({ on }: { on: boolean }) {
  return (
    <svg className={'lp-pipe' + (on ? ' on' : '')} viewBox="0 0 60 20" preserveAspectRatio="none" aria-hidden="true">
      <path d="M0 10 C 20 10, 40 10, 60 10" className="base" /><path d="M0 10 C 20 10, 40 10, 60 10" className="flow" />
    </svg>
  )
}
