import { useEffect, useState } from 'react'
import { Btn, Sub, useApp, useLoad, Wait } from './ui.jsx'

// Groceries from Swiggy Instamart. Nothing is bought without the button here, or a yes in the talk.
const rs = x => `₹${Number(x).toLocaleString('en-IN')}`
const Pic = ({ src }) => src ? <img className="pic" src={src} alt="" width="64" height="64" loading="lazy" referrerPolicy="no-referrer" onError={e => { e.target.style.visibility = 'hidden' }} /> : <span className="pic" />

// v: {order} waits for a yes, {placed} is on its way. set: puts the server's new answer in its place
export function OrderCard({ v, set }) {
  const { act, go } = useApp()
  const [busy, setBusy] = useState('')
  const [open, setOpen] = useState(-1)   // whose other products are shown
  const o = v.order
  if (!o) return v.cart ? <InCart c={v.cart} /> : v.placed ? <Placed p={v.placed} done={v.done} /> : v.done ? <div className="card"><p role="status">{v.done}</p><b className="by">Powered by Instamart</b></div> : null
  const step = async (say, path, body, method = 'POST') => {
    if (busy) return
    setBusy(say); const r = await act(path, method, body); setBusy('')
    if (r) set(method === 'DELETE' ? { order: null, placed: null, text: 'Okay, nothing was ordered.' } : r)
    else act('/api/order', 'GET').then(n => n && set(n))   // show what is really waiting now
  }
  const change = (i, x) => step('Changing…', '/api/order/change', { id: o.id, i, ...x })
  const keep = <Btn k="q wide" disabled={!!busy} onClick={() => step('One moment…', '/api/order/keep', { id: o.id })}>Keep in cart</Btn>
  const no = <button type="button" className="link bad" disabled={!!busy} onClick={() => step('One moment…', '/api/order', null, 'DELETE')}>Don’t order</button>
  return (
    <div className="card" aria-busy={!!busy}>
      <div className="top"><b className="by">Powered by Instamart</b>{o.eta && <span className="eta">{o.eta} min</span>}</div>
      {o.changed && <p className="note" role="status">Something changed since you last looked. Please check again.</p>}
      {o.items.map((x, n) => {
        const more = o.options[x.i]?.filter(p => p.name !== x.title || p.size !== x.size) || []
        return (
          <div className="it2" key={n}>
            <Pic src={x.image} />
            <div className="nm2">{x.title}<small>{[x.size, x.price != null && rs(x.price)].filter(Boolean).join(' · ')}{x.mrp > x.price && <s>{rs(x.mrp)}</s>}</small>{x.own && o.items.some(i => !i.own) && <small>Already in your cart</small>}
              {more.length > 0 && <button type="button" className="link" aria-expanded={open === n} onClick={() => setOpen(open === n ? -1 : n)}>{open === n ? 'Close' : 'Change'}</button>}</div>
            {x.i != null && <div className="qty" role="group" aria-label={`How many: ${x.title}`}>
              <button type="button" disabled={!!busy} aria-label={x.quantity > 1 ? 'One less' : 'Take it out'} onClick={() => change(x.i, { n: x.quantity - 1 })}>−</button>
              <b>{x.quantity}</b>
              <button type="button" disabled={!!busy || x.quantity >= x.max} aria-label="One more" onClick={() => change(x.i, { n: x.quantity + 1 })}>+</button>
            </div>}
            {open === n && <div className="opts">{more.map(p => (
              <button type="button" key={p.id} disabled={!!busy} onClick={() => { setOpen(-1); change(x.i, { spin: p.id }) }}>
                <Pic src={p.image} /><span>{p.name}</span><small>{p.size}{p.ad && ' · Ad'}</small><b>{p.price != null && rs(p.price)}</b>
              </button>))}</div>}
          </div>
        )
      })}
      {o.note && <p className="note">{o.note}</p>}
      {o.missing?.length > 0 && <p className="dim">Not found: {o.missing.join(', ')}</p>}
      <dl className="bill">{o.bill?.map(([l, x], n) => <div key={n}><dt>{l}</dt><dd>{x}</dd></div>)}<div className="sum"><dt>To pay</dt><dd>{rs(o.total)}</dd></div></dl>
      <p className="dim">Cash on delivery, to {o.address}</p>
      {o.stop ? <><p className="note" role="alert">{o.stop}</p>{o.fix && <Btn k="wide" onClick={() => go('apps')}>{o.fix}</Btn>}</>
        : <Btn k="wide" disabled={!!busy} onClick={() => step('Ordering…', '/api/order/yes', { id: o.id })}>{busy || `Order now, ${rs(o.total)}`}</Btn>}
      <span role="status" className="sr">{busy}</span>
      {keep}{no}
    </div>
  )
}

// Only put in the Swiggy cart, not ordered
const InCart = ({ c }) => (
  <div className="card">
    <div className="top"><b className="by">Powered by Instamart</b><b>{rs(c.total)}</b></div>
    <Got items={c.items} />
    <p className="dim">In your Swiggy cart, not ordered. Open the Swiggy app to buy it.</p>
  </div>
)
const Got = ({ items }) => <ul className="got">{items.map((x, n) => <li key={n}><Pic src={x.image} /><span>{x.quantity} × {x.title}<small>{x.size}</small></span></li>)}</ul>

function Placed({ p, done }) {
  const { req } = useApp()
  const [t, setT] = useState(null)
  useEffect(() => {
    let timer, live = true
    const ask = async () => {
      let wait = 30
      if (!document.hidden) try { const r = await req('/api/order/live'); if (!live) return; setT(r); if (r.over) return; wait = r.wait || 30 } catch { wait = 60 }
      if (live) timer = setTimeout(ask, wait * 1000)
    }
    ask()
    return () => { live = false; clearTimeout(timer) }
  }, [])
  return (
    <div className="card">
      <div className="top"><b className="by">Powered by Instamart</b>{p.total != null && <b>{rs(p.total)}</b>}</div>
      {done && <p>{done}</p>}
      <div className="go2" role="status"><b>{t?.on ? t.words : 'Order placed'}</b>
        {t?.on && !t.over && t.eta && <span className="big2">{/^\d/.test(t.eta) ? `Arriving in ${t.eta}` : t.eta}</span>}
        {t?.away != null && !t.over && <small>The rider is {t.away} km away</small>}{t?.store && <small>From {t.store}</small>}</div>
      {p.items.length > 0 && <Got items={p.items} />}
      {p.address && <p className="dim">Cash on delivery, to {p.address}</p>}
      <p className="dim">To cancel, call Swiggy at <a href="tel:08067466729">080-67466729</a>.</p>
    </div>
  )
}

// The same card as a screen of its own: from the shopping list, or when somebody asked at the robot
export function Order() {
  const { back } = useApp()
  const [d, load, err, setD] = useLoad('/api/order')
  return (
    <Sub title="Your order">
      {!d ? <Wait err={err} load={load} /> : d.order || d.placed || d.done ? <OrderCard v={d} set={setD} />
        : <><p className="dim">{d.text || 'No order is waiting. Say “order 2 packets of milk”, or order your shopping list.'}</p><Btn k="q wide" onClick={back}>Back</Btn></>}
    </Sub>
  )
}
