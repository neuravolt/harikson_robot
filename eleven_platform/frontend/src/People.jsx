import { useEffect, useState } from 'react'
import { Bot, Btn, Chips, Fld, File_, Ic, Nav, Recorder, Rnd, Row, Seg, Share, Sub, Sw, Tiles, Top, Wait, Who, ago, date, report, useApp, useLoad } from './ui.jsx'
import { Scanner, canScan } from './Start.jsx'

const inviteUrl = c => `${location.origin}/app/?join=${c.invite_code}`
const admin = c => ['owner', 'admin'].includes(c.my_role)
const toTs = v => v ? Math.floor(new Date(v.length === 10 ? `${v}T09:00` : v).getTime() / 1000) : 0
const iso = n => { const d = new Date(Date.now() + n * 864e5); return new Date(d - d.getTimezoneOffset() * 6e4).toISOString().slice(0, 10) }
// The circle a screen is about, with a choice when there are more
function useCircle(cid, only) {
  const { circles } = useApp()
  const list = only ? circles.filter(only) : circles
  const [id, setId] = useState(cid || localStorage.getItem('circle') || '')
  return [list.find(c => c.id === id) || list[0], list.length > 1 && !cid ? <Chips label="Group" of={list.map(c => [c.id, c.name])} at={(list.find(c => c.id === id) || list[0]).id} set={v => { localStorage.setItem('circle', v); setId(v) }} /> : null]
}
const NoGroup = () => <><p>Make a group for your family, friends or batch first.</p><Btn k="wide" to="group">Make a group</Btn></>

// ---------- People: my phone book ----------
const online = p => p.robots.filter(r => r.online).length
const about = p => p.kind === 'home' ? 'At home' : p.kind === 'group' ? p.where.replace(/^f/, 'F') : !p.robots.length ? 'No robot to call yet' : !online(p) ? 'Offline' : `${p.robots.length} ${p.robots.length === 1 ? 'robot' : 'robots'}`
const useWave = () => { const { act, notify } = useApp(); return async p => { const r = await act('/api/wave', 'POST', { to: p.id }); if (r) notify(r.robot ? `${p.name}’s robot is waving` : `${p.name} will see your wave`) } }
function Person({ p, first, note = about(p) }) {
  const { go } = useApp()
  const wave = useWave()
  return (
    <div className={`row ${first ? 'first' : ''}`}><button type="button" className="person" onClick={() => go('contact', { id: p.id })}><Who name={p.name} /><span><b>{p.name}</b><small className={p.kind === 'added' && p.robots.length ? `dot ${online(p) ? 'on' : ''}` : ''}>{note}</small></span></button>
      {p.kind === 'home' ? <button type="button" className="btn q mini" aria-label={`Wave to ${p.name}`} onClick={() => wave(p)}><Ic n="wave" /></button>
        : p.kind === 'added' && !p.robots.length ? <button type="button" className="btn q mini" aria-label={`Message ${p.name}`} onClick={() => go('write', { to: `@${p.id}`, name: p.name })}><Ic n="voice" /></button>
        : <button type="button" className="btn mini" aria-label={`Call ${p.name}`} onClick={() => go('call', { to: `@${p.id}`, name: p.name })}><Ic n="call" /></button>}</div>
  )
}
export function People() {
  const { act, go, home, robots, robot } = useApp()
  const [d, load, err] = useLoad('/api/people', 15000)
  const [inbox] = useLoad('/api/messages', 15000)
  const [q, setQ] = useState('')
  const unheard = inbox?.messages.filter(m => !m.heard).length || 0
  const fits = n => n.toLowerCase().includes(q.trim().toLowerCase())
  const list = d?.people.filter(p => fits(p.name) || fits(p.real_name)) || []
  const mine = list.filter(p => p.kind === 'added'), house = list.filter(p => p.kind === 'home'), rest = list.filter(p => p.kind === 'group')
  const others = robots.filter(r => r.device_id !== robot?.device_id && fits(r.name)), noPhone = home.members.filter(m => !m.account_id && fits(m.name))
  return (
    <div className="scr" style={{ animation: 'none' }}>
      <Top title="People"><Rnd n="qr" label="My QR code" onClick={() => go('mycode')} /><Rnd n="plus" label="Add person" onClick={() => go('addperson')} /></Top>
      <div className="body">
        <input className="find" type="search" placeholder="Search" aria-label="Search people" value={q} onChange={e => setQ(e.target.value)} />
        {!d && <Wait err={err} load={load} />}
        {d?.asks.map(a => <button type="button" className="note y" style={{ display: 'flex', alignItems: 'center' }} key={a.id} onClick={() => go('ask', { id: a.id })}><span style={{ flex: 1 }}><b>{a.name} wants to connect</b><small>Tap to answer</small></span><Ic n="go" /></button>)}
        {mine.map((p, i) => <Person key={p.id} p={p} first={!i} />)}
        {d && !q && !mine.length && <><p className="dim" style={{ marginTop: 8 }}>Add family and friends who have a Harikson. Then your robots can call each other.</p><Btn k="wide" to="addperson">Add person</Btn></>}
        {d?.sent.filter(a => fits(a.name)).map(a => <Row key={a.id} title={<b>{a.name}</b>} note="Waiting for their yes"><button type="button" className="link" onClick={async () => { if (confirm(`Take back your request to ${a.name}?`) && await act(`/api/people/${a.id}`, 'DELETE')) load() }}>Cancel</button></Row>)}
        {house.length + others.length + noPhone.length > 0 && <><h3>At home</h3>
          {house.map((p, i) => <Person key={p.id} p={p} first={!i} note={{ owner: 'Owner', minor: 'Child' }[home.members.find(m => m.account_id === p.id)?.role] || 'At home'} />)}
          {others.map(r => <Row key={r.device_id} title={<b>{r.name}</b>} note={`Your robot${r.room ? `, ${r.room}` : ''}, ${r.online ? 'online' : 'offline'}`}>
            <button type="button" className="btn q mini" aria-label={`Send ${r.name} a message`} onClick={() => go('write', { to: r.name })}><Ic n="voice" /></button>
            <button type="button" className="btn mini" aria-label={`Call ${r.name}`} onClick={() => go('call', { to: r.name })}><Ic n="call" /></button></Row>)}
          {noPhone.map(m => <Row key={m.id} title={<b>{m.name}</b>} note="Uses the robot, no phone yet" />)}</>}
        {rest.length > 0 && <><h3>From your groups</h3>{rest.map((p, i) => <Person key={p.id} p={p} first={!i} />)}</>}
        {q && d && !(list.length + others.length + noPhone.length) && <p className="dim">Nobody by that name.</p>}
        {!q && <><h3>More</h3><Nav to="inbox" note={unheard ? `${unheard} new` : 'Voice and text, and missed calls'}>Messages and calls</Nav></>}
      </div>
    </div>
  )
}

const codeOf = t => { const m = t.match(/[?&]add=([^&]+)/); return (m ? decodeURIComponent(m[1]) : t).trim().toUpperCase() }
const invite = code => `Connect with me on Harikson, so our robots can call each other: ${location.origin}/app/?add=${code}`
const wa = (text, phone = '') => window.open(`https://wa.me/${phone}?text=${encodeURIComponent(text)}`, '_blank', 'noopener')
// 98765 43210 and 098765 43210 are Indian numbers; anything longer already has its country code
const intl = v => { const n = v.replace(/\D/g, '').replace(/^0+/, ''); return n.length === 10 ? `91${n}` : n }

export function AddPerson({ code: start = '' }) {
  const { req, go, swap, notify } = useApp()
  const [mine] = useLoad('/api/people/code')
  const [my] = useLoad('/api/phone')
  const [none, setNone] = useState('')
  const [code, setCode] = useState(codeOf(start))
  const [phone, setPhone] = useState('')
  const [msg, setMsg] = useState('')
  async function ask(text) {
    setMsg('')
    try { const r = await req('/api/people/ask', { method: 'POST', body: JSON.stringify({ code: codeOf(text) }) }); notify(r.connected ? `${r.name} is in your people now` : `Request sent to ${r.name}`); swap('people') } catch (e) { setCode(codeOf(text)); setMsg(e.message) }
  }
  const byPhone = my?.ready && my.phone
  async function find() {
    setNone('')
    try { const r = await req('/api/people/ask', { method: 'POST', body: JSON.stringify({ phone }) }); notify(r.connected ? `${r.name} is in your people now` : `Request sent to ${r.name}`); swap('people') } catch (e) { setNone(e.message) }
  }
  const invited = () => mine && wa(invite(mine.code), intl(phone))
  return (
    <Sub title="Add person">
      {start ? <p>Send a request to the person who shared this code. They tap Accept, and you can call each other.</p> : canScan ? <Scanner onHit={ask} label="Scan their QR" /> : <p>Point your phone’s own camera at their QR code. It brings you back here. Or type their code.</p>}
      <form onSubmit={e => { e.preventDefault(); ask(code) }}>
        <Fld label={start ? 'Their code' : 'Or type their code'} placeholder="RAHUL-K7M3" autoCapitalize="characters" autoComplete="off" maxLength={20} value={code} onChange={e => setCode(e.target.value)} />
        {msg && <div className="note" role="alert">{msg}</div>}
        <button className="btn wide" disabled={code.trim().length < 6}>Send request</button>
      </form>
      {!start && <><form onSubmit={e => { e.preventDefault(); byPhone ? find() : invited() }}>
        <Fld label="Or their mobile number" type="tel" placeholder="98765 43210" autoComplete="off" pattern="\+?[0-9 ]{10,16}" title="A mobile number, 10 digits or more" maxLength={17} note={byPhone ? 'If they are on Harikson, they get your request.' : 'Opens WhatsApp with your invite. We don’t keep the number.'} value={phone} onChange={e => { setPhone(e.target.value); setNone('') }} />
        {none && <div className="note" role="alert">{none}</div>}
        <button className="btn q wide" disabled={!mine || phone.replace(/\D/g, '').length < 10}>{byPhone ? 'Find on Harikson' : 'Invite on WhatsApp'}</button>
        {byPhone && none && <Btn k="wide" onClick={invited}>Invite on WhatsApp</Btn>}
        {my?.ready && !my.phone && <button type="button" className="link" onClick={() => go('phone')}>Add your own number to find people on Harikson by theirs</button>}
      </form>
      <button type="button" className="link mid" style={{ width: '100%', marginTop: 8 }} onClick={() => swap('mycode')}>Show my QR instead</button></>}
    </Sub>
  )
}

export function MyCode() {
  const { act, me, back } = useApp()
  const [d, load, err, setD] = useLoad('/api/people/code')
  return (
    <div className="full">
      <div className="mid"><h1>Connect with {me.owner_name.split(' ')[0]}</h1><p style={{ marginTop: 6 }}>Scan this in the Harikson app</p>
        {d ? <><img className="qr" alt={`QR code for ${d.code}`} src={`data:image/svg+xml,${encodeURIComponent(d.qr_svg)}`} /><p style={{ fontSize: 26, fontWeight: 700, letterSpacing: '.06em', marginTop: 16 }}>{d.code}</p><small>You still have to accept each person.</small></> : <Wait err={err} load={load} />}</div>
      <div>
        <Btn k="y wide" disabled={!d} onClick={() => wa(invite(d.code))}>Share on WhatsApp</Btn>
        <Btn k="o wide" disabled={!d} onClick={async () => { if (confirm('Make a new code? The old QR and code stop working. People you know stay.')) { const r = await act('/api/people/code', 'POST', null, 'New code ready'); if (r) setD(r) } }}>Make a new code</Btn>
        <button type="button" className="link" onClick={back}>Close</button>
      </div>
    </div>
  )
}

export function Ask({ id }) {
  const { act, reload, swap } = useApp()
  const [d, load, err] = useLoad('/api/people')
  const [name, setName] = useState(null)
  const a = d?.asks.find(x => x.id === id)
  if (!a) return <Sub title="Request">{d ? <p>This request is not there any more.</p> : <Wait err={err} load={load} />}</Sub>
  const end = async (...x) => { if (await act(...x)) { await reload(); swap('people') } }
  return (
    <Sub title="">
      <div className="mid" style={{ marginTop: 24 }}><Who name={a.name} /><h1>{a.name} wants to connect</h1><p style={{ marginTop: 8 }}>You can then call and message each other’s robots.</p></div>
      <form onSubmit={e => { e.preventDefault(); end(`/api/people/${id}/accept`, 'POST', { name: (name ?? a.name).trim() }, 'Connected') }}>
        <Fld label="Save as" maxLength={30} value={name ?? a.name} onChange={e => setName(e.target.value)} />
        <button className="btn wide">Accept</button>
      </form>
      <Btn k="q wide" onClick={() => end(`/api/people/${id}`, 'DELETE')}>Not now</Btn>
      <button type="button" className="link bad mid" style={{ width: '100%', marginTop: 8 }} onClick={() => confirm(`Block ${a.name}? They can’t ask, call or write to you.`) && end('/api/blocks', 'POST', { tenant_id: id }, 'Blocked. You can undo it in Profile, My data.')}>Block</button>
    </Sub>
  )
}

// ---------- One person ----------
function usePerson(id) {
  const [d, load, err] = useLoad('/api/people', 15000)
  const p = d?.people.find(x => x.id === id)
  return [p, !p && <Sub title="Person">{d ? <p>This person is not in your people, groups or home any more.</p> : <Wait err={err} load={load} />}</Sub>]
}
export function Contact({ id }) {
  const { act, go } = useApp()
  const wave = useWave()
  const [p, none] = usePerson(id)
  if (!p) return none
  const to = `@${id}`, many = p.robots.length > 1
  return (
    <Sub title={p.name}>
      <div className="mid"><Who name={p.name} />{p.name !== p.real_name && <small>They call themselves {p.real_name}</small>}{p.kind === 'group' && <small>{about(p)}</small>}</div>
      {(p.kind === 'group' || p.robots.length > 0) && <Btn k="wide" to="call" p={{ to, name: p.name }}><Ic n="call" />{many ? 'Call all robots' : `Call ${p.name}`}</Btn>}
      {p.robots.length > 0 && <><h3>Their robots</h3>{p.robots.map(r => <Row key={r.ref} title={<b>{r.name}</b>} note={<span className={`dot ${r.online ? 'on' : ''}`}>{[r.room, !r.online && 'offline'].filter(Boolean).join(', ') || 'Online'}</span>}>
        <button type="button" className="btn mini" aria-label={`Call ${r.name}`} onClick={() => go('call', { to: `${to}#${r.ref}`, name: `${p.name}, ${r.room || r.name}` })}><Ic n="call" /></button></Row>)}</>}
      <Tiles of={[['voice', 'Message', 'write', { to, name: p.name }], ['wave', 'Wave', () => wave(p)]]} />
      {p.kind === 'group' && <Btn k="q wide" style={{ marginBottom: 16 }} onClick={() => act('/api/people/ask', 'POST', { to: id }, `Request sent to ${p.name}`)}>Add to my people</Btn>}
      <Nav to="saveas" p={{ id }} note={p.phone || 'Only you see these'}>Name and mobile number</Nav>
    </Sub>
  )
}

export function SaveAs({ id }) {
  const [p, none] = usePerson(id)
  return p ? <SaveForm key={id} p={p} /> : none
}
function SaveForm({ p }) {
  const { act, reload, back, swap } = useApp()
  const [name, setName] = useState(p.name)
  const [phone, setPhone] = useState(p.phone)
  const save = async (v, done) => { if (await act(`/api/contacts/${p.id}`, 'PUT', { name: v === p.real_name ? '' : v, phone: phone.trim() }, done)) { await reload(); back() } }
  const end = async (...x) => { if (await act(...x)) { await reload(); swap('people') } }
  return (
    <Sub title={p.name}>
      <form onSubmit={e => { e.preventDefault(); save(name.trim(), 'Saved') }}>
        <Fld label="Save as" required minLength={2} maxLength={30} placeholder="Maa" value={name} onChange={e => setName(e.target.value)} />
        <Fld label="Mobile number" type="tel" placeholder="98765 43210" autoComplete="off" pattern="\+?[0-9 ]{8,16}" title="Digits only, 8 or more" maxLength={17} value={phone} onChange={e => setPhone(e.target.value)} />
        <button className="btn wide" disabled={name.trim() === p.name && phone.trim() === p.phone}>Save</button>
      </form>
      {p.phone && <a className="btn q wide" href={`tel:${p.phone.replace(/ /g, '')}`}>Call this number</a>}
      {p.name !== p.real_name && <Btn k="q wide" onClick={() => save('', 'Their own name is back')}>Use their own name, {p.real_name}</Btn>}
      <p className="note" style={{ marginTop: 16 }}>Only you see this name and number. Say “Call {name.trim() || p.name}” and your robot knows who you mean.</p>
      {p.kind !== 'home' && <div className="links" style={{ marginTop: 10 }}>
        {p.kind === 'added' && <button type="button" className="link bad" onClick={() => confirm(`Remove ${p.name}? You can’t call each other’s robots any more, unless you share a group.`) && end(`/api/people/${p.id}`, 'DELETE', null, 'Removed')}>Remove person</button>}
        <button type="button" className="link bad" onClick={() => confirm(`Block ${p.name}? No messages or calls either way.`) && end('/api/blocks', 'POST', { tenant_id: p.id }, 'Blocked. You can undo it in Profile, My data.')}>Block</button></div>}
    </Sub>
  )
}

// ---------- Groups ----------
export function Groups() {
  const { go, circles } = useApp()
  return (
    <div className="scr" style={{ animation: 'none' }}>
      <Top title="Groups"><Rnd n="plus" label="New group" onClick={() => go('group')} /></Top>
      <div className="body">
        {!circles.length && <p className="dim">A group shares memories, votes and messages. Make one for your family, friends or batch.</p>}
        {circles.map((c, i) => <button type="button" className={`row ${i ? '' : 'first'}`} key={c.id} onClick={() => go('circle', { cid: c.id })}><Who name={c.name} /><div><b>{c.name}</b><small>{c.suspended ? 'Paused' : `${c.members.length} ${c.members.length === 1 ? 'person' : 'people'}${c.muted ? ', muted' : ''}`}</small></div><Ic n="go" /></button>)}
        {!circles.length && <Btn k="wide" to="group">Make a group</Btn>}
        <Btn k="q wide" to="joincircle">Join with a code</Btn>
      </div>
    </div>
  )
}

export function Circle({ cid }) {
  const { circles, me, go, notify } = useApp()
  const c = circles.find(x => x.id === cid)
  const [all, setAll] = useState(false)
  if (!c) return <Sub title="Group"><p>You are not in this group any more.</p></Sub>
  const people = c.members.filter(m => m.tenant_id !== me.tenant_id && !me.blocked.some(b => b.tenant_id === m.tenant_id))
  return (
    <Sub title={c.name} extra={<Rnd n="dots" label="Group settings" onClick={() => go('group', { cid })} />}>
      <p className="dim">{c.members.length} {c.members.length === 1 ? 'person' : 'people'}</p>
      {!!c.suspended && <div className="note" role="status">This group is paused while support looks at a report.{admin(c) && <> <Btn k="q" to="support" p={{ kind: 'appeal' }}>Appeal</Btn></>}</div>}
      <Tiles of={[['photo', 'Memories', 'memories', { cid }], c.kind === 'graduation' && ['cap', 'Batch page', 'batch', { cid }], ['vote', 'Reunion and polls', 'reunion', { cid }],
        people.length > 0 && ['voice', 'Message all', 'write', { to: c.name }], people.length > 0 && ['call', 'Call all', 'call', { to: c.name }]]} />
      {(all ? people : people.slice(0, 6)).map((m, i) => <Person key={m.tenant_id} first={!i} p={{ id: m.tenant_id, name: m.name, kind: 'group' }} note={m.name !== m.real_name ? m.real_name : { owner: 'Made this group', admin: 'Admin' }[m.role] || 'Member'} />)}
      {!all && people.length > 6 && <button type="button" className="row" onClick={() => setAll(true)}><div>All {people.length} people</div><Ic n="go" /></button>}
      {!people.length && <p className="dim">Nobody else is here yet. Send them the invite.</p>}
      {c.invite_code && <Btn k="q wide" onClick={() => Share(`Join ${c.name} on Harikson`, inviteUrl(c), notify)}>Invite someone</Btn>}
    </Sub>
  )
}

// ---------- Make or change a group ----------
export function Group({ cid }) {
  const { act, circles, me, robots, reload, notify, back, go: nav } = useApp()
  const c = circles.find(x => x.id === cid)
  const [f, setF] = useState({ name: '', kind: 'friends', college: '', batch: '', grad_year: '' })
  const go = async (path, method, body, done) => { const r = await act(`/api/circles${path}`, method, body, done); if (r) await reload(); return r }
  if (!cid) return (
    <Sub title="New group">
      <form onSubmit={async e => { e.preventDefault(); if (await go('', 'POST', { ...f, name: f.name.trim(), grad_year: Number(f.grad_year) || 0 }, 'Group made. Now invite people.')) back() }}>
        <Seg label="Kind" of={[['friends', 'Family or friends'], ['graduation', 'College batch']]} at={f.kind} set={kind => setF({ ...f, kind })} />
        <Fld label="Group name" required maxLength={60} placeholder={f.kind === 'friends' ? 'Family' : 'College gang'} value={f.name} onChange={e => setF({ ...f, name: e.target.value })} />
        {f.kind === 'graduation' && <><Fld label="College" maxLength={120} value={f.college} onChange={e => setF({ ...f, college: e.target.value })} /><div className="two"><Fld label="Course or batch" maxLength={60} value={f.batch} onChange={e => setF({ ...f, batch: e.target.value })} /><Fld label="Year" type="number" min="1950" max="2100" value={f.grad_year} onChange={e => setF({ ...f, grad_year: e.target.value })} /></div></>}
        <button className="btn wide" disabled={!f.name.trim()}>Make group</button>
      </form>
    </Sub>
  )
  if (!c) return <Sub title="Group"><p>You are not in this group any more.</p></Sub>
  return (
    <Sub title={c.name}>
      {c.invite_code && <div className="note">Invite code <b>{c.invite_code}</b><div className="links"><button type="button" className="link" onClick={() => Share(`Join ${c.name} on Harikson`, inviteUrl(c), notify)}>Send the link</button><button type="button" className="link" onClick={() => confirm('Make a new code? The old link stops working.') && go(`/${cid}/code`, 'POST')}>New code</button></div></div>}
      <Sw label="Mute" note="Messages wait in the app, the robot stays quiet" on={c.muted} set={muted => go(`/${cid}/me`, 'PUT', { muted })} />
      {robots.length > 1 && <Fld as="select" label="Which robot speaks these messages" value={c.device_id || ''} onChange={e => go(`/${cid}/me`, 'PUT', { device_id: e.target.value })}><option value="">Any of my robots</option>{robots.map(r => <option key={r.device_id} value={r.device_id}>{r.name}</option>)}</Fld>}
      <h3>{c.members.length} people</h3>
      {c.members.map(m => {
        const low = m.tenant_id !== me.tenant_id && (c.my_role === 'owner' || (c.my_role === 'admin' && m.role === 'member'))
        const blocked = me.blocked.some(b => b.tenant_id === m.tenant_id)
        return <div className="row" key={m.tenant_id}><Who name={m.name} /><div><b>{m.name}</b>{m.tenant_id === me.tenant_id && ' (you)'}<small>{m.role === 'member' ? '' : m.role === 'owner' ? 'Made this group' : 'Admin'}</small>
          {m.tenant_id !== me.tenant_id && <div className="links">
            <button type="button" className="link" onClick={() => nav('saveas', { id: m.tenant_id })}>Save as</button>
            {c.my_role === 'owner' && <button type="button" className="link" onClick={() => go(`/${cid}/members/${m.tenant_id}`, 'PUT', { role: m.role === 'admin' ? 'member' : 'admin' })}>{m.role === 'admin' ? 'Remove as admin' : 'Make admin'}</button>}
            {low && <button type="button" className="link bad" onClick={() => confirm(`Remove ${m.name} from ${c.name}?`) && go(`/${cid}/members/${m.tenant_id}`, 'DELETE')}>Remove</button>}
            {!blocked && <button type="button" className="link bad" onClick={async () => { if (confirm(`Block ${m.name}? No messages or calls either way.`) && await act('/api/blocks', 'POST', { tenant_id: m.tenant_id }, 'Blocked. You can undo it in Profile, My data.')) reload() }}>Block</button>}</div>}</div></div>
      })}
      <h3>Leave</h3>
      <div className="links">
        {(c.my_role !== 'owner' || c.members.length > 1) && <button type="button" className="link bad" onClick={async () => { if (confirm(c.my_role === 'owner' ? 'Leave? Another member becomes the owner.' : `Leave ${c.name}?`) && await go(`/${cid}/me`, 'DELETE')) nav('groups') }}>Leave this group</button>}
        {c.my_role === 'owner' ? <button type="button" className="link bad" onClick={async () => { if (confirm(`Delete ${c.name} and its memories for everyone? This cannot be undone.`) && await go(`/${cid}`, 'DELETE')) nav('groups') }}>Delete for everyone</button>
          : <button type="button" className="link" onClick={() => report(act, { circle_id: cid })}>Report</button>}
      </div>
    </Sub>
  )
}

// ---------- Call ----------
export function Call({ to, name = to }) {
  const { act, robots, robot, live, back, swap } = useApp()
  const on = robot?.online ? robot : robots.find(r => r.online)
  const [st, setSt] = useState('')     // '' | asking | calling | what went wrong
  const [seen, setSeen] = useState(false)
  const c = live.find(x => x.mine.some(m => m.device_id === on?.device_id))
  const m = c?.mine.find(x => x.device_id === on?.device_id)
  useEffect(() => { if (c) setSeen(true) }, [!!c])
  useEffect(() => { if (st !== 'calling' || seen) return; const t = setTimeout(() => setSt('The call did not start'), 12000); return () => clearTimeout(t) }, [st, seen])
  const [, tick] = useState(0)
  useEffect(() => { if (c?.state !== 'active') return; const t = setInterval(() => tick(n => n + 1), 1000); return () => clearInterval(t) }, [c?.state])
  const s = c?.answered_at ? Math.max(0, Math.floor(Date.now() / 1000 - c.answered_at)) : 0
  const over = seen && !c
  const line = !on ? '' : c ? (c.state === 'active' ? `Connected, ${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}` : `Their robot is ringing. Speak near ${on.name}.`) : over ? 'Call ended' : st === 'calling' ? 'Starting…' : st && st !== 'asking' ? st : `${on.name} will call ${name}’s robot. You talk through ${on.name}, so be near it.`
  return (
    <div className="full" style={{ textAlign: 'center' }}>
      <div style={{ paddingTop: 24 }}><h1 style={{ fontSize: 32 }}>{c?.peer || name}</h1><p role="status" style={{ marginTop: 8 }}>{on ? line : robot ? `${robot.name} is offline, so it can’t call now.` : 'Calls go from your robot to theirs. You don’t have a robot yet.'}</p>
        {c?.state === 'active' && c.people.length > 2 && <small>With {c.people.join(', ')}</small>}</div>
      <div className={`ring ${c?.state === 'ringing' || st === 'calling' ? 'on' : ''}`} aria-hidden="true">{name?.[0]?.toUpperCase()}</div>
      <div>
        {on && !c && !over && st !== 'calling' && <Btn k="y wide" onClick={async () => { setSt('calling'); const r = await act('/api/calls', 'POST', { device_id: on.device_id, to }); if (!r) setSt(''); else if (!r.ok) setSt(r.say) }}>Call {name}</Btn>}
        {c?.state === 'active' && <Btn k="o wide" onClick={() => act(`/api/calls/${c.id}/${m.muted ? 'unmute' : 'mute'}`, 'POST', { device_id: m.device_id })}>{m.muted ? 'Unmute' : 'Mute'}</Btn>}
        {c && <Btn k="r wide" onClick={() => act(`/api/calls/${c.id}/end`, 'POST', { device_id: m.device_id })}>End call</Btn>}
        {!c && <Btn k="o wide" onClick={() => swap('write', { to, name })}>Send a voice message instead</Btn>}
        {!c && <button type="button" className="link" onClick={back}>Close</button>}
      </div>
    </div>
  )
}

// ---------- Messages ----------
export function Write({ to, name = to }) {
  const { act, req, notify, back } = useApp()
  const [text, setText] = useState('')
  const [when, setWhen] = useState('')
  const [file, setFile] = useState(null)
  const [url, setUrl] = useState('')
  useEffect(() => { if (!file) return; const u = URL.createObjectURL(file); setUrl(u); return () => { URL.revokeObjectURL(u); setUrl('') } }, [file])
  return (
    <Sub title={`Message ${name}`}>
      <p className="dim">Their robot tells them, and it stays in the app.</p>
      <h3>Your voice</h3>
      {file ? <>{url && <audio src={url} controls />}<Btn k="wide" onClick={async () => { try { const r = await req(`/api/messages/voice?to=${encodeURIComponent(to)}`, { method: 'POST', body: file, headers: { 'Content-Type': file.type } }); notify(r.detail || 'Sent'); back() } catch (e) { notify(e.message) } }}>Send my voice</Btn><Btn k="q wide" onClick={() => setFile(null)}>Record again</Btn></> : <Recorder label="Record" k="wide" onDone={setFile} />}
      <h3>Or type</h3>
      <form onSubmit={async e => { e.preventDefault(); const r = await act('/api/messages', 'POST', { to, text: text.trim(), deliver_at: toTs(when) }); if (r) { notify(r.detail || 'Sent'); back() } }}>
        <Fld label="Message" as="textarea" rows={3} maxLength={300} value={text} onChange={e => setText(e.target.value)} />
        <details><summary>Send it later</summary><Fld label="Day and time" type="datetime-local" value={when} onChange={e => setWhen(e.target.value)} /></details>
        <button className="btn wide" disabled={!text.trim()}>{when ? 'Send later' : 'Send'}</button>
      </form>
    </Sub>
  )
}

const CALLED = { missed: 'Missed', declined: 'Declined', 'no answer': 'No answer' }
export function Inbox() {
  const { act, me, reload, go } = useApp()
  const [d, load, err] = useLoad('/api/messages', 15000)
  const [calls, loadCalls] = useLoad('/api/calls')
  const [sch, loadSch] = useLoad('/api/messages/scheduled')
  const [note, setNote] = useState(me.away_note || '')
  const do_ = async (...a) => { const r = await act(...a); load(); return r }
  const away = async on => { if (await act('/api/tenant/away', 'PUT', { on, note: on ? note : '' }, on ? 'Away. Messages wait here.' : 'Welcome back')) reload() }
  return (
    <Sub title="Messages" extra={d?.messages.some(m => !m.heard) && <button type="button" className="link" onClick={() => do_('/api/messages/read')}>Mark all read</button>}>
      {!d ? <Wait err={err} load={load} /> : !d.messages.length && <p className="dim">No messages yet.</p>}
      {d?.messages.map((m, i) => (
        <div className={`row ${i ? '' : 'first'}`} key={m.id} style={{ alignItems: 'start' }}><Who name={m.from_name} /><div>
          <b>{m.from_name}</b>{!m.heard && ' (new)'}<small>{[m.circle_name, m.urgent ? 'Urgent' : '', ago(m.created_at)].filter(Boolean).join(', ')}</small>
          {m.summary && <div><b>{m.summary}</b></div>}<div>{m.text}</div>
          {!!m.voice && <File_ path={`/api/messages/${m.id}/audio`} kind="voice" label="Play voice" gone="This recording has expired. The text stays." />}
          <div className="links">
            {!!m.from_other && <button type="button" className="link" onClick={() => go('write', { to: `@${m.from_tenant}`, name: m.from_name })}>Reply</button>}
            <button type="button" className="link" onClick={() => act(`/api/messages/${m.id}/remind`, 'POST', { minutes: 60 }, 'I’ll remind you in 1 hour')}>Remind me</button>
            {!!m.from_other && <button type="button" className="link" onClick={() => report(act, { message_id: m.id })}>Report</button>}
            <button type="button" className="link bad" onClick={() => do_(`/api/messages/${m.id}`, 'DELETE')}>Delete</button></div></div></div>
      ))}
      {sch?.scheduled.length > 0 && <><h3>Waiting to be sent</h3>{sch.scheduled.map(s => <Row key={s.id} title={s.text} note={`${date(s.deliver_at)}, ${new Date(s.deliver_at * 1000).toLocaleTimeString('en-IN', { hour: 'numeric', minute: '2-digit' })}`}><button type="button" className="link bad" onClick={async () => { if (confirm('Cancel this message?')) { await act(`/api/messages/scheduled/${s.id}`, 'DELETE'); loadSch() } }}>Cancel</button></Row>)}</>}
      {calls?.history.length > 0 && <><h3>Calls</h3>{calls.history.slice(0, 15).map(h => <Row key={h.id} title={h.peer} note={`${h.direction === 'out' ? 'You called' : 'Called you'}, ${ago(h.started_at)}`}><span className="dim">{h.result === 'answered' ? `${Math.floor(h.seconds / 60)}:${String(h.seconds % 60).padStart(2, '0')}` : CALLED[h.result] || h.result}</span></Row>)}</>}
      <h3>When people call or write</h3>
      {calls && <Fld as="select" label="Calls from other people" value={calls.mode} onChange={async e => { await act('/api/tenant/calls', 'PUT', { mode: e.target.value }, 'Saved'); loadCalls() }}><option value="receptionist">Ring, then take a message</option><option value="ring">Only ring</option><option value="off">Don’t take calls</option></Fld>}
      <Fld label="I’m away: note for people who write" maxLength={120} placeholder="Back at 6" value={note} onChange={e => setNote(e.target.value)} />
      <Btn k="q wide" onClick={() => away(true)}>{me.away ? 'Change the note' : 'I’m away, hold my messages'}</Btn>
      {!!me.away && <Btn k="wide" onClick={() => { away(false); setNote('') }}>I’m back</Btn>}
    </Sub>
  )
}

// ---------- Memories ----------
export function Memories({ cid }) {
  const { go, token, notify } = useApp()
  const [c, pick] = useCircle(cid)
  const [kind, setKind] = useState('all')
  const [view, setView] = useState('')   // '' | archived | deleted
  const [v, load, err] = useLoad(c ? `/api/circles/${c.id}/vault?deleted=${view === 'deleted'}` : '')
  if (!c) return <Sub title="Memories"><NoGroup /></Sub>
  const items = (v?.items || []).filter(i => (view === 'deleted' || (view === 'archived') === !!i.archived) && (kind === 'all' || i.kind === kind || (kind === 'photo' && i.kind === 'video')))
  const months = Object.entries(items.reduce((g, i) => { const k = new Date(i.taken_at * 1000).toLocaleDateString('en-IN', { month: 'long', year: 'numeric' }); (g[k] ||= []).push(i); return g }, {}))
  const open = i => go('memory', { cid: c.id, id: i.id, deleted: view === 'deleted' })
  async function zip() {
    notify('Getting your memories ready…')
    const r = await fetch(`/api/circles/${c.id}/vault/export`, { headers: { Authorization: `Bearer ${token}` } }).catch(() => null)
    if (!r?.ok) return notify('The download did not work. Try again.')
    const a = document.createElement('a'); a.href = URL.createObjectURL(await r.blob()); a.download = `${c.name}_memories.zip`; a.click()
  }
  return (
    <Sub title="Memories" extra={<button type="button" className="rnd" onClick={() => go('addmemory', { cid: c.id })} aria-label="Add memory"><Ic n="plus" /></button>}>
      {pick}
      <p className="dim">{view === 'deleted' ? 'Deleted memories stay here for 30 days' : view === 'archived' ? 'Put away, not deleted' : `${c.name}, shared by ${c.members.length} ${c.members.length === 1 ? 'person' : 'people'}`}</p>
      <Chips label="Show" of={[['all', 'All'], ['photo', 'Photos'], ['voice', 'Voices'], ['note', 'Notes']]} at={kind} set={setKind} />
      {!v && <Wait err={err} load={load} />}
      {v && !items.length && <p className="dim">{view ? 'Nothing here.' : 'No memories yet. Add the first one with +.'}</p>}
      {months.map(([m, list]) => {
        const pics = list.filter(i => ['photo', 'video'].includes(i.kind) && !i.locked)
        return <section key={m}><h3>{m}</h3>
          {pics.length > 0 && <div className="pics">{pics.map(i => <button type="button" key={i.id} onClick={() => open(i)} aria-label={`${i.kind === 'photo' ? 'Photo' : 'Video'} from ${i.by_name}${i.caption ? `: ${i.caption}` : ''}`}>{i.kind === 'photo' && view !== 'deleted' ? <File_ path={`/api/vault/${i.id}/file`} kind="photo" auto /> : <Ic n={i.kind === 'photo' ? 'today' : 'play'} />}</button>)}</div>}
          {list.filter(i => !pics.includes(i)).map(i => <button type="button" className="row" key={i.id} onClick={() => open(i)}><Who name={i.by_name} /><div>{i.locked ? `Sealed by ${i.by_name}` : i.kind === 'note' ? `“${i.caption.slice(0, 80)}${i.caption.length > 80 ? '…' : ''}”` : i.caption || 'Voice note'}<small>{i.locked ? `Opens on ${date(i.unlock_at)}` : `${i.kind === 'note' ? 'Note' : 'Voice'} from ${i.by_name}${i.comments.length ? `, ${i.comments.length} comment${i.comments.length > 1 ? 's' : ''}` : ''}`}</small></div><Ic n={i.locked ? 'lock' : 'go'} /></button>)}
        </section>
      })}
      {!view && items.length > 1 && <Btn k="q wide" to="talk" p={{ ask: `Tell me the story of ${c.name}` }}>Tell our story</Btn>}
      <div className="links" style={{ marginTop: 10 }}>
        {view ? <button type="button" className="link" onClick={() => setView('')}>Back to all memories</button> : <><button type="button" className="link" onClick={() => setView('archived')}>Put away</button><button type="button" className="link" onClick={() => setView('deleted')}>Deleted</button><button type="button" className="link" onClick={zip}>Download all</button></>}
      </div>
      {v && <p className="dim">{Math.round(v.used / 1048576)} of {Math.round(v.quota / 1048576)} MB used</p>}
    </Sub>
  )
}

export function Memory({ cid, id, deleted }) {
  const { act, circles, me, robot, notify, back } = useApp()
  const c = circles.find(x => x.id === cid)
  const [v, load, err] = useLoad(c ? `/api/circles/${cid}/vault?deleted=${!!deleted}` : '')
  const [text, setText] = useState('')
  const it = v?.items.find(x => x.id === id)
  if (!c || (v && !it)) return <Sub title="Memory"><p>This memory is not here any more, or you are not in its group.</p></Sub>
  if (!it) return <Sub title="Memory"><Wait err={err} load={load} /></Sub>
  const mine = it.tenant_id === me.tenant_id || admin(c)
  const do_ = async (path, method, body, done) => { const r = await act(`/api/vault/${id}${path}`, method, body, done); if (r) await load(); return r }
  if (it.locked && it.tenant_id !== me.tenant_id) return <Sub title="Sealed"><p style={{ marginTop: 12 }}>{it.by_name} sealed this memory. It opens on {date(it.unlock_at)}.</p></Sub>
  return (
    <Sub title={it.by_name}>
      <p className="dim">{date(it.taken_at)}, {c.name}{it.locked ? `. Sealed until ${date(it.unlock_at)}; only you see it.` : ''}</p>
      {it.kind !== 'note' && !deleted && <div className="big" style={{ marginTop: 10 }}><File_ path={`/api/vault/${id}/file`} kind={it.kind} alt={it.caption || 'Photo'} auto={it.kind === 'photo'} label={it.kind === 'video' ? 'Play video' : 'Play voice note'} /></div>}
      {it.caption && <p style={{ marginTop: 12, whiteSpace: 'pre-wrap', fontSize: it.kind === 'note' ? 20 : undefined }}>{it.caption}</p>}
      {deleted ? (it.removed ? <p className="note">Support removed this after a report.</p> : mine && <Btn k="wide" onClick={async () => { if (await act(`/api/vault/${id}/restore`, 'POST', null, 'It’s back')) back() }}>Bring it back</Btn>) : !it.locked && <>
        <div className="chips" role="group" aria-label="React" style={{ marginTop: 12 }}>{v.reactions.map(e => <button type="button" key={e} aria-label={`${e} ${it.reactions[e] || 0}`} aria-pressed={it.my_reaction === e} onClick={() => do_('/reaction', 'PUT', { emoji: it.my_reaction === e ? '' : e })}>{e} {it.reactions[e] || ''}</button>)}</div>
        {it.comments.map(x => <Row key={x.id} title={<><b>{x.by_name}</b> {x.text}</>} note={ago(x.created_at)}>{(x.tenant_id === me.tenant_id || admin(c)) && <button type="button" className="rnd" aria-label="Delete comment" onClick={() => do_(`/comments/${x.id}`, 'DELETE')}><Ic n="close" /></button>}</Row>)}
        <form onSubmit={async e => { e.preventDefault(); if (await do_('/comments', 'POST', { text: text.trim() })) setText('') }}><Fld label="Say something" maxLength={300} value={text} onChange={e => setText(e.target.value)} /><button className="btn q wide" disabled={!text.trim()}>Comment</button></form>
      </>}
      {!deleted && <div className="links" style={{ marginTop: 10 }}>
        {robot?.online && !it.locked && <button type="button" className="link" onClick={() => act(`/api/vault/${id}/play`, 'POST', { device_id: robot.device_id }, `Playing on ${robot.name}`)}>{it.kind === 'voice' ? 'Play on the robot' : 'Tell it on the robot'}</button>}
        <button type="button" className="link" onClick={() => Share('A memory on Harikson', `${location.origin}/app/?memory=${cid}.${id}`, notify)}>Send link</button>
        {mine && <button type="button" className="link" onClick={() => { const caption = prompt('Change the words', it.caption); if (caption !== null) do_('', 'PUT', { caption }) }}>Edit words</button>}
        {mine && !it.locked && <button type="button" className="link" onClick={() => do_('', 'PUT', { archived: !it.archived }, it.archived ? 'Back with the others' : 'Put away')}>{it.archived ? 'Show again' : 'Put away'}</button>}
        {it.tenant_id !== me.tenant_id && <button type="button" className="link" onClick={() => report(act, { item_id: id })}>Report</button>}
        {mine && <button type="button" className="link bad" onClick={async () => { if (confirm('Delete? You can bring it back for 30 days.') && await act(`/api/vault/${id}`, 'DELETE')) back() }}>Delete</button>}
      </div>}
    </Sub>
  )
}

export function AddMemory({ cid }) {
  const { req, notify, back } = useApp()
  const [c, pick] = useCircle(cid)
  const [kind, setKind] = useState('photo')
  const [file, setFile] = useState(null)
  const [url, setUrl] = useState('')
  const [f, setF] = useState({ caption: '', taken: '', unlock: '' })
  const [open, setOpen] = useState('now')
  const [busy, setBusy] = useState(false)
  useEffect(() => { if (!file) return; const u = URL.createObjectURL(file); setUrl(u); return () => { URL.revokeObjectURL(u); setUrl('') } }, [file])
  if (!c) return <Sub title="Add memory"><NoGroup /></Sub>
  const note = kind === 'note'
  async function save(e) {
    e.preventDefault(); setBusy(true)
    const q = new URLSearchParams({ kind: note ? 'note' : file.type.startsWith('image/') ? 'photo' : file.type.startsWith('video/') && kind === 'photo' ? 'video' : 'voice', caption: f.caption, taken_at: toTs(f.taken), unlock_at: open === 'now' ? 0 : toTs(f.unlock) })
    try { await req(`/api/vault/upload/${c.id}?${q}`, { method: 'POST', body: note ? '' : file, headers: { 'Content-Type': note ? 'text/plain' : file.type } }); notify(open === 'now' ? 'Added' : 'Sealed'); back() } catch (x) { notify(x.message) }
    setBusy(false)
  }
  return (
    <Sub title="Add memory">
      <form onSubmit={save}>
        <Seg label="Kind" of={[['photo', 'Photo'], ['voice', 'Voice'], ['note', 'Note']]} at={kind} set={k => { setKind(k); setFile(null) }} />
        {kind === 'photo' && <><label className="dim">Photo or video, up to 50 MB<input type="file" accept="image/*,video/*" onChange={e => setFile(e.target.files[0] || null)} /></label>{url && <div className="big" style={{ marginTop: 10 }}>{file.type.startsWith('video/') ? <video src={url} controls /> : <img src={url} alt="The photo you chose" style={{ maxHeight: 260, objectFit: 'cover' }} />}</div>}</>}
        {kind === 'voice' && (file && url ? <><audio src={url} controls /><Btn k="q wide" onClick={() => setFile(null)}>Record again</Btn></> : <Recorder label="Record your voice" max={120} k="wide" onDone={setFile} />)}
        <Fld label={note ? 'Your note' : 'Say something about it'} as="textarea" rows={note ? 5 : 2} maxLength={note ? 500 : 300} value={f.caption} onChange={e => setF({ ...f, caption: e.target.value })} />
        <Fld label="When was it? (optional)" type="date" max={iso(0)} value={f.taken} onChange={e => setF({ ...f, taken: e.target.value })} />
        <h3>Who can see it</h3>{pick || <p className="dim">Everyone in {c.name}</p>}
        <h3>When does it open?</h3>
        <Seg label="Opens" of={[['now', 'Now'], ['later', 'In the future']]} at={open} set={setOpen} />
        {open === 'later' && <Fld label="Opens on" type="date" required min={iso(1)} note="Until then the others see only that it exists. You can still open it." value={f.unlock} onChange={e => setF({ ...f, unlock: e.target.value })} />}
        <button className="btn wide" disabled={busy || (note ? !f.caption.trim() : !file) || (open === 'later' && !f.unlock)}>{busy ? 'Adding…' : open === 'now' ? 'Add memory' : 'Seal it'}</button>
      </form>
    </Sub>
  )
}

// ---------- Batch page: Convocation Special ----------
export function Batch({ cid }) {
  const { act, circles, me, back, robot, notify } = useApp()
  const c = circles.find(x => x.id === cid) || circles.find(x => x.kind === 'graduation')
  const [v] = useLoad(c ? `/api/circles/${c.id}/vault` : '')
  const [d, , , setD] = useLoad(c ? `/api/circles/${c.id}/dates` : '')
  const [f, setF] = useState({ label: '', when: '' })
  if (!c) return <Sub title="Batch page"><p>Make a College batch group first.</p><Btn k="wide" to="group">Make a group</Btn></Sub>
  // One line for each year: its first memory with words
  const years = {}
  for (const i of [...(v?.items || [])].reverse()) if (!i.locked && i.caption) (years[new Date(i.taken_at * 1000).getFullYear()] ||= i)
  const now = new Date(); now.setHours(0, 0, 0, 0)
  const next = x => { const t = new Date(now.getFullYear(), x.month - 1, x.day); if (t < now) t.setFullYear(t.getFullYear() + 1); return t }
  const dates = [...(d?.dates || [])].sort((a, b) => next(a) - next(b))
  return (
    <div className="scr"><div className="body f">
      <div className="hi"><div className="bar"><button type="button" className="rnd" onClick={back} aria-label="Back"><Ic n="back" /></button><div style={{ flex: 1 }}><h1>{c.name}</h1><small>{[c.college, c.batch, c.grad_year || ''].filter(Boolean).join(', ') || 'Convocation Special'}. {c.members.length} batchmates</small></div></div><Bot light="#ffd75e" cap width={150} /></div>
      <div className="pad">
        <h3>Our college story</h3>
        {v && !Object.keys(years).length && <p className="dim">Add photos, voices and notes from college. The story builds itself.</p>}
        {Object.entries(years).map(([y, i]) => <Nav key={y} to="memory" p={{ cid: c.id, id: i.id }}><b>{y}</b> {i.caption}</Nav>)}
        {Object.keys(years).length > 0 && <Btn k="y wide" to="talk" p={{ ask: `Tell me the story of ${c.name}` }}>Hear our story</Btn>}
        <Btn k="q wide" to="addmemory" p={{ cid: c.id }}>Add a memory</Btn>
        <h3>Birthdays and special days</h3>
        {!dates.length && <p className="dim">Everyone’s robot wishes them at 9 am.</p>}
        {dates.map(x => { const days = Math.round((next(x) - now) / 864e5); return <Row key={x.id} title={x.label} note={days === 0 ? 'Today' : days === 1 ? 'Tomorrow' : next(x).toLocaleDateString('en-IN', { day: 'numeric', month: 'long' })}>{(x.tenant_id === me.tenant_id || admin(c)) && <button type="button" className="rnd" aria-label={`Remove ${x.label}`} onClick={async () => { const r = await act(`/api/circles/${c.id}/dates/${x.id}`, 'DELETE'); if (r) setD(r) }}><Ic n="close" /></button>}</Row> })}
        <details><summary>Add a birthday</summary><form onSubmit={async e => { e.preventDefault(); const [, m, day] = f.when.split('-').map(Number); const r = await act(`/api/circles/${c.id}/dates`, 'POST', { label: f.label.trim(), month: m, day }); if (r) { setD(r); setF({ label: '', when: '' }) } }}>
          <Fld label="What" required minLength={2} maxLength={80} placeholder="Neha’s birthday" value={f.label} onChange={e => setF({ ...f, label: e.target.value })} /><Fld label="Date" type="date" required value={f.when} onChange={e => setF({ ...f, when: e.target.value })} /><button className="btn wide">Add</button></form></details>
        <h3>Together</h3>
        <Nav to="write" p={{ to: c.name }} note="Write now, choose the day it arrives">Message to the future</Nav>
        <Nav to="reunion" p={{ cid: c.id }} note="Vote on a day">Plan a reunion</Nav>
        {c.invite_code && <button type="button" className="row" onClick={() => Share(`Join ${c.name} on Harikson`, inviteUrl(c), notify)}><div>Invite batchmates<small>Send the link on WhatsApp</small></div><Ic n="go" /></button>}
        {robot && <p className="dim" style={{ marginTop: 10 }}>Or say: “{robot.name}, tell our college story”.</p>}
      </div>
    </div></div>
  )
}

// ---------- Reunion and polls ----------
export function Reunion({ cid }) {
  const { act, me, robot, notify } = useApp()
  const [c, pick] = useCircle(cid)
  const [d, load, err, setD] = useLoad(c ? `/api/circles/${c.id}/polls` : '')
  const [f, setF] = useState({ place: '', dates: ['', '', ''] })
  const [q, setQ] = useState({ question: '', options: '' })
  if (!c) return <Sub title="Reunion"><NoGroup /></Sub>
  const plan = async body => { const r = await act(`/api/circles/${c.id}/reunion`, 'POST', body); if (r) { setD(r); notify(r.say) } return r }
  return (
    <Sub title="Reunion">
      {pick}
      {!d ? <Wait err={err} load={load} /> : !d.polls.length && <p className="dim">Nothing planned in {c.name} yet.</p>}
      {d?.polls.map(p => {
        const total = p.votes.reduce((a, b) => a + b, 0), fixed = p.reunion?.fixed, mine = p.tenant_id === me.tenant_id || admin(c)
        return <section key={p.id}><h3>{p.question}</h3>
          {fixed && <div className="note y"><b>It’s fixed: {date(new Date(`${fixed}T12:00`) / 1000)}{p.reunion.time && `, ${p.reunion.time}`}{p.reunion.place && `, ${p.reunion.place}`}</b></div>}
          {p.options.map((o, i) => <button type="button" className="poll" key={o} aria-pressed={p.my_vote === i} disabled={p.closed || !!fixed} onClick={async () => { const r = await act(`/api/polls/${p.id}/vote`, 'POST', { choice: i }); if (r) setD(r) }}><i style={{ transform: `scaleX(${total ? p.votes[i] / total : 0})` }} /><span>{o}</span><span>{p.votes[i]}</span></button>)}
          <p className="dim" style={{ marginTop: 8 }}>{total} of {c.members.length} voted. {fixed ? '' : p.closed ? 'Voting is over.' : p.my_vote === null ? 'Tap one to vote.' : 'Tap another to change your vote.'}</p>
          <div className="links">{p.reunion && !fixed && mine && total > 0 && <button type="button" className="link" onClick={() => { const time = prompt('Fix the day with most votes and tell everyone? What time? (like 17:00, or leave empty)', ''); if (time !== null) plan({ action: 'fix', time }) }}>Fix the day</button>}
            {mine && <button type="button" className="link bad" onClick={async () => { if (confirm('Delete this vote?')) { await act(`/api/polls/${p.id}`, 'DELETE'); load() } }}>Delete</button>}</div>
        </section>
      })}
      <h3>Plan a reunion</h3>
      <form onSubmit={async e => { e.preventDefault(); const r = await plan({ action: 'plan', place: f.place.trim(), dates: f.dates.filter(Boolean) }); if (r) setF({ place: '', dates: ['', '', ''] }) }}>
        <Fld label="Where (optional)" maxLength={60} placeholder="College canteen" value={f.place} onChange={e => setF({ ...f, place: e.target.value })} />
        {f.dates.map((x, i) => <Fld key={i} label={`Day ${i + 1}${i > 1 ? ' (optional)' : ''}`} type="date" min={iso(1)} required={i < 2} value={x} onChange={e => setF({ ...f, dates: f.dates.map((y, j) => j === i ? e.target.value : y) })} />)}
        <button className="btn wide">Ask everyone to vote</button>
      </form>
      <details><summary>Ask something else</summary><form onSubmit={async e => { e.preventDefault(); const r = await act(`/api/circles/${c.id}/polls`, 'POST', { question: q.question.trim(), options: q.options.split('\n').map(x => x.trim()).filter(Boolean).slice(0, 6), days: 7 }); if (r) { setD(r); setQ({ question: '', options: '' }) } }}>
        <Fld label="Question" required minLength={3} maxLength={200} value={q.question} onChange={e => setQ({ ...q, question: e.target.value })} /><Fld label="Choices, one on each line" as="textarea" rows={3} required value={q.options} onChange={e => setQ({ ...q, options: e.target.value })} /><button className="btn wide" disabled={q.options.split('\n').filter(x => x.trim()).length < 2}>Ask</button></form></details>
      {robot && <p className="note">Or say: “{robot.name}, plan our reunion on 16 or 23 January”.</p>}
    </Sub>
  )
}
