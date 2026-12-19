import { useEffect, useState } from 'react'

const RESULT = { answered: 'Answered', missed: 'Missed', declined: 'Declined', 'no answer': 'No answer' }
const length = s => s < 60 ? `${s} s` : `${Math.floor(s / 60)} min ${s % 60} s`

// Robot calls: start one, answer, mute or end it from the app, history, who may call
export default function Calls({ req, notify, devices, people, when }) {
  const [data, setData] = useState(null)
  const [from, setFrom] = useState('')
  const [to, setTo] = useState('')
  const online = devices.filter(d => d.online)
  const robot = online.some(d => d.device_id === from) ? from : online[0]?.device_id || ''

  const load = () => req('/api/calls').then(setData).catch(() => {})
  useEffect(() => {
    load()
    const t = setInterval(() => document.hidden || load(), 4000)
    return () => clearInterval(t)
  }, [])

  const act = async (path, body, method = 'POST') => {
    try { const r = await req(path, { method, body: JSON.stringify(body) }); if (r.say) notify(r.say) } catch (e) { notify(e.message) }
    load()
  }
  if (!data) return null
  const name = id => devices.find(d => d.device_id === id)?.name || id

  return (
    <div className="card" style={{ marginTop: 18 }}>
      <div className="card-title"><h3>Calls</h3></div>
      <p className="muted">Your robot calls theirs. Say "Harikson, call Sunita". When it rings, say "answer" or "decline". In a call, say "Harikson", then "end call", "mute" or "unmute". In a group, one side talks at a time. Calls are not recorded.</p>

      {data.live.map(c => c.mine.map(m => (
        <div className="list-row between" key={c.id + m.device_id} role="status">
          <div>
            <b>{c.peer}</b> <span className="badge accent">{m.state === 'ringing' ? 'Incoming call' : c.state === 'ringing' ? 'Calling…' : m.state === 'gone' ? 'Reconnecting…' : 'In call'}</span>
            <div className="muted">on {name(m.device_id)}{c.state === 'active' && c.people.length > 2 ? ` · with ${c.people.join(', ')}` : ''}{m.muted ? ' · muted' : ''}</div>
          </div>
          <div className="row">
            {m.state === 'ringing' && <button className="btn" onClick={() => act(`/api/calls/${c.id}/answer`, m)}>Answer</button>}
            {m.state === 'in' && c.state === 'active' && <button className="btn ghost" onClick={() => act(`/api/calls/${c.id}/${m.muted ? 'unmute' : 'mute'}`, m)}>{m.muted ? 'Unmute' : 'Mute'}</button>}
            <button className="btn danger" onClick={() => act(`/api/calls/${c.id}/end`, m)}>{m.state === 'ringing' ? 'Decline' : 'End call'}</button>
          </div>
        </div>
      )))}

      <div className="row" style={{ marginTop: 8 }}>
        {online.length > 1 && (
          <select aria-label="Call from" value={robot} onChange={e => setFrom(e.target.value)}>
            {online.map(d => <option key={d.device_id} value={d.device_id}>From {d.name}</option>)}
          </select>
        )}
        <select aria-label="Call to" style={{ flex: 1 }} value={to} onChange={e => setTo(e.target.value)}>
          <option value="">Who to call…</option>
          {people}
        </select>
        <button className="btn" disabled={!to || !robot} onClick={() => act('/api/calls', { device_id: robot, to })}>Call</button>
      </div>
      {!robot && <p className="muted" style={{ marginTop: 8 }}>Your robot must be online to call.</p>}

      <label style={{ display: 'block', marginTop: 12 }}>
        <span className="muted">When people from my circles call</span>
        <select style={{ marginTop: 4, width: '100%' }} value={data.mode} onChange={e => act('/api/tenant/calls', { mode: e.target.value }, 'PUT')}>
          <option value="receptionist">Ring 25 s, then take a message</option>
          <option value="ring">Ring only, no message</option>
          <option value="off">Do not take calls (my own robots still can)</option>
        </select>
      </label>

      {data.history.length > 0 && (
        <details style={{ marginTop: 12 }}>
          <summary>Recent calls ({data.history.length})</summary>
          {data.history.map(h => (
            <div className="list-row between" key={h.id}>
              <div>
                <div>{h.direction === 'out' ? '↗' : '↙'} <b>{h.peer}</b></div>
                <div className="muted">{when(h.started_at)}</div>
              </div>
              <span className="muted" style={h.result === 'missed' ? { color: 'var(--rose)' } : undefined}>{h.result === 'answered' ? length(h.seconds) : RESULT[h.result] || h.result}</span>
            </div>
          ))}
        </details>
      )}
    </div>
  )
}
