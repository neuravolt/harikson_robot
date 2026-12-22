import { useEffect, useRef, useState } from 'react'

const fmtDay = ts => new Date(ts * 1000).toLocaleDateString('en-IN', { dateStyle: 'medium' })
const toTs = v => v ? Math.floor(new Date(v).getTime() / 1000) : 0
const mb = n => `${(n / 1048576).toFixed(n < 10485760 ? 1 : 0)} MB`

// Files need the login token, so they are fetched and shown from a blob URL
function Media({ item, token, auto }) {
  const [url, setUrl] = useState('')
  const [busy, setBusy] = useState(false)
  const load = async () => {
    setBusy(true)
    try {
      const r = await fetch(`/api/vault/${item.id}/file`, { headers: { Authorization: `Bearer ${token}` } })
      if (r.ok) setUrl(URL.createObjectURL(await r.blob()))
    } finally { setBusy(false) }
  }
  useEffect(() => { if (auto) load() }, [item.id])
  useEffect(() => () => url && URL.revokeObjectURL(url), [url])
  if (!url) return <button className="btn ghost" disabled={busy} onClick={load}>{busy ? 'Loading…' : item.kind === 'photo' ? '🖼 Show photo' : item.kind === 'video' ? '▶ Play video' : '▶ Play voice note'}</button>
  if (item.kind === 'photo') return <img src={url} alt={item.caption} style={{ width: '100%', borderRadius: 12, maxHeight: 420, objectFit: 'cover' }} />
  if (item.kind === 'video') return <video src={url} controls autoPlay style={{ width: '100%', borderRadius: 12 }} />
  return <audio src={url} controls autoPlay style={{ width: '100%' }} />
}

export function Recorder({ onDone, notify, label = '🎙 Record voice note', disabled }) {
  const rec = useRef(null)
  const [on, setOn] = useState(false)
  async function start() {
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
      const r = new MediaRecorder(stream)
      const parts = []
      r.ondataavailable = e => parts.push(e.data)
      r.onstop = () => { stream.getTracks().forEach(t => t.stop()); onDone(new File(parts, 'voice-note', { type: r.mimeType.split(';')[0] })) }
      r.start(); rec.current = r; setOn(true)
    } catch { notify('Allow the microphone to record a voice note') }
  }
  return on
    ? <button className="btn danger" onClick={() => { rec.current.stop(); setOn(false) }}>■ Stop recording</button>
    : <button className="btn ghost" disabled={disabled} onClick={start}>{label}</button>
}

export default function Vault({ focus, circle, req, notify, token, devices, me, onClose }) {
  const [v, setV] = useState(null)
  const [deleted, setDeleted] = useState(false)
  const [showArchived, setShowArchived] = useState(false)
  const [add, setAdd] = useState({ file: null, caption: '', taken: '', unlock: '' })
  const [uploading, setUploading] = useState(false)
  const [comment, setComment] = useState({})
  const [extras, setExtras] = useState({ dates: [], polls: [], scheduled: [] })
  const [date, setDate] = useState({ label: '', when: '' })
  const [poll, setPoll] = useState({ question: '', options: '', days: 7 })
  const [capsule, setCapsule] = useState({ text: '', when: '' })
  const manage = it => it.tenant_id === me || ['owner', 'admin'].includes(circle.my_role)
  const cid = circle.id
  useEffect(() => { if (focus && v) document.getElementById(`memory-${focus}`)?.scrollIntoView({ block: 'center' }) }, [focus, !!v])

  const load = () => req(`/api/circles/${cid}/vault?deleted=${deleted}`).then(setV).catch(e => notify(e.message))
  const loadExtras = async () => {
    try {
      const [d, p, s] = await Promise.all([req(`/api/circles/${cid}/dates`), req(`/api/circles/${cid}/polls`), req('/api/messages/scheduled')])
      setExtras({ dates: d.dates, polls: p.polls, scheduled: s.scheduled.filter(x => x.circle_id === cid) })
    } catch (e) { notify(e.message) }
  }
  useEffect(() => { load() }, [deleted])
  useEffect(() => { loadExtras() }, [])
  const act = async (path, method = 'POST', body, after = load) => {
    try { const r = await req(path, { method, ...(body ? { body: JSON.stringify(body) } : {}) }); await after(); return r } catch (e) { notify(e.message) }
  }

  async function upload(note) {
    const f = add.file
    const kind = note ? 'note' : f.type.startsWith('image/') ? 'photo' : f.type.startsWith('video/') ? 'video' : 'voice'
    const q = new URLSearchParams({ kind, caption: add.caption, taken_at: toTs(add.taken), unlock_at: toTs(add.unlock) })
    setUploading(true)
    try {
      await req(`/api/vault/upload/${cid}?${q}`, { method: 'POST', body: note ? '' : f, headers: { 'Content-Type': note ? 'text/plain' : f.type } })
      setAdd({ file: null, caption: '', taken: '', unlock: '' }); notify(add.unlock ? 'Time capsule sealed' : 'Added to the vault'); load()
    } catch (e) { notify(e.message) } finally { setUploading(false) }
  }

  async function exportZip() {
    notify('Preparing the download…')
    const r = await fetch(`/api/circles/${cid}/vault/export`, { headers: { Authorization: `Bearer ${token}` } })
    if (!r.ok) return notify('Export failed')
    const a = document.createElement('a')
    a.href = URL.createObjectURL(await r.blob()); a.download = `${circle.name}_memories.zip`; a.click()
  }

  if (!v) return <div className="card" style={{ marginTop: 18 }}>Loading vault…</div>
  const items = v.items.filter(i => deleted || showArchived || !i.archived)
  const byMonth = items.reduce((g, i) => {
    const k = new Date(i.taken_at * 1000).toLocaleDateString('en-IN', { month: 'long', year: 'numeric' })
    ;(g[k] = g[k] || []).push(i); return g
  }, {})
  const online = devices.filter(d => d.online)

  return (
    <div className="card" style={{ marginTop: 18 }}>
      <div className="card-title">
        <h3>📸 {circle.name} · Memory Vault</h3>
        <div className="row">
          <button className="btn ghost" onClick={exportZip}>Download all</button>
          <button className="btn ghost" onClick={onClose}>Close</button>
        </div>
      </div>
      <div className="muted">{mb(v.used)} of {mb(v.quota)} used</div>
      <div style={{ height: 6, background: 'rgba(255,255,255,.08)', borderRadius: 3, margin: '6px 0 14px' }}>
        <div style={{ width: `${Math.min(100, (v.used / v.quota) * 100)}%`, height: '100%', background: 'var(--accent, #7aa2ff)', borderRadius: 3 }} />
      </div>

      {!deleted && (
        <div className="list-row" style={{ display: 'block' }}>
          <div className="row">
            <input type="file" accept="image/*,video/*,audio/*" onChange={e => setAdd({ ...add, file: e.target.files[0] || null })} />
            <Recorder notify={notify} onDone={file => setAdd(a => ({ ...a, file }))} />
          </div>
          {add.file && <div className="muted" style={{ marginTop: 6 }}>{add.file.name} · {mb(add.file.size)}</div>}
          <textarea rows={2} style={{ marginTop: 8 }} maxLength={500} placeholder={add.file ? 'Caption' : 'Or write a note: a story, an inside joke, a message to the batch'}
            value={add.caption} onChange={e => setAdd({ ...add, caption: e.target.value })} />
          <div className="row" style={{ marginTop: 8 }}>
            <label className="muted" style={{ margin: 0 }}>When <input type="date" value={add.taken} onChange={e => setAdd({ ...add, taken: e.target.value })} /></label>
            <label className="muted" style={{ margin: 0 }}>🔒 Time capsule, opens <input type="date" value={add.unlock} min={new Date(Date.now() + 864e5).toISOString().slice(0, 10)} onChange={e => setAdd({ ...add, unlock: e.target.value })} /></label>
          </div>
          <div className="row" style={{ marginTop: 8 }}>
            <button className="btn" disabled={!add.file || uploading} onClick={() => upload(false)}>{uploading ? 'Uploading…' : 'Add file'}</button>
            <button className="btn ghost" disabled={!!add.file || !add.caption.trim() || uploading} onClick={() => upload(true)}>Add note</button>
          </div>
        </div>
      )}

      <div className="row" style={{ margin: '14px 0' }}>
        <label className="row" style={{ margin: 0, gap: 6 }}><input type="checkbox" style={{ width: 'auto', margin: 0 }} checked={deleted} onChange={e => setDeleted(e.target.checked)} /> Recently deleted (30 days)</label>
        {!deleted && <label className="row" style={{ margin: 0, gap: 6 }}><input type="checkbox" style={{ width: 'auto', margin: 0 }} checked={showArchived} onChange={e => setShowArchived(e.target.checked)} /> Show archived</label>}
      </div>

      {items.length === 0 && <p className="muted">{deleted ? 'Nothing deleted.' : 'No memories yet. Add the first photo, video, voice note or story.'}</p>}
      {Object.entries(byMonth).map(([month, list]) => (
        <div key={month}>
          <h4 style={{ margin: '18px 0 8px' }}>{month}</h4>
          {list.map(it => (
            <div className="list-row" key={it.id} id={`memory-${it.id}`} style={{ display: 'block', marginBottom: 10, opacity: it.archived ? 0.6 : 1, outline: String(it.id) === focus ? '2px solid var(--cyan)' : 'none' }}>
              <div className="between">
                <span><b>{it.by_name}</b> <span className="muted">· {fmtDay(it.taken_at)}{it.archived ? ' · archived' : ''}</span></span>
                {it.locked && <span className="badge">🔒 opens {fmtDay(it.unlock_at)}</span>}
              </div>
              {it.locked && it.tenant_id !== me ? <p className="muted">A sealed time capsule. It opens on {fmtDay(it.unlock_at)}.</p> : (
                <>
                  {it.kind === 'note' ? <p style={{ whiteSpace: 'pre-wrap' }}>{it.caption}</p> : (
                    <div style={{ margin: '8px 0' }}><Media item={it} token={token} auto={it.kind === 'photo' && !deleted} /></div>
                  )}
                  {it.kind !== 'note' && it.caption && <p>{it.caption}</p>}
                </>
              )}
              {deleted ? (
                it.removed ? <span className="muted">Removed by support after a report</span> : manage(it) && <button className="btn" onClick={() => act(`/api/vault/${it.id}/restore`)}>Restore</button>
              ) : !it.locked && (
                <>
                  <div className="row" style={{ gap: 4 }}>
                    {v.reactions.map(e => (
                      <button key={e} className={`btn ${it.my_reaction === e ? '' : 'ghost'}`} style={{ padding: '4px 8px' }}
                        onClick={() => act(`/api/vault/${it.id}/reaction`, 'PUT', { emoji: it.my_reaction === e ? '' : e })}>{e} {it.reactions[e] || ''}</button>
                    ))}
                  </div>
                  {it.comments.map(cm => (
                    <div key={cm.id} className="between" style={{ marginTop: 6 }}>
                      <span><b>{cm.by_name}</b> {cm.text}</span>
                      {(cm.tenant_id === me || ['owner', 'admin'].includes(circle.my_role)) &&
                        <button className="btn ghost" style={{ padding: '2px 8px' }} onClick={() => act(`/api/vault/${it.id}/comments/${cm.id}`, 'DELETE')}>✕</button>}
                    </div>
                  ))}
                  <div className="row" style={{ marginTop: 8 }}>
                    <input style={{ flex: 1 }} maxLength={300} placeholder="Comment" value={comment[it.id] || ''} onChange={e => setComment({ ...comment, [it.id]: e.target.value })}
                      onKeyDown={e => e.key === 'Enter' && comment[it.id]?.trim() && act(`/api/vault/${it.id}/comments`, 'POST', { text: comment[it.id] }).then(() => setComment({ ...comment, [it.id]: '' }))} />
                    {online.length > 0 && <button className="btn ghost" onClick={() => act(`/api/vault/${it.id}/play`, 'POST', { device_id: online[0].device_id }, async () => notify(`Playing on ${online[0].name}`))}>🔊 On robot</button>}
                    {manage(it) && <button className="btn ghost" onClick={() => act(`/api/vault/${it.id}`, 'PUT', { archived: !it.archived })}>{it.archived ? 'Unarchive' : 'Archive'}</button>}
                    {manage(it) && <button className="btn ghost" onClick={() => {
                      const caption = prompt('Caption', it.caption)
                      if (caption !== null) act(`/api/vault/${it.id}`, 'PUT', { caption })
                    }}>Edit</button>}
                    <button className="btn ghost" onClick={() => navigator.clipboard.writeText(`${location.origin}/app/?memory=${cid}.${it.id}`).then(() => notify('Link copied. Only members of this circle can open it.'), () => notify('Could not copy'))}>Copy link</button>
                    {it.tenant_id !== me && <button className="btn ghost" onClick={() => report(req, notify, { item_id: it.id })}>Report</button>}
                    {manage(it) && <button className="btn ghost" onClick={() => confirm('Delete? You can restore it for 30 days.') && act(`/api/vault/${it.id}`, 'DELETE')}>Delete</button>}
                  </div>
                </>
              )}
            </div>
          ))}
        </div>
      ))}

      <div className="grid-2" style={{ marginTop: 22 }}>
        <div>
          <h4>🎂 Birthdays &amp; anniversaries</h4>
          <p className="muted">Everyone's robot announces them at 9 am.</p>
          {extras.dates.map(d => (
            <div className="list-row between" key={d.id}>
              <span>{new Date(2024, d.month - 1, d.day).toLocaleDateString('en-IN', { day: 'numeric', month: 'short' })} · {d.label}</span>
              {(d.tenant_id === me || ['owner', 'admin'].includes(circle.my_role)) &&
                <button className="btn ghost" onClick={() => act(`/api/circles/${cid}/dates/${d.id}`, 'DELETE', null, loadExtras)}>✕</button>}
            </div>
          ))}
          <div className="row" style={{ marginTop: 8 }}>
            <input style={{ flex: 1 }} maxLength={80} placeholder="Riya's birthday" value={date.label} onChange={e => setDate({ ...date, label: e.target.value })} />
            <input type="date" value={date.when} onChange={e => setDate({ ...date, when: e.target.value })} />
            <button className="btn" disabled={date.label.trim().length < 2 || !date.when} onClick={() => {
              const [, m, d] = date.when.split('-').map(Number)
              act(`/api/circles/${cid}/dates`, 'POST', { label: date.label, month: m, day: d }, loadExtras).then(r => r && setDate({ label: '', when: '' }))
            }}>Add</button>
          </div>
        </div>
        <div>
          <h4>✉️ Message to the future</h4>
          <p className="muted">Delivered to everyone in {circle.name} on the day you pick.</p>
          {extras.scheduled.map(s => (
            <div className="list-row between" key={s.id}>
              <span>{new Date(s.deliver_at * 1000).toLocaleString('en-IN', { dateStyle: 'medium', timeStyle: 'short' })} · {s.text}</span>
              <button className="btn ghost" onClick={() => confirm('Cancel this message?') && act(`/api/messages/scheduled/${s.id}`, 'DELETE', null, loadExtras)}>Cancel</button>
            </div>
          ))}
          <textarea rows={2} maxLength={300} placeholder="Ten years from today, where are we?" value={capsule.text} onChange={e => setCapsule({ ...capsule, text: e.target.value })} />
          <div className="row" style={{ marginTop: 8 }}>
            <input type="datetime-local" value={capsule.when} onChange={e => setCapsule({ ...capsule, when: e.target.value })} />
            <button className="btn" disabled={!capsule.text.trim() || !capsule.when} onClick={async () => {
              const r = await act('/api/messages', 'POST', { to: circle.name, text: capsule.text, deliver_at: toTs(capsule.when) }, loadExtras)
              if (r) { notify(r.detail); setCapsule({ text: '', when: '' }) }
            }}>Schedule</button>
          </div>
        </div>
      </div>

      <h4 style={{ marginTop: 22 }}>📊 Polls</h4>
      <p className="muted">Reunion by voice: "Harikson, plan a reunion with {circle.name} in Goa on 16 or 23 January". Friends say "vote for the 16th". Then you say "fix the reunion".</p>
      {extras.polls.map(p => {
        const total = p.votes.reduce((a, b) => a + b, 0)
        return (
          <div className="list-row" key={p.id} style={{ display: 'block', marginBottom: 8 }}>
            <div className="between">
              <b>{p.question}</b>
              {p.reunion?.fixed && <span className="badge ok">Fixed: {fmtDay(new Date(p.reunion.fixed + 'T12:00').getTime() / 1000)}{p.reunion.time && `, ${p.reunion.time}`}{p.reunion.place && ` · ${p.reunion.place}`}</span>}
              <span className="muted">{p.closed ? 'closed' : `closes ${fmtDay(p.closes_at)}`} · {total} vote{total === 1 ? '' : 's'}</span>
            </div>
            {p.options.map((o, i) => (
              <button key={i} className={`btn ${p.my_vote === i ? '' : 'ghost'}`} disabled={p.closed} style={{ display: 'block', width: '100%', textAlign: 'left', marginTop: 6 }}
                onClick={() => act(`/api/polls/${p.id}/vote`, 'POST', { choice: i }, loadExtras)}>
                {o} <span className="muted">· {p.votes[i]}{total ? ` (${Math.round((p.votes[i] / total) * 100)}%)` : ''}</span>
              </button>
            ))}
            {(p.tenant_id === me || ['owner', 'admin'].includes(circle.my_role)) &&
              <button className="btn ghost" style={{ marginTop: 6 }} onClick={() => confirm('Delete this poll?') && act(`/api/polls/${p.id}`, 'DELETE', null, loadExtras)}>Delete poll</button>}
          </div>
        )
      })}
      <div className="row">
        <input style={{ flex: 2 }} maxLength={200} placeholder="Reunion where?" value={poll.question} onChange={e => setPoll({ ...poll, question: e.target.value })} />
        <input style={{ flex: 2 }} placeholder="Options, comma separated: Goa, Manali" value={poll.options} onChange={e => setPoll({ ...poll, options: e.target.value })} />
        <input type="number" min={1} max={60} style={{ width: 70 }} title="Days open" value={poll.days} onChange={e => setPoll({ ...poll, days: Number(e.target.value) })} />
        <button className="btn" disabled={poll.question.trim().length < 3 || poll.options.split(',').filter(o => o.trim()).length < 2} onClick={() =>
          act(`/api/circles/${cid}/polls`, 'POST', { question: poll.question, options: poll.options.split(',').map(o => o.trim()).filter(Boolean).slice(0, 6), days: poll.days }, loadExtras)
            .then(r => r && setPoll({ question: '', options: '', days: 7 }))}>Ask</button>
      </div>
    </div>
  )
}
