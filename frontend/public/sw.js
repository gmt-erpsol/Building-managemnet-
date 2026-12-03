/* Triple Vox service worker: lets the app be installed and start fast.
   It caches ONLY the static app files. It never caches /api (money and personal data must always be live). */
const CACHE = "tv-shell-v3";
self.addEventListener("install", (e) => { self.skipWaiting(); });
self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys().then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k)))).then(() => self.clients.claim()));
});
self.addEventListener("fetch", (e) => {
  const req = e.request; const url = new URL(req.url);
  if (req.method !== "GET" || url.origin !== location.origin) return;
  if (url.pathname.startsWith("/api") || url.pathname.startsWith("/health") || url.pathname.startsWith("/admin")) return;
  if (req.mode === "navigate") {           // pages: always try the network first, fall back to the cached shell when offline
    e.respondWith(fetch(req).then((r) => { const c = r.clone(); caches.open(CACHE).then((x) => x.put("/", c)); return r; }).catch(() => caches.match("/")));
    return;
  }
  if (/\.(js|css|woff2?|png|svg|ico|webmanifest)$/.test(url.pathname)) {   // built files have hashed names: cache first
    e.respondWith(caches.match(req).then((hit) => hit || fetch(req).then((r) => { const c = r.clone(); caches.open(CACHE).then((x) => x.put(req, c)); return r; })));
  }
});
