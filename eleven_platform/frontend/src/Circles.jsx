import { useEffect, useState } from 'react'
import Calls from './Calls.jsx'
import { report } from './Help.jsx'
import Vault, { Recorder } from './Vault.jsx'

// Circle tab: circles (friends / graduation), invites, roles, and the message inbox.
// The recording needs the login token, so it is fetched when asked for
function Voice({ id, token, notify }) {
  const [url, setUrl] = useState('')
  useEffect(() => () => url && URL.revokeObjectURL(url), [url])
  return url ? <audio src={url} controls autoPlay style={{ width: '100%', marginTop: 6 }} /> : (
    <button className="btn ghost" style={{ marginTop: 6 }} onClick={async () => {
      const r = await fetch(`/api/messages/${id}/audio`, { headers: { Authorization: `Bearer ${token}` } })
      if (r.ok) setUrl(URL.createObjectURL(await r.blob())); else notify('This recording has expired. The text stays.')
    }}>▶ Play recording</button>
  )
}

export default function Circles({ req, notify, devices, me, token, tenant, reload }) {
  const [away, setAway] = useState(tenant?.away_note || '')
  const saveAway = async on => {
    try { await req('/api/tenant/away', { method: 'PUT', body: JSON.stringify({ on, note: on ? away : '' }) }); if (!on) setAway(''); notify(on ? 'Away: messages are held' : 'Welcome back'); reload() }
    catch (e) { notify(e.message) }
  }
  const [memory] = useState(() => new URLSearchParams(location.search).get('memory') || '')  // link to one memory: circle.item
  const [open, setOpen] = useState(memory.split('.')[0])
  const [circles, setCircles] = useState([])
  const [blocked, setBlocked] = useState([])
  const [inbox, setInbox] = useState([])
  const [form, setForm] = useState({ name: '', kind: 'friends', college: '', batch: '', grad_year: '' })
  const [code, setCode] = useState(() => new URLSearchParams(location.search).get('join') || '')
  const [msg, setMsg] = useState({ to: '', text: '' })

  const load = async () => {
    try {
      const [c, m] = await Promise.all([req('/api/circles'), req('/api/messages')])
      setCircles(c.circles); setBlocked(c.blocked); setInbox(m.messages)
    } catch (e) { notify(e.message) }
  }
  useEffect(() => { load() }, [])

  const act = async (path, method = 'POST', body) => {
    try { await req(path, { method, ...(body ? { body: JSON.stringify(body) } : {}) }); await load(); return true }
    catch (e) { notify(e.message); return false }
  }
  const link = c => `${location.origin}/app/?join=${c.invite_code}`
  const unheard = inbox.filter(m => !m.heard).length
  const when = ts => new Date(ts * 1000).toLocaleString('en-IN', { dateStyle: 'medium', timeStyle: 'short' })

  const people = <>
    {devices.map(d => <option key={d.device_id} value={d.name}>🤖 {d.name}</option>)}
    {circles.map(c => <option key={c.id} value={c.name}>👥 {c.name} (everyone)</option>)}
    {[...new Map(circles.flatMap(c => c.members).filter(m => m.tenant_id !== me).map(m => [m.tenant_id, m])).values()]
      .map(m => <option key={m.tenant_id} value={m.name}>{m.name}</option>)}
  </>

  return (
    <>
      <Calls req={req} notify={notify} devices={devices} people={people} when={when} />
      <div className="grid-2" style={{ marginTop: 18 }}>
        <div className="card">
          <div className="card-title"><h3>Join a Circle</h3></div>
          <p className="muted">Got an invite link or code from a friend? Enter the 8-letter code.</p>
          <div className="row">
            <input style={{ flex: 1, textTransform: 'uppercase' }} maxLength={12} value={code} placeholder="AB7KQ2MZ" onChange={e => setCode(e.target.value)} />
            <button className="btn" disabled={code.trim().length < 6} onClick={async () => {
              if (await act('/api/circles/join', 'POST', { code: code.trim() })) {
                setCode(''); history.replaceState(null, '', '/app/'); notify('Joined!')
              }
            }}>Join</button>
          </div>
        </div>
        <div className="card">
          <div className="card-title"><h3>Create a Circle</h3></div>
          <input value={form.name} maxLength={60} placeholder="Circle name, e.g. College Gang" onChange={e => setForm({ ...form, name: e.target.value })} />
          <select style={{ marginTop: 8 }} value={form.kind} onChange={e => setForm({ ...form, kind: e.target.value })}>
            <option value="friends">Friends &amp; family</option>
            <option value="graduation">Graduation batch</option>
          </select>
          {form.kind === 'graduation' && (
            <div className="row" style={{ marginTop: 8 }}>
              <input style={{ flex: 2 }} placeholder="College" value={form.college} onChange={e => setForm({ ...form, college: e.target.value })} />
              <input style={{ flex: 1 }} placeholder="Batch" value={form.batch} onChange={e => setForm({ ...form, batch: e.target.value })} />
              <input style={{ flex: 1 }} type="number" placeholder="Year" value={form.grad_year} onChange={e => setForm({ ...form, grad_year: e.target.value })} />
            </div>
          )}
          <button className="btn" style={{ marginTop: 10, width: '100%' }} disabled={!form.name.trim()} onClick={async () => {
            if (await act('/api/circles', 'POST', { ...form, grad_year: Number(form.grad_year) || 0 })) {
              setForm({ name: '', kind: 'friends', college: '', batch: '', grad_year: '' }); notify('Circle created. Share its invite link.')
            }
          }}>Create</button>
        </div>
      </div>

      {circles.map(c => (
        <div className="card" key={c.id} style={{ marginTop: 18 }}>
          <div className="card-title">
            <h3>{c.name}</h3>
            <div className="row">
              <span className="badge accent">{c.kind === 'graduation' ? `🎓 ${[c.college, c.batch, c.grad_year || ''].filter(Boolean).join(' · ')}` : `${c.members.length} members`}</span>
              <button className="btn" onClick={() => setOpen(open === c.id ? '' : c.id)}>{open === c.id ? 'Hide vault' : '📸 Memory Vault'}</button>
            </div>
          </div>
          {c.invite_code && (
            <div className="list-row between">
              <span>Invite: <code style={{ userSelect: 'all' }}>{c.invite_code}</code></span>
              <div className="row">
                <button className="btn ghost" onClick={async () => {
                  const url = link(c)
                  if (navigator.share) navigator.share({ title: `Join ${c.name} on Harikson`, url }).catch(() => {})
                  else { await navigator.clipboard.writeText(url); notify('Invite link copied') }
                }}>Share link</button>
                <button className="btn ghost" onClick={() => confirm('Make a new code? The old link stops working.') && act(`/api/circles/${c.id}/code`)}>New code</button>
              </div>
            </div>
          )}
          {c.members.map(m => (
            <div className="list-row between" key={m.tenant_id}>
              <span><b>{m.name}</b> <span className="muted">{m.role !== 'member' ? m.role : ''}{m.tenant_id === me ? ' (you)' : ''}</span></span>
              {m.tenant_id !== me && (
                <div className="row">
                  {c.my_role === 'owner' && m.role !== 'owner' && (
                    <button className="btn ghost" onClick={() => act(`/api/circles/${c.id}/members/${m.tenant_id}`, 'PUT', { role: m.role === 'admin' ? 'member' : 'admin' })}>
                      {m.role === 'admin' ? 'Make member' : 'Make admin'}</button>
                  )}
                  {(c.my_role === 'owner' || (c.my_role === 'admin' && m.role === 'member')) && (
                    <button className="btn ghost" onClick={() => confirm(`Remove ${m.name}?`) && act(`/api/circles/${c.id}/members/${m.tenant_id}`, 'DELETE')}>Remove</button>
                  )}
                  {!blocked.some(b => b.tenant_id === m.tenant_id) && (
                    <button className="btn ghost" onClick={() => confirm(`Block ${m.name}? No messages either way.`) && act('/api/blocks', 'POST', { tenant_id: m.tenant_id })}>Block</button>
                  )}
                </div>
              )}
            </div>
          ))}
          <div className="row" style={{ marginTop: 12 }}>
            <label className="row" style={{ margin: 0, gap: 6 }}>
              <input type="checkbox" style={{ width: 'auto', margin: 0 }} checked={c.muted} onChange={e => act(`/api/circles/${c.id}/me`, 'PUT', { muted: e.target.checked })} />
              Mute (messages wait in the inbox)
            </label>
            <select value={c.device_id || ''} onChange={e => act(`/api/circles/${c.id}/me`, 'PUT', { device_id: e.target.value })}>
              <option value="">Any of my robots announces</option>
              {devices.map(d => <option key={d.device_id} value={d.device_id}>Only {d.name}</option>)}
            </select>
            <button className="btn danger" onClick={() => {
              if (c.my_role === 'owner' && confirm(`Delete ${c.name} for everyone?`)) act(`/api/circles/${c.id}`, 'DELETE')
              else if (c.my_role !== 'owner' && confirm(`Leave ${c.name}?`)) act(`/api/circles/${c.id}/me`, 'DELETE')
            }}>{c.my_role === 'owner' ? 'Delete' : 'Leave'}</button>
            {c.my_role !== 'owner' && <button className="btn ghost" onClick={() => report(req, notify, { circle_id: c.id })}>Report</button>}
            {c.my_role === 'owner' && c.members.length > 1 && (
              <button className="btn ghost" onClick={() => confirm('Leave? The longest-standing admin (or member) becomes owner.') && act(`/api/circles/${c.id}/me`, 'DELETE')}>Leave</button>
            )}
          </div>
          {!!c.suspended && <p style={{ color: 'var(--rose)' }}>This circle is suspended while support looks at a report. {['owner', 'admin'].includes(c.my_role) && 'You can appeal in Help.'}</p>}
          {open === c.id && <Vault focus={memory.split('.')[0] === c.id ? memory.split('.')[1] : ''} circle={c} req={req} notify={notify} token={token} devices={devices} me={me} onClose={() => setOpen('')} />}
        </div>
      ))}

      <div className="card" style={{ marginTop: 18 }}>
        <div className="card-title">
          <h3>Messages</h3>
          <div className="row">
            {unheard > 0 && <span className="badge accent">{unheard} new</span>}
            {unheard > 0 && <button className="btn ghost" onClick={() => act('/api/messages/read')}>Mark all heard</button>}
          </div>
        </div>
        <p className="muted">Say "Harikson, send a message to Sunita: dinner at 8", "… to College Gang: …" or "… to Kitchen Robot: …". "Play my messages" reads new ones. Quiet hours (Personalize) hold announcements.</p>
        <div className="row">
          <select value={msg.to} onChange={e => setMsg({ ...msg, to: e.target.value })}>
            <option value="">To…</option>
            {people}
          </select>
          <input style={{ flex: 1 }} maxLength={300} value={msg.text} placeholder="Dinner is ready" onChange={e => setMsg({ ...msg, text: e.target.value })} />
          <button className="btn" disabled={!msg.to || !msg.text.trim()} onClick={async () => {
            try { const r = await req('/api/messages', { method: 'POST', body: JSON.stringify(msg) }); notify(r.detail); setMsg({ ...msg, text: '' }); load() }
            catch (e) { notify(e.message) }
          }}>Send</button>
          <Recorder notify={notify} disabled={!msg.to} label="🎙 Send my voice" onDone={async f => {
            try { const r = await req(`/api/messages/voice?to=${encodeURIComponent(msg.to)}`, { method: 'POST', body: f, headers: { 'Content-Type': f.type } }); notify(r.detail); load() }
            catch (e) { notify(e.message) }
          }} />
        </div>
        <div className="list-row" style={{ display: 'block', marginTop: 10 }}>
          <b>Receptionist</b> {!!tenant?.away && <span className="badge accent">Away</span>}
          <div className="muted">When you are away your robots stay silent, messages wait here, and senders hear your note.</div>
          <div className="row" style={{ marginTop: 8 }}>
            <input style={{ flex: 1 }} maxLength={120} placeholder="Note for senders, e.g. back at 6" value={away} onChange={e => setAway(e.target.value)} />
            <button className="btn" onClick={() => saveAway(true)}>{tenant?.away ? 'Update note' : 'I am away'}</button>
            {!!tenant?.away && <button className="btn ghost" onClick={() => saveAway(false)}>I am back</button>}
          </div>
        </div>
        {inbox.length === 0 && <p className="muted" style={{ marginTop: 12 }}>No messages yet.</p>}
        {inbox.map(m => (
          <div className="list-row between" key={m.id} style={{ marginTop: 8, opacity: m.heard ? 0.7 : 1 }}>
            <div>
              <div>{!m.heard && '● '}<b>{m.from_name}</b>{m.circle_name ? ` · ${m.circle_name}` : ''} {!!m.urgent && <span className="badge" style={{ color: 'var(--rose)' }}>Urgent</span>}</div>
              {m.summary && <div><b>{m.summary}</b></div>}
              <div className={m.summary ? 'muted' : ''}>{m.text}</div>
              {!!m.voice && <Voice id={m.id} token={token} notify={notify} />}
              <div className="muted">{when(m.created_at)}</div>
            </div>
            <div className="row">
              {devices.length > 0 && <button className="btn ghost" onClick={async () => (await act(`/api/messages/${m.id}/remind`, 'POST', { minutes: 60 })) && notify('Your robot will remind you in 1 hour')}>Remind me</button>}
              {!!m.from_other && <button className="btn ghost" onClick={() => report(req, notify, { message_id: m.id })}>Report</button>}
              <button className="btn ghost" onClick={() => act(`/api/messages/${m.id}`, 'DELETE')}>Delete</button>
            </div>
          </div>
        ))}
      </div>

      {blocked.length > 0 && (
        <div className="card" style={{ marginTop: 18 }}>
          <div className="card-title"><h3>Blocked</h3></div>
          {blocked.map(b => (
            <div className="list-row between" key={b.tenant_id}>
              <span>{b.name}</span>
              <button className="btn ghost" onClick={() => act(`/api/blocks/${b.tenant_id}`, 'DELETE')}>Unblock</button>
            </div>
          ))}
        </div>
      )}
    </>
  )
}
