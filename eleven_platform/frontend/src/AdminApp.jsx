import React, { useEffect, useState } from 'react'
import { AdminLeads, AdminProducts, AdminAudit, AdminBilling, AdminCost, AdminDesk, AdminStatus, Rollout } from './AdminOps.jsx'
import AdminSettings from './AdminSettings.jsx'
import { useTheme } from './theme.jsx'
import Logo from './Logo.jsx'

const TABS = [['overview', 'Overview'], ['buyers', 'Buyers'], ['support', 'Support'], ['robots', 'Robots'], ['products', 'Products'], ['people', 'Users & Money'], ['ai', 'AI'], ['settings', 'Settings'], ['keys', 'Keys'], ['log', 'Log']]
const when = ts => ts ? new Date(ts * 1000).toLocaleString('en-IN', { dateStyle: 'medium', timeStyle: 'short' }) : '—'

// Super admin panel. Its login is separate from the customer app: it lasts 2 hours
// and lives only in this browser tab.
export default function AdminApp() {
  const [token, setToken] = useState(() => sessionStorage.getItem('harikson_admin') || '')
  const [form, setForm] = useState({ email: '', password: '' })
  const [err, setErr] = useState('')
  const [tab, setTab] = useState('overview')
  const [toast, setToast] = useState('')
  const [diag, setDiag] = useState(null)
  const [llmStatus, setLlmStatus] = useState(null)
  const [llmForm, setLlmForm] = useState({ provider: 'gemini', model: '', base_url: '' })
  const [llmChecks, setLlmChecks] = useState(null)
  const [checking, setChecking] = useState(false)
  const [adm, setAdm] = useState({ overview: null, robots: [], users: [], releases: [], products: [], speech: null })
  const [fw, setFw] = useState({ file: null, version: '' })
  const [model, setModel] = useState('harikson')  // for new firmware and new devices
  const [factoryIds, setFactoryIds] = useState('')
  const [factoryOut, setFactoryOut] = useState(null)
  const themePicker = useTheme()

  function notify(msg) {
    setToast(msg)
    setTimeout(() => setToast(''), 2600)
  }

  function signOut(note = '') {
    sessionStorage.removeItem('harikson_admin')
    setToken(''); setErr(note); setFactoryOut(null)
  }

  async function req(path, opts = {}) {
    const res = await fetch(path, {
      ...opts,
      headers: { 'Content-Type': 'application/json', ...(token ? { Authorization: `Bearer ${token}` } : {}), ...(opts.headers || {}) },
    })
    const data = await res.json().catch(() => ({}))
    if (token && res.status === 401) signOut('Your admin session ended. Sign in again.')
    if (!res.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Request failed')
    return data
  }

  function showLlm(st) {
    setLlmStatus(st)
    const cur = st.providers.find(p => p.name === st.active)
    setLlmForm({ provider: st.active, model: cur?.model || '', base_url: st.base_url || '' })
  }

  async function loadAdmin() {
    try {
      const [ov, rb, us, fwl, sp, pr] = await Promise.all([
        req('/api/admin/overview'), req('/api/admin/robots'), req('/api/admin/users'), req('/api/admin/firmware'),
        req('/api/admin/speech'), req('/api/admin/products'),
      ])
      setAdm({ overview: ov, robots: rb.robots, users: us.users, releases: fwl.releases, products: pr.products, speech: sp })
    } catch (e) { notify(e.message) }
  }
  useEffect(() => {
    if (!token) return
    loadAdmin()
    req('/api/admin/llm').then(showLlm).catch(e => notify(e.message))
  }, [token, tab === 'ai'])

  if (!token) {
    return (
      <div className="auth-wrap">
        <form className="auth-card" onSubmit={async e => {
          e.preventDefault(); setErr('')
          try {
            const r = await req('/api/auth/admin', { method: 'POST', body: JSON.stringify(form) })
            sessionStorage.setItem('harikson_admin', r.token)
            setForm({ email: form.email, password: '' }); setToken(r.token)
          } catch (ex) { setErr(ex.message) }
        }}>
          <Logo height={34} />
          <h2 style={{ margin: '12px 0 0', fontSize: 18 }}>Admin</h2>
          <div className="muted">For the Harikson team. Robot owners sign in at <a href="/app/">the app</a>.</div>
          <label htmlFor="email">Admin email</label>
          <input id="email" type="email" required autoComplete="username" value={form.email} onChange={e => setForm({ ...form, email: e.target.value })} />
          <label htmlFor="password">Password</label>
          <input id="password" type="password" required autoComplete="current-password" value={form.password} onChange={e => setForm({ ...form, password: e.target.value })} />
          {err && <div role="alert" style={{ color: 'var(--rose)', fontSize: 13, marginTop: 10 }}>{err}</div>}
          <button type="submit" className="btn" style={{ marginTop: 20, width: '100%' }}>Sign In</button>
        </form>
      </div>
    )
  }

  const releases = adm.releases.filter(r => r.model === model)
  const nav = TABS.map(([k, l]) => (
    <button key={k} className={`nav-item ${tab === k ? 'active' : ''}`} aria-current={tab === k ? 'page' : undefined} onClick={() => setTab(k)}>{l}</button>
  ))

  return (
    <div className="shell">
      <aside className="sidebar">
        <div>
          <div className="brand"><div><Logo /><div className="muted" style={{ marginTop: 8 }}>Admin</div></div></div>
          <nav className="nav-list">{nav}</nav>
        </div>
        <div>
          {themePicker}
          <button className="btn danger" style={{ width: '100%' }} onClick={() => signOut()}>Sign Out</button>
        </div>
      </aside>

      <main className="main">
        <div className="header">
          <h1>{TABS.find(t => t[0] === tab)[1]}</h1>
          <button className="btn ghost admin-out" onClick={() => signOut()}>Sign Out</button>
        </div>
        {tab === 'buyers' && <AdminLeads req={req} notify={notify} />}
        {tab === 'products' && <AdminProducts req={req} notify={notify} onChange={loadAdmin} />}
        {tab === 'support' && <AdminDesk req={req} notify={notify} />}
        {tab === 'settings' && <AdminSettings key="settings" req={req} notify={notify} />}
        {tab === 'keys' && <AdminSettings key="keys" keys req={req} notify={notify} />}
        {tab === 'log' && <AdminAudit req={req} notify={notify} />}
        {tab === 'ai' && <AdminCost req={req} notify={notify} />}
        {tab === 'overview' && <AdminStatus req={req} notify={notify} />}
        {tab === 'overview' && adm.overview && (
          <div className="card" style={{ marginTop: 18 }}>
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

        {tab === 'ai' && llmStatus && (
          <div className="grid-2">
            <div className="card">
              <div className="card-title"><h3>AI Provider</h3><span className="badge accent">all robots</span></div>
              <label>Provider</label>
              <select value={llmForm.provider} onChange={e => {
                const p = llmStatus.providers.find(x => x.name === e.target.value)
                setLlmForm({ ...llmForm, provider: e.target.value, model: p?.model || '' })
              }}>
                {llmStatus.providers.map(p => (
                  <option key={p.name} value={p.name}>
                    {{ gemini: 'Google Gemini', claude: 'Anthropic Claude', openai: 'OpenAI', custom: 'Custom LLM (OpenAI-compatible)' }[p.name]}
                    {p.name !== 'custom' && !p.key_set ? ' (no key yet)' : ''}
                  </option>
                ))}
              </select>
              <label>Model</label>
              <input value={llmForm.model} onChange={e => setLlmForm({ ...llmForm, model: e.target.value })} />
              {llmForm.provider === 'custom' && (<>
                <label>Base URL (e.g. http://127.0.0.1:11434/v1 for Ollama)</label>
                <input value={llmForm.base_url} onChange={e => setLlmForm({ ...llmForm, base_url: e.target.value })} />
              </>)}
              <p style={{ fontSize: 13, opacity: 0.7 }}>API keys are on the Keys page. Active now: <b>{llmStatus.active}</b></p>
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

        {tab === 'ai' && adm.speech && (
          <div className="card" style={{ marginTop: 18 }}>
            <div className="card-title"><h3>Speech</h3><span className="badge accent">all robots</span></div>
            <p className="muted">Free providers are the default. A paid one that fails falls back to the free one. Owners pick Hindi or English by their voice in Personalize.</p>
            <div className="grid-2">
              <div>
                <label>Speech to text (listening)</label>
                <select value={adm.speech.stt} onChange={e => setAdm({ ...adm, speech: { ...adm.speech, stt: e.target.value } })}>
                  {adm.speech.stt_providers.map(p => <option key={p.name} value={p.name}>
                    {{ google: 'Google (free)', deepgram: 'Deepgram (paid, faster)', openai: 'OpenAI (paid)' }[p.name]}{p.key_set ? '' : ' (no key yet)'}</option>)}
                </select>
              </div>
              <div>
                <label>Text to speech (robot voice)</label>
                <select value={adm.speech.tts} onChange={e => setAdm({ ...adm, speech: { ...adm.speech, tts: e.target.value } })}>
                  {adm.speech.tts_providers.map(p => <option key={p.name} value={p.name}>
                    {{ edge: 'Microsoft Edge voices (free, owner picks)', openai: 'OpenAI voice (paid, same for all)' }[p.name]}{p.key_set ? '' : ' (no key yet)'}</option>)}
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

            {tab === 'robots' && <div className="card" style={{ marginTop: 18 }}>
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

            {tab === 'people' && <AdminBilling req={req} notify={notify} token={token} users={adm.users} />}

            {tab === 'people' && <div className="card" style={{ marginTop: 18 }}>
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

            {tab === 'robots' && adm.products.length > 1 && <div className="card" style={{ marginTop: 18 }}>
              <label htmlFor="model" style={{ marginTop: 0 }}>Model, for the firmware and the new devices below</label>
              <select id="model" value={model} onChange={e => setModel(e.target.value)}>{adm.products.map(p => <option key={p.model} value={p.model}>{p.name} ({p.model})</option>)}</select>
            </div>}
            {tab === 'robots' && <div className="grid-2" style={{ marginTop: 18 }}>
              <div className="card">
                <div className="card-title"><h3>Firmware Update (OTA)</h3></div>
                <p className="muted">Arduino IDE: Sketch → Export Compiled Binary, then pick the app .bin (not "merged"). The version must match FW_VERSION in that build. Robots update when idle and roll back by themselves if the build cannot reach the server. Start with a small share; an update that fails on 3 robots pauses by itself.</p>
                <label>App .bin file</label>
                <input type="file" accept=".bin" onChange={e => setFw({ ...fw, file: e.target.files[0] || null })} />
                <label>Version</label>
                <input value={fw.version} placeholder={releases[0] ? `higher than ${releases[0].version}` : '0.2.0'} onChange={e => setFw({ ...fw, version: e.target.value })} />
                <label>First offer it to</label>
                <select value={fw.rollout ?? 10} onChange={e => setFw({ ...fw, rollout: Number(e.target.value) })}>
                  {[5, 10, 25, 50, 100].map(n => <option key={n} value={n}>{n}% of robots</option>)}
                </select>
                <button className="btn" style={{ marginTop: 12, width: '100%' }} disabled={!fw.file || !fw.version} onClick={async () => {
                  if (!confirm(`Publish firmware ${fw.version} for ${model} to ${fw.rollout ?? 10}% of them?`)) return
                  const res = await fetch(`/api/admin/firmware?version=${encodeURIComponent(fw.version)}&rollout=${fw.rollout ?? 10}&model=${encodeURIComponent(model)}`, {
                    method: 'POST', body: fw.file,
                    headers: { 'Content-Type': 'application/octet-stream', Authorization: `Bearer ${token}` },
                  })
                  const data = await res.json().catch(() => ({}))
                  if (!res.ok) { notify(data.detail || 'Upload failed'); return }
                  notify(`Published ${data.version}`)
                  setFw({ file: null, version: '' })
                  loadAdmin()
                }}>Publish</button>
                {releases.map(r => <Rollout key={r.model + r.version} r={r} req={req} notify={notify} reload={loadAdmin} />)}
              </div>

              <div className="card">
                <div className="card-title"><h3>Factory: Add Robots</h3><span className="badge accent">secret shown once</span></div>
                <p className="muted">One robot ID per line, as the robot prints on Serial ("[ID] PR-…"). Type each secret into its robot over Serial as F&lt;secret&gt;, and print its QR on the box.</p>
                <textarea rows={4} value={factoryIds} placeholder="PR-927A9808" onChange={e => setFactoryIds(e.target.value)} />
                <button className="btn" style={{ marginTop: 12, width: '100%' }} onClick={async () => {
                  try {
                    const r = await req('/api/admin/factory', { method: 'POST', body: JSON.stringify({ device_ids: factoryIds.split(/[\s,]+/).filter(Boolean), model }) })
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
      </main>

      <nav className="mobile-nav">
        {TABS.map(([k, l]) => <button key={k} className={tab === k ? 'active' : ''} onClick={() => setTab(k)}>{l}</button>)}
      </nav>
      {toast && <div className="toast" role="status">{toast}</div>}
    </div>
  )
}
