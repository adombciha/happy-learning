/**
 * Meow Quest V0.22.0 — Subpath-Safe Asset URL Resolver & Offline Mode Detector
 *
 * Pure ES module safe in both browser DOM and Node.js ESM test environments.
 */

const DEFAULT_OFFLINE_FONT_SOURCE = "BpmfGenSenRounded-Regular";

function normalizeOfflineConfig(raw) {
  if (!raw || typeof raw !== "object") return null;
  const mode = raw.mode === "full" ? "full" : "demo";
  let assetBase = ".";
  if (typeof raw.assetBase === "string") {
    const trimmed = raw.assetBase.trim();
    if (trimmed === "/") {
      assetBase = "";
    } else if (trimmed !== "") {
      assetBase = trimmed.replace(/\/+$/, "") || ".";
    }
  }
  return {
    mode,
    assetBase,
    packVersion: typeof raw.packVersion === "string" ? raw.packVersion : "",
    fontFile: typeof raw.fontFile === "string" ? raw.fontFile : "",
    fontSource:
      typeof raw.fontSource === "string" && raw.fontSource
        ? raw.fontSource
        : DEFAULT_OFFLINE_FONT_SOURCE,
    ivsVerified: raw.ivsVerified === undefined ? true : Boolean(raw.ivsVerified),
    demoRelaxedQuota:
      raw.demoRelaxedQuota === undefined ? mode === "demo" : Boolean(raw.demoRelaxedQuota),
    showDemoBanner:
      raw.showDemoBanner === undefined ? mode === "demo" : Boolean(raw.showDemoBanner),
  };
}

/**
 * Return normalized offline configuration if running in offline standalone mode,
 * or null in FastAPI server mode.
 */
export function getOfflineConfig() {
  const doc = globalThis.document;
  if (doc && typeof doc.getElementById === "function") {
    const el = doc.getElementById("mq-offline-config");
    if (el && typeof el.textContent === "string" && el.textContent.trim() !== "") {
      try {
        const parsed = JSON.parse(el.textContent);
        const normalized = normalizeOfflineConfig(parsed);
        if (normalized) return normalized;
      } catch (_) {
        // Ignore malformed JSON and fall through to query parameter check
      }
    }
  }

  const search = globalThis.location?.search;
  if (typeof search === "string" && search.length > 0) {
    try {
      const params = new URLSearchParams(search);
      if (params.get("mode") === "offline") {
        const mode = params.get("offline_mode") === "full" ? "full" : "demo";
        return normalizeOfflineConfig({
          mode,
          assetBase: ".",
          packVersion: "",
          fontFile: "",
          fontSource: DEFAULT_OFFLINE_FONT_SOURCE,
          ivsVerified: true,
          demoRelaxedQuota: mode === "demo",
          showDemoBanner: mode === "demo",
        });
      }
    } catch (_) {
      // Ignore invalid search strings
    }
  }

  return null;
}

export function isOfflineMode() {
  return getOfflineConfig() !== null;
}

export function getAssetBase() {
  const cfg = getOfflineConfig();
  if (!cfg) return "";
  if (cfg.assetBase === "") return "";
  return String(cfg.assetBase || ".").replace(/\/+$/, "") || ".";
}

/**
 * Resolve a world asset relative path (e.g. "parts/badge_rookie.svg")
 * for either server mode ("/world-assets/...") or offline subpath mode ("./world-assets/...").
 */
export function worldAssetUrl(relPath, sha8 = "") {
  if (!relPath) return "";
  let clean = String(relPath).replace(/^\/+/, "");
  while (clean.startsWith("world-assets/")) {
    clean = clean.slice("world-assets/".length).replace(/^\/+/, "");
  }
  if (!clean) return "";
  const suffix = sha8 ? `?v=${encodeURIComponent(sha8)}` : "";
  const cfg = getOfflineConfig();
  if (cfg !== null) {
    const base = getAssetBase();
    return `${base}/world-assets/${clean}${suffix}`;
  }
  return `/world-assets/${clean}${suffix}`;
}

/**
 * Resolve a content-pack asset path (e.g. "audio/aud_001.m4a")
 * for either server mode ("/assets/<packVersion>/...") or offline subpath mode ("./pack-assets/...").
 */
export function packAssetUrl(packVersion, relPath) {
  if (!relPath) return "";
  let clean = String(relPath).replace(/^\/+/, "");
  const pv = String(packVersion || "").replace(/^\/+|\/+$/g, "");
  if (pv) {
    const pvPrefix = `assets/${pv}/`;
    const encPvPrefix = `assets/${encodeURIComponent(pv)}/`;
    if (clean.startsWith(pvPrefix)) {
      clean = clean.slice(pvPrefix.length).replace(/^\/+/, "");
    } else if (clean.startsWith(encPvPrefix)) {
      clean = clean.slice(encPvPrefix.length).replace(/^\/+/, "");
    }
  }
  while (clean.startsWith("assets/")) {
    clean = clean.slice("assets/".length).replace(/^\/+/, "");
  }
  while (clean.startsWith("pack-assets/")) {
    clean = clean.slice("pack-assets/".length).replace(/^\/+/, "");
  }
  if (!clean) return "";
  const cfg = getOfflineConfig();
  if (cfg !== null) {
    const base = getAssetBase();
    return `${base}/pack-assets/${clean}`;
  }
  return `/assets/${encodeURIComponent(pv)}/${clean}`;
}

export function poolJsonUrl(packVersion, poolId) {
  const cleanId = String(poolId || "")
    .replace(/^\/+/, "")
    .replace(/^pools\//, "")
    .replace(/\.json$/, "");
  return packAssetUrl(packVersion, `pools/${cleanId}.json`);
}

/**
 * Resolve avatar URLs safely: never append cache-busting query params to data: or blob: URIs.
 */
export function resolveAvatarUrl(avatarUrl, cacheBust = null) {
  if (!avatarUrl) return null;
  const raw = String(avatarUrl);
  if (raw.startsWith("data:") || raw.startsWith("blob:")) {
    return raw;
  }
  if (cacheBust !== undefined && cacheBust !== null && cacheBust !== "") {
    const sep = raw.includes("?") ? "&" : "?";
    return `${raw}${sep}t=${encodeURIComponent(String(cacheBust))}`;
  }
  return raw;
}

export function parentPageUrl() {
  return isOfflineMode() ? "./parent.html" : "/parent";
}

export function childPageUrl() {
  return isOfflineMode() ? "./index.html" : "/";
}
