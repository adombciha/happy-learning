/**
 * Meow Quest Offline — Zero-Server IndexedDB + Pure-JS API Client
 *
 * Implements 100% method-name parity with `ApiClient.prototype` plus offline-only
 * backup/restore, demo reset, first-run PIN setup, single-use recovery code,
 * and selective precache group helpers.
 */

import { ApiError } from "../api_client.js";
import { getOfflineConfig } from "../asset_urls.js";
import {
  buildStageManifest,
  EncounterError,
  loadCheckpointWithFallback,
  normalizeCharactersMap,
  startEncounter as engineStartEncounter,
  STATEFUL_PUZZLE_INTERACTION_TYPES,
  submitAttempt as engineSubmitAttempt,
  validateAndUpdateEquipment,
} from "./encounter_engine.js";
import { PackStore } from "./pack_store.js";
import {
  applyUnlockToday,
  buildQuotaSnapshot,
  computeProfileQuotaStatus,
  computeRestRemainingSec,
  evaluateHeartbeat,
  exitLockerWindow,
  prepareLedgerForSessionStart,
  QuotaError,
  resolveQuotaConfig,
  startLockerWindow,
} from "./quota_engine.js";
import {
  buildParentMissionSummary,
  claimDailyGift as engineClaimDailyGift,
  ensureDailyMissions,
  getProfileOutfits,
  getRewardMetaSummary,
  getSecretBase,
  getTodayLedger,
  loadRewardsCopy,
  parseUnlockedParts,
  RewardError,
  syncStarMilestones,
  validateAndSaveOutfit,
  validateAndSaveSecretBase,
} from "./reward_engine.js";
import {
  createRecoveryCode,
  hashSecret,
  OfflineStorage,
  verifySecret,
} from "./storage_idb.js";

export const DEFAULT_DEMO_PIN = "1234";
export const PARENT_SESSION_TTL_SEC = 900;
export const PIN_MAX_FAILED_ATTEMPTS = 5;
export const PIN_LOCKOUT_SEC = 60;
export const LOCK2_LATENCY_CAP_SEC = 30.0;

const PARENT_SESSION_STORAGE_KEY = "mq_offline_parent_session";

const DEFAULT_CHAPTER_TITLES = Object.freeze({
  1: "第 1 章・20以內加減",
  2: "第 2 章・100以內加減",
  3: "第 3 章・九九乘法",
  4: "第 4 章・時鐘與平分",
  5: "第 5 章・千以內加減",
  6: "第 6 章・錢幣與找零",
  7: "第 7 章・長度與公分",
  8: "第 8 章・乘法兩步驟",
  9: "第 9 章・跨整點餘數",
  10: "第 10 章・分數與總挑戰",
});

const DEFAULT_CHAPTER_TITLES_EN = Object.freeze({
  1: "Chapter 1: Add & Subtract Within 20",
  2: "Chapter 2: Add & Subtract Within 100",
  3: "Chapter 3: Times Tables (1-9)",
  4: "Chapter 4: Clocks & Equal Sharing",
  5: "Chapter 5: Add & Subtract Within 1,000",
  6: "Chapter 6: Coins & Making Change",
  7: "Chapter 7: Length & Centimeters",
  8: "Chapter 8: Two-Step Multiplication",
  9: "Chapter 9: Cross-Hour & Remainders",
  10: "Chapter 10: Fractions & Grand Quest",
});

const BUILTIN_FALLBACK_MANIFEST = Object.freeze({
  schema_version: 1,
  default_language: "zh-TW-bpmf",
  default_voice: "en-US",
  languages: [
    {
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
    },
    {
      code: "zh-TW",
      base_locale: "zh-TW",
      label: "繁體中文（無注音）",
      short_label: "繁",
      html_lang: "zh-Hant-TW",
      dir: "ltr",
      writing_mode: "vertical-zh",
      show_zhuyin: false,
      show_en_subtitle: false,
      hide_zh_hints: false,
      allow_zh_story_audio: true,
      fallback_language: "zh-TW-bpmf",
      resource_file: null,
      content_overlay_file: null,
      is_default: false,
    },
    {
      code: "en-US",
      base_locale: "en-US",
      label: "English",
      short_label: "EN",
      html_lang: "en-US",
      dir: "ltr",
      writing_mode: "horizontal",
      show_zhuyin: false,
      show_en_subtitle: true,
      hide_zh_hints: true,
      allow_zh_story_audio: false,
      fallback_language: "zh-TW",
      resource_file: null,
      content_overlay_file: null,
      is_default: false,
    },
  ],
  voices: [
    {
      code: "en-US",
      label: "English voice",
      short_label: "EN",
      primary_audio_locale: "en-US",
      secondary_audio_locale: null,
      secondary_trigger: "none",
      fallback_audio_locale: "en-US",
      is_default: true,
    },
    {
      code: "cmn-TW",
      label: "中文語音",
      short_label: "中",
      primary_audio_locale: "cmn-TW",
      secondary_audio_locale: null,
      secondary_trigger: "none",
      fallback_audio_locale: "en-US",
      is_default: false,
    },
    {
      code: "en-US+cmn-TW-tap",
      label: "英文為主＋點擊中文",
      short_label: "EN+點中",
      primary_audio_locale: "en-US",
      secondary_audio_locale: "cmn-TW",
      secondary_trigger: "on_tap",
      fallback_audio_locale: "en-US",
      is_default: false,
    },
    {
      code: "en-US+cmn-TW-auto",
      label: "英文為主＋自動接播中文",
      short_label: "EN+自動中",
      primary_audio_locale: "en-US",
      secondary_audio_locale: "cmn-TW",
      secondary_trigger: "auto",
      fallback_audio_locale: "en-US",
      is_default: false,
    },
    {
      code: "off",
      label: "關閉語音",
      short_label: "靜音",
      primary_audio_locale: null,
      secondary_audio_locale: null,
      secondary_trigger: "none",
      fallback_audio_locale: null,
      is_default: false,
    },
  ],
});

const ALLOWED_PARENT_SETTINGS_KEYS = new Set([
  "vision_enabled",
  "turn_soft_cap_seconds",
  "turn_cooldown_seconds",
  "single_child_rest_seconds",
  "daily_active_quota_seconds",
  "daily_wall_cap_seconds",
  "timezone",
  "show_zhuyin",
  "zh_speech_mode",
  "ui_language",
  "voice_locale",
  "sfx_enabled",
  "demo_relaxed_quota",
]);

function deepClone(val) {
  if (val === null || val === undefined) {
    return val;
  }
  if (typeof globalThis.structuredClone === "function") {
    return globalThis.structuredClone(val);
  }
  return JSON.parse(JSON.stringify(val));
}

function makeUuid() {
  if (globalThis.crypto && typeof globalThis.crypto.randomUUID === "function") {
    return globalThis.crypto.randomUUID();
  }
  return `evt-${Date.now()}-${Math.random().toString(16).slice(2, 10)}`;
}

function randomHex(byteCount = 4) {
  const bytes = new Uint8Array(byteCount);
  if (globalThis.crypto && typeof globalThis.crypto.getRandomValues === "function") {
    globalThis.crypto.getRandomValues(bytes);
  } else {
    for (let i = 0; i < byteCount; i += 1) {
      bytes[i] = Math.floor(Math.random() * 256);
    }
  }
  return Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
}

function normalizeAssetBase(config) {
  const raw = config && config.assetBase !== undefined && config.assetBase !== null
    ? String(config.assetBase)
    : ".";
  const trimmed = raw.trim();
  if (trimmed === "" || trimmed === ".") {
    return ".";
  }
  if (trimmed === "/") {
    return "";
  }
  return trimmed.replace(/\/+$/, "");
}

function parseEquippedParts(profile) {
  if (!profile || typeof profile !== "object") {
    return {};
  }
  if (
    profile.equipped_parts &&
    typeof profile.equipped_parts === "object" &&
    !Array.isArray(profile.equipped_parts)
  ) {
    return Object.fromEntries(
      Object.entries(profile.equipped_parts).map(([k, v]) => [String(k), String(v)])
    );
  }
  if (typeof profile.equipped_parts_json === "string") {
    try {
      const parsed = JSON.parse(profile.equipped_parts_json);
      if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) {
        return Object.fromEntries(
          Object.entries(parsed).map(([k, v]) => [String(k), String(v)])
        );
      }
    } catch (_) {
      return {};
    }
  }
  return {};
}

function getLanguageRegistry(manifest) {
  const map = new Map();
  for (const entry of manifest?.languages || []) {
    if (entry && typeof entry === "object" && typeof entry.code === "string") {
      map.set(entry.code, entry);
    }
  }
  return map;
}

function getVoiceRegistry(manifest) {
  const map = new Map();
  for (const entry of manifest?.voices || []) {
    if (entry && typeof entry === "object" && typeof entry.code === "string") {
      map.set(entry.code, entry);
    }
  }
  return map;
}

function languageFromLegacyZhuyin(showZhuyin, manifest) {
  const langs = (manifest?.languages || []).filter((e) => e && typeof e.code === "string");
  if (showZhuyin) {
    for (const entry of langs) {
      if (Boolean(entry.show_zhuyin) && Boolean(entry.is_default)) {
        return String(entry.code);
      }
    }
    for (const entry of langs) {
      if (Boolean(entry.show_zhuyin)) {
        return String(entry.code);
      }
    }
  } else {
    for (const entry of langs) {
      if (!entry.show_zhuyin && entry.base_locale === "zh-TW") {
        return String(entry.code);
      }
    }
    for (const entry of langs) {
      if (!entry.show_zhuyin) {
        return String(entry.code);
      }
    }
  }
  return String(manifest?.default_language || "zh-TW-bpmf");
}

function voiceFromLegacySpeech(zhSpeechMode, manifest) {
  const voices = (manifest?.voices || []).filter((e) => e && typeof e.code === "string");
  if (zhSpeechMode === "on_tap" || zhSpeechMode === "auto") {
    for (const entry of voices) {
      if (entry.secondary_trigger === zhSpeechMode) {
        return String(entry.code);
      }
    }
  }
  for (const entry of voices) {
    if (entry.primary_audio_locale === "en-US" && entry.secondary_trigger === "none") {
      return String(entry.code);
    }
  }
  for (const entry of voices) {
    if (entry.secondary_trigger === "none" && Boolean(entry.is_default)) {
      return String(entry.code);
    }
  }
  return String(manifest?.default_voice || "en-US");
}

function legacyZhuyinFromLanguage(uiLanguage, manifest) {
  const entry = getLanguageRegistry(manifest).get(uiLanguage);
  if (entry) {
    return Boolean(entry.show_zhuyin);
  }
  return true;
}

function legacySpeechFromVoice(voiceLocale, manifest) {
  const entry = getVoiceRegistry(manifest).get(voiceLocale);
  if (entry) {
    const trigger = String(entry.secondary_trigger || "none");
    if (trigger === "on_tap" || trigger === "auto") {
      return trigger;
    }
  }
  return "off";
}

function resolveGlobalDisplayPrefs(settingsMap, manifest) {
  const langMap = getLanguageRegistry(manifest);
  const voiceMap = getVoiceRegistry(manifest);

  let hasUiLang = false;
  let hasVoice = false;
  let globalUiLang = String(manifest?.default_language || "zh-TW-bpmf");
  let globalVoice = String(manifest?.default_voice || "en-US");
  let legacyZhuyin = true;
  let legacySpeech = "off";

  if (settingsMap.has("show_zhuyin") && settingsMap.get("show_zhuyin") !== null) {
    legacyZhuyin = Boolean(settingsMap.get("show_zhuyin"));
  }
  const rawSpeech = settingsMap.get("zh_speech_mode");
  if (typeof rawSpeech === "string" && ["off", "on_tap", "auto"].includes(rawSpeech)) {
    legacySpeech = rawSpeech;
  }

  const rawLang = settingsMap.get("ui_language");
  if (typeof rawLang === "string" && langMap.has(rawLang)) {
    globalUiLang = rawLang;
    hasUiLang = true;
  } else if (settingsMap.has("show_zhuyin") && settingsMap.get("show_zhuyin") !== null) {
    globalUiLang = languageFromLegacyZhuyin(legacyZhuyin, manifest);
  }

  const rawVoice = settingsMap.get("voice_locale");
  if (typeof rawVoice === "string" && voiceMap.has(rawVoice)) {
    globalVoice = rawVoice;
    hasVoice = true;
  } else if (typeof rawSpeech === "string" && ["off", "on_tap", "auto"].includes(rawSpeech)) {
    globalVoice = voiceFromLegacySpeech(legacySpeech, manifest);
  }

  if (hasUiLang) {
    legacyZhuyin = legacyZhuyinFromLanguage(globalUiLang, manifest);
  }
  if (hasVoice) {
    legacySpeech = legacySpeechFromVoice(globalVoice, manifest);
  }

  return {
    ui_language: globalUiLang,
    voice_locale: globalVoice,
    show_zhuyin: legacyZhuyin,
    zh_speech_mode: legacySpeech,
  };
}

function decodeProfileOverrides(profile, manifest = BUILTIN_FALLBACK_MANIFEST) {
  const langMap = getLanguageRegistry(manifest);
  const voiceMap = getVoiceRegistry(manifest);

  let legacyZhuyinOvr = "inherit";
  if (
    profile?.show_zhuyin_override === "on" ||
    profile?.show_zhuyin_override === "off" ||
    profile?.show_zhuyin_override === "inherit"
  ) {
    legacyZhuyinOvr = profile.show_zhuyin_override;
  } else if (profile?.show_zhuyin !== undefined && profile?.show_zhuyin !== null) {
    legacyZhuyinOvr = profile.show_zhuyin === true || Number(profile.show_zhuyin) === 1 ? "on" : "off";
  }

  let legacySpeechOvr = "inherit";
  const validSpeech = new Set(["off", "on_tap", "auto"]);
  if (
    profile?.zh_speech_mode_override === "inherit" ||
    validSpeech.has(profile?.zh_speech_mode_override)
  ) {
    legacySpeechOvr = profile.zh_speech_mode_override;
  } else if (typeof profile?.zh_speech_mode === "string" && validSpeech.has(profile.zh_speech_mode)) {
    legacySpeechOvr = profile.zh_speech_mode;
  }

  let rawUiLang = null;
  if (
    typeof profile?.ui_language_override === "string" &&
    profile.ui_language_override !== "inherit" &&
    langMap.has(profile.ui_language_override)
  ) {
    rawUiLang = profile.ui_language_override;
  } else if (typeof profile?.ui_language === "string" && langMap.has(profile.ui_language)) {
    rawUiLang = profile.ui_language;
  }

  let uiLangOvr = "inherit";
  let zhuyinOvr = "inherit";
  if (rawUiLang !== null) {
    uiLangOvr = rawUiLang;
    zhuyinOvr = legacyZhuyinFromLanguage(rawUiLang, manifest) ? "on" : "off";
  } else if (legacyZhuyinOvr !== "inherit" && profile?.ui_language_override !== "inherit") {
    uiLangOvr = languageFromLegacyZhuyin(legacyZhuyinOvr === "on", manifest);
    zhuyinOvr = legacyZhuyinOvr;
  }

  let rawVoice = null;
  if (
    typeof profile?.voice_locale_override === "string" &&
    profile.voice_locale_override !== "inherit" &&
    voiceMap.has(profile.voice_locale_override)
  ) {
    rawVoice = profile.voice_locale_override;
  } else if (typeof profile?.voice_locale === "string" && voiceMap.has(profile.voice_locale)) {
    rawVoice = profile.voice_locale;
  }

  let voiceOvr = "inherit";
  let speechOvr = "inherit";
  if (rawVoice !== null) {
    voiceOvr = rawVoice;
    speechOvr = legacySpeechFromVoice(rawVoice, manifest);
  } else if (legacySpeechOvr !== "inherit" && profile?.voice_locale_override !== "inherit") {
    voiceOvr = voiceFromLegacySpeech(legacySpeechOvr, manifest);
    speechOvr = legacySpeechOvr;
  }

  return {
    ui_language_override: uiLangOvr,
    voice_locale_override: voiceOvr,
    show_zhuyin_override: zhuyinOvr,
    zh_speech_mode_override: speechOvr,
  };
}

function clampAnchor(raw = {}) {
  const clampNum = (v, min, max, fallback) => {
    const n = Number(v);
    if (!Number.isFinite(n)) return fallback;
    return Math.max(min, Math.min(max, n));
  };
  return {
    cx: clampNum(raw.cx, 0.0, 1.0, 0.5),
    cy: clampNum(raw.cy, 0.0, 1.0, 0.48),
    scale: clampNum(raw.scale, 0.6, 1.5, 1.0),
    rot_deg: clampNum(raw.rot_deg, -20.0, 20.0, 0.0),
  };
}

function mean(nums) {
  if (!nums.length) return 0.0;
  return nums.reduce((a, b) => a + b, 0) / nums.length;
}

function median(nums) {
  if (!nums.length) return 0.0;
  const sorted = [...nums].sort((a, b) => a - b);
  const mid = Math.floor(sorted.length / 2);
  if (sorted.length % 2 === 1) {
    return sorted[mid];
  }
  return (sorted[mid - 1] + sorted[mid]) / 2;
}

function csvCell(val) {
  const s = String(val ?? "");
  if (/[",\r\n]/.test(s)) {
    return `"${s.replace(/"/g, '""')}"`;
  }
  return s;
}

function bytesToBase64(uint8) {
  if (typeof globalThis.Buffer === "function") {
    return globalThis.Buffer.from(uint8).toString("base64");
  }
  let binary = "";
  const chunk = 0x8000;
  for (let i = 0; i < uint8.length; i += chunk) {
    binary += String.fromCharCode(...uint8.subarray(i, i + chunk));
  }
  return globalThis.btoa(binary);
}

async function blobToDataUrl512SquareWebp(imageBlob) {
  const doc = globalThis.document;
  if (doc && typeof doc.createElement === "function") {
    try {
      let source = null;
      let width = 0;
      let height = 0;
      let closeBitmap = null;

      if (typeof globalThis.createImageBitmap === "function") {
        const bitmap = await globalThis.createImageBitmap(imageBlob);
        source = bitmap;
        width = bitmap.width || 512;
        height = bitmap.height || 512;
        closeBitmap = () => bitmap.close?.();
      } else if (typeof globalThis.Image === "function" && typeof URL?.createObjectURL === "function") {
        const objUrl = URL.createObjectURL(imageBlob);
        try {
          source = await new Promise((resolve, reject) => {
            const img = new globalThis.Image();
            img.onload = () => resolve(img);
            img.onerror = (err) => reject(err);
            img.src = objUrl;
          });
          width = source.naturalWidth || 512;
          height = source.naturalHeight || 512;
        } finally {
          URL.revokeObjectURL(objUrl);
        }
      }

      if (source) {
        try {
          const canvas = doc.createElement("canvas");
          canvas.width = 512;
          canvas.height = 512;
          const ctx = canvas.getContext("2d");
          if (ctx) {
            const side = Math.max(1, Math.min(width, height));
            const sx = Math.max(0, Math.floor((width - side) / 2));
            const sy = Math.max(0, Math.floor((height - side) / 2));
            ctx.drawImage(source, sx, sy, side, side, 0, 0, 512, 512);
            const webpUrl = canvas.toDataURL("image/webp", 0.85);
            if (typeof webpUrl === "string" && webpUrl.startsWith("data:")) {
              return webpUrl;
            }
          }
        } finally {
          closeBitmap?.();
        }
      }
    } catch (_) {
      // Fall through to raw base64 data URL fallback
    }
  }

  let bytes;
  if (imageBlob instanceof Uint8Array) {
    bytes = imageBlob;
  } else if (imageBlob && typeof imageBlob.arrayBuffer === "function") {
    bytes = new Uint8Array(await imageBlob.arrayBuffer());
  } else if (imageBlob instanceof ArrayBuffer) {
    bytes = new Uint8Array(imageBlob);
  } else {
    throw new ApiError(400, "Invalid avatar image payload.");
  }
  const mime =
    imageBlob && typeof imageBlob.type === "string" && imageBlob.type.startsWith("image/")
      ? imageBlob.type
      : "image/webp";
  return `data:${mime};base64,${bytesToBase64(bytes)}`;
}

function wrapEngineError(err) {
  if (err instanceof ApiError) {
    return err;
  }
  if (err instanceof EncounterError || err instanceof QuotaError || err instanceof RewardError) {
    return new ApiError(err.statusCode || err.status || 400, err.detail || err.message);
  }
  return err;
}

export class OfflineApiClient {
  /**
   * @param {object | null} [config]
   * @param {{
   *   storage?: OfflineStorage,
   *   packStore?: PackStore,
   *   fetchFn?: typeof fetch,
   *   sessionStorage?: Storage,
   *   seedData?: object,
   *   nowFn?: () => number,
   * }} [options]
   */
  constructor(config = null, options = {}) {
    const resolved = config || getOfflineConfig() || {
      mode: "demo",
      assetBase: ".",
      packVersion: "",
      fontSource: "BpmfGenSenRounded-Regular",
      ivsVerified: true,
      demoRelaxedQuota: true,
      showDemoBanner: true,
    };
    this.config = {
      mode: resolved.mode === "full" ? "full" : "demo",
      assetBase: normalizeAssetBase(resolved),
      packVersion: typeof resolved.packVersion === "string" ? resolved.packVersion : "",
      fontFile: typeof resolved.fontFile === "string" ? resolved.fontFile : "",
      fontSource: resolved.fontSource || "BpmfGenSenRounded-Regular",
      ivsVerified: resolved.ivsVerified === undefined ? true : Boolean(resolved.ivsVerified),
      demoRelaxedQuota:
        resolved.demoRelaxedQuota === undefined
          ? resolved.mode !== "full"
          : Boolean(resolved.demoRelaxedQuota),
      showDemoBanner:
        resolved.showDemoBanner === undefined
          ? resolved.mode !== "full"
          : Boolean(resolved.showDemoBanner),
    };

    this._fetch = options.fetchFn || globalThis.fetch?.bind(globalThis);
    this._nowFn = options.nowFn || (() => Math.trunc(Date.now() / 1000));
    this._seedDataOverride = options.seedData || null;

    this.storage =
      options.storage ||
      new OfflineStorage({
        inMemory: !globalThis.indexedDB,
        mode: this.config.mode,
      });

    this.packStore =
      options.packStore ||
      new PackStore({
        config: this.config,
        fetchFn: this._fetch,
      });

    this._sessionStorage =
      options.sessionStorage !== undefined
        ? options.sessionStorage
        : globalThis.sessionStorage || null;
    this._parentSessionFallback = null;

    this._sessions = new Map();
    this._activeSessionId = null;
    this._telemetryQueue = [];
    this._flushingTelemetry = false;
    this._readyPromise = null;
    this._localeManifest = null;
  }

  _now() {
    return Math.trunc(this._nowFn());
  }

  async _fetchJsonOptional(url) {
    if (typeof this._fetch !== "function") {
      return null;
    }
    try {
      const resp = await this._fetch(url, { method: "GET" });
      if (!resp || !resp.ok) {
        return null;
      }
      return await resp.json();
    } catch (_) {
      return null;
    }
  }

  async _loadDemoSeedPayload() {
    if (this._seedDataOverride) {
      return deepClone(this._seedDataOverride);
    }
    const url = `${this.config.assetBase}/demo_seed.json`;
    if (typeof this._fetch !== "function") {
      throw new ApiError(500, "Fetch unavailable to load demo_seed.json");
    }
    const resp = await this._fetch(url, { method: "GET" });
    if (!resp || !resp.ok) {
      throw new ApiError(resp ? resp.status : 500, `Failed to load ${url}`);
    }
    return resp.json();
  }

  /**
   * Idempotent single-flight initializer: opens storage, loads PackStore bootstrap,
   * and seeds demo_seed.json automatically when running in `demo` mode on a fresh DB.
   */
  async ensureReady() {
    if (this._readyPromise) {
      return this._readyPromise;
    }
    this._readyPromise = (async () => {
      try {
        await this.storage.open();
        await this.packStore.loadBootstrap();

        if (this.config.mode === "demo") {
          const existingProfiles = await this.storage.getAll("profiles");
          const seededFlag = await this.storage.get("parent_settings", "__demo_seeded");
          if (existingProfiles.length === 0 && seededFlag?.value !== true) {
            const seedData = await this._loadDemoSeedPayload();
            await this.storage.seedIfEmpty(seedData);
          }
        }
        return this;
      } catch (err) {
        this._readyPromise = null;
        throw err;
      }
    })();
    return this._readyPromise;
  }

  // ---- Internal Session & Settings Helpers ----
  _getActiveSession(sessionId = null) {
    const sid = sessionId || this._activeSessionId;
    if (!sid) {
      throw new ApiError(401, "No active session.");
    }
    const sess = this._sessions.get(sid);
    if (!sess || sess.status !== "active") {
      throw new ApiError(401, "Session is invalid or ended.");
    }
    return sess;
  }

  async _getSettingsMap() {
    const rows = await this.storage.getAll("parent_settings");
    const map = new Map();
    for (const r of rows) {
      if (r && typeof r.key === "string") {
        map.set(r.key, r.value);
      }
    }
    return map;
  }

  async _isDemoRelaxedQuota() {
    const row = await this.storage.get("parent_settings", "demo_relaxed_quota");
    if (row && typeof row.value === "boolean") {
      return row.value;
    }
    return Boolean(this.config.demoRelaxedQuota);
  }

  async _getLocaleManifest() {
    if (this._localeManifest) {
      return this._localeManifest;
    }
    const url = `${this.config.assetBase}/locales/index.json`;
    const parsed = await this._fetchJsonOptional(url);
    if (
      parsed &&
      typeof parsed === "object" &&
      Array.isArray(parsed.languages) &&
      Array.isArray(parsed.voices)
    ) {
      this._localeManifest = parsed;
      return parsed;
    }
    return deepClone(BUILTIN_FALLBACK_MANIFEST);
  }

  async _resolveDisplayPrefs(profile, settingsMap = null, manifest = null) {
    const resolvedManifest = manifest || (await this._getLocaleManifest());
    const map = settingsMap || (await this._getSettingsMap());
    const globalPrefs = resolveGlobalDisplayPrefs(map, resolvedManifest);
    const {
      ui_language_override,
      voice_locale_override,
      show_zhuyin_override,
      zh_speech_mode_override,
    } = decodeProfileOverrides(profile, resolvedManifest);

    const effectiveUiLang =
      ui_language_override === "inherit" ? globalPrefs.ui_language : ui_language_override;
    const effectiveVoice =
      voice_locale_override === "inherit" ? globalPrefs.voice_locale : voice_locale_override;
    const effectiveZhuyin = legacyZhuyinFromLanguage(effectiveUiLang, resolvedManifest);
    const effectiveSpeech = legacySpeechFromVoice(effectiveVoice, resolvedManifest);

    return {
      ui_language: effectiveUiLang,
      voice_locale: effectiveVoice,
      ui_language_override,
      voice_locale_override,
      show_zhuyin: effectiveZhuyin,
      zh_speech_mode: effectiveSpeech,
      show_zhuyin_override,
      zh_speech_mode_override,
    };
  }

  _writeParentSession(sessionObj) {
    this._parentSessionFallback = sessionObj;
    if (this._sessionStorage) {
      try {
        if (sessionObj) {
          this._sessionStorage.setItem(PARENT_SESSION_STORAGE_KEY, JSON.stringify(sessionObj));
        } else {
          this._sessionStorage.removeItem(PARENT_SESSION_STORAGE_KEY);
        }
      } catch (_) {
        // Ignore Safari private mode or Quota errors on sessionStorage
      }
    }
  }

  _readParentSession() {
    if (this._sessionStorage) {
      try {
        const raw = this._sessionStorage.getItem(PARENT_SESSION_STORAGE_KEY);
        if (raw) {
          const parsed = JSON.parse(raw);
          if (parsed && typeof parsed === "object") {
            this._parentSessionFallback = parsed;
            return parsed;
          }
        }
      } catch (_) {
        // Fall through to in-memory session
      }
    }
    return this._parentSessionFallback;
  }

  _requireParentAuth() {
    const sess = this._readParentSession();
    const now = this._now();
    if (!sess || !sess.authenticated || Number(sess.expires_at || 0) <= now) {
      this._writeParentSession(null);
      throw new ApiError(401, "Parent authentication required.");
    }
    return sess;
  }

  async _checkSiblingCanPlayToday(excludeProfileId, cfg, now) {
    const activeProfiles = await this.storage.getAllByIndex("profiles", "by_active", 1);
    for (const sib of activeProfiles) {
      const sid = String(sib.profile_id);
      if (sid === String(excludeProfileId)) continue;
      const { ledger: sibLedger } = await getTodayLedger(this.storage, sid, now);
      if (
        sibLedger.status !== "daily_locked" &&
        Number(sibLedger.active_seconds_used || 0) < cfg.daily_active_quota_seconds &&
        Number(sibLedger.wall_seconds_used || 0) < cfg.daily_wall_cap_seconds
      ) {
        return true;
      }
    }
    return false;
  }

  // ---- Health, Locales & Auth ----
  async getHealth() {
    await this.ensureReady();
    const curriculum = this.packStore.getCurriculumGraph() || {};
    return {
      core_ready: true,
      vision_ready: false,
      active_pack_version: this.config.packVersion || curriculum.pack_version || null,
      font_source: this.config.fontSource || "BpmfGenSenRounded-Regular",
      ivs_verified: Boolean(this.config.ivsVerified),
      tls_cert_days_remaining: null,
    };
  }

  async getLocales() {
    await this.ensureReady();
    const manifest = await this._getLocaleManifest();
    const settingsMap = await this._getSettingsMap();
    const globalPrefs = resolveGlobalDisplayPrefs(settingsMap, manifest);
    return {
      ...deepClone(manifest),
      active_global_language: globalPrefs.ui_language,
      active_global_voice: globalPrefs.voice_locale,
    };
  }

  async pairDevice(_pairCode, uaFamily = "browser") {
    await this.ensureReady();
    return {
      device_id: "offline_device",
      paired: true,
      ua_family: String(uaFamily || "browser"),
    };
  }

  async getProfiles() {
    await this.ensureReady();
    const now = this._now();
    const activeProfiles = await this.storage.getAllByIndex("profiles", "by_active", 1);
    activeProfiles.sort((a, b) => {
      const sa = Number(a.sort_order ?? 0);
      const sb = Number(b.sort_order ?? 0);
      if (sa !== sb) return sa - sb;
      const ca = Number(a.created_at ?? 0);
      const cb = Number(b.created_at ?? 0);
      if (ca !== cb) return ca - cb;
      return String(a.profile_id).localeCompare(String(b.profile_id));
    });

    const settingsMap = await this._getSettingsMap();
    const localeManifest = await this._getLocaleManifest();
    const demoRelaxed = await this._isDemoRelaxedQuota();
    const visibleParts = this.packStore.getVisibleAvatarParts();
    const activeSessProfIds = new Set();
    for (const s of this._sessions.values()) {
      if (s.status === "active" && Number(s.lease_expires_at || 0) > now) {
        activeSessProfIds.add(String(s.profile_id));
      }
    }

    const summaries = [];
    for (const row of activeProfiles) {
      const pid = String(row.profile_id);
      const { ledger, cfg } = await getTodayLedger(this.storage, pid, now);
      const quotaStatus = computeProfileQuotaStatus(ledger, cfg, now, {
        demoRelaxedQuota: demoRelaxed,
        isActiveSameDevice: activeSessProfIds.has(pid),
      });
      const avatarRec = await this.storage.get("avatars", pid);
      const rawUnlocked = parseUnlockedParts(row);
      const rawEquipped = parseEquippedParts(row);
      const filteredUnlocked = rawUnlocked.filter((p) => p in visibleParts);
      const filteredEquipped = {};
      for (const [layer, partId] of Object.entries(rawEquipped)) {
        if (partId in visibleParts) {
          filteredEquipped[layer] = partId;
        }
      }
      const displayPrefs = await this._resolveDisplayPrefs(row, settingsMap, localeManifest);

      summaries.push({
        profile_id: pid,
        display_name: String(row.display_name),
        theme_color: String(row.theme_color || "#3B82F6"),
        partner_id: String(row.partner_id || "patrol_blue"),
        avatar_style: row.avatar_style || "default_partner",
        avatar_url: avatarRec?.data_url || null,
        avatar_anchor: row.avatar_anchor || null,
        status: quotaStatus.status,
        rest_remaining_sec: quotaStatus.rest_remaining_sec,
        unlocked_parts: filteredUnlocked,
        equipped_parts: filteredEquipped,
        show_zhuyin: Boolean(displayPrefs.show_zhuyin),
        zh_speech_mode: displayPrefs.zh_speech_mode,
        ui_language: displayPrefs.ui_language,
        voice_locale: displayPrefs.voice_locale,
      });
    }
    return { profiles: summaries };
  }

  async faceScan(_jpegBlob) {
    await this.ensureReady();
    return {
      decision: "unavailable",
      ml_available: false,
      matched_profile_id: null,
      top1_cosine: 0,
      margin: 0,
      faces_count: 0,
      luma: 0,
    };
  }

  // ---- Session & Quota ----
  async startSession(profileId, _loginMethod = "fallback_tap", _baselineYaw = null, _baselinePitch = null) {
    await this.ensureReady();
    const now = this._now();
    const pid = String(profileId);
    const prof = await this.storage.get("profiles", pid);
    if (!prof) {
      throw new ApiError(404, `Profile '${pid}' not found.`);
    }
    if (prof.is_active === 0 || prof.is_active === false) {
      throw new ApiError(409, `Profile '${pid}' is archived.`);
    }

    const demoRelaxed = await this._isDemoRelaxedQuota();
    const { ledger, cfg, ledgerKey } = await getTodayLedger(this.storage, pid, now);
    let preparedLedger;
    try {
      preparedLedger = prepareLedgerForSessionStart(ledger, cfg, now, {
        demoRelaxedQuota: demoRelaxed,
      });
    } catch (err) {
      throw wrapEngineError(err);
    }
    await this.storage.put("parent_settings", { key: ledgerKey, value: preparedLedger });

    // End any prior active session on this device
    for (const sess of this._sessions.values()) {
      if (sess.status === "active") {
        sess.status = "ended";
      }
    }

    const sessionId = `off_${makeUuid()}`;
    this._sessions.set(sessionId, {
      session_id: sessionId,
      profile_id: pid,
      device_id: "offline_device",
      content_pack_version: this.config.packVersion || "",
      status: "active",
      last_heartbeat_ts: now,
      lease_expires_at: now + 45,
    });
    this._activeSessionId = sessionId;

    const checkpoint = await loadCheckpointWithFallback(this.storage, this.packStore, pid, {
      nowTs: now,
    });

    let isStatefulCheckpoint = false;
    if (checkpoint !== null) {
      const cpStage = this.packStore.getStageSpec(String(checkpoint.stage_id));
      const activeItype = String(checkpoint.active_variant?.interaction_type || "");
      isStatefulCheckpoint =
        STATEFUL_PUZZLE_INTERACTION_TYPES.has(activeItype) ||
        Boolean(
          cpStage &&
            Array.isArray(cpStage.slots) &&
            cpStage.slots.some((s) => STATEFUL_PUZZLE_INTERACTION_TYPES.has(s.interaction_type))
        );
    }

    const uiPhase = checkpoint === null || isStatefulCheckpoint ? "STAGE_MAP" : "ENCOUNTER";
    const stageManifest = await buildStageManifest(this.storage, this.packStore, pid);

    const worldManifest = deepClone(this.packStore.getWorldManifest() || {});
    const visibleParts = this.packStore.getVisibleAvatarParts();
    if (Array.isArray(worldManifest.avatar_parts)) {
      worldManifest.avatar_parts = worldManifest.avatar_parts.filter(
        (item) => item && item.part_id in visibleParts
      );
    } else if (worldManifest.avatar_parts && typeof worldManifest.avatar_parts === "object") {
      const filtered = {};
      for (const [k, v] of Object.entries(worldManifest.avatar_parts)) {
        if (k in visibleParts) {
          filtered[k] = v;
        }
      }
      worldManifest.avatar_parts = filtered;
    }

    const { total_stars, newly_unlocked: retroactive_star_unlocks } = await syncStarMilestones(
      this.storage,
      this.packStore,
      pid
    );
    const dailyMissions = await ensureDailyMissions(this.storage, this.packStore, pid, {
      nowTs: now,
    });
    const rewardMeta = await getRewardMetaSummary(this.storage, pid);

    const settingsMap = await this._getSettingsMap();
    const sfxEnabled = settingsMap.has("sfx_enabled") ? Boolean(settingsMap.get("sfx_enabled")) : true;
    const quota = buildQuotaSnapshot(preparedLedger, cfg, now);
    const displayPrefs = await this._resolveDisplayPrefs(prof, settingsMap);
    const outfits = await getProfileOutfits(this.storage, pid);
    const secretBase = await getSecretBase(this.storage, pid);

    return {
      session_id: sessionId,
      ui_phase: uiPhase,
      checkpoint,
      stage_manifest: stageManifest,
      world_manifest: worldManifest,
      quota,
      display_prefs: displayPrefs,
      daily_missions: dailyMissions,
      unclaimed_gift_count: Number(rewardMeta.unclaimed_gift_count || 0),
      total_stars,
      retroactive_star_unlocks,
      reward_days_completed: Number(rewardMeta.reward_days_completed || 0),
      sfx_enabled: sfxEnabled,
      outfits,
      secret_base: secretBase,
    };
  }

  async endSession(sessionId) {
    await this.ensureReady();
    const sess = this._sessions.get(sessionId);
    if (sess) {
      sess.status = "ended";
    }
    if (this._activeSessionId === sessionId) {
      this._activeSessionId = null;
    }
    return { session_id: sessionId, status: "ended" };
  }

  async heartbeat(sessionId, lastTouchAgeSec, clientState = "active") {
    await this.ensureReady();
    const sess = this._getActiveSession(sessionId);
    const now = this._now();
    const pid = String(sess.profile_id);
    const settingsEntries = await this.storage.getAll("parent_settings");
    const demoRelaxed = await this._isDemoRelaxedQuota();
    const { ledger, cfg, ledgerKey } = await getTodayLedger(this.storage, pid, now);
    const siblingCanPlayToday = await this._checkSiblingCanPlayToday(pid, cfg, now);
    const cp = await this.storage.get("active_encounter_checkpoint", pid);

    const { ledger: nextLedger, session: nextSess, response } = evaluateHeartbeat({
      ledger,
      session: sess,
      lastTouchAgeSec,
      clientState,
      attentionState: "SIGNAL_LOST",
      nudgeReady: false,
      siblingCanPlayToday,
      hasCheckpoint: cp !== null,
      nowTs: now,
      quotaConfig: settingsEntries,
      demoRelaxedQuota: demoRelaxed,
    });

    this._sessions.set(sessionId, nextSess);
    await this.storage.put("parent_settings", { key: ledgerKey, value: nextLedger });
    return response;
  }

  async enterLocker(sessionId) {
    await this.ensureReady();
    const sess = this._getActiveSession(sessionId);
    const now = this._now();
    const { ledger, ledgerKey } = await getTodayLedger(this.storage, sess.profile_id, now);
    let res;
    try {
      res = startLockerWindow(ledger, now);
    } catch (err) {
      throw wrapEngineError(err);
    }
    await this.storage.put("parent_settings", { key: ledgerKey, value: res.ledger });
    return res.response;
  }

  async exitLocker(sessionId) {
    await this.ensureReady();
    const sess = this._getActiveSession(sessionId);
    const now = this._now();
    const { ledger, ledgerKey } = await getTodayLedger(this.storage, sess.profile_id, now);
    const res = exitLockerWindow(ledger);
    await this.storage.put("parent_settings", { key: ledgerKey, value: res.ledger });
    return res.response;
  }

  async claimDailyGift(sessionId) {
    await this.ensureReady();
    const sess = this._getActiveSession(sessionId);
    const now = this._now();
    return engineClaimDailyGift(this.storage, this.packStore, sess.profile_id, {
      nowTs: now,
    });
  }

  // ---- Encounters & Equipment ----
  async startEncounter(stageId, { resume = true } = {}) {
    await this.ensureReady();
    const sess = this._getActiveSession();
    const now = this._now();
    try {
      return await engineStartEncounter(
        this.storage,
        this.packStore,
        sess.profile_id,
        stageId,
        {
          resume: Boolean(resume),
          nowTs: now,
          packVersion: this.config.packVersion,
        }
      );
    } catch (err) {
      throw wrapEngineError(err);
    }
  }

  async submitAttempt(attemptPayload) {
    await this.ensureReady();
    const sess = this._getActiveSession();
    const now = this._now();
    try {
      return await engineSubmitAttempt(
        this.storage,
        this.packStore,
        sess.profile_id,
        attemptPayload,
        {
          nowTs: now,
          sessionId: sess.session_id,
          deviceId: "offline_device",
        }
      );
    } catch (err) {
      throw wrapEngineError(err);
    }
  }

  async updateEquipment(profileId, equippedParts, source) {
    await this.ensureReady();
    const sess = this._activeSessionId ? this._sessions.get(this._activeSessionId) : null;
    const sessionProfileId = sess && sess.status === "active" ? sess.profile_id : undefined;
    try {
      return await validateAndUpdateEquipment(
        this.storage,
        this.packStore,
        profileId,
        equippedParts,
        source,
        { nowTs: this._now(), sessionProfileId }
      );
    } catch (err) {
      throw wrapEngineError(err);
    }
  }

  async _updatePartnerRecord(profileId, partnerId) {
    const pid = String(profileId);
    const prof = await this.storage.get("profiles", pid);
    if (!prof) {
      throw new ApiError(404, `Profile '${pid}' not found.`);
    }
    const worldManifest = this.packStore.getWorldManifest() || {};
    const characters = normalizeCharactersMap(worldManifest.characters);
    const cleanPartnerId = String(partnerId || "");
    if (!(cleanPartnerId in characters)) {
      throw new ApiError(400, `Unknown partner_id '${cleanPartnerId}'.`);
    }
    const updated = { ...prof, partner_id: cleanPartnerId };
    await this.storage.put("profiles", updated);
    return {
      profile_id: pid,
      partner_id: cleanPartnerId,
      theme_color: String(updated.theme_color || "#3B82F6"),
    };
  }

  async updateProfilePartner(profileId, partnerId) {
    await this.ensureReady();
    const sess = this._getActiveSession();
    if (String(sess.profile_id) !== String(profileId)) {
      throw new ApiError(403, "Cannot modify another twin's partner.");
    }
    return this._updatePartnerRecord(profileId, partnerId);
  }

  async saveOutfit(profileId, slotIndex, payload) {
    await this.ensureReady();
    const sess = this._activeSessionId ? this._sessions.get(this._activeSessionId) : null;
    const sessionProfileId = sess && sess.status === "active" ? sess.profile_id : undefined;
    try {
      return await validateAndSaveOutfit(
        this.storage,
        this.packStore,
        profileId,
        slotIndex,
        payload,
        { nowTs: this._now(), sessionProfileId }
      );
    } catch (err) {
      throw wrapEngineError(err);
    }
  }

  async saveSecretBase(profileId, payload) {
    await this.ensureReady();
    const sess = this._activeSessionId ? this._sessions.get(this._activeSessionId) : null;
    const sessionProfileId = sess && sess.status === "active" ? sess.profile_id : undefined;
    try {
      return await validateAndSaveSecretBase(
        this.storage,
        this.packStore,
        profileId,
        payload,
        { nowTs: this._now(), sessionProfileId, requireLocker: true }
      );
    } catch (err) {
      throw wrapEngineError(err);
    }
  }

  // ---- Vision & Telemetry ----
  async sendVisionFrame(_jpegBlob, _gamePhase, _lastTouchAgeSec, _context = {}) {
    await this.ensureReady();
    return {
      ml_available: false,
      attention_state: "SIGNAL_LOST",
      nudge_ready: false,
    };
  }

  async sendVisionAction(_jpegBlob, _expectedAction) {
    await this.ensureReady();
    return {
      ml_available: false,
      gesture_available: false,
      matched: false,
      progress: 0,
      feedback_zh: "",
      feedback_code: "touch_only_mode",
    };
  }

  async sendTelemetryBatch(events) {
    await this.ensureReady();
    if (!Array.isArray(events) || events.length === 0) {
      return { accepted: 0 };
    }
    const sess = this._activeSessionId ? this._sessions.get(this._activeSessionId) : null;
    const defaultProfileId = sess && sess.status === "active" ? sess.profile_id : null;
    let accepted = 0;
    for (const ev of events) {
      if (!ev || typeof ev !== "object" || !ev.event_type) continue;
      const uuid = String(ev.event_uuid || makeUuid());
      await this.storage.put("telemetry_events", {
        event_uuid: uuid,
        ts_ms: Number(ev.ts_ms || Date.now()),
        profile_id: ev.profile_id ?? defaultProfileId,
        device_id: "offline_device",
        session_id: sess?.session_id || null,
        content_version: this.config.packVersion || "",
        stage_id: ev.stage_id || null,
        slot_id: ev.slot_id || null,
        variant_id: ev.variant_id || null,
        event_type: String(ev.event_type),
        payload: ev.payload && typeof ev.payload === "object" ? deepClone(ev.payload) : {},
      });
      accepted += 1;
    }
    return { accepted };
  }

  async reportClientHealth(kind, details = {}, context = {}) {
    this._telemetryQueue.push({
      event_uuid: makeUuid(),
      ts_ms: Date.now(),
      profile_id: context.profile_id || null,
      stage_id: context.stage_id || null,
      slot_id: context.slot_id || null,
      variant_id: context.variant_id || null,
      event_type: "client_health",
      payload: { kind, ...details },
    });
    await this.flushTelemetry();
  }

  async reportBehaviorTelemetry(eventType, payload = {}, context = {}) {
    this._telemetryQueue.push({
      event_uuid: makeUuid(),
      ts_ms: Date.now(),
      profile_id: context.profile_id || null,
      stage_id: context.stage_id || null,
      slot_id: context.slot_id || null,
      variant_id: context.variant_id || null,
      event_type: eventType,
      payload,
    });
    await this.flushTelemetry();
  }

  async flushTelemetry() {
    if (this._flushingTelemetry || this._telemetryQueue.length === 0) {
      return;
    }
    this._flushingTelemetry = true;
    try {
      while (this._telemetryQueue.length > 0) {
        const batch = this._telemetryQueue.splice(0, 20);
        await this.sendTelemetryBatch(batch);
      }
    } catch (_) {
      // Never disrupt child gameplay
    } finally {
      this._flushingTelemetry = false;
    }
  }

  // ---- Parent Auth & Offline PIN / Recovery ----
  async isPinConfigured() {
    await this.ensureReady();
    const rec = await this.storage.get("parent_settings", "pin_hash_sha256");
    return Boolean(rec?.value && typeof rec.value === "object" && rec.value.hash);
  }

  async setupInitialPin(pin) {
    await this.ensureReady();
    const cleanPin = String(pin ?? "").trim();
    if (cleanPin.length < 4) {
      throw new ApiError(422, "家長 PIN 碼至少需要 4 碼。");
    }
    const alreadyConfigured = await this.isPinConfigured();
    if (alreadyConfigured) {
      // Require active parent auth before overwriting an existing PIN
      this._requireParentAuth();
    }

    const pinRecord = await hashSecret(cleanPin);
    const recoveryCode = createRecoveryCode();
    const recoveryRecord = await hashSecret(recoveryCode);

    await this.storage.put("parent_settings", { key: "pin_hash_sha256", value: pinRecord });
    await this.storage.put("parent_settings", {
      key: "recovery_code_hash_sha256",
      value: { ...recoveryRecord, used: false },
    });
    await this.storage.put("parent_settings", {
      key: "__parent_pin_lockout",
      value: { fails: 0, locked_until_ts: 0 },
    });

    const now = this._now();
    this._writeParentSession({
      authenticated: true,
      expires_at: now + PARENT_SESSION_TTL_SEC,
    });

    return {
      recovery_code: recoveryCode,
      authenticated: true,
      expires_in_sec: PARENT_SESSION_TTL_SEC,
    };
  }

  async resetPinWithRecoveryCode(code, newPin) {
    await this.ensureReady();
    const cleanNewPin = String(newPin ?? "").trim();
    if (cleanNewPin.length < 4) {
      throw new ApiError(422, "新 PIN 碼至少需要 4 碼。");
    }
    const recEntry = await this.storage.get("parent_settings", "recovery_code_hash_sha256");
    const rec = recEntry?.value;
    if (!rec || typeof rec !== "object" || rec.used === true) {
      throw new ApiError(401, "復原碼無效或已使用過。");
    }

    const normalizedCode = String(code ?? "").trim().toUpperCase();
    const ok = await verifySecret(normalizedCode, rec);
    if (!ok) {
      throw new ApiError(401, "復原碼不正確。");
    }

    // Single-use invalidation
    await this.storage.put("parent_settings", {
      key: "recovery_code_hash_sha256",
      value: { ...rec, used: true },
    });
    const newPinRecord = await hashSecret(cleanNewPin);
    await this.storage.put("parent_settings", { key: "pin_hash_sha256", value: newPinRecord });
    await this.storage.put("parent_settings", {
      key: "__parent_pin_lockout",
      value: { fails: 0, locked_until_ts: 0 },
    });

    const now = this._now();
    this._writeParentSession({
      authenticated: true,
      expires_at: now + PARENT_SESSION_TTL_SEC,
    });

    return {
      reset: true,
      authenticated: true,
      expires_in_sec: PARENT_SESSION_TTL_SEC,
    };
  }

  async parentLogin(pin) {
    await this.ensureReady();
    const now = this._now();
    const lockoutRec = await this.storage.get("parent_settings", "__parent_pin_lockout");
    const lockout = lockoutRec?.value || { fails: 0, locked_until_ts: 0 };
    if (Number(lockout.locked_until_ts || 0) > now) {
      const rem = Number(lockout.locked_until_ts) - now;
      throw new ApiError(429, `PIN 嘗試次數過多，請 ${rem} 秒後再試。`);
    }

    const pinEntry = await this.storage.get("parent_settings", "pin_hash_sha256");
    const pinRecord = pinEntry?.value;
    let verified = false;

    if (!pinRecord || typeof pinRecord !== "object" || !pinRecord.hash) {
      if (this.config.mode === "demo") {
        verified = String(pin ?? "") === DEFAULT_DEMO_PIN;
      } else {
        throw new ApiError(403, "尚未設定家長 PIN 碼，請先完成首次設定。");
      }
    } else {
      verified = await verifySecret(String(pin ?? ""), pinRecord);
    }

    if (!verified) {
      const nextFails = Number(lockout.fails || 0) + 1;
      if (nextFails >= PIN_MAX_FAILED_ATTEMPTS) {
        await this.storage.put("parent_settings", {
          key: "__parent_pin_lockout",
          value: { fails: 0, locked_until_ts: now + PIN_LOCKOUT_SEC },
        });
        throw new ApiError(429, `PIN 連續錯誤 ${PIN_MAX_FAILED_ATTEMPTS} 次，已鎖定 ${PIN_LOCKOUT_SEC} 秒。`);
      }
      await this.storage.put("parent_settings", {
        key: "__parent_pin_lockout",
        value: { fails: nextFails, locked_until_ts: 0 },
      });
      throw new ApiError(401, "PIN 碼錯誤");
    }

    await this.storage.put("parent_settings", {
      key: "__parent_pin_lockout",
      value: { fails: 0, locked_until_ts: 0 },
    });
    this._writeParentSession({
      authenticated: true,
      expires_at: now + PARENT_SESSION_TTL_SEC,
    });

    return {
      authenticated: true,
      expires_in_sec: PARENT_SESSION_TTL_SEC,
    };
  }

  async parentLogout() {
    await this.ensureReady();
    this._writeParentSession(null);
    return { authenticated: false };
  }

  async createPairCode() {
    await this.ensureReady();
    this._requireParentAuth();
    return { pair_code: "OFFLINE", expires_in_sec: 0 };
  }

  async getParentSettings() {
    await this.ensureReady();
    this._requireParentAuth();
    const map = await this._getSettingsMap();
    const manifest = await this._getLocaleManifest();
    const out = {};
    for (const [k, v] of map.entries()) {
      if (
        k === "pin_hash_sha256" ||
        k === "recovery_code_hash_sha256" ||
        k.startsWith("__")
      ) {
        continue;
      }
      out[k] = deepClone(v);
    }
    const defaults = resolveQuotaConfig(out, {
      demoRelaxedQuota:
        out.demo_relaxed_quota !== undefined
          ? Boolean(out.demo_relaxed_quota)
          : Boolean(this.config.demoRelaxedQuota),
    });
    out.timezone = out.timezone || defaults.timezone;
    out.turn_soft_cap_seconds = out.turn_soft_cap_seconds || defaults.turn_soft_cap_seconds;
    out.turn_cooldown_seconds = out.turn_cooldown_seconds || defaults.turn_cooldown_seconds;
    out.single_child_rest_seconds =
      out.single_child_rest_seconds || defaults.single_child_rest_seconds;
    out.daily_active_quota_seconds =
      out.daily_active_quota_seconds || defaults.daily_active_quota_seconds;
    out.daily_wall_cap_seconds = out.daily_wall_cap_seconds || defaults.daily_wall_cap_seconds;
    out.demo_relaxed_quota = defaults.demo_relaxed_quota;
    out.vision_enabled = false;
    out.calibration_mode_active = false;
    out.sfx_enabled = out.sfx_enabled === undefined ? true : Boolean(out.sfx_enabled);

    const globalPrefs = resolveGlobalDisplayPrefs(map, manifest);
    out.ui_language = globalPrefs.ui_language;
    out.voice_locale = globalPrefs.voice_locale;
    out.show_zhuyin = globalPrefs.show_zhuyin;
    out.zh_speech_mode = globalPrefs.zh_speech_mode;
    out.pin_configured = await this.isPinConfigured();
    return { settings: out };
  }

  async updateParentSettings(patch) {
    await this.ensureReady();
    this._requireParentAuth();
    const body = patch && typeof patch === "object" ? patch : {};
    const now = this._now();

    if (body.vision_enabled === true) {
      throw new ApiError(400, "離線獨立版不支援啟用 M2 視覺辨識。");
    }

    const manifest = await this._getLocaleManifest();
    const langMap = getLanguageRegistry(manifest);
    const voiceMap = getVoiceRegistry(manifest);

    const hasUiLang =
      Object.prototype.hasOwnProperty.call(body, "ui_language") &&
      body.ui_language !== undefined &&
      body.ui_language !== null;
    const hasZhuyin =
      Object.prototype.hasOwnProperty.call(body, "show_zhuyin") &&
      body.show_zhuyin !== undefined &&
      body.show_zhuyin !== null;
    const hasVoice =
      Object.prototype.hasOwnProperty.call(body, "voice_locale") &&
      body.voice_locale !== undefined &&
      body.voice_locale !== null;
    const hasSpeech =
      Object.prototype.hasOwnProperty.call(body, "zh_speech_mode") &&
      body.zh_speech_mode !== undefined &&
      body.zh_speech_mode !== null;

    if (hasUiLang && !langMap.has(String(body.ui_language))) {
      throw new ApiError(422, `Unknown ui_language '${body.ui_language}'.`);
    }
    if (hasVoice && !voiceMap.has(String(body.voice_locale))) {
      throw new ApiError(422, `Unknown voice_locale '${body.voice_locale}'.`);
    }
    if (hasSpeech && !["off", "on_tap", "auto"].includes(String(body.zh_speech_mode))) {
      throw new ApiError(422, `Unknown zh_speech_mode '${body.zh_speech_mode}'.`);
    }

    if (body.unlock_today && typeof body.unlock_today === "object") {
      const targetPid = String(body.unlock_today.profile_id || "");
      const prof = await this.storage.get("profiles", targetPid);
      if (!prof) {
        throw new ApiError(404, `Profile '${targetPid}' not found.`);
      }
      const { ledger, cfg, ledgerKey } = await getTodayLedger(this.storage, targetPid, now);
      const { ledger: nextLedger } = applyUnlockToday(
        ledger,
        cfg,
        {
          extra_active_seconds: Number(body.unlock_today.extra_active_seconds ?? 600),
          reset_cooldown: body.unlock_today.reset_cooldown !== false,
        },
        now
      );
      await this.storage.put("parent_settings", { key: ledgerKey, value: nextLedger });
    }

    const updates = {};
    for (const [k, v] of Object.entries(body)) {
      if (v === undefined || v === null) continue;
      if (!ALLOWED_PARENT_SETTINGS_KEYS.has(k)) continue;
      if (k === "vision_enabled") continue;
      if (k === "ui_language" || k === "show_zhuyin" || k === "voice_locale" || k === "zh_speech_mode") {
        continue;
      }
      updates[k] = v;
    }

    if (hasUiLang) {
      const validLang = String(body.ui_language);
      updates.ui_language = validLang;
      if (!hasZhuyin) {
        updates.show_zhuyin = legacyZhuyinFromLanguage(validLang, manifest);
      }
    }
    if (hasZhuyin) {
      const boolZhuyin = Boolean(body.show_zhuyin);
      updates.show_zhuyin = boolZhuyin;
      if (!hasUiLang) {
        updates.ui_language = languageFromLegacyZhuyin(boolZhuyin, manifest);
      }
    }

    if (hasVoice) {
      const validVoice = String(body.voice_locale);
      updates.voice_locale = validVoice;
      if (!hasSpeech) {
        updates.zh_speech_mode = legacySpeechFromVoice(validVoice, manifest);
      }
    }
    if (hasSpeech) {
      const validSpeech = String(body.zh_speech_mode);
      updates.zh_speech_mode = validSpeech;
      if (!hasVoice) {
        updates.voice_locale = voiceFromLegacySpeech(validSpeech, manifest);
      }
    }

    for (const [k, v] of Object.entries(updates)) {
      await this.storage.put("parent_settings", { key: k, value: v });
    }

    return this.getParentSettings();
  }

  async _computeChapterProgress(profileId) {
    const curriculum = this.packStore.getCurriculumGraph() || { chapters: [], stages: [] };
    const chapterDefs = [...(curriculum.chapters || [])].sort(
      (a, b) => Number(a.chapter_index) - Number(b.chapter_index)
    );
    const chapterIndices =
      chapterDefs.length > 0
        ? chapterDefs.map((c) => Number(c.chapter_index))
        : Object.keys(DEFAULT_CHAPTER_TITLES).map(Number);
    const chapterTitles = new Map();
    const chapterTitlesEn = new Map();
    const chapterI18n = new Map();
    if (chapterDefs.length > 0) {
      for (const c of chapterDefs) {
        const cidx = Number(c.chapter_index);
        chapterTitles.set(cidx, String(c.title_zh || `第 ${cidx} 章`));
        chapterTitlesEn.set(cidx, c.title_en || DEFAULT_CHAPTER_TITLES_EN[cidx] || null);
        if (c.i18n && typeof c.i18n === "object") {
          chapterI18n.set(cidx, c.i18n);
        }
      }
    } else {
      for (const [idx, title] of Object.entries(DEFAULT_CHAPTER_TITLES)) {
        const cidx = Number(idx);
        chapterTitles.set(cidx, title);
        chapterTitlesEn.set(cidx, DEFAULT_CHAPTER_TITLES_EN[cidx] || null);
      }
    }

    const stagesByChapter = new Map(chapterIndices.map((idx) => [idx, []]));
    const rows = await this.storage.getAllByIndex("stage_progress", "by_profile", profileId);
    const progressMap = new Map(rows.map((r) => [String(r.stage_id), r]));
    const minCh = chapterIndices[0] ?? 1;
    const maxCh = chapterIndices[chapterIndices.length - 1] ?? 10;

    const sortedStages = [...(curriculum.stages || [])].sort(
      (a, b) => Number(a.order || 0) - Number(b.order || 0)
    );
    for (const stage of sortedStages) {
      const sid = String(stage.stage_id);
      const row = progressMap.get(sid);
      let status;
      let stars;
      let independentRate;
      if (row) {
        status = String(row.status);
        stars = Number(row.stars || 0);
        independentRate = Number(row.independent_rate || 0.0);
      } else {
        if (!stage.unlock_after_stage_id) {
          status = "available";
        } else {
          const prereq = progressMap.get(String(stage.unlock_after_stage_id));
          status = prereq && prereq.status === "cleared" ? "available" : "locked";
        }
        stars = 0;
        independentRate = 0.0;
      }

      let chIdx;
      if (stage.chapter !== null && stage.chapter !== undefined && stagesByChapter.has(Number(stage.chapter))) {
        chIdx = Number(stage.chapter);
      } else {
        chIdx = Math.min(maxCh, Math.max(minCh, Math.floor((Number(stage.order || 1) - 1) / 5) + 1));
        if (!stagesByChapter.has(chIdx)) {
          chIdx = maxCh;
        }
      }

      stagesByChapter.get(chIdx)?.push({
        stage_id: sid,
        order: Number(stage.order || 0),
        title_zh: String(stage.title_zh || sid),
        title_en: stage.title_en ?? null,
        status,
        stars: Math.max(0, Math.min(3, stars)),
        independent_rate: Math.max(0.0, Math.min(1.0, Number(independentRate.toFixed(4)))),
        stage_track: stage.stage_track || "core",
        i18n: stage.i18n ?? null,
      });
    }

    return chapterIndices.map((chIdx) => {
      const chStages = stagesByChapter.get(chIdx) || [];
      const total = chStages.length;
      const cleared = chStages.filter((s) => s.status === "cleared").length;
      const starsEarned = chStages.reduce((acc, s) => acc + s.stars, 0);
      const starsMax = total * 3;
      const meanRate =
        total > 0
          ? Number((chStages.reduce((acc, s) => acc + s.independent_rate, 0) / total).toFixed(4))
          : 0.0;
      return {
        chapter_index: chIdx,
        title_zh: chapterTitles.get(chIdx) || `第 ${chIdx} 章`,
        title_en: chapterTitlesEn.get(chIdx) ?? null,
        stages_total: total,
        stages_cleared: cleared,
        stars_earned: starsEarned,
        stars_max: starsMax,
        mean_independent_rate: meanRate,
        stages: chStages,
        i18n: chapterI18n.get(chIdx) ?? null,
      };
    });
  }

  _computeTwinTelemetryDiagnostics(telEvents) {
    let lock1FirstTotal = 0;
    let lock1FirstCorrect = 0;
    const lock2Latencies = [];
    let rapidTapCount = 0;
    let positionBiasCount = 0;
    let puzzleViolationTotal = 0;
    const violationByRule = {};
    let ruleCheckTotal = 0;
    let ruleCheckCorrect = 0;
    let loopRescueCount = 0;
    let deadEndCount = 0;

    for (const row of telEvents) {
      const etype = String(row.event_type || "");
      const payload = row.payload && typeof row.payload === "object" ? row.payload : {};

      if (etype === "attempt_lock1") {
        const isFirst = payload.is_first_attempt !== false;
        if (isFirst) {
          lock1FirstTotal += 1;
          if (payload.is_correct) {
            lock1FirstCorrect += 1;
          }
        }
      } else if (etype === "attempt_lock2") {
        const rawMs = payload.latency_ms;
        if (rawMs !== null && rawMs !== undefined) {
          const n = Number(rawMs);
          if (Number.isFinite(n)) {
            lock2Latencies.push(Math.max(0.0, Math.min(LOCK2_LATENCY_CAP_SEC, n / 1000.0)));
          }
        }
      } else if (etype === "rapid_tap_burst") {
        rapidTapCount += 1;
      } else if (etype === "position_bias") {
        positionBiasCount += 1;
      } else if (etype === "puzzle_step_violation") {
        puzzleViolationTotal += 1;
        const ruleId = String(payload.rule_id || "UNKNOWN");
        violationByRule[ruleId] = (violationByRule[ruleId] || 0) + 1;
      } else if (etype === "puzzle_rule_check") {
        ruleCheckTotal += 1;
        if (payload.is_correct) {
          ruleCheckCorrect += 1;
        }
      } else if (etype === "puzzle_loop_rescue") {
        if (String(payload.kind || "loop_rescue") === "dead_end") {
          deadEndCount += 1;
        } else {
          loopRescueCount += 1;
        }
      }
    }

    return {
      lock1_first_attempt_rate:
        lock1FirstTotal > 0 ? Number((lock1FirstCorrect / lock1FirstTotal).toFixed(4)) : 0.0,
      lock2_mean_sec: lock2Latencies.length > 0 ? Number(mean(lock2Latencies).toFixed(2)) : 0.0,
      lock2_median_sec:
        lock2Latencies.length > 0 ? Number(median(lock2Latencies).toFixed(2)) : 0.0,
      rapid_tap_burst_count: rapidTapCount,
      position_bias_count: positionBiasCount,
      reasoning_diagnostics: {
        total_violations: puzzleViolationTotal,
        violation_by_rule: violationByRule,
        rule_check_total: ruleCheckTotal,
        rule_check_first_try_correct: ruleCheckCorrect,
        rule_check_accuracy:
          ruleCheckTotal > 0 ? Number((ruleCheckCorrect / ruleCheckTotal).toFixed(4)) : 0.0,
        loop_rescue_count: loopRescueCount,
        dead_end_count: deadEndCount,
      },
    };
  }

  async getParentOverview() {
    await this.ensureReady();
    this._requireParentAuth();
    const now = this._now();

    const allProfiles = await this.storage.getAll("profiles");
    allProfiles.sort((a, b) => {
      const sa = Number(a.sort_order ?? 0);
      const sb = Number(b.sort_order ?? 0);
      if (sa !== sb) return sa - sb;
      const ca = Number(a.created_at ?? 0);
      const cb = Number(b.created_at ?? 0);
      if (ca !== cb) return ca - cb;
      return String(a.profile_id).localeCompare(String(b.profile_id));
    });

    const activeProfiles = allProfiles.filter(
      (p) => p.is_active !== 0 && p.is_active !== false
    );
    const archivedRows = allProfiles.filter(
      (p) => p.is_active === 0 || p.is_active === false
    );

    const allTel = await this.storage.getAll("telemetry_events");
    const telByProfile = new Map();
    for (const evt of allTel) {
      const pid = evt?.profile_id ? String(evt.profile_id) : "";
      if (!pid) continue;
      if (!telByProfile.has(pid)) {
        telByProfile.set(pid, []);
      }
      telByProfile.get(pid).push(evt);
    }

    const demoRelaxed = await this._isDemoRelaxedQuota();
    const localeManifest = await this._getLocaleManifest();
    const twins = [];
    for (const prof of activeProfiles) {
      const pid = String(prof.profile_id);
      const { ledger, cfg } = await getTodayLedger(this.storage, pid, now);
      const snap = buildQuotaSnapshot(ledger, cfg, now);
      const quotaStatus = computeProfileQuotaStatus(ledger, cfg, now, {
        demoRelaxedQuota: demoRelaxed,
      });

      const quotaDict = {
        local_date: ledger.local_date,
        turn_index: Number(ledger.turn_index || 0),
        active_seconds_used: Number(ledger.active_seconds_used || 0),
        wall_seconds_used: Number(ledger.wall_seconds_used || 0),
        turn_active_seconds: Number(ledger.turn_active_seconds || 0),
        active_remaining_sec: snap.active_remaining_sec,
        turn_remaining_sec: snap.turn_remaining_sec,
        wall_remaining_sec: snap.wall_remaining_sec,
        status: demoRelaxed ? "active" : quotaStatus.status === "available" ? ledger.status : quotaStatus.status,
        rest_remaining_sec: snap.rest_remaining_sec,
        locker_visits_this_turn: snap.locker_visits_this_turn,
      };

      const avatarRec = await this.storage.get("avatars", pid);
      const {
        ui_language_override,
        voice_locale_override,
        show_zhuyin_override,
        zh_speech_mode_override,
      } = decodeProfileOverrides(prof, localeManifest);
      const chapterProgress = await this._computeChapterProgress(pid);
      const dailyMissionsSummary = await buildParentMissionSummary(
        this.storage,
        this.packStore,
        pid,
        { nowTs: now }
      );
      const telDiag = this._computeTwinTelemetryDiagnostics(telByProfile.get(pid) || []);

      twins.push({
        profile_id: pid,
        display_name: String(prof.display_name),
        theme_color: String(prof.theme_color || "#3B82F6"),
        is_active: true,
        sort_order: Number(prof.sort_order ?? 0),
        show_zhuyin_override,
        zh_speech_mode_override,
        ui_language_override,
        voice_locale_override,
        lock1_first_attempt_rate: telDiag.lock1_first_attempt_rate,
        lock2_mean_sec: telDiag.lock2_mean_sec,
        lock2_median_sec: telDiag.lock2_median_sec,
        attention_score: 100.0,
        attention_breakdown: {
          ENGAGED: 0.0,
          THINKING_DOWN: 0.0,
          OFF_AXIS: 0.0,
          AWAY: 0.0,
          SIGNAL_LOST: 0.0,
        },
        rapid_tap_burst_count: telDiag.rapid_tap_burst_count,
        position_bias_count: telDiag.position_bias_count,
        face_scan_audit: {
          total_scans: 0,
          decisions: {},
          top1_cosine_samples: [],
          margin_samples: [],
          mean_top1_cosine: 0.0,
          mean_margin: 0.0,
          last_scan_ts_ms: null,
        },
        quota: quotaDict,
        chapter_progress: chapterProgress,
        reasoning_diagnostics: telDiag.reasoning_diagnostics,
        expression_diagnostics: {
          total_samples: 0,
          calibrated_counts: {},
          distribution: {
            FOCUSED: 0.0,
            HAPPY: 0.0,
            PUZZLED: 0.0,
            DISCOURAGED: 0.0,
            NEUTRAL: 0.0,
          },
          top_challenging_stages: [],
        },
        partner_id: String(prof.partner_id || "patrol_blue"),
        avatar_style: prof.avatar_style || "default_partner",
        avatar_url: avatarRec?.data_url || null,
        avatar_anchor: prof.avatar_anchor || null,
        daily_missions_summary: dailyMissionsSummary,
      });
    }

    const curriculum = this.packStore.getCurriculumGraph() || {};
    const audioManifest = this.packStore.getAudioManifest() || {};
    const worldManifest = this.packStore.getWorldManifest() || {};
    const audioFiles = audioManifest.files || {};
    const zhFiles = audioManifest.zh_files || {};

    const archivedProfiles = archivedRows.map((r) => {
      const ovr = decodeProfileOverrides(r, localeManifest);
      return {
        profile_id: String(r.profile_id),
        display_name: String(r.display_name),
        theme_color: String(r.theme_color || "#3B82F6"),
        partner_id: String(r.partner_id || "patrol_blue"),
        is_active: false,
        sort_order: Number(r.sort_order ?? 0),
        show_zhuyin_override: ovr.show_zhuyin_override,
        zh_speech_mode_override: ovr.zh_speech_mode_override,
        ui_language_override: ovr.ui_language_override,
        voice_locale_override: ovr.voice_locale_override,
      };
    });

    return {
      twins,
      system_health: {
        core_ready: true,
        vision_ready: false,
        vision_enabled: false,
        active_pack_version: this.config.packVersion || curriculum.pack_version || null,
        font_source: this.config.fontSource || "BpmfGenSenRounded-Regular",
        ivs_verified: Boolean(this.config.ivsVerified),
        tls_cert_days_remaining: null,
        backup_count: 0,
        last_backup_file: null,
        calibration_mode_active: false,
        calibration_remaining_sec: 0,
        audio_assets_count: typeof audioFiles === "object" ? Object.keys(audioFiles).length : 0,
        zh_audio_assets_count: typeof zhFiles === "object" ? Object.keys(zhFiles).length : 0,
      },
      available_partners: normalizeCharactersMap(worldManifest.characters),
      archived_profiles: archivedProfiles,
      rewards_copy: loadRewardsCopy(this.packStore),
    };
  }

  async createParentProfile(payload) {
    await this.ensureReady();
    this._requireParentAuth();
    const req = payload && typeof payload === "object" ? payload : {};
    const cleanName = String(req.display_name ?? "").trim();
    if (!cleanName) {
      throw new ApiError(422, "display_name must not be empty.");
    }

    const worldManifest = this.packStore.getWorldManifest() || {};
    const validPartners = normalizeCharactersMap(worldManifest.characters);
    const partnerId = String(req.partner_id || "");
    if (!(partnerId in validPartners)) {
      throw new ApiError(422, `Unknown partner_id '${partnerId}'.`);
    }

    const manifest = await this._getLocaleManifest();
    const langMap = getLanguageRegistry(manifest);
    const voiceMap = getVoiceRegistry(manifest);

    const hasUiLang =
      Object.prototype.hasOwnProperty.call(req, "ui_language_override") &&
      req.ui_language_override !== null &&
      req.ui_language_override !== undefined;
    const hasZhuyin =
      Object.prototype.hasOwnProperty.call(req, "show_zhuyin_override") &&
      req.show_zhuyin_override !== null &&
      req.show_zhuyin_override !== undefined;
    const hasVoice =
      Object.prototype.hasOwnProperty.call(req, "voice_locale_override") &&
      req.voice_locale_override !== null &&
      req.voice_locale_override !== undefined;
    const hasSpeech =
      Object.prototype.hasOwnProperty.call(req, "zh_speech_mode_override") &&
      req.zh_speech_mode_override !== null &&
      req.zh_speech_mode_override !== undefined;

    if (hasUiLang && req.ui_language_override !== "inherit" && !langMap.has(String(req.ui_language_override))) {
      throw new ApiError(422, `Unknown ui_language '${req.ui_language_override}'.`);
    }
    if (hasVoice && req.voice_locale_override !== "inherit" && !voiceMap.has(String(req.voice_locale_override))) {
      throw new ApiError(422, `Unknown voice_locale '${req.voice_locale_override}'.`);
    }

    let uiLangOvr = "inherit";
    let showZhuyinOvr = "inherit";
    const explicitNonInheritZhuyin = hasZhuyin && req.show_zhuyin_override !== "inherit";
    if (hasUiLang && (!explicitNonInheritZhuyin || req.ui_language_override !== "inherit")) {
      uiLangOvr = String(req.ui_language_override);
      if (explicitNonInheritZhuyin) {
        showZhuyinOvr = String(req.show_zhuyin_override);
      } else {
        showZhuyinOvr =
          uiLangOvr === "inherit"
            ? "inherit"
            : legacyZhuyinFromLanguage(uiLangOvr, manifest)
              ? "on"
              : "off";
      }
    } else if (hasZhuyin && ["inherit", "on", "off"].includes(req.show_zhuyin_override)) {
      showZhuyinOvr = String(req.show_zhuyin_override);
      uiLangOvr =
        showZhuyinOvr === "inherit"
          ? "inherit"
          : languageFromLegacyZhuyin(showZhuyinOvr === "on", manifest);
    }

    let voiceOvr = "inherit";
    let zhSpeechOvr = "inherit";
    const explicitNonInheritSpeech =
      hasSpeech && ["off", "on_tap", "auto"].includes(req.zh_speech_mode_override);
    if (hasVoice && (!explicitNonInheritSpeech || req.voice_locale_override !== "inherit")) {
      voiceOvr = String(req.voice_locale_override);
      if (explicitNonInheritSpeech) {
        zhSpeechOvr = String(req.zh_speech_mode_override);
      } else {
        zhSpeechOvr =
          voiceOvr === "inherit"
            ? "inherit"
            : legacySpeechFromVoice(voiceOvr, manifest);
      }
    } else if (hasSpeech && ["inherit", "off", "on_tap", "auto"].includes(req.zh_speech_mode_override)) {
      zhSpeechOvr = String(req.zh_speech_mode_override);
      voiceOvr =
        zhSpeechOvr === "inherit"
          ? "inherit"
          : voiceFromLegacySpeech(zhSpeechOvr, manifest);
    }

    const allProfiles = await this.storage.getAll("profiles");
    let profileId = req.profile_id ? String(req.profile_id).trim() : "";
    if (profileId) {
      if (allProfiles.some((p) => String(p.profile_id) === profileId)) {
        throw new ApiError(409, `Profile '${profileId}' already exists.`);
      }
    } else {
      do {
        profileId = `child_${randomHex(4)}`;
      } while (allProfiles.some((p) => String(p.profile_id) === profileId));
    }

    const maxSort = allProfiles.reduce(
      (maxVal, p) => Math.max(maxVal, Number(p.sort_order ?? -1)),
      -1
    );
    const now = this._now();

    const record = {
      profile_id: profileId,
      display_name: cleanName,
      theme_color: String(req.theme_color || "#3B82F6"),
      partner_id: partnerId,
      avatar_style: "default_partner",
      avatar_url: null,
      avatar_anchor: null,
      equipped_parts: {},
      unlocked_parts: [],
      is_active: 1,
      sort_order: maxSort + 1,
      show_zhuyin_override: showZhuyinOvr,
      zh_speech_mode_override: zhSpeechOvr,
      ui_language_override: uiLangOvr,
      voice_locale_override: voiceOvr,
      ui_language: uiLangOvr === "inherit" ? null : uiLangOvr,
      voice_locale: voiceOvr === "inherit" ? null : voiceOvr,
      created_at: now,
    };
    await this.storage.put("profiles", record);

    return {
      profile_id: profileId,
      display_name: cleanName,
      theme_color: record.theme_color,
      partner_id: partnerId,
      is_active: true,
      sort_order: record.sort_order,
      show_zhuyin_override: showZhuyinOvr,
      zh_speech_mode_override: zhSpeechOvr,
      ui_language_override: uiLangOvr,
      voice_locale_override: voiceOvr,
    };
  }

  async updateParentProfile(profileId, patch) {
    await this.ensureReady();
    this._requireParentAuth();
    const pid = String(profileId);
    const existing = await this.storage.get("profiles", pid);
    if (!existing) {
      throw new ApiError(404, `Profile '${pid}' not found.`);
    }

    const req = patch && typeof patch === "object" ? patch : {};
    const worldManifest = this.packStore.getWorldManifest() || {};
    const validPartners = normalizeCharactersMap(worldManifest.characters);

    if (req.partner_id !== undefined && req.partner_id !== null) {
      if (!(String(req.partner_id) in validPartners)) {
        throw new ApiError(422, `Unknown partner_id '${req.partner_id}'.`);
      }
    }

    let cleanName = String(existing.display_name);
    if (req.display_name !== undefined && req.display_name !== null) {
      cleanName = String(req.display_name).trim();
      if (!cleanName) {
        throw new ApiError(422, "display_name must not be empty.");
      }
    }

    const manifest = await this._getLocaleManifest();
    const langMap = getLanguageRegistry(manifest);
    const voiceMap = getVoiceRegistry(manifest);

    const hasUiLang =
      Object.prototype.hasOwnProperty.call(req, "ui_language_override") &&
      req.ui_language_override !== null &&
      req.ui_language_override !== undefined;
    const hasZhuyin =
      Object.prototype.hasOwnProperty.call(req, "show_zhuyin_override") &&
      req.show_zhuyin_override !== null &&
      req.show_zhuyin_override !== undefined;
    const hasVoice =
      Object.prototype.hasOwnProperty.call(req, "voice_locale_override") &&
      req.voice_locale_override !== null &&
      req.voice_locale_override !== undefined;
    const hasSpeech =
      Object.prototype.hasOwnProperty.call(req, "zh_speech_mode_override") &&
      req.zh_speech_mode_override !== null &&
      req.zh_speech_mode_override !== undefined;

    if (hasUiLang && req.ui_language_override !== "inherit" && !langMap.has(String(req.ui_language_override))) {
      throw new ApiError(422, `Unknown ui_language '${req.ui_language_override}'.`);
    }
    if (hasVoice && req.voice_locale_override !== "inherit" && !voiceMap.has(String(req.voice_locale_override))) {
      throw new ApiError(422, `Unknown voice_locale '${req.voice_locale_override}'.`);
    }

    let isActive = existing.is_active !== 0 && existing.is_active !== false;
    if (req.is_active === false && isActive) {
      const activeRows = await this.storage.getAllByIndex("profiles", "by_active", 1);
      if (activeRows.length <= 1) {
        throw new ApiError(409, "Cannot archive the last active profile.");
      }
      isActive = false;
      for (const sess of this._sessions.values()) {
        if (String(sess.profile_id) === pid && sess.status === "active") {
          sess.status = "ended";
        }
      }
    } else if (req.is_active === true) {
      isActive = true;
    }

    const prevOvr = decodeProfileOverrides(existing, manifest);
    let uiLangOvr = prevOvr.ui_language_override;
    let showZhuyinOvr = prevOvr.show_zhuyin_override;
    const explicitNonInheritZhuyin = hasZhuyin && req.show_zhuyin_override !== "inherit";
    if (hasUiLang && (!explicitNonInheritZhuyin || req.ui_language_override !== "inherit")) {
      uiLangOvr = String(req.ui_language_override);
      if (explicitNonInheritZhuyin) {
        showZhuyinOvr = String(req.show_zhuyin_override);
      } else {
        showZhuyinOvr =
          uiLangOvr === "inherit"
            ? "inherit"
            : legacyZhuyinFromLanguage(uiLangOvr, manifest)
              ? "on"
              : "off";
      }
    } else if (hasZhuyin && ["inherit", "on", "off"].includes(req.show_zhuyin_override)) {
      showZhuyinOvr = String(req.show_zhuyin_override);
      uiLangOvr =
        showZhuyinOvr === "inherit"
          ? "inherit"
          : languageFromLegacyZhuyin(showZhuyinOvr === "on", manifest);
    }

    let voiceOvr = prevOvr.voice_locale_override;
    let zhSpeechOvr = prevOvr.zh_speech_mode_override;
    const explicitNonInheritSpeech =
      hasSpeech && ["off", "on_tap", "auto"].includes(req.zh_speech_mode_override);
    if (hasVoice && (!explicitNonInheritSpeech || req.voice_locale_override !== "inherit")) {
      voiceOvr = String(req.voice_locale_override);
      if (explicitNonInheritSpeech) {
        zhSpeechOvr = String(req.zh_speech_mode_override);
      } else {
        zhSpeechOvr =
          voiceOvr === "inherit"
            ? "inherit"
            : legacySpeechFromVoice(voiceOvr, manifest);
      }
    } else if (hasSpeech && ["inherit", "off", "on_tap", "auto"].includes(req.zh_speech_mode_override)) {
      zhSpeechOvr = String(req.zh_speech_mode_override);
      voiceOvr =
        zhSpeechOvr === "inherit"
          ? "inherit"
          : voiceFromLegacySpeech(zhSpeechOvr, manifest);
    }

    const updated = {
      ...existing,
      display_name: cleanName,
      theme_color: req.theme_color !== undefined && req.theme_color !== null
        ? String(req.theme_color)
        : String(existing.theme_color || "#3B82F6"),
      partner_id: req.partner_id !== undefined && req.partner_id !== null
        ? String(req.partner_id)
        : String(existing.partner_id || "patrol_blue"),
      is_active: isActive ? 1 : 0,
      sort_order:
        req.sort_order !== undefined && req.sort_order !== null
          ? Number(req.sort_order)
          : Number(existing.sort_order ?? 0),
      show_zhuyin_override: showZhuyinOvr,
      zh_speech_mode_override: zhSpeechOvr,
      ui_language_override: uiLangOvr,
      voice_locale_override: voiceOvr,
      ui_language: uiLangOvr === "inherit" ? null : uiLangOvr,
      voice_locale: voiceOvr === "inherit" ? null : voiceOvr,
      show_zhuyin:
        showZhuyinOvr === "inherit" ? null : showZhuyinOvr === "on",
      zh_speech_mode: zhSpeechOvr === "inherit" ? null : zhSpeechOvr,
    };
    await this.storage.put("profiles", updated);

    return {
      profile_id: pid,
      display_name: updated.display_name,
      theme_color: updated.theme_color,
      partner_id: updated.partner_id,
      is_active: isActive,
      sort_order: updated.sort_order,
      show_zhuyin_override: showZhuyinOvr,
      zh_speech_mode_override: zhSpeechOvr,
      ui_language_override: uiLangOvr,
      voice_locale_override: voiceOvr,
    };
  }

  async archiveParentProfile(profileId) {
    return this.updateParentProfile(profileId, { is_active: false });
  }

  async getFontAuditData() {
    await this.ensureReady();
    this._requireParentAuth();
    return { pack_version: null, strings: [], stages: [], watchlist: [] };
  }

  async enrollFacePhoto(_profileId, _jpegBlob, _lightingTag = "normal", _reset = false) {
    await this.ensureReady();
    this._requireParentAuth();
    throw new ApiError(400, "Offline mode does not support biometric enrollment.");
  }

  async uploadAvatar(
    profileId,
    imageBlob,
    { style = "cartoon", cx = 0.5, cy = 0.48, scale = 1.0, rot_deg = 0.0 } = {}
  ) {
    await this.ensureReady();
    this._requireParentAuth();
    const pid = String(profileId);
    const prof = await this.storage.get("profiles", pid);
    if (!prof) {
      throw new ApiError(404, `Profile '${pid}' not found.`);
    }
    if (!imageBlob) {
      throw new ApiError(400, "Missing avatar image payload.");
    }

    const dataUrl = await blobToDataUrl512SquareWebp(imageBlob);
    const avatarStyle = style === "original" ? "original" : "cartoon";
    const anchor = clampAnchor({ cx, cy, scale, rot_deg });
    const now = this._now();

    await this.storage.put("avatars", {
      profile_id: pid,
      data_url: dataUrl,
      updated_at: now,
    });
    await this.storage.put("profiles", {
      ...prof,
      avatar_style: avatarStyle,
      avatar_anchor: anchor,
      avatar_url: dataUrl,
    });

    return {
      profile_id: pid,
      avatar_style: avatarStyle,
      avatar_url: dataUrl,
      anchor,
    };
  }

  async autoAnchorAvatar(_imageBlob) {
    await this.ensureReady();
    this._requireParentAuth();
    return {
      detected: false,
      anchor: { cx: 0.5, cy: 0.48, scale: 1.0, rot_deg: 0.0 },
    };
  }

  async parentUpdateProfilePartner(profileId, partnerId) {
    await this.ensureReady();
    this._requireParentAuth();
    return this._updatePartnerRecord(profileId, partnerId);
  }

  async deleteAvatar(profileId) {
    await this.ensureReady();
    this._requireParentAuth();
    const pid = String(profileId);
    const prof = await this.storage.get("profiles", pid);
    if (!prof) {
      throw new ApiError(404, `Profile '${pid}' not found.`);
    }
    await this.storage.delete("avatars", pid);
    await this.storage.put("profiles", {
      ...prof,
      avatar_style: "default_partner",
      avatar_url: null,
    });
    return {
      deleted: true,
      profile_id: pid,
      avatar_style: "default_partner",
    };
  }

  async deleteBiometrics() {
    await this.ensureReady();
    this._requireParentAuth();
    return { deleted: true, scrubbed_telemetry_rows: 0 };
  }

  async enrollExpressionSample(_profileId, _label, _jpegBlob, _reset = false) {
    await this.ensureReady();
    this._requireParentAuth();
    throw new ApiError(400, "Offline mode does not support expression calibration.");
  }

  async deleteExpressionSamples(profileId, _label = null) {
    await this.ensureReady();
    this._requireParentAuth();
    return {
      deleted: true,
      profile_id: String(profileId),
      remaining_counts: {},
    };
  }

  getExportUrl(format = "json", lang = null) {
    const suffix = lang ? `&lang=${encodeURIComponent(String(lang))}` : "";
    return `#export-${String(format || "json")}${suffix}`;
  }

  // ---- Offline-Only Methods ----
  async exportReportData(format = "json", lang = null) {
    await this.ensureReady();
    this._requireParentAuth();
    const now = this._now();
    const fmt = format === "csv" ? "csv" : "json";

    const curriculum = this.packStore.getCurriculumGraph() || { stages: [] };
    const stageTitlesMap = new Map();
    const stageTitlesEnMap = new Map();
    for (const stg of curriculum.stages || []) {
      if (stg && stg.stage_id) {
        if (stg.title_zh) stageTitlesMap.set(String(stg.stage_id), String(stg.title_zh));
        if (stg.title_en) stageTitlesEnMap.set(String(stg.stage_id), String(stg.title_en));
      }
    }

    const localeManifest = await this._getLocaleManifest();
    const langMap = getLanguageRegistry(localeManifest);
    const settingsMap = await this._getSettingsMap();
    const globalPrefs = resolveGlobalDisplayPrefs(settingsMap, localeManifest);
    const activeLang = lang ? String(lang) : globalPrefs.ui_language || "";
    const langMeta = langMap.get(activeLang);
    const preferEn = Boolean(langMeta && langMeta.hide_zh_hints);

    const rawProfiles = await this.storage.getAll("profiles");
    rawProfiles.sort((a, b) => String(a.profile_id).localeCompare(String(b.profile_id)));
    const profiles = rawProfiles.map((r) => ({
      profile_id: String(r.profile_id),
      display_name: String(r.display_name),
      theme_color: String(r.theme_color || "#3B82F6"),
      partner_id: String(r.partner_id || "patrol_blue"),
      avatar_style: r.avatar_style || "default_partner",
      unlocked_parts: parseUnlockedParts(r),
      equipped_parts: parseEquippedParts(r),
    }));

    const stageProgress = (await this.storage.getAll("stage_progress"))
      .map((r) => {
        const sid = String(r.stage_id);
        const tZh = stageTitlesMap.get(sid) ?? null;
        const tEn = stageTitlesEnMap.get(sid) ?? null;
        let resolvedTitle = null;
        if (tZh !== null || tEn !== null) {
          if (preferEn) {
            resolvedTitle = tEn || tZh || sid;
          } else if (activeLang && tZh && tEn) {
            resolvedTitle = `${tZh} (${tEn})`;
          } else {
            resolvedTitle = tZh || tEn || sid;
          }
        }
        const entry = {
          profile_id: String(r.profile_id),
          stage_id: sid,
          status: String(r.status),
          stars: Number(r.stars || 0),
          independent_rate: Number(r.independent_rate || 0),
          cleared_at: r.cleared_at ?? null,
          updated_at: Number(r.updated_at || 0),
        };
        if (tZh !== null) entry.title_zh = tZh;
        if (tEn !== null) entry.title_en = tEn;
        if (resolvedTitle !== null) entry.stage_title = resolvedTitle;
        return entry;
      })
      .sort((a, b) =>
        `${a.profile_id}:${a.stage_id}`.localeCompare(`${b.profile_id}:${b.stage_id}`)
      );

    const allSettings = await this.storage.getAll("parent_settings");
    const dailyUsageLedger = [];
    const safeSettings = {};
    for (const entry of allSettings) {
      const k = String(entry?.key || "");
      if (k.startsWith("__ledger:") && entry.value && typeof entry.value === "object") {
        const l = entry.value;
        dailyUsageLedger.push({
          profile_id: String(l.profile_id),
          local_date: String(l.local_date),
          turn_index: Number(l.turn_index || 0),
          active_seconds_used: Number(l.active_seconds_used || 0),
          wall_seconds_used: Number(l.wall_seconds_used || 0),
          turn_active_seconds: Number(l.turn_active_seconds || 0),
          locker_visits_this_turn: Number(l.locker_visits_this_turn || 0),
          status: String(l.status || "active"),
        });
      } else if (
        k !== "pin_hash_sha256" &&
        k !== "recovery_code_hash_sha256" &&
        !k.startsWith("__")
      ) {
        safeSettings[k] = deepClone(entry.value);
      }
    }
    dailyUsageLedger.sort((a, b) =>
      b.local_date !== a.local_date
        ? b.local_date.localeCompare(a.local_date)
        : a.profile_id.localeCompare(b.profile_id)
    );

    const telRows = (await this.storage.getAll("telemetry_events"))
      .sort((a, b) => Number(b.ts_ms || 0) - Number(a.ts_ms || 0))
      .slice(0, 5000)
      .map((r) => ({
        event_uuid: String(r.event_uuid),
        ts_ms: Number(r.ts_ms || 0),
        profile_id: r.profile_id ?? null,
        content_version: String(r.content_version || ""),
        stage_id: r.stage_id ?? null,
        slot_id: r.slot_id ?? null,
        variant_id: r.variant_id ?? null,
        event_type: String(r.event_type),
        payload: r.payload && typeof r.payload === "object" ? deepClone(r.payload) : {},
      }));

    if (fmt === "csv") {
      const lines = [
        [
          "record_type",
          "profile_id",
          "date_or_stage",
          "status",
          "metric_1",
          "metric_2",
          "details",
        ]
          .map(csvCell)
          .join(","),
      ];
      for (const sp of stageProgress) {
        lines.push(
          [
            "stage_progress",
            sp.profile_id,
            sp.stage_id,
            sp.status,
            sp.stars,
            sp.independent_rate,
            sp.stage_title || "",
          ]
            .map(csvCell)
            .join(",")
        );
      }
      for (const dl of dailyUsageLedger) {
        lines.push(
          [
            "daily_usage",
            dl.profile_id,
            dl.local_date,
            dl.status,
            dl.active_seconds_used,
            dl.wall_seconds_used,
            `turn=${dl.turn_index}`,
          ]
            .map(csvCell)
            .join(",")
        );
      }
      for (const ev of telRows) {
        lines.push(
          [
            `telemetry:${ev.event_type}`,
            ev.profile_id || "",
            ev.stage_id || "",
            ev.content_version,
            ev.ts_ms,
            ev.variant_id || "",
            JSON.stringify(ev.payload),
          ]
            .map(csvCell)
            .join(",")
        );
      }
      return {
        filename: "meow_quest_report.csv",
        mimeType: "text/csv;charset=utf-8",
        content: `${lines.join("\n")}\n`,
      };
    }

    const report = {
      exported_at: now,
      redacted: true,
      profiles,
      stage_progress: stageProgress,
      daily_usage_ledger: dailyUsageLedger,
      parent_settings: safeSettings,
      telemetry_events: telRows,
    };
    if (activeLang) {
      report.locale = activeLang;
    }
    return {
      filename: "meow_quest_report.json",
      mimeType: "application/json;charset=utf-8",
      content: JSON.stringify(report, null, 2),
    };
  }

  async exportBackup() {
    await this.ensureReady();
    this._requireParentAuth();
    return this.storage.exportBackupJson({ mode: this.config.mode });
  }

  async importBackup(payload) {
    await this.ensureReady();
    this._requireParentAuth();
    try {
      await this.storage.importBackupJson(payload);
    } catch (err) {
      throw new ApiError(400, err?.message || "備份檔格式錯誤，無法還原。");
    }
    this._sessions.clear();
    this._activeSessionId = null;
    return { imported: true };
  }

  async resetDemo() {
    await this.ensureReady();
    if (this.config.mode !== "demo") {
      throw new ApiError(403, "僅示範模式支援重置體驗資料。");
    }
    const seedData = await this._loadDemoSeedPayload();
    await this.storage.resetDemoData(seedData);
    this._sessions.clear();
    this._activeSessionId = null;
    return { reset: true };
  }

  async createStarterProfile() {
    await this.ensureReady();
    const existing = await this.storage.getAllByIndex("profiles", "by_active", 1);
    if (existing.length > 0) {
      return existing[0];
    }
    const worldManifest = this.packStore.getWorldManifest() || {};
    const validPartners = Object.keys(normalizeCharactersMap(worldManifest.characters));
    const partnerId = validPartners.includes("captain_milo")
      ? "captain_milo"
      : validPartners[0] || "patrol_blue";
    const now = this._now();
    const starter = {
      profile_id: "starter_1",
      display_name: "冒險小隊長",
      display_name_en: "Adventure Captain",
      theme_color: "#FF8C42",
      partner_id: partnerId,
      avatar_style: "default_partner",
      avatar_url: null,
      avatar_anchor: null,
      equipped_parts: {},
      unlocked_parts: [],
      is_active: 1,
      sort_order: 0,
      show_zhuyin_override: "inherit",
      zh_speech_mode_override: "inherit",
      ui_language_override: "inherit",
      voice_locale_override: "inherit",
      created_at: now,
    };
    await this.storage.put("profiles", starter);
    return starter;
  }

  async getPrecacheGroups() {
    await this.ensureReady();
    const url = `${this.config.assetBase}/precache_manifest.json`;
    const parsed = await this._fetchJsonOptional(url);
    return Array.isArray(parsed?.groups) ? parsed.groups : [];
  }
}
