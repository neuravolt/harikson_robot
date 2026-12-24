import { useEffect, useState } from 'react'
import { Thread } from './Help.jsx'
import { day, openInvoice } from './Billing.jsx'

const inr = n => `₹${n.toLocaleString('en-IN', { maximumFractionDigits: 2 })}`
const when = ts => ts ? new Date(ts * 1000).toLocaleString('en-IN', { dateStyle: 'medium', timeStyle: 'short' }) : '—'
const useLoad = (req, notify, path) => {
  const [d, setD] = useState(null)
  const load = () => req(path).then(setD).catch(e => notify(e.message))
  useEffect(() => { load() }, [path])
  return [d, load, setD]
}

// ---------- Support desk: requests, returns, reports, appeals ----------
export function AdminDesk({ req, notify }) {
  const [all, setAll] = useState(false)
  const [d, load] = useLoad(req, notify, `/api/admin/tickets?all=${all}`)
  const [f, setF] = useState({})
  if (!d) return null
  const post = async (path, body, ok) => { try { await req(path, { method: 'POST', body: JSON.stringify(body) }); notify(ok); load(); return true } catch (e) { notify(e.message) } }
  const moderate = (body, what) => {
    const reason = body.on ? prompt(`${what}? They are told, and can appeal. Reason (they see it):`) : ''
    if (reason !== null) post('/api/admin/moderate', { ...body, reason }, 'Done')
  }
  return (
    <div className="card" style={{ marginTop: 18 }}>
      <div className="card-title"><h3>Support Desk</h3>
        <label className="row" style={{ margin: 0, gap: 6 }}><input type="checkbox" style={{ width: 'auto', margin: 0 }} checked={all} onChange={e => setAll(e.target.checked)} /> Show closed</label>
      </div>
      {d.tickets.length === 0 && <p className="muted">No open requests.</p>}
      {d.tickets.map(t => {
        const x = f[t.id] || {}
        const set = v => setF({ ...f, [t.id]: { ...x, ...v } })
        const send = (body, ok) => post(`/api/admin/tickets/${t.id}`, body, ok).then(r => r && setF({ ...f, [t.id]: {} }))
        return (
          <details className="list-row" key={t.id} style={{ display: 'block', marginTop: 8 }}>
            <summary style={{ cursor: 'pointer' }}>
              <b>#{t.id} {t.subject}</b> <span className={`badge ${t.status === 'open' ? 'accent' : ''}`}>{t.status}</span> <span className="badge">{t.category}</span>
              <div className="muted">{t.owner_name} · {t.email} · {when(t.updated_at)}</div>
            </summary>
            {t.device_id && <div className="muted" style={{ marginTop: 8 }}>Robot {t.device_id}{t.robot?.warranty_until ? ` · paired ${when(t.robot.activated_at)} · warranty ${t.robot.warranty_until * 1000 > Date.now() ? 'until' : 'ended'} ${when(t.robot.warranty_until)}` : ''}</div>}
            <Thread t={t} />
            {['report', 'appeal'].includes(t.category) && (
              <div className="row" style={{ margin: '8px 0' }}>
                {t.about_email && <button className="btn ghost" onClick={() => moderate({ tenant_id: t.about_tenant, on: !t.about_suspended }, `Suspend ${t.about_email} from circles and messages`)}>{t.about_suspended ? 'Lift suspension of' : 'Suspend'} {t.about_email}</button>}
                {t.circle_name && <button className="btn ghost" onClick={() => moderate({ circle_id: t.circle_id, on: !t.circle_suspended }, `Suspend the circle ${t.circle_name}`)}>{t.circle_suspended ? 'Lift suspension of' : 'Suspend'} circle {t.circle_name}</button>}
                {!!t.item_id && <button className="btn ghost" onClick={() => moderate({ item_id: t.item_id, on: true }, 'Remove this memory')}>Remove memory</button>}
                {!!t.item_id && <button className="btn ghost" onClick={() => moderate({ item_id: t.item_id, on: false })}>Put memory back</button>}
                {t.category === 'appeal' && <button className="btn ghost" onClick={() => moderate({ tenant_id: t.tenant_id, on: false })}>Accept appeal: lift {t.email}</button>}
              </div>
            )}
            {t.category === 'return' && t.rma_status !== 'replaced' && (
              <div className="row" style={{ margin: '8px 0' }}>
                <select style={{ width: 'auto' }} aria-label="Return step" value={x.rma || t.rma_status} onChange={e => set({ rma: e.target.value })}>
                  {d.rma_states.map(s => <option key={s} value={s}>Return: {s}</option>)}
                </select>
                {x.rma === 'replaced' && <input style={{ width: 180 }} placeholder="New robot ID" value={x.new || ''} onChange={e => set({ new: e.target.value })} />}
                <button className="btn ghost" disabled={!x.rma || x.rma === t.rma_status || (x.rma === 'replaced' && !x.new)} onClick={() =>
                  (x.rma !== 'replaced' || confirm(`Finish with ${x.new}? ${t.device_id} is blocked and the warranty moves to the new robot.`)) && send({ rma_status: x.rma, replacement_id: x.new || '', text: x.text || '' }, 'Return updated')}>Update return</button>
              </div>
            )}
            {t.replacement_id && <div className="muted">Replaced by {t.replacement_id}</div>}
            <textarea rows={3} aria-label="Reply" placeholder="Reply to the customer" value={x.text || ''} onChange={e => set({ text: e.target.value })} />
            <div className="row" style={{ marginTop: 8 }}>
              <button className="btn" disabled={!x.text?.trim()} onClick={() => send({ text: x.text }, 'Sent')}>Send Reply</button>
              {t.status !== 'closed' && <button className="btn ghost" onClick={() => send({ text: x.text || '', status: 'closed' }, 'Closed')}>{x.text?.trim() ? 'Send and close' : 'Close'}</button>}
            </div>
          </details>
        )
      })}
    </div>
  )
}

// ---------- Health and announcements ----------
export function AdminStatus({ req, notify }) {
  const [h, loadH] = useLoad(req, notify, '/api/admin/health')
  const [a, , setA] = useLoad(req, notify, '/api/admin/announcements')
  const blank = { id: 0, kind: 'news', title: '', text: '', active: true, push: false }
  const [f, setF] = useState(blank)
  const save = async b => { try { setA(await req('/api/admin/announcements', { method: 'POST', body: JSON.stringify(b) })); notify('Saved'); setF(blank) } catch (e) { notify(e.message) } }
  return (
    <div className="grid-2" style={{ marginTop: 18 }}>
      <div className="card">
        <div className="card-title"><h3>Health</h3><button className="btn ghost" onClick={loadH}>Check again</button></div>
        {h?.checks.map(c => (
          <div className="between" key={c.name} style={{ padding: '6px 0' }}>
            <span>{c.name}</span><span style={{ textAlign: 'right' }}><b style={{ color: c.ok ? 'var(--emerald, #10b981)' : 'var(--rose)' }}>{c.ok ? 'OK' : 'Check'}</b> <span className="muted">{c.info}</span></span>
          </div>
        ))}
      </div>
      <div className="card">
        <div className="card-title"><h3>Announcements and Incidents</h3></div>
        <p className="muted">Shown at the top of everyone's app until you end it. For an incident, edit the text as things change.</p>
        <select aria-label="Kind" value={f.kind} onChange={e => setF({ ...f, kind: e.target.value })}>
          <option value="news">News</option><option value="maintenance">Planned maintenance</option><option value="incident">Incident (something is broken)</option>
        </select>
        <input style={{ marginTop: 8 }} maxLength={80} placeholder="Title" value={f.title} onChange={e => setF({ ...f, title: e.target.value })} />
        <textarea style={{ marginTop: 8 }} rows={3} maxLength={500} placeholder="What people should know" value={f.text} onChange={e => setF({ ...f, text: e.target.value })} />
        <label className="row" style={{ margin: '8px 0', gap: 6 }}><input type="checkbox" style={{ width: 'auto', margin: 0 }} checked={f.push} onChange={e => setF({ ...f, push: e.target.checked })} /> Also send a phone notification to everyone</label>
        <div className="row">
          <button className="btn" disabled={f.title.trim().length < 3 || f.text.trim().length < 3} onClick={() => (!f.push || confirm('Notify every user now?')) && save(f)}>{f.id ? 'Save Changes' : 'Publish'}</button>
          {!!f.id && <button className="btn ghost" onClick={() => setF(blank)}>Cancel</button>}
        </div>
        {a?.announcements.map(x => (
          <div className="list-row" key={x.id} style={{ display: 'block', marginTop: 8 }}>
            <b>{x.title}</b> <span className="badge">{x.kind}</span> {!x.active && <span className="muted">ended</span>}
            <div className="muted">{when(x.created_at)} · {x.text}</div>
            {!!x.active && <div className="row" style={{ marginTop: 6 }}>
              <button className="btn ghost" onClick={() => setF({ ...x, active: true, push: false })}>Edit</button>
              <button className="btn ghost" onClick={() => save({ ...x, active: false, push: false })}>End</button>
            </div>}
          </div>
        ))}
      </div>
    </div>
  )
}

// ---------- AI usage and cost ----------
export function AdminCost({ req, notify }) {
  const [days, setDays] = useState(30)
  const [d, load] = useLoad(req, notify, `/api/admin/ai-usage?days=${days}`)
  const [rates, setRates] = useState('')
  useEffect(() => { if (d) setRates(JSON.stringify(d.rates, null, 1)) }, [d])
  if (!d) return null
  const num = n => Math.round(n).toLocaleString('en-IN')
  const units = m => m.model.startsWith('stt:') ? `${num(m.units_in / 60)} min heard` : m.model.startsWith('tts:') ? `${num(m.units_in)} letters spoken` : `${num(m.units_in)} in, ${num(m.units_out)} out`
  return (
    <div className="card" style={{ marginTop: 18 }}>
      <div className="card-title"><h3>AI Usage and Cost</h3>
        <select style={{ width: 'auto' }} aria-label="Period" value={days} onChange={e => setDays(Number(e.target.value))}>{[1, 7, 30, 90, 365].map(n => <option key={n} value={n}>{n === 1 ? 'Today' : `${n} days`}</option>)}</select>
      </div>
      <div style={{ fontSize: 26, fontWeight: 700 }}>{inr(d.total_inr)}</div>
      <p className="muted">An estimate from the prices below. The provider's bill is the real number.</p>
      {d.unpriced.length > 0 && <p style={{ color: 'var(--rose)' }}>No price set, so not counted: {d.unpriced.join(', ')}</p>}
      <div className="grid-2">
        <div style={{ overflowX: 'auto' }}><table className="admin-table">
          <thead><tr><th>User</th><th>Calls</th><th>Cost</th></tr></thead>
          <tbody>{d.users.map(u => <tr key={u.tenant_id}><td>{u.who}</td><td>{num(u.calls)}</td><td>{inr(u.inr)}</td></tr>)}</tbody>
        </table></div>
        <div style={{ overflowX: 'auto' }}><table className="admin-table">
          <thead><tr><th>Service</th><th>Used</th><th>Errors</th><th>Cost</th></tr></thead>
          <tbody>{d.models.map(m => <tr key={m.model}><td>{m.model}</td><td>{units(m)}</td><td>{m.errors}</td><td>{d.unpriced.includes(m.model) ? '?' : inr(m.inr)}</td></tr>)}</tbody>
        </table></div>
      </div>
      <details style={{ marginTop: 14 }}>
        <summary style={{ cursor: 'pointer' }}>Prices</summary>
        <p className="muted">US dollars. AI models: per million tokens [in, out]. stt: [per minute]. tts: [per million letters]. Check them, and the rupee rate, against your provider's price page.</p>
        <textarea rows={12} aria-label="Prices" style={{ fontFamily: 'monospace', fontSize: 12 }} value={rates} onChange={e => setRates(e.target.value)} />
        <button className="btn" style={{ marginTop: 8 }} onClick={async () => {
          try { await req('/api/admin/ai-rates', { method: 'PUT', body: JSON.stringify(JSON.parse(rates)) }); notify('Prices saved'); load() }
          catch (e) { notify(e instanceof SyntaxError ? 'Not valid JSON' : e.message) }
        }}>Save Prices</button>
      </details>
    </div>
  )
}

// ---------- Audit log ----------
export function AdminAudit({ req, notify }) {
  const [q, setQ] = useState('')
  const [d, load] = useLoad(req, notify, `/api/admin/audit?q=${encodeURIComponent(q)}`)
  return (
    <div className="card" style={{ marginTop: 18 }}>
      <div className="card-title"><h3>Security and Audit Log</h3><button className="btn ghost" onClick={load}>Refresh</button></div>
      <p className="muted">Every change an admin makes, and sign-in problems. Kept for one year. It cannot be edited here.</p>
      <input placeholder="Search by email, action or detail" aria-label="Search the log" value={q} onChange={e => setQ(e.target.value)} />
      <div style={{ overflowX: 'auto', marginTop: 10 }}><table className="admin-table">
        <thead><tr><th>When</th><th>Who</th><th>What</th><th>Result</th><th>IP</th><th>Detail</th></tr></thead>
        <tbody>{d?.audit.map(a => (
          <tr key={a.id}><td>{when(a.at)}</td><td>{a.actor || '—'}</td><td>{a.action}</td><td style={a.ok ? {} : { color: 'var(--rose)' }}>{a.ok ? 'done' : 'refused'}</td><td>{a.ip}</td>
            <td title={a.detail} style={{ maxWidth: 320, overflow: 'hidden', textOverflow: 'ellipsis' }}>{a.detail}</td></tr>
        ))}</tbody>
      </table></div>
    </div>
  )
}

// ---------- "Buy now" queue from the website ----------
export function AdminLeads({ req, notify }) {
  const [d, load, setD] = useLoad(req, notify, '/api/admin/leads')
  const act = async (id, method, body) => { try { setD(await req(`/api/admin/leads/${id}`, { method, ...(body && { body: JSON.stringify(body) }) })) } catch (e) { notify(e.message) } }
  const rows = d?.leads || []
  const csv = () => {
    // A leading ' stops Excel from running a name such as "=1+1" as a formula
    const cell = v => `"${String(v).replace(/^[=+\-@\t\r]/, "'$&").replace(/"/g, '""')}"`
    const text = [['Place', 'Name', 'Phone', 'City', 'Status', 'Joined'], ...rows.map((r, i) => [i + 1, r.name, r.phone, r.city, r.status, when(r.created_at)])].map(r => r.map(cell).join(',')).join('\r\n')
    const a = document.createElement('a')
    a.href = URL.createObjectURL(new Blob(['\ufeff' + text], { type: 'text/csv' })); a.download = 'harikson-buyers.csv'; a.click(); URL.revokeObjectURL(a.href)
  }
  return (
    <div className="card">
      <div className="card-title"><h3>Buy now queue</h3><div className="row"><button className="btn ghost" onClick={load}>Refresh</button><button className="btn" disabled={!rows.length} onClick={csv}>Download CSV</button></div></div>
      <p className="muted">People who pressed Buy now on the website. {rows.filter(r => r.status === 'new').length} waiting for a call.</p>
      {d && !rows.length && <p>Nobody in the queue yet.</p>}
      {rows.length > 0 && <div style={{ overflowX: 'auto' }}><table className="admin-table">
        <thead><tr><th>Place</th><th>Name</th><th>Phone</th><th>City</th><th>Joined</th><th>Status</th><th></th></tr></thead>
        <tbody>{rows.map((r, i) => (
          <tr key={r.id}><td>{i + 1}</td><td>{r.name}</td><td><a href={`tel:+91${r.phone}`}>{r.phone}</a> <a href={`https://wa.me/91${r.phone}`} target="_blank" rel="noreferrer">WhatsApp</a></td><td>{r.city || '—'}</td><td>{when(r.created_at)}</td>
            <td><select aria-label={`Status of ${r.name}`} value={r.status} onChange={e => act(r.id, 'PUT', { status: e.target.value })}>
              {[['new', 'New'], ['contacted', 'Contacted'], ['sold', 'Bought'], ['no', 'Not interested']].map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></td>
            <td><button className="btn danger" onClick={() => confirm(`Delete ${r.name}'s details? This cannot be undone.`) && act(r.id, 'DELETE')}>Delete</button></td></tr>
        ))}</tbody>
      </table></div>}
    </div>
  )
}

// ---------- How an update is going ----------
export function Rollout({ req, notify, r, reload }) {
  const [pct, setPct] = useState(r.rollout)
  useEffect(() => setPct(r.rollout), [r.rollout])
  const put = async b => { try { await req(`/api/admin/firmware/${r.version}?model=${encodeURIComponent(r.model)}`, { method: 'PUT', body: JSON.stringify(b) }); notify('Saved'); reload() } catch (e) { notify(e.message) } }
  return (
    <div className="list-row" style={{ display: 'block', marginTop: 8 }}>
      <div className="between"><b>{r.version}</b><span>{r.paused ? <b style={{ color: 'var(--rose)' }}>Paused</b> : <span className="muted">offered to {r.rollout}% of robots</span>}</span></div>
      <div className="muted">{(r.size / 1048576).toFixed(2)} MB · {when(r.created_at)} · running on {r.running}</div>
      <div className="muted">Offered {r.offered} · downloading {r.downloading} · updated {r.updated} · <span style={r.failed ? { color: 'var(--rose)' } : {}}>failed or rolled back {r.failed}</span></div>
      <div className="row" style={{ marginTop: 8 }}>
        <select style={{ width: 'auto' }} aria-label={`Share of robots for ${r.version}`} value={pct} onChange={e => setPct(Number(e.target.value))}>{[...new Set([0, 5, 10, 25, 50, 100, r.rollout])].sort((a, b) => a - b).map(n => <option key={n} value={n}>{n}%</option>)}</select>
        <button className="btn ghost" disabled={pct === r.rollout} onClick={() => put({ rollout: pct })}>Set share</button>
        <button className="btn ghost" onClick={() => put({ paused: !r.paused })}>{r.paused ? 'Continue' : 'Pause'}</button>
      </div>
    </div>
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

// ---------- Products: every model we sell ----------
const CAP = { talk: 'Talk', alarms: 'Alarms', calls: 'Calls', wave: 'Wave', volume: 'Volume', mic: 'Mic off', wake_name: 'Own wake name', power: 'On and off', timer: 'Timer', level: 'Water level', open: 'Open and close' }
const NEW = { model: '', name: '', kind: 'robot', caps: [], default_name: '', blocked: '', photo: '', isNew: true }

// Shrinks the photo in the browser, so the app loads fast
async function small(file) {
  const img = await createImageBitmap(file), k = Math.min(1, 600 / Math.max(img.width, img.height))
  const c = document.createElement('canvas'); c.width = Math.round(img.width * k); c.height = Math.round(img.height * k)
  c.getContext('2d').drawImage(img, 0, 0, c.width, c.height)
  return c.toDataURL('image/webp', 0.85)
}

export function AdminProducts({ req, notify, onChange }) {
  const [d, setD] = useState(null)
  const [f, setF] = useState(null)
  useEffect(() => { req('/api/admin/products').then(setD).catch(e => notify(e.message)) }, [])
  const done = (r, say) => { setD({ ...d, products: r.products }); setF(null); notify(say); onChange?.() }
  if (!d) return <div className="card" style={{ marginTop: 18 }}>Loading…</div>
  return (
    <>
      <div className="card" style={{ marginTop: 18 }}>
        <div className="card-title"><h3>Products</h3><button className="btn" onClick={() => setF({ ...NEW })}>Add a model</button></div>
        <p className="muted">Customers never choose a model. The ID on the sticker tells the app which one it is, and the app shows only the buttons that model has. Plugs, pumps and gates can be listed here now; their controls in the app come with the hardware.</p>
        {d.products.map(p => (
          <div className="list-row between" key={p.model} style={{ marginTop: 8 }}>
            {p.photo && <img src={p.photo} alt="" style={{ width: 56, height: 56, objectFit: 'contain' }} />}
            <div style={{ flex: 1 }}><b>{p.name}</b> <span className="badge">{p.model}</span><div className="muted">{p.made} made. {p.caps.map(c => CAP[c] || c).join(', ') || 'No buttons'}</div></div>
            <button className="btn ghost" onClick={() => setF({ ...p, blocked: p.blocked.join(', ') })}>Edit</button>
          </div>
        ))}
      </div>
      {f && (
        <form className="card" style={{ marginTop: 18, maxWidth: 640 }} onSubmit={async e => {
          e.preventDefault()
          const { model, name, kind, caps, default_name, photo } = f
          try { done(await req(`/api/admin/products/${encodeURIComponent(model.trim())}`, { method: 'PUT', body: JSON.stringify({ name, kind, caps, default_name, photo, blocked: f.blocked.split(',').map(x => x.trim()).filter(Boolean) }) }), 'Saved') } catch (x) { notify(x.message) }
        }}>
          <div className="card-title"><h3>{f.isNew ? 'New model' : f.name}</h3></div>
          <label htmlFor="p-name">Name customers see</label><input id="p-name" required minLength={2} maxLength={40} value={f.name} onChange={e => setF({ ...f, name: e.target.value })} placeholder="Smart plug" />
          {f.isNew && <><label htmlFor="p-model">Model code (cannot change later)</label><input id="p-model" required pattern="[a-z0-9][a-z0-9\-]{1,29}" value={f.model} onChange={e => setF({ ...f, model: e.target.value.toLowerCase() })} placeholder="smart-plug" /></>}
          <label htmlFor="p-kind">Type</label><select id="p-kind" value={f.kind} onChange={e => setF({ ...f, kind: e.target.value })}>{[['robot', 'Robot'], ['plug', 'Plug'], ['pump', 'Water pump'], ['light', 'Light'], ['gate', 'Gate']].map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
          <fieldset style={{ border: 0, padding: 0, margin: '14px 0 0' }}><legend className="muted">What it can do</legend>
            <div className="row">{d.caps.map(c => <label key={c} className="row" style={{ margin: 0, gap: 6, minHeight: 36 }}><input type="checkbox" style={{ width: 'auto', margin: 0 }} checked={f.caps.includes(c)} onChange={e => setF({ ...f, caps: e.target.checked ? [...f.caps, c] : f.caps.filter(x => x !== c) })} />{CAP[c] || c}</label>)}</div></fieldset>
          <label htmlFor="p-def">First name it gets</label><input id="p-def" maxLength={30} value={f.default_name} onChange={e => setF({ ...f, default_name: e.target.value })} placeholder="Harikson" />
          <label htmlFor="p-block">Names nobody may use (with commas)</label><input id="p-block" value={f.blocked} onChange={e => setF({ ...f, blocked: e.target.value })} />
          <label htmlFor="p-photo">Photo</label><input id="p-photo" type="file" accept="image/*" onChange={async e => { const x = e.target.files[0]; if (x) try { const photo = await small(x); setF(o => ({ ...o, photo })) } catch { notify('This photo cannot be opened. Use JPG or PNG.') } }} />
          {f.photo && <div className="row" style={{ marginTop: 8 }}><img src={f.photo} alt="Product" style={{ height: 120 }} /><button type="button" className="btn ghost" onClick={() => setF({ ...f, photo: '' })}>Remove photo</button></div>}
          <div className="row" style={{ marginTop: 16 }}><button className="btn">Save</button><button type="button" className="btn ghost" onClick={() => setF(null)}>Cancel</button>
            {!f.isNew && f.model !== 'harikson' && <button type="button" className="btn danger" onClick={async () => { if (confirm(`Delete ${f.name}?`)) try { done(await req(`/api/admin/products/${f.model}`, { method: 'DELETE' }), 'Deleted') } catch (x) { notify(x.message) } }}>Delete</button>}</div>
        </form>
      )}
    </>
  )
}
