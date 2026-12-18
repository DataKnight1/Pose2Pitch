/* Scope the cache to this project. A match package never enters the service worker. */
const prefix = 'pose2pitch-' + self.registration.scope + '-';
const version = prefix + '__VERSION__';
const home = new URL('./index.html', self.registration.scope).href;

self.addEventListener('install', event => {
  event.waitUntil(caches.open(version).then(cache => cache.add(new Request(home, {cache: 'reload'}))));
});
self.addEventListener('activate', event => {
  event.waitUntil(caches.keys().then(keys => Promise.all(keys
    .filter(key => key.startsWith(prefix) && key !== version).map(key => caches.delete(key)))));
});
self.addEventListener('fetch', event => {
  if (event.request.mode !== 'navigate') return;
  // Match and player selection live in the fragment. Only look up the public viewer.
  const url = new URL(event.request.url);
  url.hash = '';
  if (![home, self.registration.scope].includes(url.href)) return;
  event.respondWith(caches.open(version).then(cache => cache.match(home)).then(match => match || fetch(home)));
});
