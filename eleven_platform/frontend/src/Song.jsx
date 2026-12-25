import { useEffect, useRef, useState } from 'react'

// YouTube's own player: its server refuses to hand our server the sound, and this way the artists are paid.
let api
const youtube = () => api ||= new Promise((done, no) => {
  window.onYouTubeIframeAPIReady = () => done(window.YT)
  const s = document.createElement('script'); s.src = 'https://www.youtube.com/iframe_api'
  s.onerror = () => { api = null; s.remove(); no() }
  document.head.append(s)
})

/** v: {name, ids}, best first. An owner may forbid playing outside YouTube, so the next one is tried. quiet: the microphone is on. */
export function Song({ v, quiet, onStop }) {
  const box = useRef(null), player = useRef(null)
  const [say, setSay] = useState('Loading…')
  const [lost, setLost] = useState(false)
  useEffect(() => {
    let gone = false, n = 0
    const el = document.createElement('div'); box.current.append(el)
    const fail = () => { setLost(true); setSay('This song cannot play here.') }
    youtube().then(YT => {
      if (gone) return
      const p = new YT.Player(el, {
        host: 'https://www.youtube-nocookie.com', width: '100%', height: '100%', videoId: v.ids[0], playerVars: { autoplay: 1, playsinline: 1, rel: 0 },
        events: {
          onReady: () => { player.current = p; setSay('') },
          onError: () => ++n < v.ids.length ? p.loadVideoById(v.ids[n]) : fail(),
          onAutoplayBlocked: () => setSay('Tap the play button to start.'),
          onStateChange: e => e.data === 1 && setSay(''),
        },
      })
      el.stop = () => p.destroy()
    }).catch(() => gone || fail())
    const b = box.current
    return () => { gone = true; player.current = null; try { el.stop?.() } catch { /* not ready yet */ } b.replaceChildren() }
  }, [v])
  useEffect(() => { if (quiet) player.current?.pauseVideo?.() }, [quiet])
  return <section className="song" aria-label={`Playing ${v.name}`}>
    <div className="vid" ref={box} hidden={lost} />
    <div className="wt"><b>{v.name}</b>{onStop && <button type="button" className="btn mini2" onClick={onStop}>Stop</button>}</div>
    <p role="status">{say}</p>
    {lost && <a href={`https://www.youtube.com/results?search_query=${encodeURIComponent(v.name)}`} target="_blank" rel="noreferrer">Open in YouTube</a>}
  </section>
}
