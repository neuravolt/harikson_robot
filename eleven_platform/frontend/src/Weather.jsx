const cloud = 'M7 19a4.5 4.5 0 0 1-.4-9A6 6 0 0 1 18 11.2 4 4 0 0 1 17.5 19z', high = 'M7 15a4 4 0 0 1-.3-8A5.5 5.5 0 0 1 17 8a3.5 3.5 0 0 1 .3 7z'
const ART = {
  sun: 'M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8M12 2v2M12 20v2M2 12h2M20 12h2M5 5l1.4 1.4M17.6 17.6 19 19M5 19l1.4-1.4M17.6 6.4 19 5',
  moon: 'M20 14.5A8.5 8.5 0 1 1 9.5 4a7 7 0 0 0 10.5 10.5z',
  part: `${cloud}M4 8a4 4 0 0 1 6-3.5M7 1.5v1M1.5 7h1M3 3l.8.8`,
  cloud, rain: `${high}M8 18l-1 3M12.5 18l-1 3M17 18l-1 3`, storm: `${high}M13 15l-3 4h4l-3 4`, snow: `${high}M8 19v.1M12 21v.1M16 19v.1`,
  fog: 'M4 7h12M8 11h12M3 15h13M8 19h11',
}
const Art = ({ k, s = 26 }) => <svg width={s} height={s} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={ART[k] || ART.cloud} /></svg>
const day = (d, o) => new Date(`${d}T00:00`).toLocaleDateString('en-IN', o)
const WHEN = { today: 'today', tomorrow: 'tomorrow', day_after: 'day after tomorrow' }

// The clock or the date is on the card, so an old one in the chat does not look like now
export function WeatherCard({ v }) {
  const now = v.when === 'now'
  return <section className="wx" aria-label={`Weather in ${v.place}`}>
    <div className="wt"><div>
      <h3>{v.place}, {now ? new Date(v.at * 1000).toLocaleTimeString('en-IN', { hour: 'numeric', minute: '2-digit' }) : WHEN[v.when]}</h3>
      {!now && <small>{day(v.date, { weekday: 'long', day: 'numeric', month: 'long' })}</small>}
      <p className="deg">{now ? `${v.temp}°` : <>{v.high}° <span>/ {v.low}°</span></>}</p>
      <p>{v.sky}{now && v.feels !== v.temp && `, feels like ${v.feels}°`}</p>
    </div><Art k={v.kind} s={64} /></div>
    <p>Rain {v.rain}%, {v.rain < 30 ? 'unlikely' : v.rain < 60 ? 'maybe' : 'likely'}</p>
    {!now && <small className="wr">Chance of rain</small>}
    <ul>{now ? v.days.map((d, i) => <li key={d.date}>{i ? day(d.date, { weekday: 'short' }) : 'Today'}<Art k={d.kind} /><b>{d.high}° / {d.low}°</b></li>)
      : v.parts.map(p => <li key={p.name}>{p.name}<Art k={p.kind} /><b>{p.rain}%</b></li>)}</ul>
  </section>
}
