import { useEffect, useRef, useState } from 'react'
import { AddDevice, Connect, JoinCircle, JoinHome, NameRobot, Start } from './Start.jsx'
import { Calendar, EventForm, Goals, Home, NewAlarm, Routines, Shopping, Sos, Talk, Today } from './Tabs.jsx'
import { AddMemory, AddPerson, Ask, Batch, Call, Circle, Contact, Group, Groups, Inbox, Memories, Memory, MyCode, People, Reunion, SaveAs, Write } from './People.jsx'
import { Apps, Alerts, Phone, Switch, Data, Device, Devices, Emergency, Member, Members, Plan, Profile, Quiet, Remembers, Sharing, Support, Voice } from './Me.jsx'
import { pushKeep, pushOff } from './Help.jsx'
import { Btn, Ctx, Ic } from './ui.jsx'
import { Order } from './Grocery.jsx'

const SCREENS = {
  home: Home, talk: Talk, people: People, today: Today, add: AddDevice, connect: Connect, name: NameRobot, joinhome: JoinHome, joincircle: JoinCircle,
  goals: Goals, calendar: Calendar, event: EventForm, order: Order, alarm: NewAlarm, routines: Routines, sos: Sos, call: Call, contact: Contact, saveas: SaveAs, addperson: AddPerson, mycode: MyCode, ask: Ask, groups: Groups, circle: Circle, shopping: Shopping, sharing: Sharing, inbox: Inbox, write: Write, memories: Memories, memory: Memory, addmemory: AddMemory,
  batch: Batch, reunion: Reunion, group: Group, devices: Devices, device: Device, alerts: Alerts, profile: Profile, members: Members, member: Member,
  emergency: Emergency, voice: Voice, remembers: Remembers, quiet: Quiet, apps: Apps, phone: Phone, switch: Switch, plan: Plan, support: Support, data: Data,
}
const TABS = [['home', 'Home'], ['talk', 'Talk'], ['people', 'People'], ['groups', 'Groups'], ['today', 'Today']]

// Links from stickers, invites, emails and notifications open the right screen
function linked() {
  const q = new URLSearchParams(location.search), g = k => q.get(k)
  if (g('pair')) return { s: 'connect', p: { id: g('pair') } }
  if (g('add')) return { s: 'addperson', p: { code: g('add') } }
  if (g('join')) return { s: 'joincircle', p: { code: g('join') } }
  if (g('home')) return { s: 'joinhome', p: { code: g('home') } }
  if (g('sos')) return { s: 'sos', p: { id: Number(g('sos')) } }
  if (g('memory')) { const [cid, id] = g('memory').split('.'); return { s: 'memory', p: { cid, id: Number(id) } } }
  if (g('state') && (g('code') || g('error'))) return { s: 'apps', p: { code: g('code') || '', state: g('state') } }  // back from Google or Swiggy
  if (g('order_id')) return { s: 'plan', p: {} }
  const s = { circle: 'groups', help: 'support', billing: 'plan', settings: 'profile' }[g('tab')] || g('tab')
  return { s: Object.hasOwn(SCREENS, s || '') ? s : 'home', p: {} }
}

export default function App() {
  const [token, setToken] = useState(() => localStorage.getItem('eleven_jwt') || '')
  const [at, setAt] = useState(linked)
  const [toast, setToast] = useState('')
  const [me, setMe] = useState(null)
  const [home, setHome] = useState(null)
  const [devices, setDevices] = useState(null)
  const [circles, setCircles] = useState([])
  const [live, setLive] = useState([])
  const [news, setNews] = useState([])
  const [down, setDown] = useState('')
  const [picked, setPicked] = useState(() => localStorage.getItem('robot') || '')
  const tt = useRef(0)

  const notify = msg => { setToast(msg); clearTimeout(tt.current); tt.current = setTimeout(() => setToast(''), 4000) }
  const signedIn = t => { localStorage.setItem('eleven_jwt', t); setToken(t) }
  const forget = () => { localStorage.removeItem('eleven_jwt'); setToken(''); setMe(null); setHome(null); setDevices(null); setCircles([]); setLive([]) }

  async function req(path, opts = {}) {
    const res = await fetch(path, { ...opts, headers: { 'Content-Type': 'application/json', ...(token ? { Authorization: `Bearer ${token}` } : {}), ...(opts.headers || {}) } })
      .catch(() => { throw new Error('No internet. Check your connection and try again.') })
    const data = await res.json().catch(() => ({}))
    if (res.status === 401 && token && !path.startsWith('/api/auth/')) { forget(); throw new Error('Please log in again') }
    if (!res.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Please check what you typed')
    return data
  }
  // One change: shows what went wrong, gives the answer or null
  const act = async (path, method = 'POST', body, done) => {
    try { const r = await req(path, { method, ...(body ? { body: JSON.stringify(body) } : {}) }); if (done) notify(done); return r } catch (e) { notify(e.message); return null }
  }
  const reload = async () => {
    try {
      const [m, h, d, c] = await Promise.all([req('/api/tenant/me'), req('/api/home'), req('/api/devices'), req('/api/circles')])
      setMe({ ...m.tenant, is_admin: m.is_admin, blocked: c.blocked }); setHome(h); setDevices(d.devices); setCircles(c.circles); setDown('')
    } catch (e) { setDown(e.message) }
  }

  const go = (s, p = {}) => { history.pushState({ s, p, n: (history.state?.n || 0) + 1 }, '', '/app/'); setAt({ s, p }) }
  // Same place in history: tabs, and after a step that must not be repeated
  const swap = (s, p = {}) => { history.replaceState({ s, p, n: history.state?.n || 0 }, '', '/app/'); setAt({ s, p }) }
  const back = () => history.state?.n ? history.back() : swap('home')
  useEffect(() => {
    const pop = e => setAt(e.state?.s ? e.state : { s: 'home', p: {} })
    addEventListener('popstate', pop)
    return () => removeEventListener('popstate', pop)
  }, [])

  useEffect(() => {
    if (!token) return
    reload(); pushKeep(req)
    const get = () => fetch('/api/announcements').then(r => r.json()).then(d => setNews(d.announcements || [])).catch(() => {})
    get()
    const slow = setInterval(get, 300000)
    // The robot has its own buttons, and others at home use it too: stay in step while the app is open
    const fast = setInterval(() => {
      if (document.hidden) return
      req('/api/devices').then(r => { setDevices(r.devices); setDown('') }).catch(() => {})
      req('/api/home').then(setHome).catch(() => {})
    }, 10000)
    return () => { clearInterval(slow); clearInterval(fast) }
  }, [token])
  const anyOn = !!devices?.some(d => d.online)
  useEffect(() => {
    if (!token || !anyOn) { setLive([]); return }
    const get = () => document.hidden || req('/api/calls').then(r => setLive(r.live)).catch(() => {})
    get()
    const t = setInterval(get, 4000)
    return () => clearInterval(t)
  }, [token, anyOn])

  async function logout() { await pushOff(req); forget(); swap('home') }

  const robots = (devices || []).filter(d => d.kind === 'robot')
  const robot = robots.find(d => d.device_id === picked) || robots.find(d => d.online) || robots[0] || null
  const pick = id => { localStorage.setItem('robot', id); setPicked(id) }
  const app = { req, act, notify, go, swap, back, token, signedIn, logout, me, home, devices: devices || [], robots, robot, pick, circles, setCircles, live, reload }

  let main
  if (!token) main = <Start link={at} />
  else if (!me || !home || !devices) main = <div className="scr"><div className="body" style={{ display: 'grid', placeContent: 'center', textAlign: 'center' }}>{down ? <><p role="alert">{down}</p><Btn k="wide" onClick={reload}>Try again</Btn></> : <p className="dim" role="status">Loading…</p>}</div></div>
  else {
    const S = SCREENS[at.s] || Home
    const ring = live.flatMap(c => c.mine.map(m => ({ ...m, c })))
    const isTab = TABS.some(t => t[0] === at.s)
    const unread = news.filter(n => localStorage.getItem(`seen-${n.id}`) !== String(n.updated_at))
    main = (
      <div className="scr" style={{ animation: 'none' }}>
        <div aria-live="assertive">
          {home.sos && at.s !== 'sos' && <div className="strip bad"><span><b>{home.sos.by_name} needs help</b></span><Btn onClick={() => go('sos', { id: home.sos.id })}>Open</Btn></div>}
          {at.s !== 'call' && ring.map(m => (
            <div className="strip" key={m.c.id + m.device_id}>
              <span><b>{m.c.peer}</b> {m.state === 'ringing' ? 'is calling' : m.c.state === 'ringing' ? 'ringing…' : 'on the robot now'}</span>
              {m.state === 'ringing' && <Btn onClick={() => act(`/api/calls/${m.c.id}/answer`, 'POST', { device_id: m.device_id })}>Answer</Btn>}
              <Btn k="r" onClick={() => act(`/api/calls/${m.c.id}/end`, 'POST', { device_id: m.device_id })}>{m.state === 'ringing' ? 'Decline' : 'End'}</Btn>
            </div>
          ))}
        </div>
        {isTab && !!me.suspended && <div className="strip bad"><span>You can’t post to groups or send messages right now. Your robot still works.</span><Btn onClick={() => go('support', { kind: 'appeal' })}>Appeal</Btn></div>}
        {isTab && unread.map(n => <div className={`strip ${n.kind === 'incident' ? 'bad' : ''}`} key={n.id}><span><b>{n.title}</b> {n.text}</span><Btn k="q" aria-label={`Hide: ${n.title}`} onClick={() => { localStorage.setItem(`seen-${n.id}`, n.updated_at); setNews([...news]) }}>Hide</Btn></div>)}
        <main className="view" key={at.s + JSON.stringify(at.p)}><S {...at.p} /></main>
        {isTab && <nav className="tabs" aria-label="App tabs">{TABS.map(([k, l]) => <button type="button" key={k} aria-current={k === at.s ? 'page' : undefined} onClick={() => swap(k)}><Ic n={k} />{l}</button>)}</nav>}
      </div>
    )
  }
  return <Ctx.Provider value={app}>{main}<div className="toast" role="status">{toast}</div></Ctx.Provider>
}
