import { createContext, useContext, useEffect, useRef, useState } from 'react'

// Everything a screen needs: { req, act, notify, go, back, token, me, home, devices, robot, circles, reload }
export const Ctx = createContext(null)
export const useApp = () => useContext(Ctx)

const PATHS = {
  home: 'M4 11l8-7 8 7v9h-5v-6H9v6H4z', talk: 'M4 5h16v11H10l-5 4v-4H4z',
  people: 'M9 11a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7zM2.500 20c0-4 3-6 6.500-6s6.500 2 6.500 6M16 4.500a3.500 3.500 0 0 1 0 6.500M18 14.500c2.300.8 3.500 2.700 3.500 5.500',
  groups: 'M9 15a5 5 0 1 0 0-10 5 5 0 0 0 0 10zM15 19a5 5 0 1 0 0-10 5 5 0 0 0 0 10z', dots: 'M12 5.500v.01M12 12v.01M12 18.500v.01', qr: 'M4 4h6v6H4zM14 4h6v6h-6zM4 14h6v6H4zM14 14h2v2M20 14v6h-6',
  photo: 'M4 6h16v13H4zM4 16l5-5 4 4 3-3 4 4', cap: 'M2 9l10-5 10 5-10 5zM6 11v5c3 3 9 3 12 0v-5', vote: 'M5 20V10M12 20V4M19 20v-7',
  today: 'M5 6h14v14H5zM5 10h14M9 3v4M15 3v4',
  wave: 'M8 12V6a1.500 1.500 0 0 1 3 0v5-7a1.500 1.500 0 0 1 3 0v7-5a1.500 1.500 0 0 1 3 0v9c0 4-2 6-5.500 6S7 19 5 15l-1-2a1.500 1.500 0 0 1 2.500-1.500z',
  mic: 'M9 5a3 3 0 0 1 6 0v6a3 3 0 0 1-6 0zM5 11a7 7 0 0 0 14 0M12 18v3',
  call: 'M5 4h4l2 5-2.500 1.500a11 11 0 0 0 5 5L15 13l5 2v4a1 1 0 0 1-1 1A15 15 0 0 1 4 5a1 1 0 0 1 1-1z',
  bell: 'M6 16V11a6 6 0 0 1 12 0v5l2 2H4zM10 21h4', back: 'M15 5l-7 7 7 7', plus: 'M12 5v14M5 12h14', go: 'M9 5l7 7-7 7',
  voice: 'M5 10v4M9 6v12M13 8v8M17 4v16M21 10v4', send: 'M4 12l16-8-6 16-3-7z', stop: 'M7 7h10v10H7z', close: 'M6 6l12 12M18 6L6 18', lock: 'M6 11h12v9H6zM9 11V8a3 3 0 0 1 6 0v3', play: 'M8 5l11 7-11 7z',
}
export const Ic = ({ n }) => <svg className="ic" viewBox="0 0 24 24" aria-hidden="true"><path d={PATHS[n]} /></svg>

// The robot, with its 8-light chest ring
export function Bot({ light = '#cdb8ff', cap, waving, width }) {
  return (
    <svg className={`bot ${waving ? 'wave' : ''}`} style={width ? { width } : undefined} viewBox={`70 ${cap ? -30 : 30} 300 ${cap ? 416 : 356}`} role="img" aria-label="Your robot">
      <path d="M118 262q-34 8-36 52v34q0 14 14 14t14-14v-30q0-14 16-20z" fill="#cfd3ee" />
      <g className="arm"><path d="M322 246q36 14 36 62v40q0 14-14 14t-14-14v-34q0-18-16-26z" fill="#e6e8f8" /></g>
      <path d="M118 236q0-26 26-26h152q26 0 26 26v150H118z" fill="#fff" /><path d="M268 210h28q26 0 26 26v150h-54z" fill="#d9dcf2" />
      <rect x="188" y="192" width="64" height="24" fill="#a9aed6" /><rect x="104" y="40" width="232" height="160" rx="52" fill="#fff" />
      <path d="M284 40q52 0 52 52v56q0 52-52 52h-18q34-14 34-60V92q0-40-30-52z" fill="#d9dcf2" /><rect x="130" y="66" width="172" height="108" rx="34" fill="#1b1942" />
      <g className="eyes"><circle cx="182" cy="110" r="17" fill="#fff" /><circle cx="250" cy="110" r="17" fill="#fff" /><circle cx="185" cy="109" r="7" fill="#1b1942" /><circle cx="253" cy="109" r="7" fill="#1b1942" /></g>
      <rect x="196" y="142" width="40" height="10" rx="5" fill="#fff" /><circle cx="220" cy="292" r="52" fill="#1b1942" />
      {[...Array(8)].map((_, i) => <circle key={i} className="led" style={{ '--i': i }} fill={light} r="7.5" cx={220 + 34 * Math.sin(i * Math.PI / 4)} cy={292 - 34 * Math.cos(i * Math.PI / 4)} />)}
      {cap && <><path d="M150 34v22q70 26 140 0V34z" fill="#1b1942" /><path d="M220-22l130 44-130 44L90 22z" fill="#2b2760" /><path d="M220 22l104 6v44" fill="none" stroke="#ffd75e" strokeWidth="6" /><circle cx="324" cy="78" r="10" fill="#ffd75e" /></>}
    </svg>
  )
}

export const Btn = ({ k = '', to, p, ...x }) => { const { go } = useApp(); return <button type="button" className={`btn ${k}`} onClick={to ? () => go(to, p) : undefined} {...x} /> }
// A row that opens another screen
export const Nav = ({ to, p, note, children, ...x }) => { const { go } = useApp(); return <button type="button" className="row" onClick={() => go(to, p)} {...x}><div>{children}{note && <small>{note}</small>}</div><Ic n="go" /></button> }
export const Row = ({ title, note, children, first }) => <div className={`row ${first ? 'first' : ''}`}><div>{title}{note && <small>{note}</small>}</div>{children}</div>
export const Sw = ({ label, note, on, set, disabled }) => <label className="row"><div>{label}{note && <small>{note}</small>}</div><input className="sw" type="checkbox" role="switch" checked={!!on} disabled={disabled} onChange={e => set(e.target.checked)} /></label>
export const Seg = ({ of, at, set, label }) => <div className="seg" role="group" aria-label={label}>{of.map(([v, l]) => <button type="button" key={v} aria-pressed={at === v} onClick={() => set(v)}>{l}</button>)}</div>
export const Chips = ({ of, at, set, wrap, label }) => <div className={`chips ${wrap ? 'wrap' : ''}`} role="group" aria-label={label}>{of.map(([v, l]) => <button type="button" key={v} aria-pressed={Array.isArray(at) ? at.includes(v) : at === v} onClick={() => set(v)}>{l}</button>)}</div>
export const Fld = ({ label, note, as: As = 'input', children, ...x }) => <label className="fld"><span>{label}</span><As {...x}>{children}</As>{note && <small>{note}</small>}</label>
const HUES = ['#5a2fc2', '#9a2424', '#1b4fd6', '#2b2760']
export const Who = ({ name }) => <span className="who" aria-hidden="true" style={{ background: HUES[[...name].reduce((a, c) => a + c.charCodeAt(0), 0) % 4] }}>{[...name][0]?.toUpperCase()}</span>

// The top of a tab: its name and up to two round buttons
export const Top = ({ title, children }) => <header style={{ paddingLeft: 20 }}><h1 style={{ fontSize: 28 }}>{title}</h1>{children}</header>
export const Rnd = ({ n, label, ...x }) => <button type="button" className="rnd" aria-label={label} {...x}><Ic n={n} /></button>
// Big buttons, two in a row: [icon, words, screen, what it needs] or [icon, words, function]
export const Tiles = ({ of }) => { const { go } = useApp(); return <div className="tiles">{of.filter(Boolean).map(([n, l, to, p]) => <button type="button" key={l} onClick={() => typeof to === 'string' ? go(to, p) : to()}><Ic n={n} />{l}</button>)}</div> }

export function Sub({ title, extra, children }) {
  const { back } = useApp()
  const h = useRef(null)
  useEffect(() => { h.current?.focus({ preventScroll: true }) }, [])  // a screen reader reads the new screen's name
  return <div className="scr"><header><button type="button" className="rnd" onClick={back} aria-label="Back"><Ic n="back" /></button><h1 ref={h} tabIndex={-1}>{title}</h1>{extra}</header><div className="body">{children}</div></div>
}

// [data, load again, error, set]. Shows nothing old when the address changes.
export function useLoad(path, every = 0) {
  const { req } = useApp()
  const [data, setData] = useState(null)
  const [err, setErr] = useState('')
  const now = useRef(path)
  now.current = path
  const load = async () => {
    if (!path) return
    try { const d = await req(path); if (now.current === path) { setData(d); setErr('') } } catch (e) { if (now.current === path) setErr(e.message) }
  }
  useEffect(() => {
    setData(null); setErr(''); load()
    const t = every && setInterval(() => document.hidden || load(), every)
    return () => clearInterval(t)
  }, [path])
  return [data, load, err, setData]
}
export const Wait = ({ err, load }) => err ? <div className="note" role="alert">{err} <button type="button" className="link" onClick={load}>Try again</button></div> : <p className="dim" role="status" style={{ marginTop: 16 }}>Loading…</p>

export const clock = ts => new Date(ts * 1000).toLocaleTimeString('en-IN', { hour: 'numeric', minute: '2-digit' })
export const date = ts => new Date(ts * 1000).toLocaleDateString('en-IN', { day: 'numeric', month: 'long', year: 'numeric' })
export function ago(ts) {
  const s = Date.now() / 1000 - ts
  return s < 60 ? 'Just now' : s < 3600 ? `${Math.floor(s / 60)} min ago` : s < 86400 ? `${Math.floor(s / 3600)} hours ago`.replace(/^1 hours/, '1 hour') : new Date(ts * 1000).toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' })
}

// Hold the microphone: onDone(file). Stops by itself at `max` seconds.
export function Recorder({ onDone, label, max = 60, k = 'q wide', icon, disabled }) {
  const { notify } = useApp()
  const rec = useRef(null)
  const [left, setLeft] = useState(0)
  useEffect(() => { if (left <= 0) return; const t = setTimeout(() => left === 1 ? rec.current?.stop() : setLeft(left - 1), 1000); return () => clearTimeout(t) }, [left])
  useEffect(() => () => { const r = rec.current; if (r?.state === 'recording') { r.onstop = null; r.stop(); r.stream.getTracks().forEach(t => t.stop()) } }, [])
  async function start() {
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
      const r = new MediaRecorder(stream), parts = []
      r.ondataavailable = e => parts.push(e.data)
      r.onstop = () => { stream.getTracks().forEach(t => t.stop()); setLeft(0); onDone(new File(parts, 'voice-note', { type: r.mimeType.split(';')[0] })) }
      r.start(); rec.current = r; setLeft(max)
    } catch { notify('Allow the microphone for this site, then try again') }
  }
  return left
    ? <button type="button" className={`btn r ${icon ? 'mini' : 'wide'}`} onClick={() => rec.current.stop()} aria-label={`Stop, ${left} seconds left`}><Ic n="stop" />{!icon && `Stop (${left} s left)`}</button>
    : <button type="button" className={`btn ${icon ? 'mini' : k}`} disabled={disabled} onClick={start} aria-label={label}>{icon ? <Ic n={icon} /> : label}</button>
}

// Photos and recordings need the login, so they are fetched and shown from memory. auto = as soon as it is on screen.
export function File_({ path, kind, alt = '', auto, label = 'Play', gone = 'This file is not available' }) {
  const { token, notify } = useApp()
  const box = useRef(null)
  const [url, setUrl] = useState('')
  const [bad, setBad] = useState(false)
  const load = async () => {
    const r = await fetch(path, { headers: { Authorization: `Bearer ${token}` } }).catch(() => null)
    if (r?.ok) setUrl(URL.createObjectURL(await r.blob())); else { setBad(true); if (!auto) notify(gone) }
  }
  useEffect(() => {
    if (!auto) return
    const o = new IntersectionObserver(([e]) => { if (e.isIntersecting) { o.disconnect(); load() } })
    o.observe(box.current)
    return () => o.disconnect()
  }, [path])
  useEffect(() => () => url && URL.revokeObjectURL(url), [url])
  if (kind === 'photo') return url && !bad ? <img src={url} alt={alt} onError={() => setBad(true)} /> : <span ref={box} className="ph">{bad ? 'Photo' : ''}</span>
  if (!url) return <button type="button" className="btn q" onClick={load}>{label}</button>
  return kind === 'video' ? <video src={url} controls autoPlay playsInline /> : <audio src={url} controls autoPlay />
}

export const Share = async (title, url, notify) => {
  if (navigator.share) return navigator.share({ title, url }).catch(() => {})
  try { await navigator.clipboard.writeText(url); notify('Link copied') } catch { prompt('Copy this link', url) }
}

// Report a message, a memory or a group to support. The other person is not told who reported.
export async function report(act, about) {
  const text = prompt('What is wrong? Support sees your words and only the thing you report. The other person is not told who reported it.')
  if (text) await act('/api/support', 'POST', { category: 'report', subject: 'Report', text, ...about }, 'Reported. Follow it in Help.')
}
