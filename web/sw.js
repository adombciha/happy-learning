/**
 * Meow Quest Offline Standalone Service Worker
 *
 * Cache strategy:
 * - App Shell (HTML, CSS, JS, fonts, world SVGs/SFX, bootstrap JSON): cache-first
 *   with { ignoreSearch: true } so ?v=<pack> and ?v=<sha8> queries hit precache.
 * - Audio (.m4a under /pack-assets/audio/): stale-while-revalidate in AUDIO_CACHE.
 * - Navigation: cache-first with network fallback and offline shell fallback
 *   (./parent.html or ./index.html) for root and subpath deployments.
 * - Selective precache: PRECACHE_GROUP message caches chapter/locale audio groups
 *   inside event.waitUntil(...) and posts progress or quota_exceeded errors back.
 */

const SHELL_CACHE = "mq-offline-shell-v1";
const AUDIO_CACHE = "mq-offline-audio-v1";
const VALID_CACHES = new Set([SHELL_CACHE, AUDIO_CACHE]);

const FALLBACK_APP_SHELL = [
  "./",
  "./index.html",
  "./parent.html",
  "./manifest.webmanifest",
  "./locales/index.json",
  "./styles/base.css",
  "./styles/workspace.css",
  "./styles/parent.css",
  "./js/api_client.js",
  "./js/asset_urls.js",
  "./js/capture_jpeg.js",
  "./js/chapter_defaults.js",
  "./js/i18n.js",
  "./js/locale_prefs.js",
  "./js/media_controller.js",
  "./js/state_machine.js",
  "./js/telemetry_queue.js",
  "./js/workspace_coordinator.js",
  "./js/views/daily_missions_view.js",
  "./js/views/gift_modal_view.js",
  "./js/views/stage_map_view.js",
  "./js/ui_workspace.js",
  "./js/parent_dashboard.js",
  "./js/offline/offline_auth.js",
  "./js/offline/offline_profiles.js",
  "./js/offline/offline_telemetry.js",
];

async function precacheAppShell() {
  const cache = await caches.open(SHELL_CACHE);
  let urls = FALLBACK_APP_SHELL;

  try {
    const manifestResp = await fetch("./precache_manifest.json", {
      credentials: "same-origin",
      cache: "no-cache",
    });
    if (manifestResp.ok) {
      const parsed = await manifestResp.json();
      if (parsed && Array.isArray(parsed.app_shell) && parsed.app_shell.length > 0) {
        urls = parsed.app_shell;
      }
    }
  } catch (_) {
    // Fall back to minimal app shell list when manifest is absent
  }

  // Cache each asset individually so a single optional miss never aborts SW install
  await Promise.all(
    urls.map(async (rawUrl) => {
      try {
        const req = new Request(rawUrl, { credentials: "same-origin", cache: "no-cache" });
        const resp = await fetch(req);
        if (resp && resp.ok) {
          await cache.put(req, resp);
        }
      } catch (_) {
        // Ignore transient or optional asset errors during install
      }
    })
  );
}

self.addEventListener("install", (event) => {
  self.skipWaiting();
  event.waitUntil(precacheAppShell());
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    (async () => {
      const keys = await caches.keys();
      await Promise.all(
        keys
          .filter((key) => !VALID_CACHES.has(key))
          .map((key) => caches.delete(key))
      );
      await self.clients.claim();
    })()
  );
});

async function handleNavigationRequest(request, url) {
  const cachedExact = await caches.match(request, { ignoreSearch: true });
  if (cachedExact) {
    return cachedExact;
  }

  try {
    const networkResp = await fetch(request);
    if (networkResp && networkResp.ok) {
      return networkResp;
    }
  } catch (_) {
    // Offline fallback below
  }

  const isParentPath =
    url.pathname.endsWith("/parent.html") || url.pathname.endsWith("/parent");
  const fallbackTarget = isParentPath ? "./parent.html" : "./index.html";
  const fallbackResp = await caches.match(fallbackTarget, { ignoreSearch: true });
  if (fallbackResp) {
    return fallbackResp;
  }
  return Response.error();
}

async function handleAudioStaleWhileRevalidate(event) {
  const cache = await caches.open(AUDIO_CACHE);
  const cached = await cache.match(event.request, { ignoreSearch: true });

  const revalidatePromise = fetch(event.request)
    .then(async (networkResp) => {
      if (networkResp && networkResp.ok) {
        try {
          await cache.put(event.request, networkResp.clone());
        } catch (_) {
          // Ignore Cache Storage quota errors during background revalidation
        }
      }
      return networkResp;
    })
    .catch(() => null);

  if (cached) {
    event.waitUntil(revalidatePromise);
    return cached;
  }

  const fresh = await revalidatePromise;
  return fresh || Response.error();
}

async function handleShellCacheFirst(request, url) {
  const cached = await caches.match(request, { ignoreSearch: true });
  if (cached) {
    return cached;
  }

  try {
    const networkResp = await fetch(request);
    if (networkResp && networkResp.ok) {
      const shouldCache =
        url.pathname.includes("/pack-assets/") ||
        url.pathname.includes("/world-assets/") ||
        url.pathname.includes("/locales/") ||
        url.pathname.includes("/styles/") ||
        url.pathname.includes("/js/");
      if (shouldCache) {
        const cache = await caches.open(SHELL_CACHE);
        cache.put(request, networkResp.clone()).catch(() => {});
      }
    }
    return networkResp;
  } catch (_) {
    return Response.error();
  }
}

self.addEventListener("fetch", (event) => {
  const { request } = event;
  if (request.method !== "GET") {
    return;
  }

  const url = new URL(request.url);
  if (url.origin !== self.location.origin) {
    return;
  }

  if (request.mode === "navigate") {
    event.respondWith(handleNavigationRequest(request, url));
    return;
  }

  if (url.pathname.endsWith(".m4a") || url.pathname.includes("/pack-assets/audio/")) {
    event.respondWith(handleAudioStaleWhileRevalidate(event));
    return;
  }

  event.respondWith(handleShellCacheFirst(request, url));
});

async function postToClient(source, payload) {
  if (source && typeof source.postMessage === "function") {
    source.postMessage(payload);
    return;
  }
  const clients = await self.clients.matchAll({
    type: "window",
    includeUncontrolled: true,
  });
  for (const client of clients) {
    client.postMessage(payload);
  }
}

async function handlePrecacheGroup(event, data) {
  const groupId = String(data.groupId || "");
  const urls = Array.isArray(data.urls) ? data.urls.filter(Boolean) : [];
  const total = urls.length;
  const cache = await caches.open(AUDIO_CACHE);

  let done = 0;
  for (const url of urls) {
    try {
      const req = new Request(url, { credentials: "same-origin" });
      const existing = await cache.match(req, { ignoreSearch: true });
      if (!existing) {
        const resp = await fetch(req);
        if (!resp || !resp.ok) {
          await postToClient(event.source, {
            type: "PRECACHE_ERROR",
            groupId,
            reason: `http_${resp ? resp.status : 0}`,
            url,
          });
          return;
        }
        await cache.put(req, resp);
      }
      done += 1;
      await postToClient(event.source, {
        type: "PRECACHE_PROGRESS",
        groupId,
        done,
        total,
      });
    } catch (err) {
      const isQuota =
        err?.name === "QuotaExceededError" ||
        String(err?.message || "").toLowerCase().includes("quota");
      await postToClient(event.source, {
        type: "PRECACHE_ERROR",
        groupId,
        reason: isQuota ? "quota_exceeded" : err?.message || "precache_failed",
      });
      return;
    }
  }
}

self.addEventListener("message", (event) => {
  const data = event.data;
  if (!data || typeof data !== "object") {
    return;
  }
  if (data.type === "PRECACHE_GROUP") {
    event.waitUntil(handlePrecacheGroup(event, data));
  }
});
