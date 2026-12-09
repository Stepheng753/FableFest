import { useEffect } from 'react'
import { useStudio } from '../store'

const usd = (n: number) => '$' + (n < 0.1 ? n.toFixed(4) : n.toFixed(2))
const UNIT_LABEL: Record<string, string> = { image: 'images', second: 'sec of video', song: 'songs', token: 'tokens' }

export default function CostPanel({ onClose }: { onClose: () => void }) {
  const { costs, refreshCosts } = useStudio()
  useEffect(() => { refreshCosts() }, [])
  return (
    <div className="modal-back" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="modal">
        <h2>API cost tracker</h2>
        <div className="sub">Estimated spend for this project, per API layer. Comfy Cloud bills in its own credits.</div>
        {!costs ? <div className="dim">Loading…</div> : (
          <>
            <table style={{ width: '100%', borderCollapse: 'collapse' }}>
              <thead><tr className="dim" style={{ textAlign: 'left' }}><th>Layer</th><th>Calls</th><th>Usage</th><th style={{ textAlign: 'right' }}>Est. cost</th></tr></thead>
              <tbody>
                {Object.entries(costs.layers).filter(([k, l]) => k !== 'comfy' || l.calls > 0).map(([k, l]) => (
                  <tr key={k} style={{ borderTop: '1px solid var(--line)' }}>
                    <td style={{ padding: '7px 0' }}>{l.label}</td><td>{l.calls}</td>
                    <td className="dim">{Object.entries(l.units).map(([u, n]) => `${n} ${UNIT_LABEL[u] ?? u}`).join(', ') || '—'}</td>
                    <td style={{ textAlign: 'right' }}>{l.unpriced && !l.cost_usd ? 'n/a' : usd(l.cost_usd)}{l.unpriced ? '*' : ''}</td>
                  </tr>
                ))}
                <tr style={{ borderTop: '2px solid var(--line2)', fontWeight: 700 }}>
                  <td style={{ padding: '8px 0' }}>Total</td><td /><td className="dim">{costs.budget_usd != null ? `budget ${usd(costs.budget_usd)}` : 'no budget set'}</td><td style={{ textAlign: 'right' }}>{usd(costs.total_usd)}</td>
                </tr>
              </tbody>
            </table>
            {Object.values(costs.layers).some((l) => l.unpriced) && <div className="dim" style={{ marginTop: 6 }}>* some calls have no published price and are not in the total.</div>}
            <div className="sub" style={{ marginTop: 12 }}>Recent calls</div>
            <div style={{ maxHeight: 180, overflow: 'auto', fontSize: 12 }}>
              {costs.events.length === 0 && <div className="dim">Nothing billed yet.</div>}
              {costs.events.map((e, i) => (
                <div key={i} style={{ display: 'flex', justifyContent: 'space-between', padding: '2px 0' }}>
                  <span>{new Date(e.t * 1000).toLocaleTimeString()} · {e.layer} · <span className="dim">{e.model}</span></span>
                  <span>{e.cost_usd == null ? 'n/a' : usd(e.cost_usd)}</span>
                </div>
              ))}
            </div>
            <div className="dim" style={{ marginTop: 10, fontSize: 11 }}>{costs.note} Set a spending cap with budget_usd in config/pricing.json.</div>
          </>
        )}
        <div className="actions"><button className="pill" onClick={onClose}>Close</button></div>
      </div>
    </div>
  )
}
