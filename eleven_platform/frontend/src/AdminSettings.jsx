import { Fragment, useEffect, useState } from 'react'

// Settings and Keys: both pages are drawn from the server's list (backend/settings.py). A new line there shows up here by itself.
export default function AdminSettings({ req, notify, keys = false }) {
  const path = keys ? '/api/admin/keys' : '/api/admin/settings'
  const [d, setD] = useState(null)
  const [find, setFind] = useState('')
  const [ai, setAi] = useState(null)   // which AI and model the robots use
  useEffect(() => { req(path).then(setD).catch(e => notify(e.message)); if (keys) req('/api/admin/llm').then(setAi).catch(e => notify(e.message)) }, [])
  if (!d) return <div className="card" style={{ marginTop: 18 }}>Loading…</div>
  const q = find.trim().toLowerCase()
  const groups = d.groups.map(g => ({ ...g, hit: !q || g.title.toLowerCase().includes(q) ? g.fields : g.fields.filter(f => f.label.toLowerCase().includes(q)) })).filter(g => g.hit.length)
  return (
    <>
      <p className="muted" style={{ maxWidth: 720 }}>{keys
        ? 'Keys are stored locked. After saving, only the last 4 letters are shown here, and the log never has a key in it. A change needs your admin password and works at once.'
        : 'Changes work at once, for everyone. Nothing here needs a restart.'}</p>
      {keys && !d.can_lock && <p role="alert" style={{ color: 'var(--rose)' }}>Keys cannot be saved yet: ELEVEN_JWT_SECRET is not set on the server.</p>}
      {!keys && <input type="search" aria-label="Find a setting" placeholder="Find a setting" value={find} onChange={e => setFind(e.target.value)} style={{ maxWidth: 420 }} />}
      {groups.map(g => <Group key={g.id} {...{ g, req, notify, keys, path, ai, setAi }} open={keys || !!q} done={r => setD({ ...d, ...r })} />)}
      {!groups.length && <p className="muted">Nothing found for “{find}”.</p>}
    </>
  )
}

function Group({ g, req, notify, keys, path, open, done, ai, setAi }) {
  const [edit, setEdit] = useState({})   // only what was changed
  const [password, setPassword] = useState('')
  const [busy, setBusy] = useState('')
  const [err, setErr] = useState('')
  const [test, setTest] = useState(null)
  const [to, setTo] = useState('')
  const [models, setModels] = useState({})   // AI models that were changed
  const n = Object.keys(edit).length + Object.keys(models).length
  const locked = keys && Object.keys(edit).length > 0   // a model alone needs no password
  const set = (f, v) => setEdit(o => { const x = { ...o, [f.key]: v }; if (v === (f.type === 'secret' ? '' : f.value)) delete x[f.key]; return x })

  async function save(body, say) {
    setErr(''); setBusy('save')
    try {
      done(await req(path, { method: 'PUT', body: JSON.stringify({ values: {}, reset: [], ...body, ...(keys ? { password } : {}) }) }))
      setEdit(o => Object.fromEntries(Object.entries(o).filter(([k]) => !(k in (body.values || {})) && !body.reset?.includes(k))))
      setPassword(''); setTest(null); notify(say)
      setBusy(''); return true
    } catch (e) { setErr(e.message) }
    setBusy('')
  }
  async function useAi(provider, model, use, say) {
    try { setAi(await req('/api/admin/llm', { method: 'PUT', body: JSON.stringify({ provider, model, use }) })); setModels(({ [provider]: _, ...o }) => o); if (say) notify(say) } catch (e) { setErr(e.message) }
  }
  async function submit(e) {
    e.preventDefault()
    if (locked && !password) { setErr('Type your admin password above, then tap Save'); document.getElementById(`pw-${g.id}`)?.focus(); return }
    const values = Object.fromEntries(Object.entries(edit).map(([k, v]) => [k, g.fields.find(f => f.key === k).type === 'number' && v !== '' ? Number(v) : v]))
    if (values.CASHFREE_ENV === 'production' && !confirm('Take real money from now on?')) return
    const todo = Object.entries(models)
    if (Object.keys(values).length && !await save({ values }, 'Saved')) return
    for (const [p, m] of todo) await useAi(p, m, false, 'Saved')
  }
  const back = f => {
    if (keys && !password) { setErr('Type your admin password below first'); return }
    if (confirm(f.type === 'secret' ? `Remove the ${f.label}?` : `Put “${f.label}” back to the default?`)) save({ reset: [f.key] }, f.type === 'secret' ? 'Removed' : 'Back to default')
  }

  return (
    <details className="card set" open={open || undefined}>
      <summary><h3>{g.title}</h3>{n > 0 && <span className="badge accent">not saved</span>}</summary>
      {g.note && <p className="muted">{g.note}</p>}
      <form onSubmit={submit} autoComplete="off">
        {g.hit.map(f => <Fragment key={f.key}>
          <Field f={f} v={edit[f.key] ?? (f.type === 'secret' ? '' : f.value)} set={v => set(f, v)} back={() => back(f)} />
          {f.ai && ai && <AiKey f={f} typed={(edit[f.key] || '').trim()} req={req} ai={ai} model={models[f.ai]} use={m => useAi(f.ai, m, true, `Robots now use ${m}`)}
            setModel={m => setModels(({ [f.ai]: _, ...o }) => m === ai.providers.find(p => p.name === f.ai).model ? o : { ...o, [f.ai]: m })} />}
        </Fragment>)}
        {locked && <div className="set-row"><label htmlFor={`pw-${g.id}`}>Your admin password (needed to save)</label>
          <input id={`pw-${g.id}`} type="password" autoComplete="current-password" value={password} onChange={e => setPassword(e.target.value)} /></div>}
        {err && <p role="alert" style={{ color: 'var(--rose)' }}>{err}</p>}
        <div className="row" style={{ marginTop: 16 }}>
          <button className="btn" disabled={!n || !!busy}>{busy === 'save' ? 'Saving…' : 'Save'}</button>
          {n > 0 && <button type="button" className="btn ghost" onClick={() => { setEdit({}); setModels({}); setErr('') }}>Undo</button>}
        </div>
      </form>
      {keys && g.id !== 'ai' && <div className="set-test">
        {g.ask && <div className="set-row"><label htmlFor={`to-${g.id}`}>{g.ask}, for the test</label><input id={`to-${g.id}`} type="tel" value={to} onChange={e => setTo(e.target.value)} /></div>}
        <button type="button" className="btn ghost" disabled={!!busy || n > 0} onClick={async () => {
          setBusy('test'); setTest(null); setErr('')
          try { setTest((await req('/api/admin/keys/test', { method: 'POST', body: JSON.stringify({ group: g.id, to }) })).results) } catch (e) { setErr(e.message) }
          setBusy('')
        }}>{busy === 'test' ? 'Testing…' : n > 0 ? 'Save first, then test' : 'Test'}</button>
        <div role="status">{test?.map(t => <p key={t.name}><b style={{ color: t.ok ? 'var(--emerald, #10b981)' : 'var(--rose)' }}>{t.ok ? 'OK' : 'Not working'}</b> {t.name}: {t.info}</p>)}</div>
      </div>}
    </details>
  )
}

// Under an AI key: its model, a test that works before saving, and which one the robots use
function AiKey({ f, typed, req, ai, model, setModel, use }) {
  const p = ai.providers.find(x => x.name === f.ai), talks = p && f.ai !== 'custom'   // Deepgram only listens
  const now = model ?? p?.model, has = !!typed || f.set
  const [list, setList] = useState(null)
  const [own, setOwn] = useState(false)
  const [busy, setBusy] = useState(false)
  const [res, setRes] = useState(null)
  const post = (path, more) => req(`/api/admin/keys/${path}`, { method: 'POST', body: JSON.stringify({ group: f.ai, key: typed, ...more }) })
  useEffect(() => {
    setRes(null); setList(null)
    if (!talks || !has || (typed && typed.length < 15)) return
    let live = true
    const t = setTimeout(() => post('models').then(r => { if (live) setList(r.models) }).catch(e => { if (live) setRes({ ok: false, info: e.message }) }), typed ? 700 : 0)
    return () => { live = false; clearTimeout(t) }
  }, [typed, f.set, f.last4])
  const pick = m => { setRes(null); setModel(m) }
  const active = p && ai.active === f.ai
  return (
    <div className="set-ai">
      {talks && <><label htmlFor={`m-${f.ai}`}>Model</label>
        {list?.length && !own
          ? <select id={`m-${f.ai}`} value={now} onChange={e => e.target.value ? pick(e.target.value) : setOwn(true)}>
            {!list.includes(now) && <option value={now}>{now} (not in your key’s list)</option>}
            {list.map(m => <option key={m} value={m}>{m}</option>)}<option value="">Type another name…</option></select>
          : <input id={`m-${f.ai}`} value={now} maxLength={80} required spellCheck="false" onChange={e => pick(e.target.value.trim())} />}
        {!has && <small className="muted">Type the key to see its models.</small>}</>}
      <div className="row">
        <button type="button" className="btn ghost" disabled={busy || !(has || f.ai === 'custom')} onClick={async () => {
          setBusy(true); setRes(null)
          try { setRes(await post('try', talks ? { model: now } : {})) } catch (e) { setRes({ ok: false, info: e.message }) }
          setBusy(false)
        }}>{busy ? 'Testing…' : 'Test'}</button>
        {active ? <span className="badge accent">Robots use this</span>
          : talks && f.set && !typed && <button type="button" className="btn ghost" onClick={() => use(now)}>Use for robots</button>}
      </div>
      <p role="status">{res && <><b style={{ color: res.ok ? 'var(--emerald, #10b981)' : 'var(--rose)' }}>{res.ok ? 'OK' : 'Not working'}</b> {res.info}</>}</p>
    </div>
  )
}

function Field({ f, v, set, back }) {
  const id = `s-${f.key}`, props = { id, value: v, onChange: e => set(e.target.value), 'aria-describedby': f.note ? `${id}-n` : undefined }
  if (f.type === 'bool') return (
    <div className="set-row"><label className="set-check" htmlFor={id}><input id={id} type="checkbox" checked={v} onChange={e => set(e.target.checked)} /> {f.label}</label>
      {f.note && <small className="muted">{f.note}</small>}</div>
  )
  return (
    <div className="set-row">
      <label htmlFor={id}>{f.label}</label>
      {f.type === 'choice' ? <select {...props}>{f.of.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
        : f.type === 'secret' ? <input {...props} type="password" autoComplete="new-password" spellCheck="false" placeholder={f.set ? `Saved${f.last4 ? `, ends in ${f.last4}` : ''}. Type a new one to change it` : 'Not set'} />
          : f.long ? <textarea {...props} rows={3} maxLength={f.max} />
            : <input {...props} type={{ number: 'number', time: 'time' }[f.type] || 'text'} min={f.min} max={f.max} maxLength={f.type === 'text' ? f.max : undefined} required={!f.optional} />}
      <small className="muted" id={`${id}-n`}>
        {f.note}{f.type === 'number' && ` From ${f.min} to ${f.max}.`}{f.from_file && ' This one comes from the server file.'}
        {f.changed && <> <button type="button" className="set-back" onClick={back}>{f.type === 'secret' ? 'Remove' : 'Back to default'}</button></>}
      </small>
    </div>
  )
}
