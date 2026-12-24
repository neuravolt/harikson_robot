import { useEffect, useRef, useState } from 'react'
import { usePay } from './Billing.jsx'
import { KINDS, STATUS, Thread, pushOff, pushOn, pushState } from './Help.jsx'
import { useTheme } from './theme.jsx'
import { Bot, Btn, Fld, Ic, Nav, Row, Seg, Share, Sub, Sw, Wait, Who, ago, clock, date, useApp, useLoad } from './ui.jsx'

// ---------- Devices ----------
export function Devices() {
  const { act, go, devices, robots, robot, pick, home, notify } = useApp()
  const [sm, loadSm, smErr] = useLoad('/api/smart', 10000)
  const rooms = Object.entries(devices.reduce((g, d) => { (g[d.room || 'No room yet'] ||= []).push(d); return g }, {}))
  return (
    <Sub title="My devices">
      {!devices.length && sm && !sm.devices.length && <><Bot width={150} /><p style={{ marginTop: 12 }}>No devices yet. You can still talk to Harikson on this phone.</p></>}
      {rooms.map(([room, list]) => <section key={room}><h3>{room}</h3>{list.map(d => (
        <div className="row" key={d.device_id}><Who name={d.name} /><div><b>{d.name}</b><small>{d.model_name}. {d.lost ? 'Locked: marked lost' : d.online ? 'Online' : d.last_seen ? `Offline, last seen ${ago(d.last_seen).toLowerCase()}` : 'Not connected yet'}</small>
          {robots.length > 1 && d.kind === 'robot' && (robot.device_id === d.device_id ? <small>Shown on Home</small> : <button type="button" className="link" onClick={() => { pick(d.device_id); notify(`${d.name} is on Home now`) }}>Show on Home</button>)}</div>
          <Btn k="q" to="device" p={{ id: d.device_id }}>{!d.online && !d.lost ? 'Fix it' : 'Open'}</Btn></div>
      ))}</section>)}
      {smErr && <Wait err={smErr} load={loadSm} />}
      {sm?.devices.length > 0 && <section><h3>Plugs, lights and pumps</h3>{sm.devices.map(d => (
        <div className="row" key={d.id}><button type="button" className="person" onClick={() => go('switch', { id: d.id })}><Who name={d.name} /><span><b>{d.name}</b><small>{switchNote(d)}</small></span></button>
          <input className="sw" type="checkbox" role="switch" aria-label={d.name} checked={d.on} disabled={!d.online || !home.me.can_settings} onChange={async e => { await act(`/api/smart/${d.id}/power`, 'PUT', { on: e.target.checked }); loadSm() }} /></div>
      ))}</section>}
      {home.me.role === 'owner' ? <Btn k="wide" to="add">Add device</Btn> : <p className="dim" style={{ marginTop: 12 }}>These are {home.owner}’s devices. Only they can add or remove one.</p>}
      <h3>Coming later</h3>
      {[['Gate', 'Opens only with your fingerprint or PIN'], ['Water level', 'Stops the pump when the tank is full']].map(([t, n]) => <Row key={t} title={t} note={n} />)}
    </Sub>
  )
}

const switchNote = d => [d.room, !d.online ? 'Offline' : d.on ? (d.off_at * 1000 > Date.now() ? `On until ${clock(d.off_at)}` : 'On') : 'Off', d.daily_at && `Every day at ${hm(d.daily_at)}`].filter(Boolean).join('. ')
const hm = t => new Date(`2000-01-01T${t}`).toLocaleTimeString('en-IN', { hour: 'numeric', minute: '2-digit' })
const mins = m => m < 60 ? `${m} min` : `${m / 60} ${m === 60 ? 'hour' : 'hours'}`

// ---------- One plug, light or pump ----------
export function Switch({ id, isNew }) {
  const [d, load, err, setD] = useLoad('/api/smart', 10000)
  const x = d?.devices.find(s => s.id === id)
  return x ? <SwitchForm key={id} x={x} isNew={isNew} put={r => r ? setD({ devices: d.devices.map(s => s.id === id ? r.device : s) }) : load()} /> : <Sub title="Device">{d ? <p>This device is not in your home.</p> : <Wait err={err} load={load} />}</Sub>
}
function SwitchForm({ x, isNew, put }) {
  const { act, home, back } = useApp()
  const pump = x.kind === 'pump', can = home.me.can_settings
  const [f, setF] = useState({ name: x.name, room: x.room, daily_at: x.daily_at, daily_min: x.daily_min || 30 })
  const set = k => e => setF({ ...f, [k]: e.target.value })
  const power = async (on, minutes = 0) => put(await act(`/api/smart/${x.id}/power`, 'PUT', { on, minutes }))
  const save = async (body, done) => { const r = await act(`/api/smart/${x.id}`, 'PUT', body, done); if (r) put(r) }
  const times = pump ? [10, 20, 30, 60, 120, 240] : [15, 30, 60, 120, 240]
  return (
    <Sub title={x.name}>
      <p className="dim" role="status">{switchNote(x)}</p>
      {!x.online && <div className="note y"><b>{x.name} is offline</b><br />1. Does it have power?<br />2. Is your home Wi-Fi working?<br />3. New Wi-Fi or password? It opens its own Wi-Fi, “Harikson-{x.id.slice(-4)}”. Join it and choose your Wi-Fi.</div>}
      {can && x.online && <><Btn k={x.on ? 'q wide' : 'wide'} onClick={() => power(!x.on)}>{x.on ? 'Switch off' : pump ? 'Run for 30 minutes' : 'Switch on'}</Btn>
        <h3>Switch on for</h3><div className="chips wrap" role="group" aria-label="Switch on for">{times.map(m => <button type="button" key={m} onClick={() => power(true, m)}>{mins(m)}</button>)}</div>
        <small>It switches off by itself, even if your internet stops.</small></>}
      {can && <form onSubmit={e => { e.preventDefault(); save({ daily_at: f.daily_at, daily_min: Number(f.daily_min) }, f.daily_at ? 'Saved' : 'Daily time removed') }}>
        <h3>Every day</h3>
        <Fld label="Switch on at" type="time" value={f.daily_at} onChange={set('daily_at')} />
        <Fld label="For how long" as="select" value={f.daily_min} onChange={set('daily_min')}>{times.map(m => <option key={m} value={m}>{mins(m)}</option>)}</Fld>
        <button className="btn q wide" disabled={f.daily_at === x.daily_at && (!f.daily_at || Number(f.daily_min) === x.daily_min)}>Save daily time</button>
        {x.daily_at && <button type="button" className="link" onClick={() => { setF({ ...f, daily_at: '' }); save({ daily_at: '' }, 'Daily time removed') }}>Remove daily time</button>}
        <small style={{ marginTop: 6 }}>It needs your home Wi-Fi at that time. If it can’t start, we tell you.</small></form>}
      {can && <form onSubmit={e => { e.preventDefault(); save({ name: f.name.trim(), room: f.room.trim() }, 'Saved') }}>
        <h3>{isNew ? 'Give it a name' : 'Name and room'}</h3>
        <Fld label="Name" required minLength={2} maxLength={30} value={f.name} onChange={set('name')} note={`Say “switch on ${f.name.trim() || x.name}” to your robot`} />
        <Fld label="Room" maxLength={30} placeholder="Kitchen" value={f.room} onChange={set('room')} />
        <button className="btn q wide" disabled={f.name.trim() === x.name && f.room.trim() === x.room}>Save</button></form>}
      {home.me.role === 'owner' && <button type="button" className="link bad" style={{ marginTop: 14 }} onClick={async () => { if (confirm(`Remove ${x.name} from your home? It switches off, and its daily time is deleted.`) && await act(`/api/smart/${x.id}`, 'DELETE', null, 'Removed')) back() }}>Remove device</button>}
    </Sub>
  )
}

const EVENTS = { online: 'Came online', offline: 'Went offline' }
export function Device({ id }) {
  const { act, devices, home, reload, back, notify } = useApp()
  const d = devices.find(x => x.device_id === id)
  const [ev] = useLoad(d ? `/api/devices/${id}/events` : '')
  const [vol, setVol] = useState(null)
  const [say, setSay] = useState('')
  const vt = useRef(0)
  useEffect(() => setVol(null), [d?.volume])
  if (!d) return <Sub title="Device"><p>This device is not in your home.</p></Sub>
  const owner = home.me.role === 'owner', sharing = d.diag_until * 1000 > Date.now()
  const can = c => d.online && d.caps.includes(c)
  const set = async (path, method, body, done) => { const r = await act(`/api/devices/${id}${path}`, method, body, done); if (r) await reload(); return r }
  const ctl = async (body, done) => { const r = await set('/control', 'POST', body); if (r) r.delivered ? done && notify(done) : notify(`${d.name} is offline`); return r?.delivered }
  return (
    <Sub title={d.name}>
      <p className="dim">{[d.room, d.lost ? 'locked' : !d.online ? 'offline' : d.muted ? 'mic off' : 'ready'].filter(Boolean).join(', ')}</p>
      {!d.online && !d.lost && <div className="note y"><b>{d.name} is offline</b><br />1. Is its light on?<br />2. Is your home Wi-Fi working?<br />3. Unplug it, wait 10 seconds, plug it in.<br />4. New Wi-Fi or password? It opens its own Wi-Fi, “Harikson-{id.slice(-4)}”. Join it and choose your Wi-Fi.</div>}
      {can('volume') && <Fld label={`Volume, ${vol ?? d.volume}%`} type="range" min="0" max="100" step="5" value={vol ?? d.volume} onChange={e => { const v = Number(e.target.value); setVol(v); clearTimeout(vt.current); vt.current = setTimeout(() => ctl({ volume: v }), 400) }} />}
      {can('talk') && <form style={{ marginBottom: 18 }} onSubmit={async e => { e.preventDefault(); if (say.trim() && await ctl({ speak: say.trim() }, `${d.name} is saying it`)) setSay('') }}>
        <Fld label={`Make ${d.name} say something`} maxLength={300} value={say} onChange={e => setSay(e.target.value)} placeholder="Dinner is ready" />
        <button className="btn q wide" disabled={!say.trim()}>Say it at home</button></form>}
      {home.me.can_settings && <Nav to="name" p={{ did: id }} note={d.room || 'No room yet'}>Name and room</Nav>}
      {home.me.can_settings && d.kind === 'robot' && <Nav to="sharing" note={d.shared ? 'People can call it' : 'Hidden from people'}>Sharing</Nav>}
      <details><summary>Updates and history</summary>
        <p className="dim">{d.model_name}, {id}{d.warranty_until ? `. Warranty until ${date(d.warranty_until)}` : ''}</p>
        <Row title="Updates" note={`Version ${d.fw_version || 'not known yet'}. Updates come by themselves when it is idle.`} />
        {owner && <Sw label="Share its health with support" note={sharing ? `Until ${date(d.diag_until)}. History, Wi-Fi signal and memory only, never your talks.` : 'For 3 days, when support asks. Never your talks.'} on={sharing} set={on => set('/diagnostics', 'PUT', { on })} />}
        {ev?.events.map((e, i) => <Row key={i} title={`${EVENTS[e.event] || e.event}${e.detail ? `: ${e.detail}` : ''}`} note={ago(e.at)} />)}</details>
      {owner && <details open={!!d.lost}><summary>Lost or given away</summary>
        <Btn k={d.lost ? 'wide' : 'q wide'} onClick={() => (d.lost || confirm(`Lock ${d.name}? It goes offline and nobody can use, reset or add it until you mark it found.`)) && set('/lost', 'POST', { lost: !d.lost }, d.lost ? 'Unlocked' : 'Locked')}>{d.lost ? 'I found it, unlock' : 'Lost or stolen: lock it'}</Btn>
        <Btn k="q wide" onClick={async () => { if (confirm(`Give ${d.name} to a new owner? Its alarms are deleted and it leaves your home. Your account and memories stay with you.`) && await set('', 'DELETE', null, 'Removed. The new owner can add it now.')) back() }}>Give to a new owner</Btn></details>}
    </Sub>
  )
}

// Which robots people outside this home see, and who may call
export function Sharing() {
  const { act, robots, home, reload } = useApp()
  const [c, load] = useLoad(home.me.role === 'owner' ? '/api/calls' : '')
  return (
    <Sub title="My robots, shared">
      {robots.map(r => <Sw key={r.device_id} label={<b>{r.name}</b>} note={[r.room, r.shared ? 'People can call it' : 'Hidden from people'].filter(Boolean).join('. ')} on={r.shared} set={async on => { if (await act(`/api/devices/${r.device_id}/shared`, 'PUT', { on })) reload() }} />)}
      <p className="dim">Messages still arrive on every robot.</p>
      {c && <><h3>Who can call</h3><Seg label="Who can call" of={[['on', 'People I know'], ['off', 'Nobody']]} at={c.mode === 'off' ? 'off' : 'on'} set={async v => { if ((v === 'off') !== (c.mode === 'off') && await act('/api/tenant/calls', 'PUT', { mode: v === 'off' ? 'off' : 'receptionist' }, 'Saved')) load() }} /></>}
      <p className="note">People I know: those you accepted, and your groups. You can block a person any time from their page.</p>
    </Sub>
  )
}

// ---------- Notifications ----------
export function Alerts() {
  const { act, reload } = useApp()
  const [d, load, err] = useLoad('/api/notifications')
  useEffect(() => { if (d?.items.some(n => !n.seen)) act('/api/notifications/seen').then(reload) }, [!!d])
  const List = ({ of }) => of.map((n, i) => <button type="button" key={n.id} className={`row ${i ? '' : 'first'}`} onClick={() => { location.href = n.url }}><Who name={n.title} /><div><b>{n.title}</b><small>{n.body}</small><small>{ago(n.at)}</small></div><Ic n="go" /></button>)
  const fresh = d?.items.filter(n => !n.seen) || [], old = d?.items.filter(n => n.seen) || []
  return (
    <Sub title="Notifications">
      <PhonePush />
      {!d ? <Wait err={err} load={load} /> : !d.items.length && <p className="dim" style={{ marginTop: 12 }}>Nothing yet. Missed calls, medicine and messages show here.</p>}
      {fresh.length > 0 && <><h3>New</h3><List of={fresh} /></>}
      {old.length > 0 && <><h3>Earlier</h3><List of={old} /></>}
    </Sub>
  )
}
function PhonePush() {
  const { req, notify } = useApp()
  const [on, setOn] = useState(null)
  useEffect(() => { pushState().then(setOn) }, [])
  if (on === 'iphone') return <p className="note">For alerts on iPhone: open this site in Safari, tap Share, then Add to Home Screen. Open Harikson from there.</p>
  if (on === null || on === 'none') return on && <p className="note">This browser can’t show notifications.</p>
  return <Sw label="Notifications on this phone" note="Even when the app is closed. The start of a message shows on the lock screen." on={on === 'on'} set={async v => {
    try { if (v) notify(await pushOn(req)); else await pushOff(req) } catch (e) { notify(e.message) }
    setOn(await pushState())
  }} />
}

// ---------- Profile ----------
export function Profile() {
  const { me, home, logout } = useApp()
  const [ph] = useLoad('/api/phone')
  const kid = home.me.role === 'minor'
  return (
    <Sub title="Profile">
      <div className="row first"><Who name={me.owner_name} /><div><b>{me.owner_name}</b><small>{me.email}</small></div></div>
      <Nav to="members" note={`${home.members.length} ${home.members.length === 1 ? 'person' : 'people'} in ${home.me.role === 'owner' ? 'your' : `${home.owner}’s`} home`}>Home members</Nav>
      {!kid && <Nav to="emergency" note="Who we alert when someone needs help">Emergency contacts</Nav>}
      <Nav to="devices">My devices</Nav>
      <Nav to="mycode" note="So people can connect with you">My QR code</Nav>
      {(ph?.ready || ph?.phone) && <Nav to="phone" note={ph.phone ? showPhone(ph.phone) : 'So people who have it can find you'}>My mobile number</Nav>}
      <Nav to="voice" note="Name, city, language">Voice and language</Nav>
      <Nav to="remembers" note="Likes, habits, family. See, change or delete">What it knows about you</Nav>
      <Nav to="quiet" note={me.quiet_start ? `${me.quiet_start} to ${me.quiet_end}` : 'Off'}>Quiet hours</Nav>
      <Nav to="alerts" note="On this phone">Notifications</Nav>
      <Nav to="apps" note="Google Calendar">Connected apps</Nav>
      {!kid && <Nav to="plan">Plan and bills</Nav>}
      <Nav to="support" p={{ kind: 'feedback' }} note="Tell us what to fix">Send feedback</Nav>
      <Nav to="support">Help</Nav>
      <Nav to="data" note="Password, download, delete, blocked people">My data and security</Nav>
      <button type="button" className="row" onClick={() => confirm('Log out on this phone?') && logout()}><div>Log out</div></button>
    </Sub>
  )
}

const showPhone = n => `+${n.slice(0, 2)} ${n.slice(2, 7)} ${n.slice(7)}`
export function Phone() {
  const { act } = useApp()
  const [d, load, err] = useLoad('/api/phone')
  const [phone, setPhone] = useState('')
  const [code, setCode] = useState('')
  const [sent, setSent] = useState(false)
  if (!d) return <Sub title="My mobile number"><Wait err={err} load={load} /></Sub>
  if (d.phone) return (
    <Sub title="My mobile number">
      <h2>{showPhone(d.phone)}</h2>
      <Sw label="People who have my number can find me" note="They see your name and can send a request. You still accept each person." on={d.findable} set={async on => { await act('/api/phone', 'PUT', { on }); load() }} />
      <button type="button" className="link bad" style={{ marginTop: 14 }} onClick={async () => { if (confirm('Remove your number? People can’t find you by it any more.') && await act('/api/phone', 'DELETE', null, 'Removed')) load() }}>Remove number</button>
    </Sub>
  )
  return (
    <Sub title="My mobile number">
      <p>Friends who have your number can find you on Harikson. We send you an SMS code to check that it is yours.</p>
      {!d.ready ? <p className="dim">This is not open yet.</p> : <>
        <form onSubmit={async e => { e.preventDefault(); if (await act('/api/phone', 'POST', { phone }, 'Code sent')) setSent(true) }}>
          <Fld label="Mobile number" type="tel" autoComplete="tel" placeholder="98765 43210" maxLength={16} value={phone} onChange={e => { setPhone(e.target.value); setSent(false) }} />
          <button className={`btn wide ${sent ? 'q' : ''}`} disabled={phone.replace(/\D/g, '').length < 10}>{sent ? 'Send a new code' : 'Send code'}</button></form>
        {sent && <form onSubmit={async e => { e.preventDefault(); if (await act('/api/phone/check', 'POST', { phone, code }, 'Your number is saved')) load() }}>
          <Fld label="Code from the SMS" className="code" inputMode="numeric" autoComplete="one-time-code" maxLength={6} value={code} onChange={e => setCode(e.target.value.replace(/\D/g, ''))} />
          <button className="btn wide" disabled={code.length !== 6}>Save my number</button></form>}</>}
    </Sub>
  )
}

const ROLE = { owner: 'Owner, can do everything', adult: 'Adult. Uses the robot, alarms and calls', minor: 'Child' }
const pin = v => v.replace(/\D/g, '').slice(0, 6)
export function Members() {
  const { act, home, go, reload, notify, swap } = useApp()
  const owner = home.me.role === 'owner'
  const [f, setF] = useState({ name: '', role: 'adult', pin: '' })
  const [link, setLink] = useState(null)
  const [mine, setMine] = useState('')
  const [fam] = useLoad(owner ? '/api/family' : '')
  const self = fam?.profiles.find(p => p.role === 'owner')
  return (
    <Sub title="Home members">
      <p className="dim">Each person uses their own phone. Chats, goals and memories stay private.</p>
      {home.members.map((m, i) => {
        const body = <><Who name={m.name} /><div><b>{m.name}</b><small>{m.me ? 'You. ' : ''}{ROLE[m.role]}{m.phone ? '' : ', no phone yet'}</small></div></>
        return owner && m.role !== 'owner' ? <button type="button" key={m.id} className={`row ${i ? '' : 'first'}`} onClick={() => go('member', { id: m.id })}>{body}<Ic n="go" /></button> : <div key={m.id} className={`row ${i ? '' : 'first'}`}>{body}</div>
      })}
      {owner && <>
        <h3>Invite someone at home</h3>
        {link ? <div className="note y"><b>Invite for {link.name}</b><br />Code: <b>{link.code}</b>. It works once, for one person.<Btn k="wide" onClick={() => Share('Join my home on Harikson', link.url, notify)}>Send the link</Btn><button type="button" className="link" onClick={() => setLink(null)}>Invite another person</button></div>
          : <form onSubmit={async e => { e.preventDefault(); const r = await act('/api/home/invite', 'POST', { name: f.name.trim(), role: f.role }); if (r) { setLink({ ...r, name: f.name.trim() }); setF({ ...f, name: '' }) } }}>
            <Fld label="Their name, as you say it" minLength={2} maxLength={30} required value={f.name} onChange={e => setF({ ...f, name: e.target.value })} />
            <Seg label="Who" of={[['adult', 'Adult'], ['minor', 'Child']]} at={f.role} set={role => setF({ ...f, role })} />
            <button className="btn wide" disabled={f.name.trim().length < 2}>Make an invite</button></form>}
        <details><summary>Someone without a phone</summary>
          <p className="dim">They say “I am {f.name.trim() || 'Dadi'}” to the robot, then this PIN, to open their own memory.</p>
          <form onSubmit={async e => { e.preventDefault(); if (await act('/api/family', 'POST', { name: f.name.trim(), role: f.role, pin: f.pin }, 'Added')) { setF({ name: '', role: 'adult', pin: '' }); reload() } }}>
            <Fld label="Name" minLength={2} maxLength={30} required value={f.name} onChange={e => setF({ ...f, name: e.target.value })} />
            <Seg label="Who" of={[['adult', 'Adult'], ['minor', 'Child']]} at={f.role} set={role => setF({ ...f, role })} />
            <Fld label="Spoken PIN, 4 to 6 digits" inputMode="numeric" autoComplete="off" value={f.pin} onChange={e => setF({ ...f, pin: pin(e.target.value) })} />
            <button className="btn wide" disabled={f.name.trim().length < 2 || f.pin.length < 4}>Add</button></form></details>
      </>}
      {(owner ? fam : home.me.role === 'adult') && <details><summary>My spoken PIN</summary>
        <p className="dim">{owner && !self ? 'With a PIN, only you can hear your messages or delete memories by voice.' : 'Say your name and this PIN, and the robot opens your private memory. It locks again after 5 quiet minutes.'}</p>
        <form onSubmit={async e => { e.preventDefault(); const r = !owner ? await act('/api/home/me/pin', 'PUT', { pin: mine }, 'Saved') : self ? await act(`/api/family/${self.id}`, 'PUT', { pin: mine }, 'Saved') : await act('/api/family', 'POST', { name: home.owner, role: 'owner', pin: mine }, 'Saved'); if (r) { setMine(''); reload() } }}>
          <Fld label="New PIN, 4 to 6 digits" type="password" inputMode="numeric" autoComplete="new-password" value={mine} onChange={e => setMine(pin(e.target.value))} /><button className="btn wide" disabled={mine.length < 4}>Save PIN</button></form></details>}
      {!owner && <button type="button" className="link bad" style={{ marginTop: 12 }} onClick={async () => { if (confirm(`Leave ${home.owner}’s home? Your chats and private memories here are deleted.`) && await act('/api/home/me', 'DELETE', null, 'You left')) { await reload(); swap('home') } }}>Leave this home</button>}
    </Sub>
  )
}

export function Member({ id }) {
  const { act, reload, back } = useApp()
  const [d, load, err, setD] = useLoad('/api/family')
  const [x, setX] = useState({ old: '', pin: '' })
  const [open, setOpen] = useState(null)
  const m = d?.profiles.find(p => p.id === id)
  const [q, setQ] = useState(null)
  if (!m) return <Sub title="Home member">{d ? <p>This person is not in your home.</p> : <Wait err={err} load={load} />}</Sub>
  const kid = m.role === 'minor', quiet = q || { quiet_start: m.quiet_start, quiet_end: m.quiet_end }
  const put = async (body, done) => { const r = await act(`/api/family/${id}`, 'PUT', body, done); if (r) setD(r); return r }
  return (
    <Sub title={m.name}>
      <p className="dim">{ROLE[m.role]}{m.phone ? '' : '. Uses the robot, no phone yet'}</p>
      {kid ? <>
        <h3>What {m.name} can do</h3>
        <Row title="Stories and quizzes" note="Always suitable for children" />
        <Sw label="Message and call people" note="Their people and groups" on={m.can_message} set={v => put({ can_message: v })} />
        <Sw label="Change robot settings" note="Name, volume, microphone" on={m.can_settings} set={v => put({ can_settings: v })} />
        <h3>Quiet time</h3><p className="dim">The robot and the app don’t chat with {m.name} then.</p>
        <div className="two"><Fld label="From" type="time" value={quiet.quiet_start} onChange={e => setQ({ ...quiet, quiet_start: e.target.value })} /><Fld label="Until" type="time" value={quiet.quiet_end} onChange={e => setQ({ ...quiet, quiet_end: e.target.value })} /></div>
        <Btn k="q wide" disabled={!q} onClick={async () => { if (await put(quiet, 'Saved')) setQ(null) }}>Save quiet time</Btn>
        {m.quiet_start && <button type="button" className="link" onClick={() => { setQ(null); put({ quiet_start: '', quiet_end: '' }, 'Off') }}>Turn off</button>}
      </> : <p className="note">{m.name}’s chats, goals and private memories are theirs. You can’t see them here.</p>}
      <details><summary>{kid ? 'Spoken PIN' : 'Private memory and PIN'}</summary>
        {!kid && <><p className="dim">Only with {m.name}’s own PIN.</p><Fld label="Their current PIN" type="password" inputMode="numeric" autoComplete="off" value={x.old} onChange={e => setX({ ...x, old: pin(e.target.value) })} />
          <Btn k="q wide" disabled={x.old.length < 4} onClick={async () => { const r = await act(`/api/family/${id}/open`, 'POST', { pin: x.old }); if (r) setOpen(r.memories) }}>Open memory</Btn>{open && (open.length ? open.map(o => <Row key={o.id} title={o.text} />) : <p className="dim">Nothing saved yet.</p>)}</>}
        <Fld label="New PIN, 4 to 6 digits" type="password" inputMode="numeric" autoComplete="new-password" value={x.pin} onChange={e => setX({ ...x, pin: pin(e.target.value) })} />
        <Btn k="q wide" disabled={x.pin.length < 4 || (!kid && x.old.length < 4)} onClick={async () => { if (await put({ pin: x.pin, old_pin: x.old }, 'PIN changed')) setX({ old: '', pin: '' }) }}>Change PIN</Btn></details>
      <button type="button" className="link bad" onClick={async () => { if (confirm(`Remove ${m.name}? Their private memories and chats in this home are deleted.`) && await act(`/api/family/${id}`, 'DELETE', null, 'Removed')) { await reload(); back() } }}>Remove from home</button>
    </Sub>
  )
}

export function Emergency() {
  const { act, home, me, circles } = useApp()
  const [d, load, err, setD] = useLoad('/api/emergency')
  const [f, setF] = useState({ who: '', name: '', phone: '' })
  const [pp] = useLoad('/api/people')
  const people = [...new Map([...(pp?.people || []).map(p => [p.id, [p.name, p.real_name]]), ...home.members.filter(m => m.account_id && !m.me).map(m => [m.account_id, [m.name, m.real_name]]), ...circles.flatMap(c => c.members).filter(m => m.tenant_id !== me.tenant_id).map(m => [m.tenant_id, [m.name, m.real_name]])]).entries()]
  if (home.me.role === 'minor') return <Sub title="Emergency contacts"><p>Ask a parent to choose these.</p></Sub>
  return (
    <Sub title="Emergency contacts">
      <p>When someone holds the red button, or tells the robot they need help, we alert these people in this order until one answers.</p>
      {!d ? <Wait err={err} load={load} /> : !d.contacts.length && <p className="note">Nobody chosen yet, so the button alerts nobody. Add at least one person.</p>}
      {d?.contacts.map((c, i) => <Row key={c.id} title={`${i + 1}. ${c.name}`} note={c.account_id ? `Alert in their app${c.phone ? `, ${c.phone}` : ''}` : `${c.phone}. You call them yourself`}><button type="button" className="rnd" aria-label={`Remove ${c.name}`} onClick={async () => { if (confirm(`Remove ${c.name}?`)) { const r = await act(`/api/emergency/${c.id}`, 'DELETE'); if (r) setD(r) } }}><Ic n="close" /></button></Row>)}
      {d && d.contacts.length < 5 && <form onSubmit={async e => { e.preventDefault(); const r = await act('/api/emergency', 'POST', { account_id: f.who, name: f.who ? people.find(p => p[0] === f.who)[1][1] : f.name.trim(), phone: f.phone.trim() }, 'Added'); if (r) { setD(r); setF({ who: '', name: '', phone: '' }) } }}>
        <h3>Add someone</h3>
        <Fld as="select" label="Who" value={f.who} onChange={e => setF({ ...f, who: e.target.value })}><option value="">Someone without the app</option>{people.map(([id, [n]]) => <option key={id} value={id}>{n}</option>)}</Fld>
        {!f.who && <Fld label="Name" required minLength={2} maxLength={40} value={f.name} onChange={e => setF({ ...f, name: e.target.value })} />}
        <Fld label={f.who ? 'Phone (optional)' : 'Phone'} type="tel" autoComplete="off" required={!f.who} maxLength={17} note={f.who ? '' : 'We can’t call this number for you. It becomes a call button on the emergency screen.'} value={f.phone} onChange={e => setF({ ...f, phone: e.target.value })} />
        <button className="btn wide">Add</button></form>}
      <p className="dim" style={{ marginTop: 12 }}>This doesn’t replace 112. It needs the internet, and their notifications turned on.</p>
    </Sub>
  )
}

export function Voice() {
  const { act, me, home, reload, back } = useApp()
  const [f, setF] = useState({ owner_name: me.owner_name, home_city: me.home_city, tts_voice: me.tts_voice, persona_prompt: me.persona_prompt || '' })
  const set = k => e => setF({ ...f, [k]: e.target.value })
  const theme = useTheme('fld')
  return (
    <Sub title="Voice and language">
      <form onSubmit={async e => { e.preventDefault(); if (await act('/api/tenant/settings', 'PUT', { ...f, owner_name: f.owner_name.trim() }, 'Saved')) { await reload(); back() } }}>
        <Fld label="Call me" required maxLength={60} value={f.owner_name} onChange={set('owner_name')} />
        <Fld label="City, for the weather" required maxLength={60} value={f.home_city} onChange={set('home_city')} />
        {home.me.role === 'owner' ? <><Fld as="select" label="Voice" value={f.tts_voice} onChange={set('tts_voice')}>
          <option value="en-IN-NeerjaNeural">Neerja, Indian English</option><option value="en-IN-PrabhatNeural">Prabhat, Indian English</option><option value="hi-IN-SwaraNeural">Swara, Hindi (listens in Hindi too)</option><option value="hi-IN-MadhurNeural">Madhur, Hindi (listens in Hindi too)</option><option value="en-US-AriaNeural">Aria, American English</option></Fld>
          <Fld as="textarea" label="How should it talk?" rows={3} maxLength={500} placeholder="Keep answers short and cheerful." value={f.persona_prompt} onChange={set('persona_prompt')} /></> : <p className="dim" style={{ marginTop: 12 }}>{home.owner} chooses the robot’s voice.</p>}
        <button className="btn wide">Save</button>
      </form>
      <h3>This app</h3>{theme}
    </Sub>
  )
}

const KNOWS = [['', 'You asked it to remember'], ['likes', 'Likes and dislikes'], ['routine', 'Habits'], ['family', 'Family and friends'], ['dates', 'Dates'], ['health', 'Health'], ['other', 'More about you']]
const LEARN = { ask: 'It notices things in your chats and asks you before it keeps them.', auto: 'It keeps what it notices. It still asks about health.', off: 'It only knows what you tell it to remember.' }
export function Remembers() {
  const { act, home } = useApp()
  const [d, load, err] = useLoad('/api/memories')
  const [text, setText] = useState('')
  const owner = home.me.role === 'owner'
  const do_ = async (path, method, body) => { const r = await act(`/api/memories${path}`, method, body); if (r) await load(); return r }
  const can = m => owner || !m.shared
  const wait = d?.memories.filter(m => !m.approved) || [], kept = d?.memories.filter(m => m.approved) || [], learned = d?.memories.filter(m => m.learned && can(m)).length
  return (
    <Sub title="What it knows about you">
      <p className="dim">Say “remember that…” or “forget…”, or change it here.</p>
      {!d && <Wait err={err} load={load} />}
      {wait.length > 0 && <><h3>Should I keep these?</h3>{wait.map(m => <Row key={m.id} title={m.text}><Btn onClick={() => do_(`/${m.id}`, 'PUT', { approved: true })}>Keep</Btn><Btn k="q" onClick={() => do_(`/${m.id}`, 'DELETE')}>No</Btn></Row>)}</>}
      {d && !kept.length && <p className="dim" style={{ marginTop: 12 }}>Nothing yet.</p>}
      {KNOWS.map(([k, name]) => [name, kept.filter(m => (m.kind || '') === k)]).filter(([, some]) => some.length).map(([name, some]) => <div key={name}><h3>{name}</h3>{some.map(m => <Row key={m.id} title={m.text} note={[m.learned && 'Noticed in your chats', !owner && (m.shared ? 'Shared by everyone at home' : 'Only you')].filter(Boolean).join('. ')}>{can(m) && <><button type="button" className="link" onClick={() => { const t = prompt('Change it', m.text); if (t?.trim()) do_(`/${m.id}`, 'PUT', { text: t.trim() }) }}>Edit</button><button type="button" className="rnd" aria-label={`Delete: ${m.text}`} onClick={() => confirm('Forget this?') && do_(`/${m.id}`, 'DELETE')}><Ic n="close" /></button></>}</Row>)}</div>)}
      <form onSubmit={async e => { e.preventDefault(); if (await do_('', 'POST', { text: text.trim() })) setText('') }}><Fld label="Remember something new" maxLength={200} placeholder="My mother’s birthday is 5 March" value={text} onChange={e => setText(e.target.value)} /><button className="btn wide" disabled={!text.trim()}>Save</button></form>
      {d?.learn && <><h3>Learn from my chats</h3>
        <Seg label="Learn from my chats" of={[['ask', 'Ask me first'], ['auto', 'By itself'], ['off', 'Off']]} at={d.learn} set={mode => do_('/learn', 'PUT', { mode })} />
        <p className="dim">{LEARN[d.learn]} It looks once a day. It never keeps passwords, PINs or money matters, and never learns from a child’s own chats.</p>
        {learned > 0 && <button type="button" className="link bad" onClick={() => confirm('Forget everything it noticed about you? What you asked it to remember stays.') && do_('/learned', 'DELETE')}>Forget all it noticed</button>}</>}
    </Sub>
  )
}

export function Quiet() {
  const { act, me, reload, back } = useApp()
  const [q, setQ] = useState({ start: me.quiet_start || '22:00', end: me.quiet_end || '06:00' })
  const save = async b => { if (await act('/api/tenant/quiet', 'PUT', b, b.start ? 'Saved' : 'Off')) { await reload(); back() } }
  return (
    <Sub title="Quiet hours">
      <p>The robot doesn’t read out messages in these hours. They wait. Alarms and medicine still ring.</p>
      <div className="two"><Fld label="From" type="time" value={q.start} onChange={e => setQ({ ...q, start: e.target.value })} /><Fld label="Until" type="time" value={q.end} onChange={e => setQ({ ...q, end: e.target.value })} /></div>
      <Btn k="wide" disabled={!q.start || !q.end} onClick={() => save(q)}>Save</Btn>
      {me.quiet_start && <Btn k="q wide" onClick={() => save({ start: '', end: '' })}>Turn off</Btn>}
    </Sub>
  )
}

function NewAddress({ done }) {
  const { act, req, home, notify } = useApp()
  const [f, setF] = useState(null)
  const [busy, setBusy] = useState(false)
  const [q, setQ] = useState('')
  const [hits, setHits] = useState(null)   // null: nothing searched yet
  const [say, setSay] = useState('')
  const [gps, setGps] = useState(null)     // the exact point, only while the PIN and city still belong to it
  const last = useRef(''), turn = useRef(0)   // turn: a late answer about the place must not undo a newer choice
  // Search while typing, after a short rest
  useEffect(() => {
    const w = q.trim(); last.current = w
    if (w.length < 3) { setHits(null); return }
    const t = setTimeout(async () => {
      try { const r = await req('/api/places', { method: 'POST', body: JSON.stringify({ q: w }) }); if (last.current === w) { setHits(r.places); setSay('') } }
      catch (e) { if (last.current === w) { setHits(null); setSay(e.message) } }
    }, 450)
    return () => clearTimeout(t)
  }, [q])
  const fill = p => setF(o => ({ ...o, street: p.street || '', area: p.area, city: p.city, state: p.state, pin: p.pin }))
  const pick = p => { turn.current++; fill(p); setGps(null); setQ(''); setHits(null); setSay('Filled in below. Add your house number and check the rest.') }
  const here = () => {
    if (!navigator.geolocation) { setSay('This phone does not share its location. Please search instead.'); return }
    const mine = ++turn.current
    setSay('Finding where you are… If your browser asks, tap Allow.')
    navigator.geolocation.getCurrentPosition(async ({ coords: c }) => {
      try {
        const p = (await req('/api/places', { method: 'POST', body: JSON.stringify({ lat: c.latitude, lng: c.longitude }) })).places[0]
        if (mine !== turn.current) return
        if (!p) setSay('No address found here. Please search instead.')
        else {
          fill(p); const m = Math.round(c.accuracy), sure = m <= 100
          setGps(sure ? { lat: c.latitude, lng: c.longitude, pin: p.pin, city: p.city } : null)
          setSay(sure ? `Filled in below, exact to about ${m} metres. Add your house number and check the rest.`
            : `Your device knows only the rough place, about ${m < 1000 ? `${m} metres` : `${Math.round(m / 1000)} km`} around. Check every line below.`)
        }
      } catch (e) { setSay(e.message) }
    }, e => { if (mine === turn.current) setSay(e.code === 1 ? 'Location is blocked for this app. Allow it in your browser’s settings, or search instead.' : 'Could not find your location. Please search instead.') },
    { enableHighAccuracy: true, timeout: 15000, maximumAge: 60000 })
  }
  if (!f) return <Btn k="q wide" onClick={() => setF({ name: home.me.name, phone: '', flat: '', street: '', area: '', city: '', state: '', pin: '', kind: 'HOME' })}>Add a new address</Btn>
  const p = (k, label, more) => ({ label, value: f[k], onChange: e => setF({ ...f, [k]: e.target.value }), required: true, ...more })
  return (
    <form onSubmit={async e => {
      e.preventDefault(); setBusy(true)
      const r = await act('/api/swiggy/addresses', 'POST', { ...f, ...(gps && gps.pin === f.pin && gps.city === f.city ? { lat: gps.lat, lng: gps.lng } : {}) }); setBusy(false)
      if (r) { notify(r.picked ? 'Address added. Orders go there now.' : 'Address added. Now choose it under “Deliver to”.'); setF(null); done() }
    }}>
      <h3>New address</h3>
      <Btn k="q wide" onClick={here}>Use my current location</Btn>
      <Fld label="Or search" type="search" value={q} maxLength={100} placeholder="PIN code, area, street or city" autoComplete="off"
        onChange={e => setQ(e.target.value)} onKeyDown={e => { if (e.key === 'Enter') e.preventDefault() }} />
      {hits?.map(p => <button type="button" className="row" key={p.title} onClick={() => pick(p)}><div>{p.title}</div></button>)}
      <p className="dim" role="status">{hits ? hits.length ? `${hits.length} found. Tap yours.` : 'Nothing found. Try the PIN code, or type the address below.' : say}</p>
      <Fld {...p('name', 'Name', { minLength: 2, maxLength: 60, autoComplete: 'name' })} />
      <Fld {...p('phone', 'Mobile number', { type: 'tel', inputMode: 'tel', maxLength: 16, autoComplete: 'tel' })} />
      <Fld {...p('flat', 'House or flat number, floor', { maxLength: 80 })} />
      <Fld {...p('street', 'Building and street', { minLength: 2, maxLength: 120, autoComplete: 'street-address' })} />
      <Fld {...p('area', 'Area (if any)', { required: false, maxLength: 80 })} />
      <Fld {...p('city', 'City', { minLength: 2, maxLength: 60, autoComplete: 'address-level2' })} />
      <Fld {...p('state', 'State', { minLength: 2, maxLength: 60, autoComplete: 'address-level1' })} />
      <Fld {...p('pin', 'PIN code', { inputMode: 'numeric', pattern: '[1-9][0-9]{5}', title: '6 digits', maxLength: 6, autoComplete: 'postal-code' })} />
      <Fld {...p('kind', 'This is', { as: 'select' })}>{[['HOME', 'Home'], ['WORK', 'Work'], ['FRIENDS_AND_FAMILY', 'Friends and family'], ['OTHER', 'Other']].map(([k, l]) => <option key={k} value={k}>{l}</option>)}</Fld>
      <p className="dim">It is saved in your Swiggy account, so you see it in the Swiggy app too. Search data © <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">OpenStreetMap</a>, and India Post.</p>
      <button className="btn wide" disabled={busy}>{busy ? 'Saving…' : 'Save and deliver here'}</button>
      <Btn k="q wide" onClick={() => setF(null)}>Cancel</Btn>
    </form>
  )
}

function Swiggy({ sw, load }) {
  const { act } = useApp()
  const [d, again, err] = useLoad('/api/swiggy/addresses')
  const [limit, setLimit] = useState(sw.limit)
  const now = d?.addresses.find(a => a.id === sw.address_id)
  useEffect(() => { if (err) load() }, [err])   // Swiggy may have ended the connection: show Connect again
  return (
    <>
      {!d ? <Wait err={err} load={again} /> : !d.addresses.length ? <p className="note">Your Swiggy account has no address yet. Add one here.</p>
        : <Fld label="Deliver to" as="select" value={sw.address_id} onChange={async e => { if (await act('/api/swiggy', 'PUT', { address_id: e.target.value }, 'Saved')) load() }}>
          {!now && <option value="">Choose your address</option>}{d.addresses.map(a => <option key={a.id} value={a.id}>{a.label}: {a.line}</option>)}</Fld>}
      {d && <NewAddress done={() => { again(); load() }} />}
      <form onSubmit={async e => { e.preventDefault(); if (await act('/api/swiggy', 'PUT', { limit: Number(limit) }, 'Saved')) load() }}>
        <Fld label="Most it may spend in a day, ₹" type="number" inputMode="numeric" min={99} max={20000} required value={limit} onChange={e => setLimit(e.target.value)} />
        {Number(limit) !== sw.limit && <button className="btn wide">Save</button>}
      </form>
      <button type="button" className="link bad" onClick={async () => { if (confirm('Disconnect Swiggy? Harikson can’t order any more. Orders already placed still come.') && await act('/api/swiggy', 'DELETE', null, 'Disconnected')) load() }}>Disconnect Swiggy</button>
    </>
  )
}

export function Apps({ code, state }) {
  const { act, home, swap } = useApp()
  const [d, load, err] = useLoad('/api/apps')
  const once = useRef(false)
  useEffect(() => {
    if (!state || once.current) return
    once.current = true
    const sw = state.startsWith('sw.')
    if (code) act(sw ? '/api/swiggy/finish' : '/api/google/finish', 'POST', { code, state }, sw ? 'Swiggy is connected' : 'Google Calendar is connected').then(() => swap('apps')); else swap('apps')
  }, [])
  const g = d?.google, sw = d?.swiggy, kid = home.me.role === 'minor'
  if (state) return <Sub title="Connected apps"><p role="status">Connecting…</p></Sub>
  return (
    <Sub title="Connected apps">
      <p>You choose what Harikson can see. You can switch it off any time.</p>
      {!d ? <Wait err={err} load={load} /> : <>
        <Row title={<b>Google Calendar</b>} note={g.connected ? 'Connected. Your day is in Today.' : 'Event names, times and places. It can’t change anything.'}>{!g.ready ? <span className="dim">Coming later</span> : !g.connected && !kid && <Btn onClick={async () => { const r = await act('/api/google/start', 'POST'); if (r) location.href = r.url }}>Connect</Btn>}</Row>
        {g.connected && <><Sw label="Robot may read it to anyone who asks" note="Off: it asks for your PIN first. This phone always works." on={g.speak} set={async on => { await act('/api/google', 'PUT', { on }); load() }} />
          <button type="button" className="link bad" onClick={async () => { if (confirm('Disconnect Google Calendar? Harikson can’t read your events any more.') && await act('/api/google', 'DELETE', null, 'Disconnected')) load() }}>Disconnect</button></>}
        <Row title={<b>Swiggy Instamart</b>} note={sw.connected ? 'Connected. Say “order 2 packets of milk”.' : 'Order groceries, cash on delivery. It always asks you before it orders.'}>{!sw.ready ? <span className="dim">Coming later</span> : !sw.connected && !kid && <Btn onClick={async () => { const r = await act('/api/swiggy/start', 'POST'); if (r) location.href = r.url }}>Connect</Btn>}</Row>
        {sw.ready && sw.connected && <Swiggy sw={sw} load={load} />}
      </>}
      {[['Outlook Calendar', 'Event names and times'], ['Email', 'Forward a mail, and it becomes a reminder. It never sees the rest of your inbox.']].map(([t, n]) => <Row key={t} title={t} note={n}><span className="dim">Coming later</span></Row>)}
      <Btn k="q wide" to="support" p={{ kind: 'feedback' }}>Tell us which one you need</Btn>
    </Sub>
  )
}

// ---------- Plan ----------
const inr = n => `₹${Number(n).toLocaleString('en-IN', { maximumFractionDigits: 2 })}`
export function Plan() {
  const { req, token, notify } = useApp()
  const { b, form, setForm, busy, buy, invoice, err, load } = usePay({ req, token, notify })
  if (!b) return <Sub title="Plan and bills"><Wait err={err} load={load} /></Sub>
  const s = b.subscription, ok = /^(\+91)?[6-9]\d{9}$/.test(form.phone.replace(/\s/g, '')) && form.state, paid = b.payments.filter(p => p.status !== 'created')
  return (
    <Sub title="Plan and bills">
      <div className="note y"><b>{s.active ? (s.plan === 'credit' ? 'Harikson Plus, free days' : 'Harikson Plus') : 'Free plan'}</b><small>{s.active ? `Until ${date(s.until)}` : 'Prices include GST. Plans don’t renew by themselves.'}</small></div>
      {!b.enabled ? <p className="dim" style={{ marginTop: 12 }}>Paid plans are not open yet.</p> : <>
        <h3>{s.active ? 'Add more days' : 'Get Plus'}{b.mode === 'sandbox' && ' (test mode)'}</h3>
        <Fld label="Mobile number, for the payment" type="tel" autoComplete="tel" maxLength={14} value={form.phone} onChange={e => setForm({ ...form, phone: e.target.value })} />
        <Fld as="select" label="Your state, for GST" value={form.state} onChange={e => setForm({ ...form, state: e.target.value })}><option value="">Choose…</option>{b.states.map(x => <option key={x}>{x}</option>)}</Fld>
        {b.plans.map(p => <Row key={p.id} title={<b>{p.name}, {inr(p.price)}</b>} note={`${p.days} days`}><Btn disabled={!ok || !!busy} onClick={() => buy(p)}>{busy === p.id ? 'Opening…' : 'Pay'}</Btn></Row>)}
        <p className="dim">UPI, cards and net banking through Cashfree.</p></>}
      {paid.length > 0 && <><h3>Payments</h3>{paid.map(p => <Row key={p.order_id} title={`${p.plan_name}, ${inr(p.amount)}`} note={`${date(p.paid_at || p.created_at)}, ${p.status}`}>{p.invoice_no && <Btn k="q" onClick={() => invoice(p.order_id)}>Invoice</Btn>}</Row>)}</>}
    </Sub>
  )
}

// ---------- Help and feedback ----------
export function Support({ kind }) {
  const { act, devices, me } = useApp()
  const [d, load, err] = useLoad('/api/support')
  const [f, setF] = useState({ category: kind || (me.suspended ? 'appeal' : 'help'), subject: '', text: '', device_id: '' })
  const [reply, setReply] = useState({})
  const robot = ['robot', 'return'].includes(f.category), fb = f.category === 'feedback'
  return (
    <Sub title={kind === 'feedback' ? 'Send feedback' : 'Help'}>
      <form onSubmit={async e => { e.preventDefault(); if (await act('/api/support', 'POST', { ...f, device_id: robot ? f.device_id : '' }, fb ? 'Thank you. We read every one.' : 'Sent. The answer comes here.')) { setF({ ...f, subject: '', text: '' }); load() } }}>
        <Fld as="select" label="What is it about?" value={f.category} onChange={e => setF({ ...f, category: e.target.value })}>{Object.entries(KINDS).filter(([k]) => k !== 'report').map(([k, v]) => <option key={k} value={k}>{v}</option>)}</Fld>
        {robot && <Fld as="select" label="Which device" required={f.category === 'return'} value={f.device_id} onChange={e => setF({ ...f, device_id: e.target.value })}><option value="">Choose…</option>{devices.map(x => <option key={x.device_id} value={x.device_id}>{x.name}</option>)}</Fld>}
        <Fld as="textarea" label={fb ? 'What should we fix or add?' : 'What happened?'} rows={4} required minLength={3} maxLength={2000} value={f.text} onChange={e => setF({ ...f, text: e.target.value })} />
        <button className="btn wide" disabled={f.text.trim().length < 3}>Send</button>
        <p className="dim" style={{ marginTop: 10 }}>Never send a password or a PIN.</p>
      </form>
      <h3>My requests</h3>
      {!d ? <Wait err={err} load={load} /> : !d.tickets.length && <p className="dim">Nothing yet.</p>}
      {d?.tickets.map(t => <details key={t.id} open={t.status === 'answered'}><summary>{t.subject || KINDS[t.category]} ({STATUS[t.status].toLowerCase()})</summary>
        {t.rma_status && <p className="dim">Return: {t.rma_status}</p>}<Thread t={t} />
        <Fld as="textarea" label="Reply" rows={2} maxLength={2000} value={reply[t.id] || ''} onChange={e => setReply({ ...reply, [t.id]: e.target.value })} />
        <div className="links"><button type="button" className="link" disabled={!reply[t.id]?.trim()} onClick={async () => { if (await act(`/api/support/${t.id}/messages`, 'POST', { text: reply[t.id] }, 'Sent')) { setReply({ ...reply, [t.id]: '' }); load() } }}>Send reply</button>{t.status !== 'closed' && <button type="button" className="link" onClick={async () => { await act(`/api/support/${t.id}/close`); load() }}>Close it</button>}</div></details>)}
    </Sub>
  )
}

// ---------- My data ----------
export function Data() {
  const { req, act, me, reload, notify, signedIn, logout } = useApp()
  const [pw, setPw] = useState({ current: '', new: '' })
  const [del, setDel] = useState('')
  async function download() {
    try {
      const a = document.createElement('a')
      a.href = URL.createObjectURL(new Blob([JSON.stringify(await req('/api/tenant/export'), null, 2)], { type: 'application/json' }))
      a.download = 'harikson-my-data.json'; a.click()
    } catch (e) { notify(e.message) }
  }
  return (
    <Sub title="My data and security">
      <h3>Change password</h3>
      <form onSubmit={async e => { e.preventDefault(); const r = await act('/api/tenant/password', 'PUT', pw, 'Changed. Other phones are logged out.'); if (r) { signedIn(r.token); setPw({ current: '', new: '' }) } }}>
        <Fld label="Current password" type="password" autoComplete="current-password" value={pw.current} onChange={e => setPw({ ...pw, current: e.target.value })} /><Fld label="New password" type="password" autoComplete="new-password" minLength={8} note="At least 8 characters" value={pw.new} onChange={e => setPw({ ...pw, new: e.target.value })} />
        <button className="btn wide" disabled={!pw.current || pw.new.length < 8}>Change password</button></form>
      <h3>Blocked people</h3>
      {!me.blocked.length && <p className="dim">Nobody.</p>}
      {me.blocked.map(b => <Row key={b.tenant_id} title={b.name}><Btn k="q" onClick={async () => { await act(`/api/blocks/${b.tenant_id}`, 'DELETE'); reload() }}>Unblock</Btn></Row>)}
      <h3>My data</h3>
      <Btn k="q wide" onClick={download}>Download my data</Btn>
      <p className="dim" style={{ marginTop: 8 }}><a href="/privacy/" target="_blank" rel="noreferrer" style={{ color: 'inherit' }}>Privacy policy</a></p>
      <details><summary>Delete my account</summary>
        <p>This deletes your chats, memories, alarms, goals and lists, and removes your devices. It cannot be undone.</p>
        <form onSubmit={async e => { e.preventDefault(); if (confirm('Delete everything now? It cannot be undone.') && await act('/api/tenant', 'DELETE', { password: del }, 'Account deleted')) logout() }}><Fld label="Your password" type="password" autoComplete="current-password" value={del} onChange={e => setDel(e.target.value)} /><button className="btn r wide" disabled={!del}>Delete my account</button></form></details>
    </Sub>
  )
}
