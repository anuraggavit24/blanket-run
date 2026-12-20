// Keeps a copy of the site itself on the phone, so it opens with no signal.
// Only these files are ever kept here. Answers from the API never are: they can hold an address.
const KEEP = "blanket-run-site", WAIT = 4000;
const FILES = ["./", "index.html", "style.css", "config.js", "delhi.js", "app.js", "core.js", "field.js", "staff.js", "shelter.js", "map.js", "offline.js", "public.js", "hindi.js",
  "manifest.json", "icon-192.png", "khand-600.woff2", "mukta-400.woff2", "mukta-500.woff2", "mukta-700.woff2", "khand-hindi-600.woff2", "mukta-hindi-400.woff2"];
const OURS = new Set(FILES.map(f => new URL(f, self.registration.scope).pathname));

self.addEventListener("install", e => e.waitUntil(caches.open(KEEP).then(c => c.addAll(FILES.map(f => new Request(f, { cache: "reload" })))).then(() => self.skipWaiting())));
self.addEventListener("activate", e => e.waitUntil(self.clients.claim()));
self.addEventListener("fetch", e => {
  const url = new URL(e.request.url);
  if (e.request.method !== "GET" || url.origin !== location.origin || !OURS.has(url.pathname)) return;
  e.respondWith((async () => {                                    // the newest if it comes quickly, otherwise the copy
    const box = await caches.open(KEEP), copy = await box.match(e.request, { ignoreSearch: true });
    const fresh = fetch(e.request).then(r => { if (r.ok) box.put(e.request, r.clone()); return r; });
    if (!copy) return fresh;
    return Promise.race([fresh.catch(() => copy), new Promise(done => setTimeout(() => done(copy), WAIT))]);
  })());
});
