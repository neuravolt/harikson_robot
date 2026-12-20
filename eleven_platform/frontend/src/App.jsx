import React, { useEffect, useState } from 'react'
import Circles from './Circles.jsx'
import Family from './Family.jsx'
import Help, { Notifications, pushKeep, pushOff } from './Help.jsx'
import { AdminAudit, AdminCost, AdminDesk, AdminStatus, Rollout } from './AdminOps.jsx'
import Billing, { AdminBilling } from './Billing.jsx'

const API = ''

const Icon = ({ name }) => {
  const paths = {
    devices: 'M4 6h16v10H4zM8 20h8M12 16v4',
    automation: 'M12 6v6l4 2M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20z',
    lists: 'M9 6h11M9 12h11M9 18h11M4 6h.01M4 12h.01M4 18h.01',
    billing: 'M1 4h22v16H1zM1 10h22',
    help: 'M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20zM9.1 9a3 3 0 0 1 5.8 1c0 2-2.9 3-2.9 3M12 17h.01',
    circle: 'M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM23 21v-2a4 4 0 0 0-3-3.87M16 3.13a4 4 0 0 1 0 7.75',
    admin: 'M12 2l8 4v6c0 5-3.5 8.5-8 10-4.5-1.5-8-5-8-10V6z',
    mesh: 'M12 3v6M5.6 18l4.2-4.2M18.4 18l-4.2-4.2M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6z',
    settings: 'M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 0 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 0 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 0 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9c.26.6.77 1 1.51 1H21a2 2 0 0 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z',
  }
  return (
    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
      <path d={paths[name]} />
    </svg>
  )
}

export default function App() {
  const [token, setToken] = useState(() => localStorage.getItem('eleven_jwt') || '')
  const [tenant, setTenant] = useState(null)
  const [tab, setTab] = useState(() => { const q = new URLSearchParams(location.search); return q.get('join') || q.get('memory') ? 'circle' : ['circle', 'help', 'admin', 'billing', 'settings'].includes(q.get('tab')) ? q.get('tab') : q.get('order_id') ? 'billing' : 'devices' })
  const [isAdmin, setIsAdmin] = useState(false)
  const [diag, setDiag] = useState(null)
  const [admTab, setAdmTab] = useState('overview')
  const [news, setNews] = useState([])
  useEffect(() => {
    if (!token) return
    const get = () => fetch('/api/announcements').then(r => r.json()).then(d => setNews(d.announcements || [])).catch(() => {})
    get(); pushKeep(req)
    const t = setInterval(get, 300000)
    return () => clearInterval(t)
  }, [token])
  const [llmStatus, setLlmStatus] = useState(null)
  const [llmForm, setLlmForm] = useState({ provider: 'gemini', model: '', base_url: '' })
  const [llmChecks, setLlmChecks] = useState(null)
  const [checking, setChecking] = useState(false)
  const [adm, setAdm] = useState({ overview: null, robots: [], users: [], releases: [], speech: null })
  const [fw, setFw] = useState({ file: null, version: '' })
  const [factoryIds, setFactoryIds] = useState('')
  const [factoryOut, setFactoryOut] = useState(null)
  const [memories, setMemories] = useState([])
  const [newMemory, setNewMemory] = useState('')
  const loadMemories = () => req('/api/memories').then(r => setMemories(r.memories)).catch(e => notify(e.message))
  const [theme, setTheme] = useState(() => localStorage.getItem('theme') || 'auto')
  useEffect(() => {
    localStorage.setItem('theme', theme)
    const mq = matchMedia('(prefers-color-scheme: light)')
    const apply = () => {
      const t = theme === 'auto' ? (mq.matches ? 'light' : 'dark') : theme
      document.documentElement.dataset.theme = t
      document.querySelector('meta[name=theme-color]')?.setAttribute('content', t === 'light' ? '#f3f5fa' : '#050814')
    }
    apply(); mq.addEventListener('change', apply)
    return () => mq.removeEventListener('change', apply)
  }, [theme])
  const themePicker = (
    <select aria-label="Theme" style={{ marginBottom: 8 }} value={theme} onChange={e => setTheme(e.target.value)}>
            <option value="auto">Theme: Auto</option>
            <option value="light">Theme: Light</option>
            <option value="dark">Theme: Dark</option>
          </select>
  )
  const [quiet, setQuiet] = useState({ start: '', end: '' })
  const [devEvents, setDevEvents] = useState(null)
  const [editMem, setEditMem] = useState(null)
  useEffect(() => { if (tab === 'settings' && token) loadMemories() }, [tab, token])
  const [authMode, setAuthMode] = useState(() => new URLSearchParams(location.search).get('reset') ? 'reset' : 'login')
  const [resetToken] = useState(() => new URLSearchParams(location.search).get('reset') || '')
  const [authNote, setAuthNote] = useState('')
  const [pw, setPw] = useState({ current: '', new: '' })
  const [authForm, setAuthForm] = useState({ email: '', password: '', owner_name: 'Ajay', home_city: 'Delhi' })
  const [err, setErr] = useState('')
  const [toast, setToast] = useState('')

  const [devices, setDevices] = useState([])
  const [pairId, setPairId] = useState(() => new URLSearchParams(location.search).get('pair') || '')
  const [pairName, setPairName] = useState('Harikson Robot')
  const [pairCode, setPairCode] = useState('')
  const [sayText, setSayText] = useState('')

  const [alarms, setAlarms] = useState([])
  const [routines, setRoutines] = useState([])
  const [newTimer, setNewTimer] = useState({ label: 'Tea Break', seconds: 300 })
  const [newRoutine, setNewRoutine] = useState({ name: 'Morning Briefing', trigger_time: '07:30', text: 'Good morning! Here is your weather update.' })

  const [lists, setLists] = useState([])
  const [newListItem, setNewListItem] = useState('')
  const [activity, setActivity] = useState([])

  const [meshNodes, setMeshNodes] = useState([])
  const [smartDevices, setSmartDevices] = useState([])
  const [newNode, setNewNode] = useState({ node_id: 'NODE-ROOM-2', name: 'Bedroom Relay', protocol: 'esp_now', hops: 1 })

  const [settings, setSettings] = useState({ owner_name: '', home_city: '', tts_voice: 'en-IN-NeerjaNeural', persona_prompt: '' })

  function notify(msg) {
    setToast(msg)
    setTimeout(() => setToast(''), 2600)
  }

  async function req(path, opts = {}) {
    const res = await fetch(`${API}${path}`, {
      ...opts,
      headers: {
        'Content-Type': 'application/json',
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
        ...(opts.headers || {}),
      },
    })
    const data = await res.json().catch(() => ({}))
    if (res.status === 401 && token && !path.startsWith('/api/auth/')) {
      localStorage.removeItem('eleven_jwt'); setToken('')
    }
    if (!res.ok) throw new Error(data.detail || 'Request failed')
    return data
  }

  async function loadAll() {
    if (!token) return
    try {
      const [me, devs, alms, rtns, lst, act, msh] = await Promise.all([
        req('/api/tenant/me'),
        req('/api/devices'),
        req('/api/alarms'),
        req('/api/routines'),
        req('/api/lists'),
        req('/api/activity'),
        req('/api/mesh'),
      ])
      setTenant(me.tenant)
      setIsAdmin(!!me.is_admin)
      if (me.is_admin) showLlm(await req('/api/admin/llm'))
      setSettings({
        owner_name: me.tenant.owner_name,
        home_city: me.tenant.home_city,
        tts_voice: me.tenant.tts_voice,
        persona_prompt: me.tenant.persona_prompt || '',
      })
      setDevices(devs.devices)
      setAlarms(alms.alarms)
      setRoutines(rtns.routines)
      setLists(lst.items)
      setActivity(act.conversations)
      setMeshNodes(msh.nodes)
      setSmartDevices(msh.smart_devices)
    } catch (e) {
      if (String(e.message).includes('401') || String(e.message).includes('token')) logout()
    }
  }

  useEffect(() => { loadAll() }, [token])
  // The robot has its own volume and mute buttons: keep the screen in step while it is open
  useEffect(() => {
    if (!token) return
    const t = setInterval(() => {
      if (!document.hidden) req('/api/devices').then(r => setDevices(r.devices)).catch(() => {})
    }, 10000)
    return () => clearInterval(t)
  }, [token])

  async function loadAdmin() {
    try {
      const [ov, rb, us, fwl, sp] = await Promise.all([
        req('/api/admin/overview'), req('/api/admin/robots'), req('/api/admin/users'), req('/api/admin/firmware'),
        req('/api/admin/speech'),
      ])
      setAdm({ overview: ov, robots: rb.robots, users: us.users, releases: fwl.releases, speech: sp })
    } catch (e) { notify(e.message) }
  }
  useEffect(() => { if (tab === 'admin' && isAdmin) loadAdmin() }, [tab, isAdmin])

  const when = ts => ts ? new Date(ts * 1000).toLocaleString('en-IN', { dateStyle: 'medium', timeStyle: 'short' }) : '—'

  function showLlm(st) {
    setLlmStatus(st)
    const cur = st.providers.find(p => p.name === st.active)
    setLlmForm({ provider: st.active, model: cur?.model || '', base_url: st.base_url || '' })
  }

  async function handleAuth(e) {
    e.preventDefault()
    setErr('')
    try {
      if (authMode === 'forgot') {
        const r = await req('/api/auth/forgot', { method: 'POST', body: JSON.stringify({ email: authForm.email }) })
        setAuthNote(r.detail); setAuthMode('login'); return
      }
      if (authMode === 'reset') {
        await req('/api/auth/reset', { method: 'POST', body: JSON.stringify({ token: resetToken, new: authForm.password }) })
        history.replaceState(null, '', '/')
        setAuthNote('Password changed. Sign in with the new one.'); setAuthMode('login'); return
      }
      const path = authMode === 'login' ? '/api/auth/login' : '/api/auth/register'
      const data = await req(path, { method: 'POST', body: JSON.stringify(authForm) })
      localStorage.setItem('eleven_jwt', data.token)
      setToken(data.token)
    } catch (ex) {
      setErr(ex.message)
    }
  }

  async function logout() {
    await pushOff(req)
    localStorage.removeItem('eleven_jwt')
    setToken('')
    setTenant(null)
  }

  const navTabs = [
    ['devices', 'Devices'],
    ['automation', 'Automation'],
    ['lists', 'Lists & Chat'],
    ['circle', 'Circle'],
    ['mesh', 'Smart Mesh'],
    ['settings', 'Personalize'],
    ['billing', 'Plan & Billing'],
    ['help', 'Help'],
    ...(isAdmin ? [['admin', 'Admin']] : []),
  ]

  const primaryDev = devices[0]
  const activeDeviceId = primaryDev?.device_id || pairId

  if (!token) {
    return (
      <div className="auth-wrap">
        <form className="auth-card" onSubmit={handleAuth}>
          <div className="brand" style={{ paddingLeft: 0 }}>
            <div className="orb-wrap"><div className="orb" /></div>
            <div>
              <h2 style={{ margin: 0, fontSize: 22 }}>Harikson</h2>
              <div className="muted">harikson.neuravolt.in · AI Robot &amp; Smart Home</div>
            </div>
          </div>
          {authMode !== 'reset' && (<>
            <label>Email</label>
            <input type="email" required value={authForm.email} onChange={e => setAuthForm({ ...authForm, email: e.target.value })} placeholder="ajay@example.com" />
          </>)}
          {authMode !== 'forgot' && (<>
            <label>{authMode === 'reset' ? 'New Password (8+ characters)' : 'Password'}</label>
            <input type="password" required minLength={authMode === 'login' ? undefined : 8} value={authForm.password} onChange={e => setAuthForm({ ...authForm, password: e.target.value })} placeholder="••••••••" />
          </>)}
          {authMode === 'register' && (
            <>
              <label>Your Name</label>
              <input value={authForm.owner_name} onChange={e => setAuthForm({ ...authForm, owner_name: e.target.value })} />
              <label>Home City (for Weather)</label>
              <input value={authForm.home_city} onChange={e => setAuthForm({ ...authForm, home_city: e.target.value })} />
            </>
          )}
          {err && <div style={{ color: 'var(--rose)', fontSize: 13, marginTop: 10 }}>{err}</div>}
          {authNote && <div className="muted" style={{ marginTop: 10 }}>{authNote}</div>}
          <div className="row" style={{ marginTop: 20 }}>
            <button type="submit" className="btn" style={{ flex: 1 }}>
              {{ login: 'Sign In', register: 'Create Account', forgot: 'Email Me a Reset Link', reset: 'Set New Password' }[authMode]}
            </button>
            <button type="button" className="btn ghost" onClick={() => { setErr(''); setAuthMode(authMode === 'login' ? 'register' : 'login') }}>
              {authMode === 'login' ? 'Register' : 'Back to Sign In'}
            </button>
          </div>
          {authMode === 'login' && (
            <button type="button" className="btn ghost" style={{ marginTop: 10, width: '100%' }} onClick={() => { setErr(''); setAuthNote(''); setAuthMode('forgot') }}>Forgot password?</button>
          )}
        </form>
      </div>
    )
  }

  return (
    <div className="shell">
      <aside className="sidebar">
        <div>
          <div className="brand">
            <div className="orb-wrap"><div className="orb" /></div>
            <div>
              <div style={{ fontWeight: 700, fontSize: 18 }}>Harikson</div>
              <div className="muted" style={{ fontSize: 12 }}>harikson.neuravolt.in</div>
            </div>
          </div>
          <div className="nav-list">
            {navTabs.map(([k, label]) => (
              <button key={k} className={`nav-item ${tab === k ? 'active' : ''}`} onClick={() => setTab(k)}>
                <Icon name={k} />
                <span>{label}</span>
              </button>
            ))}
          </div>
        </div>
        <div>
          <div className="list-row" style={{ marginBottom: 12 }}>
            <div style={{ fontWeight: 600, fontSize: 13 }}>{tenant?.owner_name}</div>
            <div className="muted" style={{ fontSize: 12 }}>{tenant?.home_city} · {tenant?.tts_voice?.split('-')[2] || 'Neerja'}</div>
          </div>
          {themePicker}
          <button className="btn danger" style={{ width: '100%' }} onClick={logout}>Sign Out</button>
        </div>
      </aside>

      <main className="main">
        <div className="header">
          <div>
            <h1>{navTabs.find(t => t[0] === tab)?.[1]}</h1>
            <div className="muted">Isolated Workspace · {devices.length} Device(s) · {smartDevices.length} Smart Nodes</div>
          </div>
          <div className="row">
            <span className={`badge ${primaryDev?.online ? 'ok' : ''}`}>
              <span className="dot" /> {primaryDev?.online ? 'ESP32 Online' : 'ESP32 Offline'}
            </span>
            <button className="btn ghost" onClick={() => { loadAll(); notify('Synced with server') }}>Sync</button>
          </div>
        </div>

        {tenant?.suspended ? (
          <div className="notice bad" role="status"><b>Your account is suspended from circles and messages.</b> Your own robot keeps working. <button className="btn ghost" onClick={() => setTab('help')}>Appeal</button></div>
        ) : null}
        {news.filter(n => localStorage.getItem(`seen-${n.id}`) !== String(n.updated_at)).map(n => (
          <div className={`notice ${n.kind === 'incident' ? 'bad' : ''}`} role="status" key={n.id}>
            <span><b>{n.title}</b> {n.text}</span>
            <button className="btn ghost" aria-label={`Hide: ${n.title}`} onClick={() => { localStorage.setItem(`seen-${n.id}`, n.updated_at); setNews([...news]) }}>Hide</button>
          </div>
        ))}
        {tab === 'help' && <Help req={req} notify={notify} devices={devices} reload={loadAll} suspended={!!tenant?.suspended} />}
        {tab === 'admin' && isAdmin && (
          <div className="row" role="tablist" style={{ marginBottom: 4 }}>
            {[['overview', 'Overview'], ['support', 'Support'], ['robots', 'Robots'], ['people', 'Users & Money'], ['ai', 'AI'], ['log', 'Log']].map(([k, l]) => (
              <button key={k} role="tab" aria-selected={admTab === k} className={admTab === k ? 'btn' : 'btn ghost'} onClick={() => setAdmTab(k)}>{l}</button>
            ))}
          </div>
        )}
        {tab === 'admin' && isAdmin && admTab === 'support' && <AdminDesk req={req} notify={notify} />}
        {tab === 'admin' && isAdmin && admTab === 'log' && <AdminAudit req={req} notify={notify} />}
        {tab === 'admin' && isAdmin && admTab === 'ai' && <AdminCost req={req} notify={notify} />}

        {tab === 'devices' && (
          <>
            {primaryDev ? (
              <div className="card hero-card">
                <div className="row" style={{ justifyContent: 'space-between' }}>
                  <div className="row" style={{ gap: 18 }}>
                    <div className="orb-lg" />
                    <div>
                      <h2 style={{ margin: '0 0 4px', fontSize: 20 }}>{primaryDev.name}</h2>
                      <div className="row">
                        <span className="badge accent">{primaryDev.device_id}</span>
                        <span className="badge">Wi-Fi {primaryDev.rssi || '-'} dBm</span>
                        <span className="badge">RAM {Math.round((primaryDev.heap || 0) / 1024)} KB</span>
                      </div>
                    </div>
                  </div>
                  <div className="row">
                    <button className="btn ghost" onClick={() => { req(`/api/devices/${primaryDev.device_id}/control`, { method: 'POST', body: JSON.stringify({ gesture: 'wave' }) }); notify('Wave sent') }}>Wave Hand</button>
                    <button className="btn ghost" onClick={() => { req(`/api/devices/${primaryDev.device_id}/control`, { method: 'POST', body: JSON.stringify({ gesture: 'raise' }) }); notify('Raise sent') }}>Raise Hand</button>
                    <button className="btn ghost" onClick={async () => {
                      await req(`/api/devices/${primaryDev.device_id}/control`, { method: 'POST', body: JSON.stringify({ muted: !primaryDev.muted }) })
                      loadAll()
                    }}>{primaryDev.muted ? 'Unmute Mic' : 'Mute Mic'}</button>
                    <button className="btn ghost" onClick={async () => {
                      try { setDevEvents(devEvents ? null : (await req(`/api/devices/${primaryDev.device_id}/events`)).events) } catch (e) { notify(e.message) }
                    }}>History</button>
                    <button className="btn danger" onClick={async () => {
                      if (!confirm(`Remove ${primaryDev.name} from your account? Its alarms are deleted and it will ask to be paired again (for example by a new owner).`)) return
                      try { await req(`/api/devices/${primaryDev.device_id}`, { method: 'DELETE' }); notify('Robot removed'); loadAll() } catch (e) { notify(e.message) }
                    }}>Unpair</button>
                    <button className={`btn ${primaryDev.lost ? 'ghost' : 'danger'}`} onClick={async () => {
                      const lost = !primaryDev.lost
                      if (lost && !confirm('Block this robot? It will go offline and nobody can use, reset or pair it until you mark it found.')) return
                      try {
                        await req(`/api/devices/${primaryDev.device_id}/lost`, { method: 'POST', body: JSON.stringify({ lost }) })
                      } catch (e) { notify(e.message); return }
                      notify(lost ? 'Robot blocked' : 'Robot unblocked')
                      loadAll()
                    }}>{primaryDev.lost ? 'Mark Found' : 'Mark Lost'}</button>
                  </div>
                </div>

                {devEvents && (
                  <div style={{ marginTop: 16 }}>
                    <div className="muted">Firmware {primaryDev.fw_version} · up {Math.round((primaryDev.uptime || 0) / 3600)} h · last seen {primaryDev.last_seen ? new Date(primaryDev.last_seen * 1000).toLocaleString('en-IN') : '—'}</div>
                    {devEvents.length === 0 && <div className="muted">No history yet.</div>}
                    {devEvents.map((e, i) => (
                      <div className="list-row between" key={i}>
                        <span>{e.event}{e.detail ? ` · ${e.detail}` : ''}</span>
                        <span className="muted">{new Date(e.at * 1000).toLocaleString('en-IN', { dateStyle: 'medium', timeStyle: 'short' })}</span>
                      </div>
                    ))}
                  </div>
                )}

                <div className="grid-2" style={{ marginTop: 22 }}>
                  <div>
                    <div className="between">
                      <span className="muted">Speaker Volume</span>
                      <strong>{primaryDev.volume}%</strong>
                    </div>
                    <input
                      style={{ marginTop: 10 }}
                      type="range" min="0" max="100" value={primaryDev.volume}
                      onChange={async e => {
                        const v = Number(e.target.value)
                        await req(`/api/devices/${primaryDev.device_id}/control`, { method: 'POST', body: JSON.stringify({ volume: v }) })
                        loadAll()
                      }}
                    />
                  </div>
                  <div>
                    <div className="muted" style={{ marginBottom: 8 }}>Make Harikson Speak (with Lip-Sync)</div>
                    <div className="row">
                      <input style={{ flex: 1 }} value={sayText} onChange={e => setSayText(e.target.value)} placeholder="Type anything for Harikson to speak..." />
                      <button className="btn" onClick={async () => {
                        if (!sayText.trim()) return
                        await req(`/api/devices/${primaryDev.device_id}/control`, { method: 'POST', body: JSON.stringify({ speak: sayText, gesture: 'wave' }) })
                        setSayText('')
                        notify('Sent to speaker')
                      }}>Speak</button>
                    </div>
                  </div>
                </div>
              </div>
            ) : null}

            <div className="grid-2">
              <div className="card">
                <div className="card-title"><h3>Pair New ESP32 Robot</h3><span className="badge accent">/v1/register</span></div>
                <label>Hardware Device ID (Serial Monitor)</label>
                <input value={pairId} onChange={e => setPairId(e.target.value)} />
                <label>Pairing Code (the 6 digits your robot says)</label>
                <input value={pairCode} inputMode="numeric" maxLength={6} onChange={e => setPairCode(e.target.value)} />
                <label>Friendly Name</label>
                <input value={pairName} onChange={e => setPairName(e.target.value)} />
                <button className="btn" style={{ marginTop: 14, width: '100%' }} onClick={async () => {
                  try {
                    await req('/api/devices/pair', { method: 'POST', body: JSON.stringify({ device_id: pairId, pair_code: pairCode, name: pairName }) })
                  } catch (e) { notify(e.message); return }
                  setPairCode('')
                  notify(`Paired ${pairId}`)
                  loadAll()
                }}>Pair Device to My Tenant</button>
              </div>
            </div>
          </>
        )}

        {tab === 'automation' && (
          <div className="grid-2">
            <div className="card">
              <div className="card-title"><h3>Timers &amp; Alarms</h3><span className="badge">{alarms.length}</span></div>
              <label>Label</label>
              <input value={newTimer.label} onChange={e => setNewTimer({ ...newTimer, label: e.target.value })} />
              <label>Countdown (seconds)</label>
              <input type="number" value={newTimer.seconds} onChange={e => setNewTimer({ ...newTimer, seconds: Number(e.target.value) })} />
              <button className="btn" style={{ marginTop: 14, width: '100%' }} onClick={async () => {
                await req('/api/alarms', { method: 'POST', body: JSON.stringify({ device_id: activeDeviceId, kind: 'timer', label: newTimer.label, seconds_from_now: newTimer.seconds }) })
                notify('Timer started')
                loadAll()
              }}>Start Timer</button>
              {alarms.map(a => (
                <div className="list-row between" key={a.id}>
                  <div>
                    <div style={{ fontWeight: 600 }}>{a.label}</div>
                    <div className="muted">{new Date(a.trigger_at * 1000).toLocaleTimeString()} · {a.fired ? 'Completed' : 'Active'}</div>
                  </div>
                  <button className="btn danger" onClick={async () => { await req(`/api/alarms/${a.id}`, { method: 'DELETE' }); loadAll() }}>Delete</button>
                </div>
              ))}
            </div>

            <div className="card">
              <div className="card-title"><h3>Daily Routines</h3><span className="badge accent">Auto Scheduler</span></div>
              <label>Routine Name</label>
              <input value={newRoutine.name} onChange={e => setNewRoutine({ ...newRoutine, name: e.target.value })} />
              <label>Trigger Time (24h HH:MM)</label>
              <input value={newRoutine.trigger_time} onChange={e => setNewRoutine({ ...newRoutine, trigger_time: e.target.value })} />
              <label>Speech Announcement (+ Wave + Weather)</label>
              <input value={newRoutine.text} onChange={e => setNewRoutine({ ...newRoutine, text: e.target.value })} />
              <button className="btn" style={{ marginTop: 14, width: '100%' }} onClick={async () => {
                await req('/api/routines', {
                  method: 'POST',
                  body: JSON.stringify({
                    device_id: activeDeviceId,
                    name: newRoutine.name,
                    trigger_time: newRoutine.trigger_time,
                    actions: [{ type: 'wave' }, { type: 'speak', text: newRoutine.text }, { type: 'weather' }],
                  }),
                })
                notify('Routine scheduled')
                loadAll()
              }}>Create Routine</button>
              {routines.map(r => (
                <div className="list-row between" key={r.id}>
                  <div>
                    <div style={{ fontWeight: 600 }}>{r.name} <span className="badge">{r.trigger_time}</span></div>
                    <div className="muted" style={{ marginTop: 4 }}>{r.actions.map(x => x.type).join(' → ')}</div>
                  </div>
                  <div className="row">
                    <button className="btn ghost" onClick={() => { req(`/api/routines/${r.id}/run`, { method: 'POST' }); notify('Running routine...') }}>Run</button>
                    <button className="btn danger" onClick={async () => { await req(`/api/routines/${r.id}`, { method: 'DELETE' }); loadAll() }}>Del</button>
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}

        {tab === 'lists' && (
          <div className="grid-2">
            <div className="card">
              <div className="card-title"><h3>Shopping &amp; To-Do</h3><span className="badge">{lists.length}</span></div>
              <div className="row">
                <input style={{ flex: 1 }} value={newListItem} onChange={e => setNewListItem(e.target.value)} placeholder="Add item (or say 'add milk to my list')" />
                <button className="btn" onClick={async () => {
                  if (!newListItem.trim()) return
                  await req('/api/lists', { method: 'POST', body: JSON.stringify({ text: newListItem }) })
                  setNewListItem('')
                  loadAll()
                }}>Add</button>
              </div>
              {lists.map(it => (
                <div className="list-row between" key={it.id}>
                  <span style={{ textDecoration: it.done ? 'line-through' : 'none', opacity: it.done ? 0.55 : 1 }}>{it.text}</span>
                  <div className="row">
                    <button className="btn ghost" onClick={async () => { await req(`/api/lists/${it.id}?done=${!it.done}`, { method: 'PATCH' }); loadAll() }}>{it.done ? 'Undo' : 'Done'}</button>
                    <button className="btn danger" onClick={async () => { await req(`/api/lists/${it.id}`, { method: 'DELETE' }); loadAll() }}>Del</button>
                  </div>
                </div>
              ))}
            </div>

            <div className="card">
              <div className="card-title">
                <h3>Conversation Memory</h3>
                <button className="btn danger" onClick={async () => { await req('/api/activity', { method: 'DELETE' }); notify('Memory cleared'); loadAll() }}>Clear</button>
              </div>
              <div className="chat-scroll">
                {activity.length === 0 && <div className="muted">No voice conversations yet. Say "Harikson" to start!</div>}
                {activity.map(c => (
                  <React.Fragment key={c.id}>
                    <div className="bubble user">{c.user_text}</div>
                    <div className="bubble bot">
                      <div>{c.reply_text}</div>
                      <div className="muted" style={{ fontSize: 11, marginTop: 4 }}>{c.intent}</div>
                    </div>
                  </React.Fragment>
                ))}
              </div>
            </div>
          </div>
        )}

        {tab === 'billing' && <Billing req={req} notify={notify} token={token} />}
        {tab === 'circle' && <Circles req={req} notify={notify} devices={devices} me={tenant?.tenant_id} token={token} tenant={tenant} reload={loadAll} />}

        {tab === 'mesh' && (
          <div className="grid-2">
            <div className="card">
              <div className="card-title"><h3>Smart Home Appliances</h3><span className="badge accent">Live Relay</span></div>
              {smartDevices.map(sd => (
                <div className="list-row between" key={sd.id}>
                  <div>
                    <div style={{ fontWeight: 600 }}>{sd.name}</div>
                    <div className="muted">{sd.room} · {sd.protocol}</div>
                  </div>
                  <button
                    className={`switch ${sd.state_on ? 'on' : ''}`}
                    aria-label="toggle"
                    onClick={async () => {
                      await req(`/api/smart-home/${sd.id}/toggle?on=${!sd.state_on}`, { method: 'POST' })
                      notify(`${sd.name} ${!sd.state_on ? 'ON' : 'OFF'}`)
                      loadAll()
                    }}
                  />
                </div>
              ))}
            </div>

            <div className="card">
              <div className="card-title"><h3>Neighbor Mesh Network</h3><span className="badge ok">{meshNodes.length} Nodes</span></div>
              <label>Node ID</label>
              <input value={newNode.node_id} onChange={e => setNewNode({ ...newNode, node_id: e.target.value })} />
              <label>Node Name</label>
              <input value={newNode.name} onChange={e => setNewNode({ ...newNode, name: e.target.value })} />
              <label>Mesh Protocol</label>
              <select value={newNode.protocol} onChange={e => setNewNode({ ...newNode, protocol: e.target.value })}>
                <option value="esp_now">ESP-NOW Mesh (Neighbor ESP32)</option>
                <option value="ble_mesh">BLE Mesh Relay</option>
                <option value="zigbee2mqtt">Zigbee2MQTT Bridge</option>
                <option value="matter">Matter / Thread Bridge</option>
              </select>
              <button className="btn" style={{ marginTop: 14, width: '100%' }} onClick={async () => {
                await req('/api/mesh/nodes', { method: 'POST', body: JSON.stringify({ ...newNode, gateway_device_id: activeDeviceId }) })
                notify('Mesh node linked')
                loadAll()
              }}>Link Mesh Node</button>
              {meshNodes.map(n => (
                <div className="list-row between" key={n.node_id}>
                  <div>
                    <div style={{ fontWeight: 600 }}>{n.name} <span className="badge">{n.protocol}</span></div>
                    <div className="muted">via {n.gateway_device_id} · {n.hops} hop · {n.rssi} dBm · {n.battery}% bat</div>
                  </div>
                  <span className="badge ok"><span className="dot" /> Linked</span>
                </div>
              ))}
            </div>
          </div>
        )}

        {tab === 'settings' && (
          <div className="card" style={{ maxWidth: 560 }}>
            <div className="card-title"><h3>Personalization &amp; Voice</h3><span className="badge accent">Per-Tenant</span></div>
            <label>Owner Name</label>
            <input value={settings.owner_name} onChange={e => setSettings({ ...settings, owner_name: e.target.value })} />
            <label>Home City (Default Weather)</label>
            <input value={settings.home_city} onChange={e => setSettings({ ...settings, home_city: e.target.value })} />
            <label>Voice &amp; Language</label>
            <select value={settings.tts_voice} onChange={e => setSettings({ ...settings, tts_voice: e.target.value })}>
              <option value="en-IN-NeerjaNeural">Neerja (Indian English)</option>
              <option value="en-IN-PrabhatNeural">Prabhat (Indian English Male)</option>
              <option value="hi-IN-SwaraNeural">Swara (Hindi: robot listens and replies in Hindi)</option>
              <option value="hi-IN-MadhurNeural">Madhur (Hindi Male: listens and replies in Hindi)</option>
              <option value="en-US-AriaNeural">Aria (US English)</option>
            </select>
            <label>Custom AI Persona / Rules</label>
            <textarea rows={3} value={settings.persona_prompt} onChange={e => setSettings({ ...settings, persona_prompt: e.target.value })} placeholder="Always call me boss and keep replies cheerful..." />
            <button className="btn" style={{ marginTop: 16 }} onClick={async () => {
              await req('/api/tenant/settings', { method: 'PUT', body: JSON.stringify(settings) })
              notify('Personalization saved!')
              loadAll()
            }}>Save Personalization</button>
          </div>
        )}
        {tab === 'settings' && (
          <div className="card" style={{ maxWidth: 560, marginTop: 18 }}>
            <div className="card-title"><h3>Memory</h3><span className="badge accent">{memories.length} / 50</span></div>
            <p className="muted">Say "Harikson, remember that…" or add it here. The robot uses these in its answers. Say "forget…" or delete here.</p>
            {memories.filter(m => !m.approved).length > 0 && <div className="muted" style={{ margin: '8px 0' }}>Harikson noticed these in your conversations. Keep them?</div>}
            {memories.filter(m => !m.approved).map(m => (
              <div className="list-row between" key={m.id} style={{ borderStyle: 'dashed' }}>
                <span>💡 {m.text}</span>
                <div className="row">
                  <button className="btn" onClick={async () => { try { await req(`/api/memories/${m.id}`, { method: 'PUT', body: JSON.stringify({ approved: true }) }); loadMemories() } catch (e) { notify(e.message) } }}>Keep</button>
                  <button className="btn ghost" onClick={async () => { try { await req(`/api/memories/${m.id}`, { method: 'DELETE' }); loadMemories() } catch (e) { notify(e.message) } }}>No</button>
                </div>
              </div>
            ))}
            {memories.filter(m => m.approved).map(m => editMem?.id === m.id ? (
              <div className="row" key={m.id} style={{ marginTop: 6 }}>
                <input style={{ flex: 1 }} maxLength={200} value={editMem.text} onChange={e => setEditMem({ ...editMem, text: e.target.value })} />
                <button className="btn" disabled={!editMem.text.trim()} onClick={async () => {
                  try { await req(`/api/memories/${m.id}`, { method: 'PUT', body: JSON.stringify({ text: editMem.text }) }); setEditMem(null); loadMemories() } catch (e) { notify(e.message) }
                }}>Save</button>
                <button className="btn ghost" onClick={() => setEditMem(null)}>Cancel</button>
              </div>
            ) : (
              <div className="list-row between" key={m.id}>
                <span>{m.text}</span>
                <div className="row">
                  <button className="btn ghost" onClick={() => setEditMem({ id: m.id, text: m.text })}>Edit</button>
                  <button className="btn ghost" onClick={async () => {
                    try { await req(`/api/memories/${m.id}`, { method: 'DELETE' }); loadMemories() } catch (e) { notify(e.message) }
                  }}>Delete</button>
                </div>
              </div>
            ))}
            <div className="row" style={{ marginTop: 10 }}>
              <input style={{ flex: 1 }} value={newMemory} maxLength={200} placeholder="My mother's birthday is 5 March" onChange={e => setNewMemory(e.target.value)} />
              <button className="btn" disabled={!newMemory.trim()} onClick={async () => {
                try { await req('/api/memories', { method: 'POST', body: JSON.stringify({ text: newMemory }) }); setNewMemory(''); loadMemories() }
                catch (e) { notify(e.message) }
              }}>Add</button>
            </div>
          </div>
        )}
        {tab === 'settings' && <Notifications req={req} notify={notify} />}
        {tab === 'settings' && <Family req={req} notify={notify} />}
        {tab === 'settings' && (
          <div className="card" style={{ maxWidth: 560, marginTop: 18 }}>
            <div className="card-title"><h3>Quiet Hours</h3></div>
            <p className="muted">During these hours robots do not announce messages (they wait). Alarms still ring.</p>
            <div className="row">
              <input type="time" value={quiet.start || tenant?.quiet_start || ''} onChange={e => setQuiet({ start: e.target.value, end: quiet.end || tenant?.quiet_end || '' })} />
              <span>to</span>
              <input type="time" value={quiet.end || tenant?.quiet_end || ''} onChange={e => setQuiet({ start: quiet.start || tenant?.quiet_start || '', end: e.target.value })} />
              <button className="btn" onClick={async () => {
                try { await req('/api/tenant/quiet', { method: 'PUT', body: JSON.stringify(quiet) }); notify('Quiet hours saved'); loadAll() } catch (e) { notify(e.message) }
              }}>Save</button>
              <button className="btn ghost" onClick={async () => {
                try { await req('/api/tenant/quiet', { method: 'PUT', body: JSON.stringify({ start: '', end: '' }) }); setQuiet({ start: '', end: '' }); notify('Quiet hours off'); loadAll() } catch (e) { notify(e.message) }
              }}>Off</button>
            </div>
          </div>
        )}
        {tab === 'settings' && (
          <div className="card" style={{ maxWidth: 560, marginTop: 18 }}>
            <div className="card-title"><h3>Account</h3></div>
            <div className="row" style={{ marginBottom: 12 }}>
              <div style={{ flex: 1 }}>{themePicker}</div>
              <button className="btn danger" onClick={logout}>Sign Out</button>
            </div>
            <label>Change password</label>
            <input type="password" placeholder="Current password" value={pw.current} onChange={e => setPw({ ...pw, current: e.target.value })} />
            <input type="password" style={{ marginTop: 8 }} placeholder="New password (8+ characters)" value={pw.new} onChange={e => setPw({ ...pw, new: e.target.value })} />
            <button className="btn" style={{ marginTop: 10 }} disabled={!pw.current || pw.new.length < 8} onClick={async () => {
              try {
                const r = await req('/api/tenant/password', { method: 'PUT', body: JSON.stringify(pw) })
                localStorage.setItem('eleven_jwt', r.token); setToken(r.token); setPw({ current: '', new: '' })
                notify('Password changed. Other devices are signed out.')
              } catch (e) { notify(e.message) }
            }}>Change Password</button>
            <label style={{ marginTop: 18 }}>Your data</label>
            <div className="row">
              <button className="btn ghost" onClick={async () => {
                try {
                  const data = await req('/api/tenant/export')
                  const a = document.createElement('a')
                  a.href = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' }))
                  a.download = 'harikson-my-data.json'; a.click(); URL.revokeObjectURL(a.href)
                } catch (e) { notify(e.message) }
              }}>Download My Data</button>
              <button className="btn danger" onClick={async () => {
                const p = prompt('This deletes your account, conversations, memories, alarms and lists, and unpairs your robots. It cannot be undone.\n\nType your password to delete:')
                if (!p) return
                try { await req('/api/tenant', { method: 'DELETE', body: JSON.stringify({ password: p }) }); logout(); notify('Account deleted') }
                catch (e) { notify(e.message) }
              }}>Delete Account</button>
            </div>
          </div>
        )}
        {tab === 'admin' && isAdmin && admTab === 'overview' && <AdminStatus req={req} notify={notify} />}
        {tab === 'admin' && isAdmin && admTab === 'overview' && adm.overview && (
          <div className="card" style={{ marginBottom: 18 }}>
            <div className="card-title"><h3>Overview</h3><button className="btn" onClick={loadAdmin}>Refresh</button></div>
            <div className="row" style={{ gap: 28 }}>
              {[['Users', adm.overview.users], ['Robots made', adm.overview.robots_made], ['Paired', adm.overview.robots_paired],
                ['Online now', adm.overview.live_robots], ['Lost', adm.overview.robots_lost],
                ['Voice turns, 24 h', adm.overview.turns_24h], ['Active users, 24 h', adm.overview.active_users_24h]].map(([k, v]) => (
                <div key={k}><div style={{ fontSize: 26, fontWeight: 700 }}>{v}</div><div className="muted">{k}</div></div>
              ))}
            </div>
            {adm.overview.usage.length > 0 && (
              <table className="admin-table" style={{ marginTop: 16 }}>
                <thead><tr><th>Day (IST)</th><th>Voice turns</th><th>Users</th></tr></thead>
                <tbody>{[...adm.overview.usage].reverse().map(d => <tr key={d.day}><td>{d.day}</td><td>{d.turns}</td><td>{d.users}</td></tr>)}</tbody>
              </table>
            )}
          </div>
        )}

        {tab === 'admin' && isAdmin && admTab === 'ai' && llmStatus && (
          <div className="grid-2">
            <div className="card">
              <div className="card-title"><h3>AI Provider</h3><span className="badge accent">Super Admin · all robots</span></div>
              <label>Provider</label>
              <select value={llmForm.provider} onChange={e => {
                const p = llmStatus.providers.find(x => x.name === e.target.value)
                setLlmForm({ ...llmForm, provider: e.target.value, model: p?.model || '' })
              }}>
                {llmStatus.providers.map(p => (
                  <option key={p.name} value={p.name}>
                    {{ gemini: 'Google Gemini', claude: 'Anthropic Claude', openai: 'OpenAI', custom: 'Custom LLM (OpenAI-compatible)' }[p.name]}
                    {p.name !== 'custom' && !p.key_set ? ' (no key on server)' : ''}
                  </option>
                ))}
              </select>
              <label>Model</label>
              <input value={llmForm.model} onChange={e => setLlmForm({ ...llmForm, model: e.target.value })} />
              {llmForm.provider === 'custom' && (<>
                <label>Base URL (e.g. http://127.0.0.1:11434/v1 for Ollama)</label>
                <input value={llmForm.base_url} onChange={e => setLlmForm({ ...llmForm, base_url: e.target.value })} />
              </>)}
              <p style={{ fontSize: 13, opacity: 0.7 }}>API keys stay in the server's /etc/harikson.env, never here. Active now: <b>{llmStatus.active}</b></p>
              <button className="btn" style={{ marginTop: 8, width: '100%' }} onClick={async () => {
                try { showLlm(await req('/api/admin/llm', { method: 'PUT', body: JSON.stringify(llmForm) })) }
                catch (e) { notify(e.message); return }
                notify(`Robots now use ${llmForm.provider}`)
              }}>Use This Provider</button>
            </div>
            <div className="card">
              <div className="card-title"><h3>Latency Check</h3><span className="badge accent">real request</span></div>
              <p style={{ fontSize: 13, opacity: 0.7 }}>Sends one short question to every provider with a key. "First word" is what the robot's user waits for.</p>
              <button className="btn" disabled={checking} style={{ width: '100%' }} onClick={async () => {
                setChecking(true)
                try { setLlmChecks((await req('/api/admin/llm/check', { method: 'POST', body: '{}' })).results) }
                catch (e) { notify(e.message) }
                setChecking(false)
              }}>{checking ? 'Checking…' : 'Check All Providers'}</button>
              {llmChecks && (
                <table style={{ width: '100%', marginTop: 14, fontSize: 14, borderCollapse: 'collapse' }}>
                  <thead><tr><th align="left">Provider</th><th align="right">First word</th><th align="right">Total</th></tr></thead>
                  <tbody>
                    {llmChecks.length === 0 && <tr><td colSpan={3}>No provider has a key yet.</td></tr>}
                    {[...llmChecks].sort((a, b) => (b.ok - a.ok) || ((a.first_ms ?? 1e9) - (b.first_ms ?? 1e9))).map(r => (
                      <tr key={r.provider}>
                        <td>{r.provider}<div style={{ fontSize: 12, opacity: 0.6 }}>{r.model}</div></td>
                        {r.ok
                          ? (<><td align="right">{r.first_ms} ms</td><td align="right">{r.total_ms} ms</td></>)
                          : (<td colSpan={2} align="right" style={{ color: '#d33' }}>{r.error}</td>)}
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </div>
          </div>
        )}

        {tab === 'admin' && isAdmin && admTab === 'ai' && adm.speech && (
          <div className="card" style={{ marginTop: 18 }}>
            <div className="card-title"><h3>Speech</h3><span className="badge accent">all robots</span></div>
            <p className="muted">Free providers are the default. A paid one that fails falls back to the free one. Owners pick Hindi or English by their voice in Personalize.</p>
            <div className="grid-2">
              <div>
                <label>Speech to text (listening)</label>
                <select value={adm.speech.stt} onChange={e => setAdm({ ...adm, speech: { ...adm.speech, stt: e.target.value } })}>
                  {adm.speech.stt_providers.map(p => <option key={p.name} value={p.name}>
                    {{ google: 'Google (free)', deepgram: 'Deepgram (paid, faster)', openai: 'OpenAI (paid)' }[p.name]}{p.key_set ? '' : ' (no key on server)'}</option>)}
                </select>
              </div>
              <div>
                <label>Text to speech (robot voice)</label>
                <select value={adm.speech.tts} onChange={e => setAdm({ ...adm, speech: { ...adm.speech, tts: e.target.value } })}>
                  {adm.speech.tts_providers.map(p => <option key={p.name} value={p.name}>
                    {{ edge: 'Microsoft Edge voices (free, owner picks)', openai: 'OpenAI voice (paid, same for all)' }[p.name]}{p.key_set ? '' : ' (no key on server)'}</option>)}
                </select>
                {adm.speech.tts === 'openai' && (<>
                  <label>OpenAI voice</label>
                  <select value={adm.speech.openai_voice} onChange={e => setAdm({ ...adm, speech: { ...adm.speech, openai_voice: e.target.value } })}>
                    {adm.speech.openai_voices.map(v => <option key={v} value={v}>{v}</option>)}
                  </select>
                </>)}
              </div>
            </div>
            <button className="btn" style={{ marginTop: 12 }} onClick={async () => {
              try {
                const sp = await req('/api/admin/speech', { method: 'PUT', body: JSON.stringify({ stt: adm.speech.stt, tts: adm.speech.tts, openai_voice: adm.speech.openai_voice }) })
                setAdm({ ...adm, speech: sp }); notify('Speech settings saved')
              } catch (e) { notify(e.message) }
            }}>Save Speech Settings</button>
          </div>
        )}

        {tab === 'admin' && isAdmin && (
          <>
            {admTab === 'robots' && <div className="card" style={{ marginTop: 18 }}>
              <div className="card-title"><h3>Robots</h3><span className="badge accent">{adm.robots.length}</span></div>
              <div style={{ overflowX: 'auto' }}>
                <table className="admin-table">
                  <thead><tr><th>ID</th><th>Owner</th><th>Name</th><th>Firmware</th><th>Status</th><th>Last seen</th><th>Warranty until</th><th></th></tr></thead>
                  <tbody>{adm.robots.map(r => (
                    <tr key={r.device_id}>
                      <td>{r.device_id}</td><td>{r.owner || (r.registered ? 'not paired' : 'not registered')}</td><td>{r.name || '—'}</td>
                      <td>{r.fw_version || '—'}</td>
                      <td>{r.lost ? <b style={{ color: '#d33' }}>LOST</b> : r.online ? 'online' : 'offline'}</td>
                      <td>{when(r.last_seen)}</td>
                      <td>{when(r.warranty_until)}</td>
                      <td><button className="btn ghost" title="Needs the owner's consent" onClick={async () => {
                        try { setDiag({ id: r.device_id, ...(await req(`/api/admin/robots/${r.device_id}/events`)) }) } catch (e) { notify(e.message) }
                      }}>Diagnostics</button> {r.made_at !== null && (
                        <button className="btn" onClick={async () => {
                          if (!r.lost && !confirm(`Block ${r.device_id}? It goes offline and cannot be used, reset or paired until unblocked.`)) return
                          try { await req(`/api/admin/robots/${r.device_id}/lost`, { method: 'POST', body: JSON.stringify({ lost: !r.lost }) }) }
                          catch (e) { notify(e.message); return }
                          loadAdmin()
                        }}>{r.lost ? 'Unblock' : 'Block'}</button>
                      )}</td>
                    </tr>
                  ))}</tbody>
                </table>
              </div>
              {diag && (
                <div className="list-row" style={{ display: 'block', marginTop: 12 }}>
                  <div className="between"><b>Diagnostics: {diag.id}</b><button className="btn ghost" onClick={() => setDiag(null)}>Close</button></div>
                  {diag.robot && <div className="muted">Firmware {diag.robot.fw_version} · Wi-Fi {diag.robot.rssi} dBm · free memory {Math.round(diag.robot.heap / 1024)} KB · up {Math.round(diag.robot.uptime / 3600)} h · shared until {when(diag.robot.diag_until)}</div>}
                  {diag.events.map((e, i) => <div key={i} className="muted">{when(e.at)} · {e.event} {e.detail}</div>)}
                </div>
              )}
            </div>}

            {admTab === 'people' && <AdminBilling req={req} notify={notify} token={token} users={adm.users} />}

            {admTab === 'people' && <div className="card" style={{ marginTop: 18 }}>
              <div className="card-title"><h3>Users</h3><span className="badge accent">{adm.users.length}</span></div>
              <div style={{ overflowX: 'auto' }}>
                <table className="admin-table">
                  <thead><tr><th>Email</th><th>Name</th><th>City</th><th>Robots</th><th>Joined</th><th>Last active</th></tr></thead>
                  <tbody>{adm.users.map(u => (
                    <tr key={u.tenant_id}><td>{u.email}</td><td>{u.owner_name}</td><td>{u.home_city}</td><td>{u.robots}{u.suspended ? ' · suspended' : ''}</td>
                      <td>{when(u.created_at)}</td><td>{when(u.last_active)}</td></tr>
                  ))}</tbody>
                </table>
              </div>
            </div>}

            {admTab === 'robots' && <div className="grid-2" style={{ marginTop: 18 }}>
              <div className="card">
                <div className="card-title"><h3>Firmware Update (OTA)</h3></div>
                <p className="muted">Arduino IDE: Sketch → Export Compiled Binary, then pick the app .bin (not "merged"). The version must match FW_VERSION in that build. Robots update when idle and roll back by themselves if the build cannot reach the server. Start with a small share; an update that fails on 3 robots pauses by itself.</p>
                <label>App .bin file</label>
                <input type="file" accept=".bin" onChange={e => setFw({ ...fw, file: e.target.files[0] || null })} />
                <label>Version</label>
                <input value={fw.version} placeholder={adm.releases[0] ? `higher than ${adm.releases[0].version}` : '0.2.0'} onChange={e => setFw({ ...fw, version: e.target.value })} />
                <label>First offer it to</label>
                <select value={fw.rollout ?? 10} onChange={e => setFw({ ...fw, rollout: Number(e.target.value) })}>
                  {[5, 10, 25, 50, 100].map(n => <option key={n} value={n}>{n}% of robots</option>)}
                </select>
                <button className="btn" style={{ marginTop: 12, width: '100%' }} disabled={!fw.file || !fw.version} onClick={async () => {
                  if (!confirm(`Publish firmware ${fw.version} to ${fw.rollout ?? 10}% of robots?`)) return
                  const res = await fetch(`${API}/api/admin/firmware?version=${encodeURIComponent(fw.version)}&rollout=${fw.rollout ?? 10}`, {
                    method: 'POST', body: fw.file,
                    headers: { 'Content-Type': 'application/octet-stream', Authorization: `Bearer ${token}` },
                  })
                  const data = await res.json().catch(() => ({}))
                  if (!res.ok) { notify(data.detail || 'Upload failed'); return }
                  notify(`Published ${data.version}`)
                  setFw({ file: null, version: '' })
                  loadAdmin()
                }}>Publish</button>
                {adm.releases.map(r => <Rollout key={r.version} r={r} req={req} notify={notify} reload={loadAdmin} />)}
              </div>

              <div className="card">
                <div className="card-title"><h3>Factory: Add Robots</h3><span className="badge accent">secret shown once</span></div>
                <p className="muted">One robot ID per line, as the robot prints on Serial ("[ID] PR-…"). Type each secret into its robot over Serial as F&lt;secret&gt;, and print its QR on the box.</p>
                <textarea rows={4} value={factoryIds} placeholder="PR-927A9808" onChange={e => setFactoryIds(e.target.value)} />
                <button className="btn" style={{ marginTop: 12, width: '100%' }} onClick={async () => {
                  try {
                    const r = await req('/api/admin/factory', { method: 'POST', body: JSON.stringify({ device_ids: factoryIds.split(/[\s,]+/).filter(Boolean) }) })
                    setFactoryOut(r.robots); setFactoryIds(''); loadAdmin()
                  } catch (e) { notify(e.message) }
                }}>Add to Inventory</button>
                {factoryOut && factoryOut.map(r => (
                  <div key={r.device_id} className="list-row" style={{ marginTop: 12, display: 'block' }}>
                    <b>{r.device_id}</b>
                    {r.error ? <div style={{ color: '#d33' }}>{r.error}</div> : (<>
                      <div className="muted">Secret (copy now, not shown again):</div>
                      <code style={{ wordBreak: 'break-all', userSelect: 'all' }}>{r.secret}</code>
                      <div className="row" style={{ marginTop: 8 }}>
                        <a className="btn" download={`${r.device_id}.svg`} href={'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(r.qr_svg)}>Download QR sticker</a>
                      </div>
                    </>)}
                  </div>
                ))}
              </div>
            </div>}
          </>
        )}
      </main>

      <nav className="mobile-nav">
        {navTabs.map(([k, label]) => (
          <button key={k} className={tab === k ? 'active' : ''} onClick={() => setTab(k)}>
            <Icon name={k} />
            <span>{label}</span>
          </button>
        ))}
      </nav>

      {toast && <div className="toast">{toast}</div>}
    </div>
  )
}
