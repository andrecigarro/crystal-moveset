// URLs are relative to this script, so the same list works at the site root
// (python -m http.server inside app/) and under /crystal-moveset/ on Pages.
const CACHE = "crystal-moveset-v19";
const ASSETS = [
  "./",
  "./index.html",
  "./styles.css",
  "./advisor.js",
  "./progress.js",
  "./hm_planner.js",
  "./app.js",
  "./manifest.webmanifest",
  "./data/crystal.json",
  "./data/evolutions.json",
  "./data/progress.json",
  "./data/guide.json",
  "./icons/icon-192.png",
  "./icons/icon-512.png",
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE).then(async (cache) => {
      // cache: "reload" skips the HTTP cache. addAll() does not, so an update
      // from crystal-moveset-v2 can precache the previous crystal.json and
      // installed copies keep the old Electric-only Magnemite typing.
      await Promise.all(
        ASSETS.map(async (path) => {
          const response = await fetch(path, { cache: "reload" });
          if (!response.ok) throw new Error("Failed to precache " + path);
          await cache.put(path, response);
        })
      );
    }).then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k)))
    ).then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (event) => {
  const req = event.request;
  if (req.method !== "GET") return;
  event.respondWith(
    caches.match(req).then((cached) => {
      if (cached) return cached;
      return fetch(req).then((res) => {
        const copy = res.clone();
        if (res.ok && new URL(req.url).origin === self.location.origin) {
          caches.open(CACHE).then((cache) => cache.put(req, copy));
        }
        return res;
      });
    })
  );
});
