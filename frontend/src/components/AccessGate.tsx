import { useEffect, useRef, useState } from 'react'
import { api } from '../api'

type Ask = (ok: boolean) => void
let ask: ((done: Ask) => void) | null = null

/** Resolves true once the visitor is allowed in: straight away if they already entered the password, otherwise after the password card. */
export async function unlock(): Promise<boolean> {
  try {
    const s = await api.authStatus()
    if (s.authed) return true
  } catch { return false }
  return new Promise<boolean>((resolve) => (ask ? ask(resolve) : resolve(false)))
}

// the small password card; mounted once at the root and opened by unlock() or whenever the server says "locked"
export default function AccessHost() {
  const [waiting, setWaiting] = useState<Ask[] | null>(null)
  const [pw, setPw] = useState('')
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const [configured, setConfigured] = useState(true)
  const input = useRef<HTMLInputElement>(null)

  useEffect(() => {
    ask = (done) => { setWaiting((w) => [...(w || []), done]); api.authStatus().then((s) => setConfigured(s.configured)).catch(() => {}) }
    const onLocked = () => setWaiting((w) => w || [() => {}])
    window.addEventListener('ff-locked', onLocked)
    return () => { ask = null; window.removeEventListener('ff-locked', onLocked) }
  }, [])
  useEffect(() => { if (waiting) setTimeout(() => input.current?.focus(), 50) }, [waiting])
  if (!waiting) return null

  const close = (ok: boolean) => { waiting.forEach((w) => w(ok)); setWaiting(null); setPw(''); setErr('') }
  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!pw || busy) return
    setBusy(true); setErr('')
    try { await api.login(pw); close(true); window.dispatchEvent(new Event('ff-unlocked')) } catch (x: any) { setErr(x.message); setPw(''); input.current?.focus() }
    setBusy(false)
  }
  return (
    <div className="gate-back" onMouseDown={(e) => e.target === e.currentTarget && close(false)}>
      <form className="gate-card" onSubmit={submit}>
        <div className="gate-lock" aria-hidden="true">
          <svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round"><rect x="5" y="11" width="14" height="9" rx="2.2" /><path d="M8 11V8a4 4 0 0 1 8 0v3" /></svg>
        </div>
        <h2>Studio access</h2>
        <p>Anyone can look around. Editing and the AI tools use paid credits, so they need the password.</p>
        {configured ? (
          <>
            <input ref={input} type="password" value={pw} placeholder="Password" autoComplete="current-password" onChange={(e) => setPw(e.target.value)} aria-label="Password" />
            {err && <div className="gate-err" role="alert">{err}</div>}
            <div className="gate-actions">
              <button type="button" className="pill" onClick={() => close(false)}>Not now</button>
              <button type="submit" className="pill accent" disabled={!pw || busy}>{busy ? 'Checking…' : 'Unlock'}</button>
            </div>
          </>
        ) : (
          <>
            <div className="gate-err">No password has been set yet. The owner sets one in <code>config/credentials/access.json</code>.</div>
            <div className="gate-actions"><button type="button" className="pill" onClick={() => close(false)}>Close</button></div>
          </>
        )}
      </form>
    </div>
  )
}
