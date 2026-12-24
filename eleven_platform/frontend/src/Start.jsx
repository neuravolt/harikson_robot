import { useEffect, useRef, useState } from 'react'
import { Bot, Btn, Chips, Fld, Ic, Sub, useApp } from './ui.jsx'

// ---------- Welcome, create account, log in ----------
export function Start({ link }) {
  const { req, signedIn, swap } = useApp()
  const reset = new URLSearchParams(location.search).get('reset') || ''
  const [mode, setMode] = useState(reset ? 'reset' : 'welcome')
  const [f, setF] = useState({ email: '', password: '', owner_name: '', home_city: '', code: '' })
  const [wantCode, setWantCode] = useState(false)
  const [sent, setSent] = useState(false)
  const [msg, setMsg] = useState('')
  const [busy, setBusy] = useState(false)
  const set = k => e => setF({ ...f, [k]: e.target.value })
  const open = m => { setMsg(''); setSent(false); setMode(m) }
  useEffect(() => { fetch('/api/auth/options').then(r => r.json()).then(r => setWantCode(!!r.email_code)).catch(() => {}) }, [])
  const invited = ['connect', 'addperson', 'joinhome', 'joincircle', 'sos', 'memory'].includes(link.s)

  async function submit(e) {
    e.preventDefault(); setMsg(''); setBusy(true)
    const post = (p, b) => req(p, { method: 'POST', body: JSON.stringify(b) })
    try {
      if (mode === 'login') signedIn((await post('/api/auth/login', { email: f.email.trim(), password: f.password })).token)
      else if (mode === 'forgot') { setMsg((await post('/api/auth/forgot', { email: f.email.trim() })).detail) }
      else if (mode === 'reset') {
        await post('/api/auth/reset', { token: reset, new: f.password })
        history.replaceState(null, '', '/app/'); setF({ ...f, password: '' }); setMode('login'); setMsg('Password changed. Log in with the new one.')
      } else if (wantCode && !sent) { await post('/api/auth/code', { email: f.email.trim() }); setSent(true) }
      else {
        const r = await post('/api/auth/register', { ...f, email: f.email.trim(), owner_name: f.owner_name.trim(), home_city: f.home_city.trim() || 'Delhi' })
        if (!invited) swap(mode === 'try' ? 'talk' : 'add')
        signedIn(r.token)
      }
    } catch (x) { setMsg(x.message) }
    setBusy(false)
  }

  if (mode === 'welcome') return (
    <main className="full">
      <div><h1 style={{ fontSize: 38 }}>Hello. I’m your Harikson.</h1><p style={{ marginTop: 8 }}>{link.s === 'joinhome' ? 'Someone invited you to their home. Create an account or log in to join.' : link.s === 'addperson' ? 'Someone wants to connect with you. Create an account or log in to answer.' : link.s === 'joincircle' ? 'You’re invited to a group. Create an account or log in to join.' : 'Talk to me here, or at home.'}</p></div>
      <Bot light="#ffd75e" width={240} />
      <div>
        <Btn k="y wide" onClick={() => open('signup')}>Create account</Btn><Btn k="o wide" onClick={() => open('login')}>Log in</Btn>
        {!invited && <button type="button" className="link" onClick={() => open('try')}>I don’t have a robot yet</button>}
      </div>
    </main>
  )
  const join = mode === 'signup' || mode === 'try'
  return (
    <main className="scr">
      <header><button type="button" className="rnd" onClick={() => sent ? setSent(false) : open(mode === 'forgot' ? 'login' : 'welcome')} aria-label="Back"><svg className="ic" viewBox="0 0 24 24" aria-hidden="true"><path d="M15 5l-7 7 7 7" /></svg></button><h1>{{ login: 'Log in', forgot: 'Forgot password', reset: 'New password' }[mode] || 'Create account'}</h1></header>
      <form className="body" onSubmit={submit} key={mode + sent}>
        {mode === 'try' && !sent && <p>You can use Harikson on your phone now. Add a robot any time.</p>}
        {sent ? <>
          <h2 style={{ marginTop: 12 }}>Check your email</h2><p className="dim">If {f.email} is new here, we sent it a 6-digit code. It works for 10 minutes.</p>
          <Fld label="Code" className="code" inputMode="numeric" autoComplete="one-time-code" maxLength={6} required value={f.code} onChange={set('code')} autoFocus />
        </> : <>
          {join && <Fld label="Your name" autoComplete="name" required minLength={2} maxLength={60} value={f.owner_name} onChange={set('owner_name')} />}
          {mode !== 'reset' && <Fld label="Email" type="email" autoComplete="email" required value={f.email} onChange={set('email')} />}
          {mode !== 'forgot' && <Fld label={mode === 'reset' ? 'New password' : 'Password'} type="password" autoComplete={mode === 'login' ? 'current-password' : 'new-password'} required minLength={mode === 'login' ? undefined : 8} note={mode === 'login' ? '' : 'At least 8 characters'} value={f.password} onChange={set('password')} />}
          {join && <Fld label="Your city, for the weather" maxLength={60} value={f.home_city} onChange={set('home_city')} />}
        </>}
        {msg && <div className="note" role="alert">{msg}</div>}
        {mode === 'login' && <button type="button" className="link" onClick={() => open('forgot')}>Forgot password?</button>}
        <button className="btn wide" disabled={busy}>{busy ? 'One moment…' : mode === 'login' ? 'Log in' : mode === 'forgot' ? 'Email me a link' : mode === 'reset' ? 'Save new password' : sent || !wantCode ? 'Create account' : 'Send me a code'}</button>
        {join && <p className="dim" style={{ marginTop: 12 }}>How we use your data: <a href="/privacy/" target="_blank" rel="noreferrer" style={{ color: 'inherit' }}>privacy policy</a></p>}
        {mode === 'login' && <p className="dim" style={{ marginTop: 16 }}>New here? <button type="button" className="link" onClick={() => open('signup')}>Create account</button></p>}
      </form>
    </main>
  )
}

// ---------- Add a device ----------
const idOf = text => { const t = text.trim(); const m = t.match(/[?&]pair=([^&]+)/); return (m ? decodeURIComponent(m[1]) : t).toUpperCase() }

// Reads one QR code with the camera. ponytail: iPhones have no BarcodeDetector, there the phone's own camera opens our links
export const canScan = 'BarcodeDetector' in window
export function Scanner({ onHit, label = 'Open camera' }) {
  const { notify } = useApp()
  const video = useRef(null)
  const [on, setOn] = useState(false)
  useEffect(() => {
    if (!on) return
    let stream, stop = false
    ;(async () => {
      try {
        stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: 'environment' } })
        if (stop) return stream.getTracks().forEach(t => t.stop())
        video.current.srcObject = stream; await video.current.play()
        const det = new window.BarcodeDetector({ formats: ['qr_code'] })
        while (!stop) {
          const [hit] = await det.detect(video.current).catch(() => [])
          if (hit && !stop) { setOn(false); onHit(hit.rawValue); return }
          await new Promise(r => setTimeout(r, 250))
        }
      } catch { if (!stop) { setOn(false); notify('Allow the camera for this site, or type it') } }
    })()
    return () => { stop = true; stream?.getTracks().forEach(t => t.stop()) }
  }, [on])
  return <div className="scan">{on ? <video ref={video} muted playsInline /> : <Btn k="y" onClick={() => setOn(true)}><Ic n="qr" />{label}</Btn>}</div>
}

export function AddDevice() {
  const { go, req, home } = useApp()
  const [id, setId] = useState('')
  const [msg, setMsg] = useState('')
  async function find(text) {
    setMsg('')
    try { const d = await req(`/api/devices/lookup/${encodeURIComponent(idOf(text))}`); go('connect', { id: d.device_id }) } catch (e) { setMsg(e.message) }
  }
  if (home.me.role !== 'owner') return <Sub title="Add device"><p>Only {home.owner} can add devices to this home.</p></Sub>
  return (
    <Sub title="Add device">
      {canScan ? <>
        <p>Point your camera at the sticker under the device.</p>
        <Scanner onHit={find} />
      </> : <p>Open your phone’s own camera and point it at the sticker under the device. It brings you back here. Or type the ID.</p>}
      <form onSubmit={e => { e.preventDefault(); find(id) }}>
        <Fld label="ID on the sticker" placeholder="PR-0000000A" autoCapitalize="characters" autoComplete="off" maxLength={60} value={id} onChange={e => setId(e.target.value)} />
        {msg && <div className="note" role="alert">{msg}</div>}
        <button className="btn wide" disabled={id.trim().length < 4}>Find my device</button>
      </form>
      <Btn k="q wide" to="home">I’ll do this later</Btn>
      <p className="dim" style={{ marginTop: 12 }}>You don’t choose a model. The ID tells us which one it is.</p>
    </Sub>
  )
}

export function Connect({ id }) {
  const { req, act, swap, reload, home, devices } = useApp()
  const did = idOf(id || '')
  const [d, setD] = useState(null)
  const [msg, setMsg] = useState('')
  const [code, setCode] = useState('')
  const mine = devices.some(x => x.device_id === did)
  useEffect(() => { req(`/api/devices/lookup/${encodeURIComponent(did)}`).then(setD).catch(e => setMsg(e.message)) }, [])
  if (home.me.role !== 'owner') return <Sub title="Connect"><p>Only {home.owner} can add devices to this home.</p></Sub>
  if (mine) return <Sub title="Connect"><p>This device is already yours.</p><Btn k="wide" to="devices">My devices</Btn></Sub>
  if (!d) return <Sub title="Connect">{msg ? <><p role="alert">{msg}</p><Btn k="wide" to="add">Try another ID</Btn></> : <p className="dim">Looking it up…</p>}</Sub>
  const robot = d.kind === 'robot'
  const pair = async e => {
    e.preventDefault()
    const r = await act('/api/devices/pair', 'POST', { device_id: did, pair_code: code, name: '' })
    if (!r) return
    await reload(); robot ? swap('name', { did, isNew: true }) : swap('switch', { id: did, isNew: true })
  }
  return (
    <Sub title="Connect">
      {(d.photo || robot) && <div className="card3">{d.photo ? <img src={d.photo} alt={d.name} /> : <Bot width={130} />}</div>}
      <h2 style={{ marginTop: 16 }}>We found your {d.name}</h2><p className="dim">{did}</p>
      <h3>Put it on your Wi-Fi</h3>
      {[['Switch it on', robot ? 'The chest light turns on' : 'Its small light blinks'], [`Join its Wi-Fi: Harikson-${did.slice(-4)}`, 'In your phone’s Wi-Fi list. If it already knows your Wi-Fi, skip this.'], ['Choose your home Wi-Fi', 'Type its password on the page that opens. Then come back here.']].map(([t, n], i) => <div className="row" key={t}><span className="who" style={{ background: '#5a2fc2' }}>{i + 1}</span><div>{t}<small>{n}</small></div></div>)}
      <form onSubmit={pair}>
        {robot ? <><h3>Type the code it speaks</h3>
          <Fld label="6 digits" className="code" inputMode="numeric" autoComplete="off" maxLength={6} value={code} onChange={e => setCode(e.target.value.replace(/\D/g, ''))} />
          <small style={{ marginTop: 6 }}>No code? Switch it off and on again. It says a new one.</small></>
          : <><h3>Hold its button for 5 seconds</h3><p className="dim">This shows it is in your hands. Then tap Connect.</p></>}
        <button className="btn wide" disabled={robot && code.length !== 6}>Connect</button>
      </form>
    </Sub>
  )
}

const IDEAS = ['Kira', 'Robi', 'Tara', 'Golu', 'Moti']
export function NameRobot({ did, isNew }) {
  const { req, act, devices, reload, swap, back } = useApp()
  const d = devices.find(x => x.device_id === did)
  const [name, setName] = useState(d?.name || 'Kira')
  const [room, setRoom] = useState(d?.room || '')
  const [chk, setChk] = useState(null)
  const [saved, setSaved] = useState('')
  const [test, setTest] = useState(null)
  const wakes = d?.caps.includes('wake_name')
  useEffect(() => {
    if (!d || !name.trim()) { setChk(null); return }
    let old = false
    const t = setTimeout(() => req(`/api/devices/${did}/name`, { method: 'PUT', body: JSON.stringify({ name, check_only: true }) }).then(r => old || setChk(r)).catch(() => {}), 300)
    return () => { old = true; clearTimeout(t) }
  }, [name])
  useEffect(() => {
    if (!saved || !wakes) return
    const get = () => req(`/api/devices/${did}/wake-test`).then(setTest).catch(() => {})
    get(); const t = setInterval(get, 2000)
    return () => clearInterval(t)
  }, [saved])
  if (!d) return <Sub title="Name"><p>This device is not in your home.</p></Sub>
  const done = () => isNew ? swap('home') : back()
  if (saved && wakes) return (
    <Sub title={`Hello, ${saved}`}>
      <div className="card3"><Bot light="#ffd75e" width={150} waving={test?.heard > 2} /></div>
      {saved.toLowerCase() !== 'harikson' && <>
        <h2 style={{ marginTop: 18 }}>Say “Hello {saved}” 3 times</h2>
        <div className="note y" role="status">{!test ? 'One moment…' : !test.online ? 'Your robot is off or not on Wi-Fi. It learns the name when it comes back.' : !test.ready ? 'The robot is learning the name. It restarts once, this takes about a minute.' : test.heard > 2 ? 'I heard you 3 times. This name works.' : `I heard you ${test.heard} of 3 times`}</div>
        <p className="dim" style={{ marginTop: 10 }}>If it misses you often, pick another name. “Hello Harikson” always works too.</p>
        <Btn k="q wide" onClick={() => { setSaved(''); setTest(null) }}>Try another name</Btn>
      </>}
      <Btn k="wide" onClick={done}>Done</Btn>
    </Sub>
  )
  return (
    <Sub title={wakes ? 'Name your robot' : 'Name this device'}>
      {wakes && <div className="card3"><Bot light="#ffd75e" width={130} /></div>}
      <form onSubmit={async e => { e.preventDefault(); const r = await act(`/api/devices/${did}/name`, 'PUT', { name, room }); if (r) { await reload(); wakes ? setSaved(r.device.name) : done() } }}>
        <Fld label={wakes ? 'What should we call me?' : 'Name'} value={name} maxLength={wakes ? 16 : 30} autoComplete="off" onChange={e => setName(e.target.value)} />
        {wakes && <><Chips wrap label="Ideas" of={IDEAS.map(n => [n, n])} at={name} set={setName} /><div className={`note ${chk?.ok ? 'y' : ''}`} role="status">{!chk ? 'Type a name to check it.' : chk.ok ? 'Good name. Save it, then test it with your voice.' : chk.why}</div></>}
        <Fld label="Room" placeholder="Living room" maxLength={30} value={room} onChange={e => setRoom(e.target.value)} />
        <button className="btn wide" disabled={!chk?.ok}>Save</button>
        {isNew && <Btn k="q wide" onClick={done}>Later</Btn>}
      </form>
    </Sub>
  )
}

// ---------- Invites ----------
export function JoinHome({ code: start = '' }) {
  const { req, act, reload, swap } = useApp()
  const [code, setCode] = useState(start)
  const [inv, setInv] = useState(null)
  const [msg, setMsg] = useState('')
  const look = async c => { setMsg(''); try { setInv(await req(`/api/home/invite/${encodeURIComponent(c.trim())}`)) } catch (e) { setMsg(e.message) } }
  useEffect(() => { if (start) look(start) }, [])
  if (inv) return (
    <Sub title="Join a home">
      <h2 style={{ marginTop: 12 }}>{inv.owner} invited you</h2>
      <p style={{ marginTop: 8 }}>You join as {inv.name}{inv.role === 'minor' ? ', as a child' : ''}. You can use the robot, alarms and calls of this home from your phone.</p>
      <div className="note">Your chats, goals and memories stay yours. {inv.owner} can’t read them here.</div>
      <Btn k="wide" onClick={async () => { if (await act('/api/home/join', 'POST', { code: code.trim() }, `You’re in ${inv.owner}’s home`)) { await reload(); swap('home') } }}>Join this home</Btn>
      <Btn k="q wide" onClick={() => swap('home')}>Not now</Btn>
    </Sub>
  )
  return <Sub title="Join a home"><form onSubmit={e => { e.preventDefault(); look(code) }}><Fld label="Invite code" value={code} maxLength={20} autoCapitalize="characters" autoComplete="off" onChange={e => setCode(e.target.value)} />{msg && <div className="note" role="alert">{msg}</div>}<button className="btn wide" disabled={code.trim().length < 4}>Continue</button></form></Sub>
}

export function JoinCircle({ code: start = '' }) {
  const { act, reload, swap } = useApp()
  const [code, setCode] = useState(start)
  return (
    <Sub title="Join a group">
      <form onSubmit={async e => { e.preventDefault(); if (await act('/api/circles/join', 'POST', { code: code.trim() }, 'You’re in')) { await reload(); swap('groups') } }}>
        <p>People in a group can send each other messages, call, and share memories.</p>
        <Fld label="Code from the invite" value={code} maxLength={12} autoCapitalize="characters" autoComplete="off" onChange={e => setCode(e.target.value)} />
        <button className="btn wide" disabled={code.trim().length < 6}>Join</button>
      </form>
    </Sub>
  )
}
