/* Aditya Traders: keeps the app on the phone so it opens from its icon, even without signal (3.17, 5 Dec 2026).

   - The app page is always asked from the server first, so a new version arrives at once. The copy kept here is used
     only when there is no signal (or the server takes more than 6 seconds); the app then shows its last saved data.
   - The fixed-version libraries (database client, PDF, Excel, fonts) are kept after their first use.
   - Nothing else is touched: the database, logins, photos and weigh slips always go straight to the server, and the
     demo and guide pages are left to the browser. */
const SHELL = "tt-shell-v1", LIBS = "tt-libs-v1";
const BASE = new URL("./", self.location).href;                 // https://<site>/  or  https://<site>/aditya/
const BASE_PATH = new URL(BASE).pathname;
const LIB_HOSTS = ["cdn.jsdelivr.net", "cdnjs.cloudflare.com", "fonts.googleapis.com", "fonts.gstatic.com"];
const FIRST_LIBS = ["https://cdn.jsdelivr.net/npm/@supabase/supabase-js@2.45.4/dist/umd/supabase.js"];

const OFFLINE_PAGE = `<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Aditya Traders</title><style>body{margin:0;font:16px/1.5 system-ui,sans-serif;background:#f3eee4;color:#1c1712;display:grid;place-items:center;min-height:100vh;text-align:center;padding:20px;box-sizing:border-box}
b{display:block;font-size:22px;margin-bottom:6px;color:#1b4332}button{margin-top:16px;min-height:46px;padding:9px 22px;border-radius:999px;border:0;background:#b85c14;color:#fff;font:inherit;font-weight:700}</style></head>
<body><div><b>No internet</b>The app opens once this phone has signal one time.<br><button onclick="location.reload()">Try again</button></div></body></html>`;

self.addEventListener("install", event => {
  event.waitUntil((async () => {
    const shell = await caches.open(SHELL), libs = await caches.open(LIBS);
    try { const r = await fetch(BASE, {cache: "reload"}); if (r.ok && !r.redirected) await shell.put(BASE, r); } catch (e) {}
    await Promise.all(FIRST_LIBS.map(async u => { try { const r = await fetch(u, {mode: "cors"}); if (r.ok) await libs.put(u, r); } catch (e) {} }));
    await self.skipWaiting();
  })());
});

self.addEventListener("activate", event => {
  event.waitUntil((async () => {
    for (const k of await caches.keys()) if (![SHELL, LIBS].includes(k)) await caches.delete(k);
    await self.clients.claim();
  })());
});

const isAppPage = url => url.origin === self.location.origin && (url.pathname === BASE_PATH || url.pathname === BASE_PATH + "index.html");

async function appPage(request){
  const shell = await caches.open(SHELL);
  const net = fetch(request).then(r => { if (r.ok && r.type === "basic" && !r.redirected) shell.put(BASE, r.clone()).catch(() => {}); return r; });
  net.catch(() => {});   // no signal: handled below
  const kept = await shell.match(BASE);
  if (!kept) { try { return await net; } catch (e) { return new Response(OFFLINE_PAGE, {headers: {"Content-Type": "text/html; charset=utf-8"}}); } }
  const slow = new Promise(res => setTimeout(() => res(null), 6000));
  try { return (await Promise.race([net, slow])) || kept; } catch (e) { return kept; }
}

async function library(request){
  const libs = await caches.open(LIBS);
  const kept = await libs.match(request, {ignoreVary: true});
  if (kept) return kept;
  const r = await fetch(request);
  if (r.ok || r.type === "opaque") libs.put(request, r.clone()).catch(() => {});
  return r;
}

self.addEventListener("fetch", event => {
  const req = event.request;
  if (req.method !== "GET") return;
  const url = new URL(req.url);
  if (req.mode === "navigate") { if (isAppPage(url)) event.respondWith(appPage(req)); return; }
  if (LIB_HOSTS.includes(url.hostname)) event.respondWith(library(req));
});
