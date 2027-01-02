/* TrayBeam Print Drop PWA Service Worker (/app/)
 * Intercepts Android WhatsApp Share -> TrayBeam (POST /app/share-target),
 * stores shared File objects temporarily in IndexedDB, and redirects to /app/?shared=1.
 * Files never leave the user's phone until uploaded directly to the selected café's HTTPS tunnel.
 */

const CACHE_NAME = "traybeam-app-v2";
const SHELL_ASSETS = [
  "/app/",
  "/app/index.html",
  "/app/kiosk.css",
  "/app/manifest.json",
  "/app/logo-192.png",
  "/app/logo-512.png",
];
const IDB_NAME = "traybeam_share_db";
const IDB_STORE = "files";

function openShareDb() {
  return new Promise((resolve, reject) => {
    const req = indexedDB.open(IDB_NAME, 1);
    req.onupgradeneeded = () => {
      const db = req.result;
      if (!db.objectStoreNames.contains(IDB_STORE)) {
        db.createObjectStore(IDB_STORE, { keyPath: "id", autoIncrement: true });
      }
    };
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
}

async function saveSharedFiles(files) {
  const db = await openShareDb();
  await new Promise((resolve, reject) => {
    const tx = db.transaction(IDB_STORE, "readwrite");
    const store = tx.objectStore(IDB_STORE);
    store.clear();
    for (const f of files) {
      if (!f || typeof f === "string") continue;
      store.add({
        name: f.name || `whatsapp_${Date.now()}.pdf`,
        type: f.type || "application/octet-stream",
        size: f.size || 0,
        lastModified: f.lastModified || Date.now(),
        blob: f,
        ts: Date.now(),
      });
    }
    tx.oncomplete = () => resolve();
    tx.onerror = () => reject(tx.error);
  });
  db.close();
}

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) => cache.addAll(SHELL_ASSETS).catch(() => {}))
  );
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(keys.filter((k) => k !== CACHE_NAME).map((k) => caches.delete(k)))
    ).then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (event) => {
  const url = new URL(event.request.url);

  // Intercept Android Web Share Target (WhatsApp -> Share -> TrayBeam)
  if (url.pathname === "/app/share-target" && event.request.method === "POST") {
    event.respondWith(
      (async () => {
        try {
          const form = await event.request.formData();
          const collected = [];
          for (const [, val] of form.entries()) {
            if (val && typeof val !== "string" && typeof val.size === "number") {
              collected.push(val);
            }
          }
          if (collected.length) {
            await saveSharedFiles(collected);
          }
          return Response.redirect("/app/?shared=1", 303);
        } catch (err) {
          return Response.redirect("/app/?shared_err=1", 303);
        }
      })()
    );
    return;
  }

  // Never cache API calls or cross-origin café tunnel uploads
  if (
    event.request.method !== "GET" ||
    url.origin !== self.location.origin ||
    url.pathname.startsWith("/api/")
  ) {
    return;
  }

  // Network-first for app shell so updates roll out immediately
  if (url.pathname.startsWith("/app/")) {
    event.respondWith(
      fetch(event.request)
        .then((resp) => {
          if (resp && resp.ok) {
            const copy = resp.clone();
            caches.open(CACHE_NAME).then((c) => c.put(event.request, copy)).catch(() => {});
          }
          return resp;
        })
        .catch(() => caches.match(event.request).then((m) => m || caches.match("/app/index.html")))
    );
  }
});
