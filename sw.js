const CACHE = 'twstock-v19153-hardened-v1';
const DATA_CACHE = 'twstock-data-v19153';
const FILES = [
  './',
  './index.html',
  './styles.css',
  './app.js?v=19153',
  './manifest.webmanifest',
  './supabase-config.js'
];

self.addEventListener('install', (e) => {
  e.waitUntil(
    caches.open(CACHE)
      .then((c) => c.addAll(FILES))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener('activate', (e) => {
  e.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(
        keys.filter((k) => k !== CACHE && k !== DATA_CACHE).map((k) => caches.delete(k))
      ))
      .then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', (e) => {
  if (e.request.method !== 'GET') return;
  const u = new URL(e.request.url);
  if ((u.protocol !== 'http:' && u.protocol !== 'https:') || u.origin !== self.location.origin) return;

  const isData = u.pathname.includes('/data/history/') ||
    (u.pathname.includes('/data/') && u.pathname.endsWith('.json'));

  if (isData) {
    e.respondWith(
      fetch(e.request, { cache: 'no-store' })
        .then((res) => {
          if (res.ok && !u.pathname.endsWith('.gz')) {
            const copy = res.clone();
            caches.open(DATA_CACHE).then((c) => c.put(u.pathname, copy)).catch(() => {});
          }
          return res;
        })
        .catch(() =>
          caches.open(DATA_CACHE)
            .then((c) => c.match(u.pathname))
            .then((hit) => hit || new Response(
              JSON.stringify({ error: 'offline', message: '目前處於離線狀態且無快取資料' }),
              { status: 503, headers: { 'Content-Type': 'application/json; charset=utf-8' } }
            ))
        )
    );
    return;
  }

  e.respondWith(
    caches.match(e.request).then((hit) => hit || fetch(e.request).then((res) => {
      if (res.ok && res.type === 'basic') {
        const copy = res.clone();
        caches.open(CACHE).then((c) => c.put(e.request, copy)).catch(() => {});
      }
      return res;
    }).catch(() => caches.match('./index.html')))
  );
});
