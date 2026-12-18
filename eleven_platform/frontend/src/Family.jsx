import { useEffect, useState } from 'react'

const ROLES = { owner: 'Owner', adult: 'Adult', minor: 'Child' }
const pinOk = p => /^\d{4,6}$/.test(p)

// Family members who share this account's robots, each with a spoken PIN and private memory
export default function Family({ req, notify }) {
  const [list, setList] = useState(null)
  const [form, setForm] = useState({ name: '', role: 'adult', pin: '' })
  const [pins, setPins] = useState({})       // per person: the PIN typed to open or change
  const [opened, setOpened] = useState({})

  const call = async (path, method, body) => {
    try { const r = await req(`/api/family${path}`, { method, ...(body ? { body: JSON.stringify(body) } : {}) }); if (r.profiles) setList(r.profiles); return r }
    catch (e) { notify(e.message) }
  }
  useEffect(() => { call('', 'GET') }, [])
  if (!list) return null
  const hasOwner = list.some(p => p.role === 'owner')
  const setPin = (id, k, v) => setPins({ ...pins, [id]: { ...pins[id], [k]: v.replace(/\D/g, '') } })

  return (
    <div className="card" style={{ maxWidth: 560, marginTop: 18 }}>
      <div className="card-title"><h3>Family</h3><span className="badge accent">{list.length} / 10</span></div>
      <p className="muted">Say "Harikson, I am Priya" and then the PIN to open your own memory. It locks by itself after 5 quiet minutes. Without a PIN the robot uses only what the whole household shares.</p>
      {!hasOwner && <p className="muted"><b>Add yourself as Owner first.</b> After that only you can hear your messages or delete household memories by voice, and messages to other people need a PIN.</p>}
      {list.map(p => {
        const x = pins[p.id] || {}
        return (
          <div className="list-row" key={p.id} style={{ display: 'block', marginTop: 8 }}>
            <div className="between">
              <span><b>{p.name}</b> <span className="muted">{ROLES[p.role]}</span></span>
              <button className="btn ghost" onClick={() => confirm(`Remove ${p.name}? Their private memories and conversations are deleted too.`) && call(`/${p.id}`, 'DELETE')}>Remove</button>
            </div>
            {p.role === 'minor' && (
              <>
                <label className="row" style={{ margin: '8px 0', gap: 6 }}>
                  <input type="checkbox" style={{ width: 'auto', margin: 0 }} checked={!!p.can_message} onChange={e => call(`/${p.id}`, 'PUT', { can_message: e.target.checked })} />
                  May message people in Circles
                </label>
                <ChildQuiet key={p.quiet_start + p.quiet_end} p={p} save={b => call(`/${p.id}`, 'PUT', b)} />
              </>
            )}
            <details style={{ marginTop: 8 }}>
              <summary className="muted">{p.role === 'adult' ? 'Private memory and PIN' : 'PIN'}</summary>
              {p.role === 'adult' && (
                <>
                  <p className="muted">Only {p.name}'s PIN opens this. It is not shown anywhere else in the account.</p>
                  <div className="row">
                    <input type="password" inputMode="numeric" autoComplete="off" aria-label="Current PIN" placeholder="Current PIN" maxLength={6} style={{ flex: 1 }} value={x.old || ''} onChange={e => setPin(p.id, 'old', e.target.value)} />
                    <button className="btn ghost" disabled={!pinOk(x.old || '')} onClick={async () => { const r = await call(`/${p.id}/open`, 'POST', { pin: x.old }); if (r) setOpened({ ...opened, [p.id]: r.memories }) }}>Open</button>
                    {opened[p.id] && <button className="btn ghost" onClick={() => { setOpened({ ...opened, [p.id]: null }); setPins({ ...pins, [p.id]: {} }) }}>Close</button>}
                  </div>
                  {opened[p.id]?.length === 0 && <p className="muted">Nothing saved yet.</p>}
                  {opened[p.id]?.map(m => <div className="list-row" key={m.id} style={{ marginTop: 6 }}>{m.text}</div>)}
                </>
              )}
              <div className="row" style={{ marginTop: 8 }}>
                <input type="password" inputMode="numeric" autoComplete="new-password" aria-label="New PIN" placeholder="New PIN (4 to 6 digits)" maxLength={6} style={{ flex: 1 }} value={x.pin || ''} onChange={e => setPin(p.id, 'pin', e.target.value)} />
                <button className="btn ghost" disabled={!pinOk(x.pin || '') || (p.role === 'adult' && !pinOk(x.old || ''))} onClick={async () => {
                  if (await call(`/${p.id}`, 'PUT', { pin: x.pin, old_pin: x.old || '' })) { notify('PIN changed'); setPins({ ...pins, [p.id]: {} }) }
                }}>Change PIN</button>
              </div>
            </details>
          </div>
        )
      })}
      <div className="row" style={{ marginTop: 12 }}>
        <input style={{ flex: 2 }} maxLength={30} placeholder="Name, as you say it" value={form.name} onChange={e => setForm({ ...form, name: e.target.value })} />
        <select style={{ flex: 1 }} aria-label="Role" value={form.role} onChange={e => setForm({ ...form, role: e.target.value })}>
          {Object.entries(ROLES).filter(([k]) => k !== 'owner' || !hasOwner).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
        </select>
        <input style={{ flex: 1 }} type="password" inputMode="numeric" autoComplete="new-password" aria-label="PIN" maxLength={6} placeholder="PIN" value={form.pin} onChange={e => setForm({ ...form, pin: e.target.value.replace(/\D/g, '') })} />
        <button className="btn" disabled={form.name.trim().length < 2 || !pinOk(form.pin)} onClick={async () => {
          if (await call('', 'POST', form)) setForm({ name: '', role: 'adult', pin: '' })
        }}>Add</button>
      </div>
    </div>
  )
}

function ChildQuiet({ p, save }) {
  const [q, setQ] = useState({ quiet_start: p.quiet_start, quiet_end: p.quiet_end })
  return (
    <div className="row">
      <span className="muted">Quiet time</span>
      <input type="time" aria-label="Quiet from" value={q.quiet_start} onChange={e => setQ({ ...q, quiet_start: e.target.value })} />
      <input type="time" aria-label="Quiet until" value={q.quiet_end} onChange={e => setQ({ ...q, quiet_end: e.target.value })} />
      <button className="btn ghost" onClick={() => save(q)}>Save</button>
      {p.quiet_start && <button className="btn ghost" onClick={() => save({ quiet_start: '', quiet_end: '' })}>Off</button>}
    </div>
  )
}
