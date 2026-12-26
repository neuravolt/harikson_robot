import { useEffect, useRef, useState } from 'react'

// Talking like with the robot: it hears when you stop, answers in the robot's voice, and listens again.
const QUIET = 700, EARLY = 300, WAIT = 8000, MAX = 30000   // ms: quiet that ends a sentence, quiet after which the words are already sent off to be understood, no speech at all, the longest sentence
const BYE = /^(?:ok(?:ay)? )?(?:bye|bye bye|goodbye|stop|stop it|that'?s all|bas|band karo|chup|ruko|बस|बंद करो|रुको|बाय)[.!।]?$/i

/** Is this 50 ms loud enough to be speech? Learns how loud the room is. floor: the last answer's floor. */
export function loud(rms, floor) {
  const f = rms < floor ? floor * 0.8 + rms * 0.2 : Math.min(floor * 1.01, 0.05)
  return [rms > Math.max(0.012, f * 2.5), f]
}

/** answer(text) sends the words and gives back what to say ('' = nothing). */
export function useVoice({ req, token, voice, notify, answer, bye }) {
  const [now, setNow] = useState('')        // '' | hear | think | speak
  const [level, setLevel] = useState(0)
  const run = useRef(0), ctx = useRef(null), cut = useRef(null), ask = useRef(answer), leave = useRef(bye)
  ask.current = answer; leave.current = bye
  const sound = () => { ctx.current ||= new (window.AudioContext || window.webkitAudioContext)(); if (ctx.current.state !== 'running') ctx.current.resume(); return ctx.current }  // phones allow sound only after a tap
  const stop = () => { run.current++; cut.current?.(); window.speechSynthesis?.cancel(); setNow(''); setLevel(0) }
  useEffect(() => {
    const away = () => document.hidden && stop()
    document.addEventListener('visibilitychange', away)
    return () => { document.removeEventListener('visibilitychange', away); stop(); ctx.current?.close(); ctx.current = null }
  }, [])

  const phoneVoice = t => new Promise(done => {   // only when the robot's voice cannot be loaded
    if (!window.speechSynthesis) return done()
    const u = new SpeechSynthesisUtterance(t); u.lang = /[ऀ-ॿ]/.test(t) || voice.startsWith('hi') ? 'hi-IN' : 'en-IN'
    u.onend = u.onerror = done; cut.current = () => { speechSynthesis.cancel(); done() }; speechSynthesis.speak(u)
  })
  // The robot's voice, played while it is still arriving
  async function speak(text) {
    const me = run.current, c = sound(), gone = new AbortController(), on = new Set()
    let off = false, at = 0, left = new Uint8Array(0), over
    cut.current = () => { off = true; gone.abort(); on.forEach(s => { s.onended = null; try { s.stop() } catch { /* already over */ } }); over?.() }
    const play = bytes => {
      const n = new Int16Array(bytes.buffer, bytes.byteOffset, bytes.length >> 1), b = c.createBuffer(1, n.length, 24000), x = b.getChannelData(0), s = c.createBufferSource()
      for (let i = 0; i < n.length; i++) x[i] = n[i] / 32768
      s.buffer = b; s.connect(c.destination); at = Math.max(at, c.currentTime + 0.06); s.start(at); at += b.duration
      on.add(s); s.onended = () => { on.delete(s); if (!on.size) over?.() }
    }
    try {
      const r = await fetch('/api/chat/speak', { method: 'POST', signal: gone.signal, headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' }, body: JSON.stringify({ text }) })
      if (!r.ok) throw new Error()
      const rd = r.body.getReader()
      for (;;) {
        const { done, value } = await rd.read()
        if (off || run.current !== me) return
        const all = new Uint8Array(left.length + (value?.length || 0)); all.set(left); if (value) all.set(value, left.length)
        const n = done || all.length >= 7200 ? all.length & ~1 : 0   // 0.15 s at a time
        if (n) play(all.slice(0, n))
        left = all.slice(n)
        if (done) break
      }
    } catch { if (!off && !at && run.current === me) { await phoneVoice(text); cut.current = null; return } }
    if (!off && on.size) await new Promise(done => { over = done })
    cut.current = null
  }
  const blip = () => {   // "I heard you", at once, while it thinks
    const c = sound(), o = c.createOscillator(), g = c.createGain(), t = c.currentTime
    o.frequency.setValueAtTime(520, t); o.frequency.linearRampToValueAtTime(700, t + 0.09); g.gain.setValueAtTime(0.06, t); g.gain.exponentialRampToValueAtTime(0.0001, t + 0.16)
    o.connect(g); g.connect(c.destination); o.start(t); o.stop(t + 0.17)
  }
  const words = async file => (await req('/api/chat/listen', { method: 'POST', body: file, headers: { 'Content-Type': file.type } })).text
  // One sentence from the microphone: {file, early}. early: its words, asked for before it was sure that you stopped. null if nobody spoke
  const listen = stream => new Promise(done => {
    const c = sound(), src = c.createMediaStreamSource(stream), an = c.createAnalyser(), buf = new Float32Array(1024)
    an.fftSize = 1024; src.connect(an)
    const r = new MediaRecorder(stream), parts = [], t0 = Date.now()
    let floor = 0.01, hits = 0, spoke = 0, last = 0, over = false, early = null, tries = 0, want = false
    const file = () => new File(parts, 'talk', { type: r.mimeType.split(';')[0] })
    const end = ok => { if (over) return; over = true; clearInterval(tick); src.disconnect(); cut.current = null; setLevel(0); r.onstop = () => done(ok ? { file: file(), early } : null); r.state === 'recording' ? r.stop() : done(null) }
    r.ondataavailable = e => { parts.push(e.data); if (want) { want = false; early = words(file()).catch(() => '') } }
    r.start(); cut.current = () => end(false)
    const tick = setInterval(() => {
      an.getFloatTimeDomainData(buf)
      const rms = Math.sqrt(buf.reduce((a, x) => a + x * x, 0) / buf.length), t = Date.now(), [on, f] = loud(rms, floor)
      if (!on || !spoke) floor = f
      setLevel(Math.min(1, rms * 8))
      hits = on ? hits + 1 : 0
      if (hits >= 3) { spoke ||= t; last = t; early = null; want = false }   // still speaking: those words were not all
      if (spoke && !early && !want && tries < 3 && t - last > EARLY) { tries++; want = true; r.requestData() }
      if (spoke ? t - last > QUIET || t - spoke > MAX : t - t0 > WAIT) end(!!spoke)
    }, 50)
  })
  async function start() {
    const me = ++run.current; sound(); setNow('hear')
    let missed = 0
    while (run.current === me) {
      let stream
      try { stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } }) } catch { notify('Allow the microphone for this site, then try again'); break }
      const heard = run.current === me ? await listen(stream) : null
      stream.getTracks().forEach(t => t.stop())   // closed while it thinks and speaks, so it does not hear itself
      if (run.current !== me) return
      if (!heard) break
      setNow('think'); blip()
      let text = ''
      try { text = await heard.early || await words(heard.file) } catch (e) { if (++missed > 1) { notify(e.message); break } }
      if (run.current !== me) return
      if (!text) { setNow('hear'); continue }
      if (BYE.test(text.trim())) { leave.current?.(text.trim()); break }
      missed = 0
      const reply = await ask.current(text)
      if (run.current !== me) return
      if (reply === null) break                   // the robot at home says it: listening now would hear the robot
      if (reply) { setNow('speak'); await speak(reply) }
      if (run.current === me) setNow('hear')
    }
    if (run.current === me) { run.current++; setNow('') }
  }
  return { now, level, start, stop, skip: () => cut.current?.(), speak: t => { stop(); return speak(t) }, unlock: sound }
}
