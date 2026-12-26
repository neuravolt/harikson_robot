import { useEffect, useRef, useState } from 'react'
import { Bot, Btn, Chips, Fld, Ic, Nav, Rnd, Row, Seg, Sub, Sw, Top, Wait, ago, clock, useApp, useLoad } from './ui.jsx'
import { OrderCard } from './Grocery.jsx'
import { useVoice } from './Voice.jsx'
import { WeatherCard } from './Weather.jsx'
import { Song } from './Song.jsx'

const DAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']
const today0 = () => new Date().setHours(0, 0, 0, 0) / 1000
const isToday = ts => ts >= today0() && ts < today0() + 86400
const whenRings = a => a.days ? [...a.days].map(d => DAYS[d - 1].slice(0, 3)).join(', ') : a.repeat_daily ? 'Every day' : isToday(a.trigger_at) ? 'Today' : new Date(a.trigger_at * 1000).toLocaleDateString('en-IN', { weekday: 'short', day: 'numeric', month: 'short' })
const takenToday = a => a.taken_at >= today0() && !a.due_at
const waiting = a => !a.fired || a.due_at > 0

function Taken({ a, load }) {
  const { act } = useApp()
  if (takenToday(a)) return <span className="dim">Taken</span>
  // Only for today's dose
  return a.due_at || isToday(a.trigger_at) ? <Btn k={a.due_at ? '' : 'q'} onClick={async () => { await act(`/api/alarms/${a.id}/taken`); load() }}>Mark taken</Btn> : null
}

// Press and hold, so a pocket or a child does not raise an alarm. From a screen reader or keyboard it asks instead.
export function HelpButton() {
  const { act, go, reload } = useApp()
  const [on, setOn] = useState(false)
  const t = useRef(0)
  const call = async () => { setOn(false); const r = await act('/api/sos'); if (r) { reload(); go('sos', { id: r.sos?.id || 0, say: r.say }) } }
  const start = e => { if (e.button) return; setOn(true); clearTimeout(t.current); t.current = setTimeout(call, 1500) }
  const stop = () => { clearTimeout(t.current); setOn(false) }
  useEffect(() => () => clearTimeout(t.current), [])
  return <button type="button" className={`btn r wide sos ${on ? 'on' : ''}`} onPointerDown={start} onPointerUp={stop} onPointerLeave={stop} onPointerCancel={stop} onContextMenu={e => e.preventDefault()}
    onClick={e => { if (e.detail === 0 && confirm('Alert your emergency contacts now?')) call() }}><i /><span>{on ? 'Keep holding…' : 'Hold for emergency help'}</span></button>
}

export function Sos({ id, say }) {
  const { act, home, me, token, req, swap } = useApp()
  const [s, load, err] = useLoad(id ? `/api/sos/${id}` : '', 3000)
  const [contacts, setContacts] = useState([])
  const mine = s?.tenant_id === (home.members.find(m => m.role === 'owner')?.account_id)
  useEffect(() => { req('/api/emergency').then(r => setContacts(r.contacts)).catch(() => {}) }, [token])
  const over = s && s.state !== 'active'
  return (
    <div className="full red">
      <div role="status">
        <h1 style={{ fontSize: 34 }}>{!id ? 'Nobody was alerted' : !s ? 'Emergency help' : over ? { answered: `${s.answered_by} is on it`, cancelled: 'All clear', unanswered: 'Nobody has answered' }[s.state] : `${s.by_name} needs help`}</h1>
        <p style={{ marginTop: 10 }}>{err || (!id ? say : !s ? 'One moment…' : s.state === 'active' ? (mine ? 'We are alerting the emergency contacts, one after the other, until someone answers.' : `Started ${ago(s.at).toLowerCase()}. Call them, then tap “I’m on it” so the others know.`) : s.state === 'cancelled' ? 'The alert was cancelled.' : s.state === 'unanswered' ? 'Please call 112 or a neighbour now.' : 'The other contacts have been told.')}</p>
      </div>
      <div>
        <a className="btn wide" href="tel:112">Call 112</a>
        {(mine || !id) && contacts.filter(c => c.phone).map(c => <a key={c.id} className="btn o wide" href={`tel:${c.phone}`}>Call {c.name}</a>)}
        {!over && s && !(mine && s.by_name === (home.me.name || me.owner_name)) && <Btn k="y wide" onClick={async () => { await act(`/api/sos/${id}/answer`); load() }}>I’m on it</Btn>}
        {!over && s && mine && <Btn k="o wide" onClick={async () => { await act(`/api/sos/${id}/cancel`); load() }}>Cancel, all is well</Btn>}
        {!contacts.length && home.me.role !== 'minor' && (mine || !id) && <Btn k="o wide" to="emergency">Choose emergency contacts</Btn>}
        {(over || !id || err) && <button type="button" className="link" onClick={() => swap('home')}>Close</button>}
      </div>
    </div>
  )
}

// ---------- Home ----------
export function Home() {
  const { act, go, me, home, robot: r, robots, devices, reload, notify } = useApp()
  const [goals] = useLoad('/api/goals')
  const [al, loadAl] = useLoad('/api/alarms')
  const [waving, setWaving] = useState(false)
  const id = r?.device_id
  const can = c => r?.caps.includes(c)
  const ctl = async (body, done) => { const x = await act(`/api/devices/${id}/control`, 'POST', body); if (x) { x.delivered ? done && notify(done) : notify(`${r.name} is offline`); reload() } return x }
  const h = new Date().getHours(), first = (home.me.name || me.owner_name).split(' ')[0]
  const left = goals ? goals.today.filter(g => g.status !== 'yes') : []
  const due = al?.alarms.find(a => a.kind === 'medicine' && a.due_at)
  const next = due || al?.alarms.filter(a => !a.fired && isToday(a.trigger_at) && !takenToday(a)).sort((a, b) => a.trigger_at - b.trigger_at)[0]
  const line = `${h < 12 ? 'Good morning' : h < 17 ? 'Good afternoon' : 'Good evening'}, ${first}. ${!r ? 'I live in your phone for now.' : r.lost ? 'I’m locked, because you marked me lost.' : !r.online ? 'I’m offline right now. You can still talk to me here.' : due ? `Time for ${due.label}.` : left.length ? `${left.length === 1 ? 'One goal' : `${left.length} goals`} left today.` : next ? `${next.label} at ${clock(next.trigger_at)}.` : 'What shall we do?'}`
  const state = !r ? 'No robot yet' : `${r.room ? `${r.room}, ` : ''}${r.lost ? 'locked' : !r.online ? 'offline' : r.muted ? 'mic off' : 'ready'}`
  const muted = r && (r.muted || r.lost)
  return (
    <div className="body f">
      <div className={`hi ${!r || !r.online ? 'none' : muted ? 'off' : ''}`}>
        <div className="bar">
          <button type="button" className="nm" onClick={() => robots.length > 1 ? go('devices') : r ? go('device', { id }) : go('add')}>{r?.name || 'Harikson'}<small>{state}</small></button>
          <button type="button" className="rnd" onClick={() => go('alerts')} aria-label={`Notifications${home.unseen ? `, ${home.unseen} new` : ''}`}><Ic n="bell" />{home.unseen > 0 && <b>{home.unseen > 9 ? '9+' : home.unseen}</b>}</button>
          <button type="button" className="rnd" onClick={() => go('profile')} aria-label="Profile">{first[0]?.toUpperCase()}</button>
        </div>
        <p className="speech">{line}</p>
        <Bot light={muted ? '#ff6b5e' : '#cdb8ff'} waving={waving} />
      </div>
      <div className="acts">
        <button type="button" onClick={() => go('talk')}><i><Ic n="talk" /></i>Talk</button>
        <button type="button" onClick={() => go('people')}><i><Ic n="call" /></i>Call</button>
        {can('wave') && <button type="button" onClick={async () => { const x = await ctl({ gesture: 'wave' }); if (x?.delivered) { setWaving(true); setTimeout(() => setWaving(false), 2800) } }}><i><Ic n="wave" /></i>Wave</button>}
        {can('mic') && <button type="button" onClick={() => ctl({ muted: !r.muted }, r.muted ? 'Mic on' : 'Mic off. Alarms still ring.')}><i><Ic n="mic" /></i>{r.muted ? 'Mic on' : 'Mic off'}</button>}
        {!r && <button type="button" onClick={() => go(home.me.role === 'owner' && !devices.length ? 'joinhome' : 'members')}><i><Ic n="people" /></i>{devices.length ? 'Members' : 'Join home'}</button>}
        {!r && <button type="button" onClick={() => go('add')}><i><Ic n="plus" /></i>Add robot</button>}
      </div>
      <div className="pad">
        <HelpButton /><p className="dim" style={{ marginTop: 8 }}>Alerts the people you chose. It doesn’t replace 112.</p>
        {al && goals && (next
          ? <div className="note bar" style={{ marginTop: 14 }}><button type="button" className="person" onClick={() => go('today')}><span><small>{due ? 'Now' : 'Next'}</small><b>{next.label}, {clock(next.due_at || next.trigger_at)}</b></span></button>{due && <Taken a={due} load={loadAl} />}</div>
          : <button type="button" className="note" style={{ marginTop: 14 }} onClick={() => go('goals')}><small>Today</small><b>{!goals.today.length ? 'Set a goal for today' : left.length ? `Goal: ${left[0].text}` : 'All goals done. Well done!'}</b></button>)}
      </div>
    </div>
  )
}

// ---------- Talk ----------
const DID = { set_alarm: 'Saved in Today', set_timer: 'Timer started', cancel_alarm: 'Alarm cancelled', change_alarm: 'Saved in Today', add_to_list: 'Added to the list', my_list: 'Lists', send_message: 'Message', remember: 'Saved in What I remember', forget: 'Forgotten', goals: 'Goals', calendar_events: 'Calendar', add_event: 'Saved in Calendar', change_event: 'Calendar changed', cancel_event: 'Removed from Calendar', order_groceries: 'Powered by Instamart', grocery_status: 'Powered by Instamart', smart_home: 'Switched', medicine_taken: 'Medicine', plan_reunion: 'Reunion', vote_reunion: 'Reunion', fix_reunion: 'Reunion', emergency_help: 'Emergency help', set_volume: 'Volume', gesture: 'Robot', mute_mic: 'Microphone', start_call: 'Call' }
const HUSH = /^(?:ok(?:ay)? )?(?:please )?(?:stop|pause|band karo|bas|chup|ruko|(?:stop|pause) (?:the |this )?(?:music|songs?)|(?:gaana|gana|music|song) band (?:karo|kar do)|बस|बंद करो|(?:गाना|म्यूज़िक|म्यूजिक) बंद (?:करो|कर दो))[.!।]?$/i   // ends the song, no need to ask the server
const NEXT = /^(?:please )?(?:(?:play )?(?:the )?next(?: song| one)?|skip(?: this)?(?: song)?|(?:agla|agle|dusra|doosra) (?:gaana|gana|song)(?: (?:bajao|chalao|lagao))?|अगला(?: गाना)?(?: (?:बजाओ|चलाओ|लगाओ))?|दूसरा गाना(?: (?:बजाओ|चलाओ|लगाओ))?)[.!।]?$/i
const OLD_ORDER = 'I talked with them about an Instamart order.'   // what the server saves instead of Swiggy's details (kept_reply)
export function Talk({ ask }) {
  const { req, act, robot, me, home, token, notify } = useApp()
  const [h, , err, setH] = useLoad('/api/chat')
  const [text, setText] = useState('')
  const [busy, setBusy] = useState('')
  const [only, setOnly] = useState(true)
  const [aloud, setAloud] = useState(() => localStorage.getItem('aloud') === '1')
  const end = useRef(null)
  const asked = useRef(false)
  const menu = useRef(null)
  const name = robot?.name || 'Harikson', on = robot?.online
  useEffect(() => { end.current?.scrollIntoView({ block: 'end' }) }, [h?.turns.length, busy])
  const here = only || !on   // answers belong to this phone, not to the robot at home
  const v = useVoice({ req, token, voice: me.tts_voice || '', notify, answer: async t => { const r = await send(t, true); return here ? r : null }, bye: t => HUSH.test(t) && hush() })
  async function send(q, spoken) {
    q = q.trim(); if (!q || busy) return ''
    let said = ''
    if (playing && HUSH.test(q)) { setText(''); hush(); return '' }
    if (playing && NEXT.test(q)) { setText(''); dj.current?.next(); return null }
    if (aloud && !spoken) v.unlock()
    setText(''); setBusy(q)
    try {
      const r = await req('/api/chat', { method: 'POST', body: JSON.stringify({ text: q, private: only || !on, device_id: robot?.device_id || '' }) })
      const ends = r.song?.minutes ? Date.now() + r.song.minutes * 60000 : 0
      const again = playing && r.song && (r.song.minutes || !r.song.one) && h.turns[tune].song.name.toLowerCase() === r.song.name.toLowerCase()   // the same music, only longer or shorter: it plays on
      if (r.song && !again) {
        if (playing) hush()
        if ((spoken || aloud) && here) { await Promise.race([v.speak(r.reply), new Promise(d => setTimeout(d, 8000))]); v.skip() }   // "Playing …" first, then the music
      }
      if (again) setH(o => ({ turns: o.turns.map(t => t.song ? { ...t, song: { ...t.song, until: ends } } : t) }))
      setH(o => ({ turns: [...(o?.turns || []), { id: `n${Date.now()}`, you: q, did: r.did, choose: r.card?.order ? undefined : r.choose, card: r.card, sky: r.weather, song: again ? undefined : r.song && { ...r.song, until: ends }, reply: (r.weather || []).reduce((x, w) => x.replace(w.text, ''), r.reply).trim() }] }))
      said = r.song ? null : r.reply   // a song: no talking over it, and the microphone would only hear the music
      if (said && aloud && !spoken && here) v.speak(said)
    } catch (e) { said = e.message; setH(o => ({ turns: [...(o?.turns || []), { id: `n${Date.now()}`, you: q, reply: e.message }] })) }
    setBusy('')
    return said
  }
  // An order that still waits, or is on its way, comes back when the chat is opened again
  useEffect(() => { if (h && home.me.role !== 'minor') req('/api/order').then(c => { if (c.order || c.placed) setH(o => o.turns.some(t => t.card) ? o : { turns: [...o.turns, { id: 'order', reply: c.order?.text || 'Your Instamart order', card: c }] }) }).catch(() => {}) }, [!!h])
  const last = h?.turns.findLastIndex(t => t.card)   // only the newest card can be tapped, older ones are words
  const tune = h?.turns.findLastIndex(t => t.song), playing = tune >= 0   // one song at a time
  const dj = useRef(null), moreSongs = async (kind, name, seen) => (await req('/api/chat/songs', { method: 'POST', body: JSON.stringify({ kind, name, seen }) })).ids
  const hush = () => setH(o => ({ turns: o.turns.map(t => t.song ? { ...t, song: undefined } : t) }))
  const seen = h?.turns.findLastIndex(t => t.reply === OLD_ORDER)
  const cart = async () => { setBusy('See my cart'); const c = await act('/api/order/cart', 'POST'); setBusy(''); if (c) setH(o => ({ turns: [...o.turns, { id: `n${Date.now()}`, you: 'See my cart', reply: c.order.text, card: c }] })) }
  const setCard = c => setH(o => ({ turns: o.turns.map((t, n) => n === last ? { ...t, card: c, reply: c.text || c.done || c.order?.text || t.reply } : t) }))
  useEffect(() => { if (ask && h && !asked.current) { asked.current = true; send(ask) } }, [!!h])
  return (
    <div className="scr">
      <Top title="Talk"><Rnd n="dots" label="Chat settings" onClick={() => { v.stop(); menu.current.showModal() }} /></Top>
      <dialog className="sheet" ref={menu} aria-label="Chat settings" onClick={e => e.target === menu.current && menu.current.close()}>
        {on && <Sw label="Only me" note={only ? `${name} won’t say these things aloud` : 'Answers are also spoken at home'} on={only} set={setOnly} />}
        {here && <Sw label="Read answers aloud" note={`In ${name}’s voice, on this phone`} on={aloud} set={x => { localStorage.setItem('aloud', x ? '1' : '0'); setAloud(x); if (!x) v.stop() }} />}
        {h?.turns.length > 0 && <button type="button" className="row" style={{ color: 'var(--redt)' }} onClick={async () => { if (confirm('Clear this chat? It cannot be undone.') && await act('/api/chat', 'DELETE')) { setH({ turns: [] }); menu.current.close() } }}>Clear chat</button>}
        <Btn k="q wide" onClick={() => menu.current.close()}>Done</Btn>
      </dialog>
      <div className="body f"><div className="chat">
        {err && <Wait err={err} />}
        {h && !h.turns.length && !busy && <div className="b it">Hi {(home.me.name || me.owner_name).split(' ')[0]}. Ask me anything. I remember the same things here and at home.</div>}
        {h?.turns.map((t, n) => <div key={t.id} style={{ display: 'contents' }}>{t.you && <div className="b me">{t.you}</div>}{n === last && (t.card.order || t.card.placed || t.card.cart) ? <OrderCard v={t.card} set={setCard} /> : <>{n === tune && <Song v={t.song} quiet={!!v.now} onStop={hush} more={moreSongs} ctl={dj} />}{t.sky?.map((w, i) => <WeatherCard v={w} key={i} />)}{(t.reply || !t.sky) && <div className="b it">{t.reply === OLD_ORDER ? 'I showed you Instamart items here. I don’t save them, because prices and stock change. Ask again to see them now.' : t.reply}{n === seen && <button type="button" className="btn mini2" disabled={!!busy} onClick={cart}>See my cart</button>}{[...new Set((t.did || []).map(d => DID[d]).filter(Boolean))].map(d => <em key={d}>{d}</em>)}</div>}</>}</div>)}
        {busy && <><div className="b me">{busy === '…' ? 'Listening…' : busy}</div><div className="b it" role="status">Thinking…</div></>}
        <div ref={end} />
      </div></div>
      <div className="ask">
        {!v.now && <div className="chips">{(h?.turns.length ? h.turns.at(-1).choose || [] : ['What are my goals?', 'Tell me a story', 'Play a bhajan', 'How is the weather?', 'Wake me at 6:30']).map(c => <button type="button" key={c} disabled={!!busy} onClick={() => send(c)}>{c}</button>)}</div>}
        {v.now ? <div className="live">
          <button type="button" className={`orb ${v.now}`} style={{ '--l': v.level }} onClick={v.now === 'speak' ? v.skip : undefined} disabled={v.now !== 'speak'} aria-label={v.now === 'speak' ? 'Skip the answer' : ''}><Ic n={v.now === 'speak' ? 'talk' : 'mic'} /></button>
          <p role="status"><b>{{ hear: 'Listening…', think: 'Thinking…', speak: `${name} is talking` }[v.now]}</b><small>{{ hear: 'Speak, then just stop. I will answer.', think: 'One moment', speak: 'Tap the circle to interrupt' }[v.now]}</small></p>
          <Btn k="r" onClick={v.stop}>End</Btn>
        </div> : <form onSubmit={e => { e.preventDefault(); send(text) }}>
          <input aria-label={`Type to ${name}`} placeholder={`Type to ${name}`} maxLength={500} autoComplete="off" value={text} onChange={e => setText(e.target.value)} />
          {text.trim() ? <button className="btn mini" aria-label="Send" disabled={!!busy}><Ic n="send" /></button> : <button type="button" className="btn mini" aria-label={`Talk with ${name}`} disabled={!!busy} onClick={v.start}><Ic n="mic" /></button>}
        </form>}
      </div>
    </div>
  )
}

// ---------- Today ----------
export function Today() {
  const { act, go, home, robot, devices } = useApp()
  const [goals, , , setGoals] = useLoad('/api/goals')
  const [al, loadAl, e1] = useLoad('/api/alarms', 20000)
  const [ls] = useLoad('/api/lists')
  const [cal, loadCal, e2] = useLoad('/api/events', 60000)
  const on = cal?.events.filter(v => v.kind !== 'reminder')  // those are in the list below
  const name = robot?.name || 'Harikson'
  const open = ls?.items.filter(i => !i.done).length
  const where = a => [devices.find(d => d.device_id === a.device_id)?.name, a.for_account && (home.members.find(m => m.account_id === a.for_account)?.me ? 'your phone' : home.members.find(m => m.account_id === a.for_account)?.name)].filter(Boolean).join(' and ')
  return (
    <div className="scr" style={{ animation: 'none' }}>
      <Top title="Today"><Rnd n="plus" label="Add alarm or medicine" onClick={() => go('alarm')} /></Top>
      <div className="body">
        <h3 style={{ marginTop: 4 }}>Goals</h3>
        {goals?.today.map(g => <label className="row" key={g.id}><input className="tick" type="checkbox" checked={g.status === 'yes'} onChange={async e => { const r = await act(`/api/goals/${g.id}`, 'PUT', { status: e.target.checked ? 'yes' : '' }); if (r) setGoals(r) }} /><div className={g.status === 'yes' ? 'did' : ''}>{g.text}</div></label>)}
        <button type="button" className="link" onClick={() => go('goals')}>{!goals?.today.length ? 'Set a goal for today' : goals.today.length < goals.max ? 'Add a goal, see the week' : 'See the week'}</button>
        <h3>Calendar</h3>
        {!cal ? <Wait err={e2} load={loadCal} /> : !on.length && <p className="dim">Nothing on today.</p>}
        {on?.map((v, i) => <EventRow v={v} key={i} />)}
        <button type="button" className="link" onClick={() => go('calendar')}>Open calendar</button>
        <h3>Alarms and medicine</h3>
        {!al ? <Wait err={e1} load={loadAl} /> : !al.alarms.filter(waiting).length && <p className="dim">Nothing set. Tap + or tell {name} “wake me at 6:30”.</p>}
        {al?.alarms.filter(waiting).map(a => (
          <div className="row" key={a.id}>
            <span className="time">{clock(a.due_at || a.trigger_at)}</span>
            <div>{a.label}<small>{a.due_at ? 'Waiting for you' : whenRings(a)}{where(a) && `, on ${where(a)}`}</small>{a.kind === 'medicine' && <Taken a={a} load={loadAl} />}</div>
            <Rnd n="close" label={`Delete ${a.label}`} onClick={async () => { if (confirm(`Delete “${a.label}”?`) && await act(`/api/alarms/${a.id}`, 'DELETE')) loadAl() }} />
          </div>
        ))}
        <h3>More</h3>
        <Nav to="shopping" note={open ? `${open} ${open === 1 ? 'thing' : 'things'}` : 'Nothing to buy'}>Shopping list</Nav>
        <Nav to="routines" note="Says something by itself at a time you choose">Daily routines</Nav>
      </div>
    </div>
  )
}

// ---------- Harikson Calendar ----------
const iso = d => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
const plus = (d, n) => new Date(d.getFullYear(), d.getMonth(), d.getDate() + n)
const onDay = (v, d) => v.at < plus(d, 1) / 1000 && Math.max(v.end, v.at + 1) > d / 1000
const EVERY = { week: 'Every week', month: 'Every month', year: 'Every year' }
let lastDay = null  // coming back from an event shows the same day

function EventRow({ v, day }) {
  const { go } = useApp()
  const from = { google: 'Google Calendar', reminder: 'Reminder', group: v.place }[v.kind] || (v.by ? `From ${v.by}` : v.shared ? 'Shared at home' : '')
  const note = [v.kind !== 'group' && v.place, EVERY[v.repeat], from].filter(Boolean).join(', ')
  const inside = <><span className="time">{v.all_day ? 'All day' : clock(v.at)}</span><div>{v.title}{note && <small>{note}</small>}</div></>
  return v.mine ? <button type="button" className="row" onClick={() => { lastDay = day; go('event', { id: v.id }) }}>{inside}<Ic n="go" /></button> : <div className="row">{inside}</div>
}

export function Calendar() {
  const { go, robot } = useApp()
  const [day, setDay] = useState(() => lastDay || new Date(new Date().setHours(0, 0, 0, 0)))
  const [month, setMonth] = useState(() => new Date(day.getFullYear(), day.getMonth(), 1))
  const first = plus(month, -((month.getDay() + 6) % 7)), today = iso(new Date())
  const [d, load, err] = useLoad(`/api/events?day=${iso(first)}&days=42`, 60000)
  useEffect(() => { lastDay = null }, [])
  const list = d?.events.filter(v => onDay(v, day)) || []
  const turn = n => { const m = new Date(month.getFullYear(), month.getMonth() + n, 1); setMonth(m); setDay(iso(m).slice(0, 7) === today.slice(0, 7) ? new Date(new Date().setHours(0, 0, 0, 0)) : m) }
  return (
    <Sub title="Calendar" extra={<Rnd n="plus" label="Add an event" onClick={() => { lastDay = day; go('event', { date: iso(day) }) }} />}>
      <div className="bar"><Rnd n="back" label="Month before" onClick={() => turn(-1)} /><h2 style={{ flex: 1, textAlign: 'center', fontSize: 21 }} aria-live="polite">{month.toLocaleDateString('en-IN', { month: 'long', year: 'numeric' })}</h2><Rnd n="go" label="Next month" onClick={() => turn(1)} /></div>
      <div className="cal">
        {DAYS.map(x => <span key={x} aria-hidden="true">{x[0]}</span>)}
        {[...Array(42)].map((_, i) => {
          const x = plus(first, i), n = d?.events.filter(v => onDay(v, x)).length || 0
          return <button type="button" key={i} className={`${x.getMonth() === month.getMonth() ? '' : 'far'} ${iso(x) === today ? 'now' : ''}`} aria-pressed={iso(x) === iso(day)}
            aria-label={`${x.toLocaleDateString('en-IN', { weekday: 'long', day: 'numeric', month: 'long' })}${n ? `, ${n} ${n === 1 ? 'event' : 'events'}` : ''}`} onClick={() => setDay(x)}>{x.getDate()}<i>{[...Array(Math.min(n, 3))].map((_, k) => <b key={k} />)}</i></button>
        })}
      </div>
      <h3>{iso(day) === today ? 'Today' : day.toLocaleDateString('en-IN', { weekday: 'long', day: 'numeric', month: 'long' })}</h3>
      {!d ? <Wait err={err} load={load} /> : !list.length && <p className="dim">Nothing on this day. Tap + or tell {robot?.name || 'Harikson'} “meeting with Ravi on Friday at 4”.</p>}
      {list.map((v, i) => <EventRow v={v} day={day} key={i} />)}
      {d?.google === 'down' && <p className="note">Google Calendar did not answer, so something may be missing.</p>}
    </Sub>
  )
}

const TIMED = [['', 'No reminder'], [0, 'When it starts'], [10, '10 minutes before'], [30, '30 minutes before'], [60, '1 hour before'], [1440, '1 day before'], [10080, '1 week before']]
const WHOLE = [['', 'No reminder'], [-540, 'That morning at 9'], [900, 'The day before at 9 in the morning'], [9540, '1 week before']]

export function EventForm({ id, date }) {
  const { act, back, home, robots, robot } = useApp()
  const [old, load, err] = useLoad(id ? `/api/events/${id}` : null)
  const alone = home.members.filter(m => m.account_id).length < 2
  const [f, setF] = useState(id ? null : { title: '', place: '', date: date || iso(new Date()), time: '10:00', end_date: date || iso(new Date()), end_time: '11:00', repeat: '', remind: 30, shared: false, device_id: alone ? robot?.device_id || '' : '', whole: false })
  const [busy, setBusy] = useState(false)
  // A robot that has left the home meanwhile is not offered again
  useEffect(() => { if (old) setF({ ...old, whole: !old.time, time: old.time || '10:00', end_time: old.end_time || '11:00', remind: old.remind ?? '', device_id: robots.some(r => r.device_id === old.device_id) ? old.device_id : '' }) }, [old])
  if (!f) return <Sub title="Event"><Wait err={err} load={load} /></Sub>
  const set = x => setF(o => ({ ...o, ...x }))
  const input = k => ({ value: f[k], onChange: e => set({ [k]: e.target.value }) })
  // Moving the start keeps the length
  const moveDate = v => { const n = Math.round((new Date(`${f.end_date}T12:00`) - new Date(`${f.date}T12:00`)) / 864e5); set({ date: v, ...(v ? { end_date: iso(plus(new Date(`${v}T12:00`), n || 0)) } : {}) }) }
  const moveTime = v => { const m = t => { const [a, b] = t.split(':').map(Number); return a * 60 + b }, e = m(v || '00:00') + Math.max(5, m(f.end_time) - m(f.time)); set({ time: v, ...(v ? { end_time: e > 1439 ? '23:59' : `${String(Math.floor(e / 60)).padStart(2, '0')}:${String(e % 60).padStart(2, '0')}` } : {}) }) }
  async function save(e) {
    e.preventDefault(); setBusy(true)
    const { title, place, repeat, shared, device_id, whole } = f
    const r = await act(`/api/events${id ? `/${id}` : ''}`, id ? 'PUT' : 'POST', { title, place, date: f.date, time: whole ? '' : f.time, end_date: f.end_date, end_time: whole ? '' : f.end_time, repeat, shared, device_id, remind: f.remind === '' ? null : Number(f.remind) }, 'Saved')
    setBusy(false); if (r) back()
  }
  const times = whole => { const of = whole ? WHOLE : TIMED; return of.some(([v]) => v === f.remind) ? of : [...of, [f.remind, `${f.remind} minutes before`]] }
  return (
    <Sub title={id ? 'Event' : 'New event'}>
      <form onSubmit={save}>
        <Fld label="What" required maxLength={80} placeholder="Meeting with Ravi" {...input('title')} />
        <Sw label="Whole day" on={f.whole} set={v => set({ whole: v, remind: f.remind === '' ? '' : v ? -540 : 30 })} />
        <div className="two"><Fld label={f.whole ? 'First day' : 'Day'} type="date" required value={f.date} onChange={e => moveDate(e.target.value)} />
          {f.whole ? <Fld label="Last day" type="date" required min={f.date} {...input('end_date')} /> : <span />}</div>
        {!f.whole && <div className="two"><Fld label="From" type="time" required value={f.time} onChange={e => moveTime(e.target.value)} /><Fld label="To" type="time" required {...input('end_time')} /></div>}
        <Fld label="Repeat" as="select" {...input('repeat')}><option value="">Only once</option>{Object.entries(EVERY).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</Fld>
        <Fld label="Remind me" as="select" value={f.remind} onChange={e => set({ remind: e.target.value === '' ? '' : Number(e.target.value) })}>{times(f.whole).map(([v, l]) => <option key={v} value={v}>{l}</option>)}</Fld>
        {f.remind !== '' && robots.length > 0 && <><h3>Where</h3><Chips wrap label="Where" of={[...robots.map(r => [r.device_id, `${r.name} and phone`]), ['', 'Phone only']]} at={f.device_id} set={v => set({ device_id: v })} />
          <small>{f.device_id ? 'The robot says it aloud, so others in the room hear it.' : 'Turn on notifications in Profile, or your phone stays silent.'}</small></>}
        <Fld label="Place (optional)" maxLength={120} {...input('place')} />
        {!alone && <Sw label="Share with everyone at home" note="They see it, only you can change it" on={f.shared} set={v => set({ shared: v })} />}
        <button className="btn wide" disabled={busy}>Save</button>
        {id && <button type="button" className="link bad" onClick={async () => { if (confirm(f.repeat ? `Delete “${f.title}” and all its repeats?` : `Delete “${f.title}”?`) && await act(`/api/events/${id}`, 'DELETE', null, 'Deleted')) back() }}>Delete event</button>}
      </form>
    </Sub>
  )
}

export function Shopping() {
  const { act, go, home } = useApp()
  const [ls, load, err] = useLoad('/api/lists')
  const [apps] = useLoad('/api/apps')
  const [item, setItem] = useState('')
  const [busy, setBusy] = useState(false)
  return (
    <Sub title="Shopping">
      {!ls ? <Wait err={err} load={load} /> : !ls.items.length && <p className="dim">Nothing here yet.</p>}
      {ls?.items.map(i => (
        <div className="row" key={i.id}>
          <input className="tick" type="checkbox" id={`i${i.id}`} checked={!!i.done} onChange={async e => { await act(`/api/lists/${i.id}?done=${e.target.checked}`, 'PATCH'); load() }} />
          <label htmlFor={`i${i.id}`} style={{ flex: 1 }} className={i.done ? 'did' : ''}>{i.text}</label>
          <Rnd n="close" label={`Remove ${i.text}`} onClick={async () => { await act(`/api/lists/${i.id}`, 'DELETE'); load() }} />
        </div>
      ))}
      <form onSubmit={async e => { e.preventDefault(); if (item.trim() && await act('/api/lists', 'POST', { text: item.trim() })) { setItem(''); load() } }}>
        <Fld label="Add something" maxLength={100} value={item} onChange={e => setItem(e.target.value)} placeholder="Bread" /><button className="btn wide" disabled={!item.trim()}>Add</button>
      </form>
      <p className="dim" style={{ marginTop: 12 }}>Or say “add milk to my list”.</p>
      {apps?.swiggy.connected && home.me.role !== 'minor' && ls?.items.some(i => !i.done && i.list_name === 'shopping') && <Btn k="q wide" disabled={busy} onClick={async () => { setBusy(true); const r = await act('/api/order', 'POST'); setBusy(false); if (r) go('order') }}>{busy ? 'Looking in Instamart…' : 'Order this list from Instamart'}</Btn>}
    </Sub>
  )
}

export function NewAlarm() {
  const { act, home, me, robots, robot, back } = useApp()
  const [kind, setKind] = useState('alarm')
  const [label, setLabel] = useState('')
  const [time, setTime] = useState('06:30')
  const [mins, setMins] = useState(10)
  const [days, setDays] = useState([])
  const [on, setOn] = useState(robot?.device_id || '')
  const [who, setWho] = useState(home.me.account_id)
  const [tell, setTell] = useState(true)
  const [busy, setBusy] = useState(false)
  const kindTo = k => { setKind(k); if (k === 'medicine') { setTime('21:00'); setDays([1, 2, 3, 4, 5, 6, 7]) } else if (k !== 'timer') { setTime(k === 'alarm' ? '06:30' : '17:30'); setDays([]) } }
  const people = home.members.filter(m => m.account_id)
  async function save(e) {
    e.preventDefault()
    const [h, m] = time.split(':').map(Number), t = new Date()
    t.setHours(h, m, 0, 0); if (t <= new Date()) t.setDate(t.getDate() + 1)
    setBusy(true)
    const ok = await act('/api/alarms', 'POST', {
      kind, label: label.trim() || { alarm: 'Wake up', timer: 'Timer', reminder: 'Reminder', medicine: 'Medicine' }[kind], device_id: on, tell,
      for_account: kind === 'medicine' || !on || who !== home.me.account_id ? who : '',
      ...(kind === 'timer' ? { seconds_from_now: mins * 60 } : { trigger_at: Math.floor(t / 1000), days: [...days].sort().join('') }),
    }, 'Saved')
    setBusy(false); if (ok) back()
  }
  return (
    <Sub title="Add">
      <form onSubmit={save}>
        <Seg label="What" of={[['alarm', 'Alarm'], ['reminder', 'Reminder'], ['medicine', 'Medicine'], ['timer', 'Timer']]} at={kind} set={kindTo} />
        <Fld label={{ medicine: 'Medicine name', reminder: 'What should I say?' }[kind] || 'Name (optional)'} required={kind === 'medicine' || kind === 'reminder'} maxLength={80} value={label} onChange={e => setLabel(e.target.value)} placeholder={{ alarm: 'Wake up', reminder: 'Pick up Priya', medicine: 'Evening tablet', timer: 'Tea' }[kind]} />
        {kind === 'timer' ? <Fld label="Minutes" type="number" min="1" max="1440" required value={mins} onChange={e => setMins(Number(e.target.value))} /> : <>
          <Fld label="Time" type="time" required value={time} onChange={e => setTime(e.target.value)} style={{ fontSize: 30, textAlign: 'center' }} />
          <h3>Repeat</h3>
          <div className="days">{DAYS.map((d, i) => <button type="button" key={d} aria-label={d} aria-pressed={days.includes(i + 1)} onClick={() => setDays(days.includes(i + 1) ? days.filter(x => x !== i + 1) : [...days, i + 1])}>{d[0]}</button>)}</div>
          <small style={{ marginTop: 6 }}>{days.length === 7 ? 'Every day' : days.length ? '' : 'Only once'}</small></>}
        <h3>Where</h3><Chips wrap label="Where" of={[...robots.map(r => [r.device_id, r.name]), ['', 'Phone only']]} at={on} set={setOn} />
        {people.length > 1 && <><h3>For</h3><Chips wrap label="For" of={people.map(p => [p.account_id, p.me ? 'Me' : p.name])} at={who} set={setWho} /></>}
        {!on && <p className="dim">Turn on notifications in Profile, or your phone stays silent.</p>}
        {kind === 'medicine' && <><p className="note">I ask 3 times, 15 minutes apart, until someone says “taken” or taps it here.</p><Sw label="Tell the family if it’s missed" note="After the third time" on={tell} set={setTell} /></>}
        <button className="btn wide" disabled={busy}>Save</button>
      </form>
    </Sub>
  )
}

export function Routines() {
  const { act, robots, robot, notify } = useApp()
  const [d, load, err] = useLoad('/api/routines')
  const [f, setF] = useState({ name: '', time: '07:30', text: '', weather: true })
  if (!robot) return <Sub title="Daily routines"><p>Routines run on a robot. Add yours first.</p><Btn k="wide" to="add">Add device</Btn></Sub>
  return (
    <Sub title="Daily routines">
      {!d ? <Wait err={err} load={load} /> : d.routines.map((r, i) => (
        <div className={`row ${i ? '' : 'first'}`} key={r.id}><span className="time">{r.trigger_time}</span><div>{r.name}<small>{r.actions.find(a => a.type === 'speak')?.text}</small>
          <div className="links"><button type="button" className="link" onClick={() => act(`/api/routines/${r.id}/run`, 'POST', null, robots.some(x => x.online) ? 'Running now' : 'The robot is offline')}>Try it</button><button type="button" className="link bad" onClick={async () => { if (confirm(`Delete “${r.name}”?`)) { await act(`/api/routines/${r.id}`, 'DELETE'); load() } }}>Delete</button></div></div></div>
      ))}
      <h3>New routine</h3>
      <form onSubmit={async e => { e.preventDefault(); if (await act('/api/routines', 'POST', { device_id: robot.device_id, name: f.name.trim(), trigger_time: f.time, actions: [{ type: 'wave' }, { type: 'speak', text: f.text.trim() }, ...(f.weather ? [{ type: 'weather' }] : [])] }, 'Saved')) { setF({ ...f, name: '', text: '' }); load() } }}>
        <Fld label="Name" required maxLength={40} placeholder="Good morning" value={f.name} onChange={e => setF({ ...f, name: e.target.value })} />
        <Fld label="Every day at" type="time" required value={f.time} onChange={e => setF({ ...f, time: e.target.value })} />
        <Fld label={`What ${robot.name} says`} as="textarea" rows={2} required maxLength={300} placeholder="Good morning! Time for your walk." value={f.text} onChange={e => setF({ ...f, text: e.target.value })} />
        <Sw label="Then tell the weather" on={f.weather} set={v => setF({ ...f, weather: v })} />
        <button className="btn wide">Save</button>
      </form>
    </Sub>
  )
}

// ---------- Goals ----------
export function Goals() {
  const { act, robot } = useApp()
  const [g, load, err, setG] = useLoad('/api/goals')
  const [text, setText] = useState('')
  const put = async (path, method, body) => { const r = await act(`/api/goals${path}`, method, body); if (r) setG(r); return r }
  if (!g) return <Sub title="Goals"><Wait err={err} load={load} /></Sub>
  const done = g.today.filter(x => x.status === 'yes').length, all = g.today.length, name = robot?.name || 'Harikson'
  const more = g.yesterday.filter(t => !g.today.some(x => x.text.toLowerCase() === t.toLowerCase())).slice(0, g.max - all)
  return (
    <Sub title="Goals">
      {all > 0 && <div className="note y" role="status"><b>{done} of {all} done today</b><small>{g.streak ? `${g.streak.text}: ${g.streak.days} days in a row.` : done === all ? 'All done. Enjoy your evening!' : 'Small steps count.'}</small></div>}
      {!all && <p>What do you want to get done today? Pick up to {g.max}.</p>}
      {all > 0 && <h3>How did it go?</h3>}
      {g.today.map(x => <div key={x.id} style={{ paddingTop: 8 }}>
        <div className="bar"><span style={{ flex: 1 }}>{x.text}</span><button type="button" className="rnd" aria-label={`Remove ${x.text}`} onClick={() => put(`/${x.id}`, 'DELETE')}><Ic n="close" /></button></div>
        <div className="three" role="group" aria-label={x.text}>{[['yes', 'Yes'], ['partly', 'Partly'], ['no', 'Not today']].map(([v, l]) => <button type="button" key={v} aria-pressed={x.status === v} onClick={() => put(`/${x.id}`, 'PUT', { status: x.status === v ? '' : v })}>{l}</button>)}</div>
      </div>)}
      {g.smaller && <div className="note">This one was hard {g.smaller.missed} times. Try “{g.smaller.text}” instead?<br /><button type="button" className="link" onClick={() => put(`/${g.smaller.id}`, 'PUT', { text: g.smaller.text })}>Yes, make it smaller</button></div>}
      {all < g.max && <form onSubmit={async e => { e.preventDefault(); if (await put('', 'POST', { text: text.trim() })) setText('') }}>
        <Fld label={all ? 'Add another' : 'My goal'} minLength={2} maxLength={80} placeholder="Walk 20 minutes" value={text} onChange={e => setText(e.target.value)} />
        <button className="btn wide" disabled={text.trim().length < 2}>Add goal</button></form>}
      {more.length > 0 && <Btn k="q wide" onClick={async () => { for (const t of more) if (!await put('', 'POST', { text: t })) break }}>Same as last time: {more.join(', ')}</Btn>}
      <h3>This week</h3>
      <div className="week">{g.week.map((w, i) => <div key={w.day} className={i === 6 ? 't' : ''} role="img" aria-label={`${w.day}: ${w.done} of ${w.total} done`}><i style={{ height: 6 + w.done * 21 }} />{new Date(`${w.day}T12:00`).toLocaleDateString('en-IN', { weekday: 'narrow' })}</div>)}</div>
      <Sw label="Private" note={g.private ? `${name} won’t say your goals aloud unless it knows it’s you` : `${name} may tell your goals to people at home`} on={g.private} set={v => put('/private', 'PUT', { on: v })} />
      <p className="dim" style={{ marginTop: 10 }}>{name} asks in the morning what you plan, and at 8 pm how it went.</p>
    </Sub>
  )
}
