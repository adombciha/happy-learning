/**
 * Meow Quest v0.23.0 — Capability-Driven Dual-Axis i18n Runtime (web/js/i18n.js)
 *
 * Zero-dependency native ES module safe in browser DOM, Node.js ESM tests,
 * and minimal DOM stubs lacking documentElement or body.
 *
 * Supports:
 *   - Dynamic registry loading from /api/v1/locales or ./locales/index.json
 *   - Independent language and voice metadata lookups
 *   - t(key, vars) with named interpolation, Intl.PluralRules, and cycle-guarded fallback chains
 *   - formatNumber() and formatDate() via native Intl
 *   - 3-tier pickLocalized(): content_overlay_file -> inline obj.i18n -> co-located suffixes -> fallback chain
 *   - pickCueText() for LocalizedRichCue transcripts
 */

import { getAssetBase, isOfflineMode } from "./asset_urls.js";

const FALLBACK_LANGUAGE_META = Object.freeze({
  code: "zh-TW-bpmf",
  base_locale: "zh-TW",
  label: "繁體中文（含注音）",
  short_label: "注",
  html_lang: "zh-Hant-TW",
  dir: "ltr",
  writing_mode: "vertical-zh",
  show_zhuyin: true,
  show_en_subtitle: false,
  hide_zh_hints: false,
  allow_zh_story_audio: true,
  fallback_language: null,
  resource_file: null,
  content_overlay_file: null,
  is_default: true,
});

const FALLBACK_VOICE_META = Object.freeze({
  code: "en-US",
  label: "English voice",
  short_label: "EN",
  primary_audio_locale: "en-US",
  secondary_audio_locale: null,
  secondary_trigger: "none",
  fallback_audio_locale: "en-US",
  is_default: true,
});

let _manifest = null;
let _activeLanguageCode = FALLBACK_LANGUAGE_META.code;
let _activeVoiceCode = FALLBACK_VOICE_META.code;
let _localesBaseUrl = null;
let _fetchFn = null;

const _dictionaries = new Map(); // resource_file -> dict object
const _overlays = new Map(); // content_overlay_file -> overlay object
const _warnedMissingKeys = new Set();

function resolveFetchFn(customFetch = null) {
  if (typeof customFetch === "function") return customFetch;
  if (typeof _fetchFn === "function") return _fetchFn;
  if (typeof globalThis.fetch === "function") return globalThis.fetch.bind(globalThis);
  return null;
}

function isNonEmptyValue(val) {
  if (val === undefined || val === null) return false;
  if (Array.isArray(val)) return val.length > 0;
  if (typeof val === "string") return val !== "";
  return true;
}

function joinLocalePath(baseUrl, relPath) {
  const cleanRel = String(relPath || "").replace(/^\/+/, "");
  if (!cleanRel) return "";
  const cleanBase = String(baseUrl || "/locales").replace(/\/+$/, "");
  return `${cleanBase}/${cleanRel}`;
}

async function fetchJsonSafe(url, fetchFn) {
  if (!url || typeof fetchFn !== "function") return null;
  try {
    const resp = await fetchFn(url, { credentials: "same-origin" });
    if (!resp || !resp.ok) return null;
    return await resp.json();
  } catch (_) {
    return null;
  }
}

async function ensureLanguageAssetsLoaded(langCode, visited = new Set()) {
  if (!langCode || visited.has(langCode)) return;
  visited.add(langCode);

  const meta = getLanguageMeta(langCode);
  const fetchFn = resolveFetchFn();

  if (meta.resource_file && !_dictionaries.has(meta.resource_file) && _localesBaseUrl && fetchFn) {
    const dict = await fetchJsonSafe(joinLocalePath(_localesBaseUrl, meta.resource_file), fetchFn);
    if (dict && typeof dict === "object") {
      _dictionaries.set(meta.resource_file, dict);
    }
  }

  if (
    meta.content_overlay_file &&
    !_overlays.has(meta.content_overlay_file) &&
    _localesBaseUrl &&
    fetchFn
  ) {
    const overlay = await fetchJsonSafe(
      joinLocalePath(_localesBaseUrl, meta.content_overlay_file),
      fetchFn
    );
    if (overlay && typeof overlay === "object") {
      _overlays.set(meta.content_overlay_file, overlay);
    }
  }

  if (meta.fallback_language) {
    await ensureLanguageAssetsLoaded(meta.fallback_language, visited);
  }
}

/**
 * Load the capability manifest, active dictionaries, and any configured overlay files.
 */
export async function loadLocales(apiClientOrBaseUrl = null, options = {}) {
  _fetchFn = options.fetchFn || apiClientOrBaseUrl?.fetchFn || null;
  const fetchFn = resolveFetchFn(_fetchFn);

  if (
    apiClientOrBaseUrl &&
    typeof apiClientOrBaseUrl === "object" &&
    apiClientOrBaseUrl.manifest &&
    typeof apiClientOrBaseUrl.manifest === "object"
  ) {
    _manifest = apiClientOrBaseUrl.manifest;
    _dictionaries.clear();
    _overlays.clear();
    _warnedMissingKeys.clear();
    _localesBaseUrl = apiClientOrBaseUrl.localesBaseUrl || options.localesBaseUrl || null;

    if (apiClientOrBaseUrl.dictionaries) {
      const entries =
        apiClientOrBaseUrl.dictionaries instanceof Map
          ? apiClientOrBaseUrl.dictionaries.entries()
          : Object.entries(apiClientOrBaseUrl.dictionaries);
      for (const [file, dict] of entries) {
        if (file && dict && typeof dict === "object") {
          _dictionaries.set(file, dict);
        }
      }
    }
    if (apiClientOrBaseUrl.overlays) {
      const entries =
        apiClientOrBaseUrl.overlays instanceof Map
          ? apiClientOrBaseUrl.overlays.entries()
          : Object.entries(apiClientOrBaseUrl.overlays);
      for (const [file, overlay] of entries) {
        if (file && overlay && typeof overlay === "object") {
          _overlays.set(file, overlay);
        }
      }
    }
  } else {
    let manifest = null;

    if (options.localesBaseUrl) {
      _localesBaseUrl = String(options.localesBaseUrl).replace(/\/+$/, "");
    } else if (typeof apiClientOrBaseUrl === "string" && apiClientOrBaseUrl.trim() !== "") {
      const trimmed = apiClientOrBaseUrl.trim().replace(/\/+$/, "");
      if (trimmed.endsWith(".json")) {
        const lastSlash = trimmed.lastIndexOf("/");
        _localesBaseUrl = lastSlash > 0 ? trimmed.slice(0, lastSlash) : ".";
      } else if (trimmed.endsWith("/locales")) {
        _localesBaseUrl = trimmed;
      } else {
        _localesBaseUrl = `${trimmed}/locales`;
      }
    } else if (isOfflineMode()) {
      _localesBaseUrl = `${getAssetBase()}/locales`;
    } else {
      _localesBaseUrl = "/locales";
    }

    if (apiClientOrBaseUrl && typeof apiClientOrBaseUrl.getLocales === "function") {
      try {
        manifest = await apiClientOrBaseUrl.getLocales();
      } catch (_) {
        manifest = null;
      }
    } else if (typeof apiClientOrBaseUrl === "string" && apiClientOrBaseUrl.trim() !== "") {
      const trimmed = apiClientOrBaseUrl.trim().replace(/\/+$/, "");
      if (trimmed.endsWith(".json")) {
        manifest = await fetchJsonSafe(trimmed, fetchFn);
      } else {
        manifest =
          (await fetchJsonSafe(`${trimmed}/api/v1/locales`, fetchFn)) ||
          (await fetchJsonSafe(`${_localesBaseUrl}/index.json`, fetchFn));
      }
    } else {
      manifest = isOfflineMode()
        ? await fetchJsonSafe(`${_localesBaseUrl}/index.json`, fetchFn)
        : (await fetchJsonSafe("/api/v1/locales", fetchFn)) ||
          (await fetchJsonSafe(`${_localesBaseUrl}/index.json`, fetchFn));
    }

    if (manifest && typeof manifest === "object" && Array.isArray(manifest.languages)) {
      _manifest = manifest;
      _dictionaries.clear();
      _overlays.clear();
      _warnedMissingKeys.clear();
    }
  }

  const langs = getAvailableLanguages();
  const voices = getAvailableVoices();
  const defaultLang =
    _manifest?.active_global_language && langs.some((l) => l.code === _manifest.active_global_language)
      ? _manifest.active_global_language
      : _manifest?.default_language && langs.some((l) => l.code === _manifest.default_language)
      ? _manifest.default_language
      : langs[0]?.code || FALLBACK_LANGUAGE_META.code;

  const defaultVoice =
    _manifest?.active_global_voice && voices.some((v) => v.code === _manifest.active_global_voice)
      ? _manifest.active_global_voice
      : _manifest?.default_voice && voices.some((v) => v.code === _manifest.default_voice)
      ? _manifest.default_voice
      : voices[0]?.code || FALLBACK_VOICE_META.code;

  _activeLanguageCode = defaultLang;
  _activeVoiceCode = defaultVoice;

  await ensureLanguageAssetsLoaded(_activeLanguageCode, new Set());
  if (_manifest?.default_language && _manifest.default_language !== _activeLanguageCode) {
    await ensureLanguageAssetsLoaded(_manifest.default_language, new Set());
  }

  if (options.applyDom !== false) {
    applyDocumentLocale(getLanguageMeta(_activeLanguageCode));
  }

  return _manifest;
}

export function getManifest() {
  return _manifest;
}

export function getAvailableLanguages() {
  if (_manifest && Array.isArray(_manifest.languages) && _manifest.languages.length > 0) {
    return _manifest.languages;
  }
  return [FALLBACK_LANGUAGE_META];
}

export function getAvailableVoices() {
  if (_manifest && Array.isArray(_manifest.voices) && _manifest.voices.length > 0) {
    return _manifest.voices;
  }
  return [FALLBACK_VOICE_META];
}

export function getLanguageMeta(code = null) {
  const langs = getAvailableLanguages();
  const target = code || _activeLanguageCode;
  const found = langs.find((l) => l && l.code === target);
  if (found) return found;
  const defCode = _manifest?.default_language;
  return (
    langs.find((l) => l && l.code === defCode) ||
    langs.find((l) => l && l.is_default) ||
    langs[0] ||
    FALLBACK_LANGUAGE_META
  );
}

export function getVoiceMeta(code = null) {
  const voices = getAvailableVoices();
  const target = code || _activeVoiceCode;
  const found = voices.find((v) => v && v.code === target);
  if (found) return found;
  const defCode = _manifest?.default_voice;
  return (
    voices.find((v) => v && v.code === defCode) ||
    voices.find((v) => v && v.is_default) ||
    voices[0] ||
    FALLBACK_VOICE_META
  );
}

export function applyDocumentLocale(langMeta = null) {
  const meta = langMeta || getLanguageMeta();
  const doc = globalThis.document;
  if (!doc || typeof doc !== "object") return;

  if (doc.documentElement && typeof doc.documentElement === "object") {
    doc.documentElement.lang = meta.html_lang || "zh-Hant-TW";
    doc.documentElement.dir = meta.dir || "ltr";
  }
  if (doc.body && typeof doc.body === "object" && doc.body.dataset) {
    doc.body.dataset.language = meta.code || FALLBACK_LANGUAGE_META.code;
    doc.body.dataset.writingMode = meta.writing_mode || "vertical-zh";
    doc.body.dataset.zhuyin = meta.show_zhuyin ? "on" : "off";
  }
}

export async function setLanguage(code, { applyDom = true } = {}) {
  const meta = getLanguageMeta(code);
  _activeLanguageCode = meta.code;
  await ensureLanguageAssetsLoaded(meta.code, new Set());
  if (applyDom) {
    applyDocumentLocale(meta);
  }
  return meta;
}

export function setVoice(code) {
  const meta = getVoiceMeta(code);
  _activeVoiceCode = meta.code;
  return meta;
}

function resolveDictPath(dict, dottedKey) {
  if (!dict || typeof dict !== "object" || !dottedKey) return undefined;
  if (Object.prototype.hasOwnProperty.call(dict, dottedKey)) {
    const direct = dict[dottedKey];
    if (typeof direct === "string" || typeof direct === "number" || typeof direct === "boolean") {
      return String(direct);
    }
  }
  const parts = String(dottedKey).split(".");
  let cur = dict;
  for (const part of parts) {
    if (!cur || typeof cur !== "object" || !Object.prototype.hasOwnProperty.call(cur, part)) {
      return undefined;
    }
    cur = cur[part];
  }
  if (typeof cur === "string" || typeof cur === "number" || typeof cur === "boolean") {
    return String(cur);
  }
  return undefined;
}

function lookupTemplateInDict(dict, key, vars, htmlLang) {
  if (!dict || typeof dict !== "object") return undefined;
  if (vars && typeof vars.count === "number" && Number.isFinite(vars.count)) {
    try {
      const pluralCat = new Intl.PluralRules(htmlLang || "zh-Hant-TW").select(vars.count);
      const pluralHit = resolveDictPath(dict, `${key}.${pluralCat}`);
      if (pluralHit !== undefined) return pluralHit;
    } catch (_) {}
    const otherHit = resolveDictPath(dict, `${key}.other`);
    if (otherHit !== undefined) return otherHit;
  }
  return resolveDictPath(dict, key);
}

function interpolate(template, vars) {
  if (!vars || typeof vars !== "object") return template;
  return String(template).replace(/\{([a-zA-Z0-9_]+)\}/g, (match, name) => {
    if (!Object.prototype.hasOwnProperty.call(vars, name)) return match;
    const val = vars[name];
    return val === undefined || val === null ? match : String(val);
  });
}

/**
 * Translate a UI dictionary key with optional plural rules, named {var} interpolation,
 * and cycle-guarded fallback_language resolution.
 */
export function t(key, vars = {}) {
  const keyStr = String(key ?? "");
  if (!keyStr) return "";

  const visited = new Set();
  const tryLang = (langCode) => {
    if (!langCode || visited.has(langCode)) return undefined;
    visited.add(langCode);
    const meta = getLanguageMeta(langCode);
    const dict = meta.resource_file ? _dictionaries.get(meta.resource_file) : null;
    const hit = lookupTemplateInDict(dict, keyStr, vars, meta.html_lang);
    if (hit !== undefined) return hit;
    if (meta.fallback_language) {
      return tryLang(meta.fallback_language);
    }
    return undefined;
  };

  let template = tryLang(_activeLanguageCode);
  if (template === undefined && _manifest?.default_language) {
    template = tryLang(_manifest.default_language);
  }
  if (template === undefined) {
    if (!_warnedMissingKeys.has(keyStr) && typeof console !== "undefined" && console.warn) {
      _warnedMissingKeys.add(keyStr);
      console.warn(`[i18n] Missing translation key: ${keyStr}`);
    }
    return keyStr;
  }
  return interpolate(template, vars);
}

export function formatNumber(value, options = {}) {
  const meta = getLanguageMeta();
  const num = Number(value);
  if (!Number.isFinite(num)) return String(value ?? "");
  try {
    return new Intl.NumberFormat(meta.html_lang || "zh-Hant-TW", options).format(num);
  } catch (_) {
    return String(num);
  }
}

export function formatDate(timestampOrDate, options = {}) {
  const meta = getLanguageMeta();
  const dateObj = timestampOrDate instanceof Date ? timestampOrDate : new Date(timestampOrDate);
  if (Number.isNaN(dateObj.getTime())) {
    return String(timestampOrDate ?? "");
  }
  try {
    return new Intl.DateTimeFormat(meta.html_lang || "zh-Hant-TW", options).format(dateObj);
  } catch (_) {
    return dateObj.toISOString();
  }
}

/**
 * 3-tier localized content resolver with cycle-guarded fallback_language chain:
 *   1. External content_overlay_file (if configured on langMeta)
 *   2. Inline obj.i18n[code] / obj.i18n[base_locale]
 *   3. Co-located suffix fields (_ivs / _zh / _<primarySubtag>)
 *   4. Recursive fallback_language chain -> default_language -> bare obj[baseKey]
 */
export function pickLocalized(
  obj,
  baseKey,
  { namespace = null, entityId = null, language = null } = {}
) {
  if (!baseKey) return "";
  const startCode = language || _activeLanguageCode;
  const visited = new Set();

  const resolveForLang = (langCode) => {
    if (!langCode || visited.has(langCode)) return undefined;
    visited.add(langCode);

    const meta = getLanguageMeta(langCode);

    // Tier 1: external content_overlay_file
    if (meta.content_overlay_file && namespace && entityId) {
      const overlay = _overlays.get(meta.content_overlay_file);
      const overlayVal = overlay?.[namespace]?.[entityId]?.[baseKey];
      if (isNonEmptyValue(overlayVal)) return overlayVal;
    }

    if (obj && typeof obj === "object") {
      // Tier 2: inline i18n map
      const inlineExact = obj.i18n?.[meta.code]?.[baseKey];
      if (isNonEmptyValue(inlineExact)) return inlineExact;
      const inlineBase = meta.base_locale ? obj.i18n?.[meta.base_locale]?.[baseKey] : undefined;
      if (isNonEmptyValue(inlineBase)) return inlineBase;

      // Tier 3: co-located suffix fields
      const primarySubtag = String(meta.base_locale || meta.code || "")
        .split("-")[0]
        .toLowerCase();

      if (meta.show_zhuyin === true) {
        if (isNonEmptyValue(obj[`${baseKey}_ivs`])) return obj[`${baseKey}_ivs`];
        if (isNonEmptyValue(obj[`${baseKey}_zh`])) return obj[`${baseKey}_zh`];
      } else if (meta.base_locale === "zh-TW" || primarySubtag === "zh") {
        if (isNonEmptyValue(obj[`${baseKey}_zh`])) return obj[`${baseKey}_zh`];
        if (isNonEmptyValue(obj[`${baseKey}_ivs`])) return obj[`${baseKey}_ivs`];
      } else if (primarySubtag) {
        if (isNonEmptyValue(obj[`${baseKey}_${primarySubtag}`])) {
          return obj[`${baseKey}_${primarySubtag}`];
        }
      }
    }

    // Tier 4: fallback_language chain
    if (meta.fallback_language) {
      return resolveForLang(meta.fallback_language);
    }
    return undefined;
  };

  let resolved = resolveForLang(startCode);
  if (resolved === undefined && _manifest?.default_language) {
    resolved = resolveForLang(_manifest.default_language);
  }
  if (resolved === undefined && obj && typeof obj === "object" && isNonEmptyValue(obj[baseKey])) {
    resolved = obj[baseKey];
  }
  return resolved !== undefined ? resolved : "";
}

/**
 * Resolve transcript text from a LocalizedRichCue ({ transcript, i18n }) for the active or given language.
 */
export function pickCueText(cue, language = null) {
  if (!cue || typeof cue !== "object") return "";
  const startCode = language || _activeLanguageCode;
  const visited = new Set();

  const resolveForLang = (langCode) => {
    if (!langCode || visited.has(langCode)) return undefined;
    visited.add(langCode);

    const meta = getLanguageMeta(langCode);
    const primarySubtag = String(meta.base_locale || meta.code || "")
      .split("-")[0]
      .toLowerCase();

    const inlineCue =
      cue.i18n?.[meta.code]?.text ??
      (typeof cue.i18n?.[meta.code] === "string" ? cue.i18n[meta.code] : undefined) ??
      cue.transcript?.i18n?.[meta.code];
    if (isNonEmptyValue(inlineCue)) return inlineCue;

    const inlineBaseCue =
      (meta.base_locale ? cue.i18n?.[meta.base_locale]?.text : undefined) ??
      (meta.base_locale && typeof cue.i18n?.[meta.base_locale] === "string"
        ? cue.i18n[meta.base_locale]
        : undefined) ??
      (meta.base_locale ? cue.transcript?.i18n?.[meta.base_locale] : undefined);
    if (isNonEmptyValue(inlineBaseCue)) return inlineBaseCue;

    const tr = cue.transcript;
    if (tr && typeof tr === "object") {
      if (meta.show_zhuyin === true) {
        if (isNonEmptyValue(tr.zh_tw?.ivs)) return tr.zh_tw.ivs;
        if (isNonEmptyValue(tr.zh_tw?.plain)) return tr.zh_tw.plain;
      } else if (meta.base_locale === "zh-TW" || primarySubtag === "zh") {
        if (isNonEmptyValue(tr.zh_tw?.plain)) return tr.zh_tw.plain;
        if (isNonEmptyValue(tr.zh_tw?.ivs)) return tr.zh_tw.ivs;
      } else {
        if (isNonEmptyValue(tr[meta.code])) return tr[meta.code];
        if (meta.base_locale && isNonEmptyValue(tr[meta.base_locale])) return tr[meta.base_locale];
        if (primarySubtag && isNonEmptyValue(tr[primarySubtag])) return tr[primarySubtag];
      }
    }

    if (meta.fallback_language) {
      return resolveForLang(meta.fallback_language);
    }
    return undefined;
  };

  let resolved = resolveForLang(startCode);
  if (resolved === undefined && _manifest?.default_language) {
    resolved = resolveForLang(_manifest.default_language);
  }
  return resolved !== undefined ? String(resolved) : "";
}
