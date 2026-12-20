// Cache only the public offline notice. Never cache sessions, profiles, chat,
// authenticated responses, or the SPA shell containing versioned references.
const CACHE = "aster-offline-v1";
self.addEventListener("install", event => event.waitUntil(caches.open(CACHE).then(cache => cache.add("/offline.html"))));
self.addEventListener("activate", event => event.waitUntil(caches.keys().then(keys => Promise.all(keys.filter(key => key.startsWith("aster-offline-") && key !== CACHE).map(key => caches.delete(key))))));
self.addEventListener("fetch", event => {
  const req = event.request;
  if (req.method === "GET" && req.mode === "navigate" && new URL(req.url).origin === self.location.origin && !new URL(req.url).pathname.startsWith("/api/") && !new URL(req.url).pathname.startsWith("/django-admin/")) {
    event.respondWith(fetch(req).catch(() => caches.match("/offline.html")));
  }
});
