// Shared with the admin panel
export const KINDS = { help: 'Question', feedback: 'Feedback or idea', robot: 'Robot problem', billing: 'Payment', return: 'Return or repair', appeal: 'Appeal a suspension', report: 'Report' }
export const STATUS = { open: 'With support', answered: 'Answered', closed: 'Closed' }
const when = ts => new Date(ts * 1000).toLocaleString('en-IN', { dateStyle: 'medium', timeStyle: 'short' })

export function Thread({ t }) {
  return t.messages.map((m, i) => (
    <div key={i} style={{ margin: '8px 0', paddingLeft: m.from_support ? 12 : 0, borderLeft: m.from_support ? '3px solid var(--cyan)' : 'none' }}>
      <div className="muted">{m.from_support ? 'Support' : t.owner_name} · {when(m.at)}</div>
      <div style={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }}>{m.text}</div>
    </div>
  ))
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

// 'on' | 'off' | 'iphone' (needs Add to Home Screen first) | 'none'
export async function pushState() {
  if (/iPhone|iPad/.test(navigator.userAgent) && !navigator.standalone) return 'iphone'
  return !supported ? 'none' : await current().catch(() => null) ? 'on' : 'off'
}

export async function pushOn(req) {
  if (await Notification.requestPermission() !== 'granted') throw new Error('Notifications are blocked. Allow them in the browser settings for this site.')
  const { key } = await req('/api/push')
  const raw = Uint8Array.from(atob(key.replace(/-/g, '+').replace(/_/g, '/')), c => c.charCodeAt(0))
  const reg = await navigator.serviceWorker.getRegistration()
  if (!reg) throw new Error('Reload the app once, then try again')
  const s = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: raw })
  await req('/api/push', { method: 'POST', body: asBody(s) })
  const r = await req('/api/push/test', { method: 'POST' })
  return r.sent ? 'On. A test notification is on its way.' : 'On, but the test could not be sent'
}
