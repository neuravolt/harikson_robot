import { useEffect, useState } from 'react'

const day = ts => ts ? new Date(ts * 1000).toLocaleDateString('en-IN', { dateStyle: 'medium' }) : '—'
const inr = n => `₹${Number(n).toLocaleString('en-IN', { maximumFractionDigits: 2 })}`

function loadCashfree() {
  if (window.Cashfree) return Promise.resolve(window.Cashfree)
  return new Promise((resolve, reject) => {
    const s = document.createElement('script')
    s.src = 'https://sdk.cashfree.com/js/v3/cashfree.js'
    s.onload = () => resolve(window.Cashfree)
    s.onerror = () => reject(new Error('Could not load Cashfree. Check your internet.'))
    document.head.appendChild(s)
  })
}

async function openInvoice(req, token, orderId) {
  const res = await fetch(`/api/billing/invoice/${orderId}`, { headers: { Authorization: `Bearer ${token}` } })
  if (!res.ok) throw new Error('Invoice not found')
  const w = window.open(URL.createObjectURL(new Blob([await res.text()], { type: 'text/html' })))
  if (!w) throw new Error('Allow pop-ups to see the invoice')
}

// Customer: plan status, buy, payment history with GST invoices
export default function Billing({ req, notify, token }) {
  const [b, setB] = useState(null)
  const [form, setForm] = useState({ phone: '', state: '' })
  const [busy, setBusy] = useState('')

  const load = () => req('/api/billing').then(r => {
    setB(r); setForm(f => ({ phone: f.phone || r.subscription.phone, state: f.state || r.subscription.billing_state }))
  }).catch(e => notify(e.message))

  useEffect(() => {
    const orderId = new URLSearchParams(location.search).get('order_id')
    if (!orderId) { load(); return }
    history.replaceState(null, '', '/')
    // Back from Cashfree: the server asks Cashfree whether it was paid
    req('/api/billing/verify', { method: 'POST', body: JSON.stringify({ order_id: orderId }) })
      .then(r => notify(r.status === 'paid' ? 'Payment received. Thank you!' : 'Payment not completed yet. If money was taken, it updates in a few minutes.'))
      .catch(e => notify(e.message)).finally(load)
  }, [])

  if (!b) return <div className="card">Loading…</div>
  const s = b.subscription

  async function buy(plan) {
    setBusy(plan.id)
    try {
      const o = await req('/api/billing/order', { method: 'POST', body: JSON.stringify({ plan_id: plan.id, ...form }) })
      const Cashfree = await loadCashfree()
      await Cashfree({ mode: o.mode }).checkout({ paymentSessionId: o.payment_session_id, redirectTarget: '_self' })
    } catch (e) { notify(e.message) } finally { setBusy('') }
  }

  return (
    <>
      <div className="card hero-card">
        <h2 style={{ margin: 0 }}>{s.active ? (s.plan === 'credit' ? 'Harikson Plus (free days)' : 'Harikson Plus') : 'Free plan'}</h2>
        <div className="muted">{s.active ? `Active until ${day(s.until)}` : 'Upgrade any time. Prices include GST.'}</div>
      </div>

      {!b.enabled && <div className="card" style={{ marginTop: 18 }}><p className="muted">Payments are not switched on yet.</p></div>}
      {b.enabled && (
        <div className="card" style={{ marginTop: 18 }}>
          <div className="card-title"><h3>{s.active ? 'Extend' : 'Upgrade'}</h3>{b.mode === 'sandbox' && <span className="badge">test mode</span>}</div>
          <div className="row">
            <input style={{ flex: 1 }} inputMode="tel" maxLength={13} placeholder="Mobile number (for the payment)" value={form.phone} onChange={e => setForm({ ...form, phone: e.target.value })} />
            <select style={{ flex: 1 }} value={form.state} onChange={e => setForm({ ...form, state: e.target.value })}>
              <option value="">Your state (for GST)</option>
              {b.states.map(x => <option key={x}>{x}</option>)}
            </select>
          </div>
          <div className="grid-2" style={{ marginTop: 12 }}>
            {b.plans.map(p => (
              <div className="list-row" key={p.id} style={{ display: 'block' }}>
                <b>{p.name}</b>
                <div style={{ fontSize: 24, fontWeight: 700, margin: '6px 0' }}>{inr(p.price)}</div>
                <div className="muted">{p.days} days{s.active ? ', added after your current end date' : ''}</div>
                <button className="btn" style={{ marginTop: 10, width: '100%' }} disabled={!/^(\+91)?[6-9]\d{9}$/.test(form.phone.replace(/\s/g, '')) || !form.state || busy}
                  onClick={() => buy({ ...p })}>{busy === p.id ? 'Opening…' : 'Pay with Cashfree'}</button>
              </div>
            ))}
          </div>
          <p className="muted" style={{ marginTop: 10 }}>UPI, cards, net banking and wallets through Cashfree. Plans do not renew by themselves.</p>
        </div>
      )}

      <div className="card" style={{ marginTop: 18 }}>
        <div className="card-title"><h3>Payments &amp; Invoices</h3></div>
        {b.payments.filter(p => p.status !== 'created').length === 0 && <p className="muted">No payments yet.</p>}
        {b.payments.filter(p => p.status !== 'created').map(p => (
          <div className="list-row between" key={p.order_id}>
            <span><b>{p.plan_name}</b> · {inr(p.amount)} · {day(p.paid_at || p.created_at)} · {p.status}</span>
            {p.invoice_no && <button className="btn ghost" onClick={() => openInvoice(req, token, p.order_id).catch(e => notify(e.message))}>Invoice {p.invoice_no}</button>}
          </div>
        ))}
      </div>
    </>
  )
}

// Super admin: revenue, plans editor, payments with refund, free days
export function AdminBilling({ req, notify, token, users }) {
  const [a, setA] = useState(null)
  const [plansText, setPlansText] = useState('')
  const [grant, setGrant] = useState({ tenant_id: '', days: 30, note: '' })
  const load = () => req('/api/admin/billing').then(r => { setA(r); setPlansText(JSON.stringify(r.plans, null, 2)) }).catch(e => notify(e.message))
  useEffect(() => { load() }, [])
  if (!a) return null
  return (
    <div className="card" style={{ marginTop: 18 }}>
      <div className="card-title"><h3>Billing (Cashfree)</h3><span className="badge accent">{a.enabled ? a.mode : 'keys not set'}</span></div>
      <div className="row" style={{ gap: 28 }}>
        {[['Paid, all time', inr(a.paid_total)], ['Paid, 30 days', inr(a.paid_30d)], ['Refunded', inr(a.refunded_total)], ['Active subscribers', a.active_subscribers]].map(([k, v]) => (
          <div key={k}><div style={{ fontSize: 22, fontWeight: 700 }}>{v}</div><div className="muted">{k}</div></div>
        ))}
      </div>
      <div className="grid-2" style={{ marginTop: 16 }}>
        <div>
          <label>Plans (price in ₹ including GST, days added)</label>
          <textarea rows={8} style={{ fontFamily: 'monospace', fontSize: 12 }} value={plansText} onChange={e => setPlansText(e.target.value)} />
          <button className="btn" style={{ marginTop: 8 }} onClick={async () => {
            try { await req('/api/admin/billing/plans', { method: 'PUT', body: JSON.stringify({ plans: JSON.parse(plansText) }) }); notify('Plans saved'); load() }
            catch (e) { notify(e.message.startsWith('Unexpected') ? 'Not valid JSON' : e.message) }
          }}>Save Plans</button>
        </div>
        <div>
          <label>Give free days (support credit)</label>
          <select value={grant.tenant_id} onChange={e => setGrant({ ...grant, tenant_id: e.target.value })}>
            <option value="">User…</option>
            {users.map(u => <option key={u.tenant_id} value={u.tenant_id}>{u.email}</option>)}
          </select>
          <div className="row" style={{ marginTop: 8 }}>
            <input type="number" min={1} max={3650} value={grant.days} onChange={e => setGrant({ ...grant, days: Number(e.target.value) })} />
            <input style={{ flex: 1 }} placeholder="Reason" value={grant.note} onChange={e => setGrant({ ...grant, note: e.target.value })} />
          </div>
          <button className="btn" style={{ marginTop: 8 }} disabled={!grant.tenant_id || grant.days < 1} onClick={async () => {
            try { await req('/api/admin/billing/grant', { method: 'POST', body: JSON.stringify(grant) }); notify('Days added'); load() } catch (e) { notify(e.message) }
          }}>Give Days</button>
        </div>
      </div>
      <div style={{ overflowX: 'auto', marginTop: 16 }}>
        <table className="admin-table">
          <thead><tr><th>Date</th><th>User</th><th>Plan</th><th>Amount</th><th>Status</th><th>Invoice</th><th></th></tr></thead>
          <tbody>{a.payments.map(p => (
            <tr key={p.order_id}>
              <td>{day(p.paid_at || p.created_at)}</td><td>{p.email}</td><td>{p.plan_name}</td><td>{inr(p.amount)}</td><td>{p.status}</td>
              <td>{p.invoice_no && <a href="#" onClick={e => { e.preventDefault(); openInvoice(req, token, p.order_id).catch(x => notify(x.message)) }}>{p.invoice_no}</a>}</td>
              <td>{p.status === 'paid' && p.amount > 0 && (
                <button className="btn" onClick={async () => {
                  if (!confirm(`Refund ${inr(p.amount)} to ${p.email} through Cashfree? The plan days from this payment are removed. This cannot be undone.`)) return
                  try { await req('/api/admin/billing/refund', { method: 'POST', body: JSON.stringify({ order_id: p.order_id }) }); notify('Refund started'); load() } catch (e) { notify(e.message) }
                }}>Refund</button>
              )}</td>
            </tr>
          ))}</tbody>
        </table>
      </div>
    </div>
  )
}
