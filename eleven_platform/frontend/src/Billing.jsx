import { useEffect, useState } from 'react'

export const day = ts => ts ? new Date(ts * 1000).toLocaleDateString('en-IN', { dateStyle: 'medium' }) : '—'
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

export async function openInvoice(req, token, orderId) {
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
    history.replaceState(null, '', '/app/')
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
