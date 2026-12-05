// Minimaler Service Worker: macht die App installierbar und offline nutzbar (Netz zuerst, sonst Cache).
const CACHE = "rezepte-v1";
self.addEventListener("install", (e) => self.skipWaiting());
self.addEventListener("activate", (e) => e.waitUntil(self.clients.claim()));
self.addEventListener("fetch", (e) => {
  if (e.request.method !== "GET" || new URL(e.request.url).origin !== location.origin) return;
  e.respondWith(
    fetch(e.request)
      .then((res) => { const kopie = res.clone(); caches.open(CACHE).then((c) => c.put(e.request, kopie)); return res; })
      .catch(() => caches.match(e.request))
  );
});
