import { useEffect, useState } from 'react'

const KINDS = { help: 'Question', robot: 'Robot problem', billing: 'Payment', return: 'Return or repair', appeal: 'Appeal a suspension', report: 'Report' }
const STATUS = { open: 'With support', answered: 'Answered', closed: 'Closed' }
const when = ts => new Date(ts * 1000).toLocaleString('en-IN', { dateStyle: 'medium', timeStyle: 'short' })

export function Thread({ t }) {
  return t.messages.map((m, i) => (
    <div key={i} style={{ margin: '8px 0', paddingLeft: m.from_support ? 12 : 0, borderLeft: m.from_support ? '3px solid var(--cyan)' : 'none' }}>
      <div className="muted">{m.from_support ? 'Support' : t.owner_name} · {when(m.at)}</div>
      <div style={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }}>{m.text}</div>
    </div>
  ))
}

// Report a message, a memory or a circle to support. The other person is not told who reported.
export async function report(req, notify, about) {
  const text = prompt('What is wrong? Support sees your words and only the thing you report. The other person is not told who reported it.')
  if (!text) return
  try { await req('/api/support', { method: 'POST', body: JSON.stringify({ category: 'report', subject: 'Report', text, ...about }) }); notify('Reported. Follow it in Help.') }
  catch (e) { notify(e.message) }
}

export default function Help({ req, notify, devices, reload, suspended }) {
  const [list, setList] = useState([])
  const [form, setForm] = useState({ category: suspended ? 'appeal' : 'help', subject: '', text: '', device_id: '' })
  const [reply, setReply] = useState({})
  const load = () => req('/api/support').then(r => setList(r.tickets)).catch(e => notify(e.message))
  useEffect(() => { load() }, [])
  const act = async (path, method, body) => {
    try { await req(path, { method, body: JSON.stringify(body || {}) }); load(); return true } catch (e) { notify(e.message) }
  }
  const needsRobot = ['robot', 'return'].includes(form.category)

  return (
    <div className="grid-2">
      <div className="card">
        <div className="card-title"><h3>Ask for Help</h3></div>
        <label htmlFor="help-kind">What is it about?</label>
        <select id="help-kind" value={form.category} onChange={e => setForm({ ...form, category: e.target.value })}>
          {Object.entries(KINDS).filter(([k]) => k !== 'report').map(([k, v]) => <option key={k} value={k}>{v}</option>)}
        </select>
        {needsRobot && (<>
          <label htmlFor="help-robot">Robot</label>
          <select id="help-robot" value={form.device_id} onChange={e => setForm({ ...form, device_id: e.target.value })}>
            <option value="">Choose…</option>
            {devices.map(d => <option key={d.device_id} value={d.device_id}>{d.name} ({d.device_id})</option>)}
          </select>
        </>)}
        <label htmlFor="help-subject">Subject</label>
        <input id="help-subject" maxLength={100} value={form.subject} onChange={e => setForm({ ...form, subject: e.target.value })} />
        <label htmlFor="help-text">What happened?</label>
        <textarea id="help-text" rows={5} maxLength={2000} value={form.text} onChange={e => setForm({ ...form, text: e.target.value })} />
        <button className="btn" style={{ marginTop: 12 }} disabled={form.text.trim().length < 3 || (form.category === 'return' && !form.device_id)} onClick={async () => {
          if (await act('/api/support', 'POST', { ...form, device_id: needsRobot ? form.device_id : '' })) { notify('Sent to support'); setForm({ category: 'help', subject: '', text: '', device_id: '' }) }
        }}>Send</button>
        <p className="muted" style={{ marginTop: 12 }}>To report a message, a memory or a circle, use its Report button. Never send your password or a PIN.</p>

        {devices.map(d => {
          const on = d.diag_until * 1000 > Date.now()
          return (
            <div className="list-row" key={d.device_id} style={{ display: 'block', marginTop: 10 }}>
              <div className="between"><b>{d.name}</b><span className="muted">{d.warranty_until ? `Warranty until ${new Date(d.warranty_until * 1000).toLocaleDateString('en-IN', { dateStyle: 'medium' })}` : ''}</span></div>
              <div className="muted" style={{ margin: '4px 0 8px' }}>Share this robot's history, Wi-Fi signal and memory with support for 3 days. Never your conversations.</div>
              <button className="btn ghost" onClick={async () => { if (await act(`/api/devices/${d.device_id}/diagnostics`, 'PUT', { on: !on })) reload() }}>
                {on ? `Stop sharing (until ${when(d.diag_until)})` : 'Share with support'}
              </button>
            </div>
          )
        })}
      </div>

      <div className="card">
        <div className="card-title"><h3>My Requests</h3><span className="badge accent">{list.length}</span></div>
        {list.length === 0 && <p className="muted">Nothing yet. Your questions and the answers appear here.</p>}
        {list.map(t => (
          <details className="list-row" key={t.id} style={{ display: 'block', marginTop: 8 }} open={t.status === 'answered'}>
            <summary style={{ cursor: 'pointer' }}>
              <b>{t.subject}</b> <span className="badge">{STATUS[t.status]}</span>
              <div className="muted">{KINDS[t.category]}{t.device_id && ` · ${t.device_id}`}{t.rma_status && ` · return ${t.rma_status}`}{t.circle_name && ` · ${t.circle_name}`}</div>
            </summary>
            <Thread t={t} />
            <textarea rows={2} maxLength={2000} aria-label="Your reply" placeholder="Write a reply" value={reply[t.id] || ''} onChange={e => setReply({ ...reply, [t.id]: e.target.value })} />
            <div className="row" style={{ marginTop: 8 }}>
              <button className="btn" disabled={!reply[t.id]?.trim()} onClick={async () => { if (await act(`/api/support/${t.id}/messages`, 'POST', { text: reply[t.id] })) setReply({ ...reply, [t.id]: '' }) }}>Reply</button>
              {t.status !== 'closed' && <button className="btn ghost" onClick={() => act(`/api/support/${t.id}/close`, 'POST')}>Close</button>}
            </div>
          </details>
        ))}
      </div>
    </div>
  )
}

// ---------- Phone notifications ----------
const supported = 'serviceWorker' in navigator && 'PushManager' in window && 'Notification' in window
const current = async () => supported ? (await navigator.serviceWorker.getRegistration())?.pushManager.getSubscription() : null
const asBody = s => { const j = s.toJSON(); return JSON.stringify({ endpoint: j.endpoint, p256dh: j.keys.p256dh, auth: j.keys.auth }) }

export async function pushOff(req) {  // also on sign out: the next person on this phone must not see my messages
  const s = await current().catch(() => null)
  if (!s) return
  await req('/api/push/off', { method: 'POST', body: JSON.stringify({ endpoint: s.endpoint }) }).catch(() => {})
  await s.unsubscribe().catch(() => {})
}

// The server forgets phones after a password change; a signed-in one registers itself again
export const pushKeep = async req => { const s = await current().catch(() => null); if (s) await req('/api/push', { method: 'POST', body: asBody(s) }).catch(() => {}) }

export function Notifications({ req, notify }) {
  const [on, setOn] = useState(false)
  const [busy, setBusy] = useState(false)
  useEffect(() => { current().then(s => setOn(!!s)).catch(() => {}) }, [])
  const iphone = /iPhone|iPad/.test(navigator.userAgent) && !navigator.standalone
  const turnOn = async () => {
    setBusy(true)
    try {
      if (await Notification.requestPermission() !== 'granted') throw new Error('Notifications are blocked. Allow them in the browser settings for this site.')
      const { key } = await req('/api/push')
      const raw = Uint8Array.from(atob(key.replace(/-/g, '+').replace(/_/g, '/')), c => c.charCodeAt(0))
      const reg = await navigator.serviceWorker.ready
      const s = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: raw })
      await req('/api/push', { method: 'POST', body: asBody(s) })
      setOn(true)
      const r = await req('/api/push/test', { method: 'POST' })
      notify(r.sent ? 'On. A test notification is on its way.' : 'On, but the test could not be sent')
    } catch (e) { notify(e.message) }
    setBusy(false)
  }
  return (
    <div className="card" style={{ maxWidth: 560, marginTop: 18 }}>
      <div className="card-title"><h3>Notifications on This Phone</h3><span className={`badge ${on ? 'ok' : ''}`}>{on ? 'On' : 'Off'}</span></div>
      <p className="muted">New messages and answers from support, even when the app is closed. The sender's name and the start of the message show on the lock screen.</p>
      {iphone ? <p className="muted">On iPhone: open this site in Safari, tap Share, then Add to Home Screen. Open Harikson from there and turn this on.</p>
        : !supported ? <p className="muted">This browser has no notifications.</p>
          : <button className={on ? 'btn ghost' : 'btn'} disabled={busy} onClick={async () => { if (on) { await pushOff(req); setOn(false) } else turnOn() }}>{on ? 'Turn off' : 'Turn on'}</button>}
    </div>
  )
}
