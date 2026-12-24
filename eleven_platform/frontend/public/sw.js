// Harikson portal service worker: makes the app installable and opens it
// offline (shows the last loaded screens; live data needs the internet).
const CACHE = 'harikson-v18'

self.addEventListener('install', (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(['/app/', '/manifest.json', '/icon-192.png'])))
  self.skipWaiting()
})

self.addEventListener('activate', (e) => {
  e.waitUntil(
    caches.keys().then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
  )
  self.clients.claim()
})

self.addEventListener('fetch', (e) => {
  const url = new URL(e.request.url)
  // Only this site's GETs; never cache account data or robot traffic
  if (e.request.method !== 'GET' || url.origin !== location.origin) return
  if (e.request.mode === 'navigate' && !url.pathname.startsWith('/app')) return  // website and admin panel
  if (url.pathname.startsWith('/api/') || url.pathname.startsWith('/v1/')) return

  if (e.request.mode === 'navigate') {
    // Page: network first so updates show at once, cached copy when offline
    e.respondWith(
      fetch(e.request)
        .then((res) => {
          const copy = res.clone()
          caches.open(CACHE).then((c) => c.put('/app/', copy))
          return res
        })
        .catch(() => caches.match('/app/'))
    )
    return
  }
  // Built files have hashed names: cache first
  e.respondWith(
    caches.match(e.request).then(
      (hit) =>
        hit ||
        fetch(e.request).then((res) => {
          if (res.ok) {
            const copy = res.clone()
            caches.open(CACHE).then((c) => c.put(e.request, copy))
          }
          return res
        })
    )
  )
})

// Phone notifications
self.addEventListener('push', (e) => {
  let m = {}
  try { m = e.data.json() } catch { /* show the default */ }
  e.waitUntil(self.registration.showNotification(m.title || 'Harikson', {
    body: m.body || '', icon: '/icon-192.png', tag: m.tag || undefined, data: { url: m.url || '/app/' }, requireInteraction: !!m.urgent,
  }))
})

self.addEventListener('notificationclick', (e) => {
  e.notification.close()
  const url = new URL(e.notification.data.url, location.origin)
  if (url.origin !== location.origin) return
  e.waitUntil(clients.matchAll({ type: 'window', includeUncontrolled: true }).then((all) => {
    const open = all[0]
    return open ? open.focus().then((w) => w.navigate(url.href)).catch(() => clients.openWindow(url.href)) : clients.openWindow(url.href)
  }))
})
