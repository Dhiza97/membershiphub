const cacheName = 'membershiphub-offline-v3'

self.addEventListener('install', (event) => {
  event.waitUntil(caches.open(cacheName).then((cache) => cache.addAll(['/offline.html', '/icon.svg', '/icon-192.png', '/icon-512.png'])))
})

self.addEventListener('activate', (event) => {
  event.waitUntil(caches.keys().then((keys) => Promise.all(keys.filter((key) => key.startsWith('membershiphub-offline-') && key !== cacheName).map((key) => caches.delete(key)))).then(() => self.clients.claim()))
})

self.addEventListener('fetch', (event) => {
  if (event.request.mode !== 'navigate') return
  event.respondWith(fetch(event.request).catch(() => caches.match('/offline.html')))
})

self.addEventListener('push', (event) => {
  let payload
  try { payload = event.data?.json() ?? {} } catch { payload = {} }
  event.waitUntil(self.registration.showNotification('MembershipHub', {
    body: payload.body || 'You have a new notification.',
    icon: '/icon-192.png',
    badge: '/icon-192.png',
    tag: payload.tag,
    data: { url: '/?notifications=1' },
  }))
})

self.addEventListener('notificationclick', (event) => {
  event.notification.close()
  event.waitUntil(self.clients.matchAll({ type: 'window', includeUncontrolled: true }).then(async (clients) => {
    const client = clients.find((item) => new URL(item.url).origin === self.location.origin)
    if (client) {
      client.postMessage({ type: 'OPEN_NOTIFICATIONS' })
      await client.focus()
      return
    }
    await self.clients.openWindow('/?notifications=1')
  }))
})