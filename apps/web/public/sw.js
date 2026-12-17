// Hand-written service worker. Privacy rule: never cache /api/* or HTML of app pages
// (they contain personal data); only content-hashed static assets and the offline page.
// shortcut: bump VERSION by hand when app/offline changes; derive it from the build ID if that gets forgotten.
const VERSION = "v3";
const STATIC_CACHE = `ev-static-${VERSION}`;
const OFFLINE_URL = "/offline";

self.addEventListener("install", (event) => {
  // Precache the offline page plus the hashed JS/CSS it references, or it cannot hydrate offline.
  event.waitUntil(
    (async () => {
      const cache = await caches.open(STATIC_CACHE);
      const response = await fetch(new Request(OFFLINE_URL, { cache: "reload" }));
      if (!response.ok) throw new Error(`Offline page: HTTP ${response.status}`);
      const html = await response.clone().text();
      const assets = [...new Set(html.match(/\/_next\/static\/[^"'\s)\\]+/g) ?? [])];
      await cache.addAll(assets);
      await cache.put(OFFLINE_URL, response);
      await self.skipWaiting();
    })(),
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== STATIC_CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim()),
  );
});

self.addEventListener("fetch", (event) => {
  const { request } = event;
  if (request.method !== "GET") return;
  const url = new URL(request.url);
  if (url.origin !== self.location.origin || url.pathname.startsWith("/api/")) return;

  if (request.mode === "navigate") {
    // Network only; the offline page is the sole cached HTML. Redirect (not serve) it, so the
    // Next.js router hydrates /offline instead of the originally requested app route.
    event.respondWith(
      fetch(request).catch(() =>
        url.pathname === OFFLINE_URL ? caches.match(OFFLINE_URL) : Response.redirect(OFFLINE_URL, 302),
      ),
    );
    return;
  }

  if (url.pathname.startsWith("/_next/static/")) {
    // Content-hashed: safe to serve from cache forever.
    event.respondWith(
      caches.match(request).then(
        (hit) =>
          hit ||
          fetch(request).then((response) => {
            if (response.ok) {
              const copy = response.clone();
              caches.open(STATIC_CACHE).then((cache) => cache.put(request, copy));
            }
            return response;
          }),
      ),
    );
  }
});
