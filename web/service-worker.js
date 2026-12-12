const CACHE = 'meethalf-static-v6';
const SAFE = ['/offline','/assets/style.css','/assets/mark.svg','/assets/icon-192.png','/assets/icon-512.png',
  '/assets/main.js','/assets/atlas.js','/assets/common.js','/assets/demo.js','/assets/rooms.js',
  '/assets/street-map.js','/assets/google-map.js','/assets/hosting.js','/assets/i18n.js'];
self.addEventListener('install', event => event.waitUntil(caches.open(CACHE).then(cache => cache.addAll(SAFE))
  .then(()=>self.skipWaiting())));
self.addEventListener('activate', event => event.waitUntil(caches.keys().then(keys =>
  Promise.all(keys.filter(key => key.startsWith('meethalf-static-') && key !== CACHE).map(key => caches.delete(key))))
  .then(()=>self.clients.claim())));
self.addEventListener('fetch', event => {
  const request = event.request;
  const url = new URL(request.url);
  if (request.method !== 'GET' || url.origin !== self.location.origin) return;
  if (request.mode === 'navigate') {
    event.respondWith(fetch(request).catch(() => caches.match('/offline')));
  } else if (SAFE.includes(url.pathname) && !url.search) {
    event.respondWith(fetch(request).catch(() => caches.match(url.pathname)));
  }
});
