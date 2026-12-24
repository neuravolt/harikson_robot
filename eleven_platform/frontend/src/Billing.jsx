import { useEffect, useState } from 'react'

export const day = ts => ts ? new Date(ts * 1000).toLocaleDateString('en-IN', { dateStyle: 'medium' }) : '—'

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

// Customer: plan status, buy, payment history (screen in Me.jsx)
export function usePay({ req, notify, token }) {
  const [b, setB] = useState(null)
  const [form, setForm] = useState({ phone: '', state: '' })
  const [busy, setBusy] = useState('')
  const [err, setErr] = useState('')

  const load = () => req('/api/billing').then(r => {
    setB(r); setErr(''); setForm(f => ({ phone: f.phone || r.subscription.phone, state: f.state || r.subscription.billing_state }))
  }).catch(e => setErr(e.message))

  useEffect(() => {
    const orderId = new URLSearchParams(location.search).get('order_id')
    if (!orderId) { load(); return }
    history.replaceState(history.state, '', '/app/')
    // Back from Cashfree: the server asks Cashfree whether it was paid
    req('/api/billing/verify', { method: 'POST', body: JSON.stringify({ order_id: orderId }) })
      .then(r => notify(r.status === 'paid' ? 'Payment received. Thank you!' : 'Payment not completed yet. If money was taken, it updates in a few minutes.'))
      .catch(e => notify(e.message)).finally(load)
  }, [])

  async function buy(plan) {
    setBusy(plan.id)
    try {
      const o = await req('/api/billing/order', { method: 'POST', body: JSON.stringify({ plan_id: plan.id, ...form }) })
      const Cashfree = await loadCashfree()
      await Cashfree({ mode: o.mode }).checkout({ paymentSessionId: o.payment_session_id, redirectTarget: '_self' })
    } catch (e) { notify(e.message) } finally { setBusy('') }
  }

  const invoice = id => openInvoice(req, token, id).catch(e => notify(e.message))
  return { b, form, setForm, busy, buy, invoice, err, load }
}
