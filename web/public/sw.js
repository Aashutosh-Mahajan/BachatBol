// Shows offline.html when a page cannot load. It keeps nothing else: no pages, scripts, answers or account data.
// Change the number when offline.html changes, so browsers fetch the new one.
const CACHE = "bachatbol-offline-1";
const OFFLINE = "/offline.html";

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE).then((cache) => cache.add(OFFLINE)).then(() => self.skipWaiting()),
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys().then((keys) => Promise.all(keys.filter((key) => key !== CACHE).map((key) => caches.delete(key)))).then(() => self.clients.claim()),
  );
});

self.addEventListener("fetch", (event) => {
  if (event.request.method !== "GET") return;
  if (event.request.mode !== "navigate") return;
  // After a failed load, Next.js can open a page's data file (/home/index.txt) as if it were the page.
  const url = new URL(event.request.url);
  if (url.pathname.endsWith("/index.txt")) {
    event.respondWith(Response.redirect(url.origin + url.pathname.slice(0, -"index.txt".length), 302));
    return;
  }
  event.respondWith(fetch(event.request).catch(() => caches.match(OFFLINE)));
});
