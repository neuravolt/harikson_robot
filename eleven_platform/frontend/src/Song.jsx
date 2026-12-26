import { useEffect, useRef, useState } from 'react'

// YouTube's own player: its server refuses to hand our server the sound, and this way the artists are paid.
let api
const youtube = () => api ||= new Promise((done, no) => {
  window.onYouTubeIframeAPIReady = () => done(window.YT)
  const s = document.createElement('script'); s.src = 'https://www.youtube.com/iframe_api'
  s.onerror = () => { api = null; s.remove(); no() }
  document.head.append(s)
})

/** v: {name, kind, ids, one, until}. one: ids are the same song (an owner may forbid playing outside YouTube, so the next one is tried), else different songs.
 *  Songs of this kind go on until Stop, or until the time in v.until. quiet: the microphone is on. more(kind, name, seen): ids of other songs. ctl.current.next(): skip. */
export function Song({ v, quiet, onStop, more, ctl }) {
  const box = useRef(null), player = useRef(null), now = useRef(null), held = useRef(false)
  const [say, setSay] = useState('Loading…')
  const [title, setTitle] = useState('')
  const [state, setState] = useState('')   // '' | lost
  now.current = onStop
  useEffect(() => {
    let gone = false, bad = 0, busy = false
    const spare = v.one ? v.ids.slice(1) : [], queue = v.one ? [] : v.ids.slice(1), seen = [v.ids[0]]
    const el = document.createElement('div'); box.current.append(el)
    const lost = t => { setState('lost'); setSay(t) }
    const play = id => { spare.length && spare[0] === id && spare.shift(); setState(''); setTitle(''); player.current?.loadVideoById(id) }
    let asking = null
    const fill = () => asking ||= more(v.kind, v.one ? v.name : '', seen.slice(-100)).then(x => { queue.push(...x) }).finally(() => { asking = null })
    async function next() {
      if (busy || !player.current) return
      busy = true
      if (!queue.length) {
        setSay('Finding the next song…')
        try { await fill() } catch (e) { busy = false; if (!gone) lost(e.message); return }
      }
      busy = false
      if (gone) return
      const id = queue.shift()
      if (!id) return lost('I could not find more songs like this.')
      spare.length = 0; seen.push(id); play(id)
    }
    ctl.current = { next }
    youtube().then(YT => {
      if (gone) return
      const p = new YT.Player(el, {
        host: 'https://www.youtube-nocookie.com', width: '100%', height: '100%', videoId: v.ids[0], playerVars: { autoplay: 1, playsinline: 1, rel: 0 },
        events: {
          onReady: () => { player.current = p; setSay('') },
          onError: () => { if (spare.length) play(spare[0]); else if (++bad < 8) next(); else lost('This song cannot play here.') },
          onAutoplayBlocked: () => setSay('Tap the play button to start.'),
          onStateChange: e => {
            if (e.data === 1) { bad = 0; setSay(''); setState(''); setTitle(p.getVideoData?.().title || ''); if (!queue.length) fill().catch(() => {}) }   // found while this one plays, so the next starts at once
            if (e.data === 0) next()
          },
        },
      })
      el.stop = () => p.destroy()
    }).catch(() => gone || lost('This song cannot play here.'))
    const b = box.current
    return () => { gone = true; player.current = null; ctl.current = null; try { el.stop?.() } catch { /* not ready yet */ } b.replaceChildren() }
  }, [v.ids])
  useEffect(() => {   // it waits while you talk, then goes on
    const p = player.current
    if (quiet) { held.current = p?.getPlayerState?.() === 1; p?.pauseVideo?.() } else if (held.current) { held.current = false; p?.playVideo?.() }
  }, [quiet])
  useEffect(() => {
    if (!v.until) return
    const t = setInterval(() => Date.now() >= v.until && now.current(), 1000)
    return () => clearInterval(t)
  }, [v.until])
  return <section className="song" aria-label={`Playing ${v.name}`}>
    <div className="vid" ref={box} hidden={state === 'lost'} />
    <div className="wt"><b>{v.name}</b><span>{state !== 'lost' && <button type="button" className="btn mini2" onClick={() => ctl.current?.next()}>Next</button>} <button type="button" className="btn mini2" onClick={onStop}>Stop</button></span></div>
    {title && <p>{title}</p>}
    {state !== 'lost' && <p className="dim">{v.until ? `Stops at ${new Date(v.until).toLocaleTimeString('en-IN', { hour: 'numeric', minute: '2-digit' })}` : `More ${v.kind} songs follow until you stop`}</p>}
    <p role="status">{say}</p>
    {state === 'lost' && <a href={`https://www.youtube.com/results?search_query=${encodeURIComponent(v.name)}`} target="_blank" rel="noreferrer">Open in YouTube</a>}
  </section>
}
