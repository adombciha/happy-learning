/**
 * Meow Quest — Unified Dual-Axis Locale Preferences, Mirroring, and Storage Ownership
 *
 * Pure ES module with zero top-level window, document, or localStorage access on import
 * (safe in Node.js ESM unit tests as well as browser contexts).
 */

export const DEMO_LANGUAGE_STORAGE_KEY = "mq_ui_language_override";
export const DEMO_VOICE_STORAGE_KEY = "mq_voice_locale_override";
export const PARENT_LANGUAGE_STORAGE_KEY = "mq_parent_ui_language";

const VALID_ZH_SPEECH_MODES = new Set(["off", "on_tap", "auto"]);
const VALID_ZHUYIN_OVERRIDES = new Set(["inherit", "on", "off"]);

export const FALLBACK_LANGUAGE_META = Object.freeze({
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

export const FALLBACK_VOICE_META = Object.freeze({
  code: "en-US",
  label: "English voice",
  short_label: "EN",
  primary_audio_locale: "en-US",
  secondary_audio_locale: null,
  secondary_trigger: "none",
  fallback_audio_locale: "en-US",
  is_default: true,
});

export const BUILTIN_FALLBACK_MANIFEST = Object.freeze({
  schema_version: 1,
  default_language: "zh-TW-bpmf",
  default_voice: "en-US",
  languages: [
    FALLBACK_LANGUAGE_META,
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
    FALLBACK_VOICE_META,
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

export class LocaleValidationError extends Error {
  constructor(status, detail) {
    super(detail);
    this.name = "LocaleValidationError";
    this.status = status;
    this.detail = detail;
  }
}

export function safeLocalGet(key) {
  try {
    return globalThis.localStorage?.getItem(key) || null;
  } catch (_) {
    return null;
  }
}

export function safeLocalSet(key, value) {
  try {
    if (value === null || value === undefined) {
      globalThis.localStorage?.removeItem(key);
    } else {
      globalThis.localStorage?.setItem(key, String(value));
    }
  } catch (_) {}
}

export function readDemoLocaleOverrides() {
  return {
    language: safeLocalGet(DEMO_LANGUAGE_STORAGE_KEY),
    voice: safeLocalGet(DEMO_VOICE_STORAGE_KEY),
  };
}

export function writeDemoLanguageOverride(code) {
  safeLocalSet(DEMO_LANGUAGE_STORAGE_KEY, code);
}

export function writeDemoVoiceOverride(code) {
  safeLocalSet(DEMO_VOICE_STORAGE_KEY, code);
}

export function clearDemoLocaleOverrides() {
  safeLocalSet(DEMO_LANGUAGE_STORAGE_KEY, null);
  safeLocalSet(DEMO_VOICE_STORAGE_KEY, null);
}

export function readParentLanguageOverride() {
  return safeLocalGet(PARENT_LANGUAGE_STORAGE_KEY);
}

export function writeParentLanguageOverride(code) {
  safeLocalSet(PARENT_LANGUAGE_STORAGE_KEY, code);
}

export function clearParentLanguageOverride() {
  safeLocalSet(PARENT_LANGUAGE_STORAGE_KEY, null);
}

export function getLanguageRegistry(manifest = BUILTIN_FALLBACK_MANIFEST) {
  const map = new Map();
  for (const entry of manifest?.languages || []) {
    if (entry && typeof entry === "object" && typeof entry.code === "string") {
      map.set(entry.code, entry);
    }
  }
  return map;
}

export function getVoiceRegistry(manifest = BUILTIN_FALLBACK_MANIFEST) {
  const map = new Map();
  for (const entry of manifest?.voices || []) {
    if (entry && typeof entry === "object" && typeof entry.code === "string") {
      map.set(entry.code, entry);
    }
  }
  return map;
}

export function languageFromLegacyZhuyin(showZhuyin, manifest = BUILTIN_FALLBACK_MANIFEST) {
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
  return String(manifest?.default_language || FALLBACK_LANGUAGE_META.code);
}

export function voiceFromLegacySpeech(zhSpeechMode, manifest = BUILTIN_FALLBACK_MANIFEST) {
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
  return String(manifest?.default_voice || FALLBACK_VOICE_META.code);
}

export function legacyZhuyinFromLanguage(uiLanguage, manifest = BUILTIN_FALLBACK_MANIFEST) {
  const entry = getLanguageRegistry(manifest).get(uiLanguage);
  if (entry) {
    return Boolean(entry.show_zhuyin);
  }
  return true;
}

export function legacySpeechFromVoice(voiceLocale, manifest = BUILTIN_FALLBACK_MANIFEST) {
  const entry = getVoiceRegistry(manifest).get(voiceLocale);
  if (entry) {
    const trigger = String(entry.secondary_trigger || "none");
    if (trigger === "on_tap" || trigger === "auto") {
      return trigger;
    }
  }
  return "off";
}

function readSettingValue(settingsMapOrObj, key) {
  if (!settingsMapOrObj) return { has: false, value: undefined };
  if (settingsMapOrObj instanceof Map) {
    return {
      has: settingsMapOrObj.has(key),
      value: settingsMapOrObj.get(key),
    };
  }
  if (typeof settingsMapOrObj === "object") {
    const has = Object.prototype.hasOwnProperty.call(settingsMapOrObj, key);
    return { has, value: has ? settingsMapOrObj[key] : undefined };
  }
  return { has: false, value: undefined };
}

export function resolveGlobalDisplayPrefs(settingsMapOrObj, manifest = BUILTIN_FALLBACK_MANIFEST) {
  const resolvedManifest = manifest || BUILTIN_FALLBACK_MANIFEST;
  const langMap = getLanguageRegistry(resolvedManifest);
  const voiceMap = getVoiceRegistry(resolvedManifest);

  let hasUiLang = false;
  let hasVoice = false;
  let globalUiLang = String(resolvedManifest.default_language || FALLBACK_LANGUAGE_META.code);
  let globalVoice = String(resolvedManifest.default_voice || FALLBACK_VOICE_META.code);
  let legacyZhuyin = true;
  let legacySpeech = "off";

  const showZhuyinEntry = readSettingValue(settingsMapOrObj, "show_zhuyin");
  if (
    showZhuyinEntry.has &&
    showZhuyinEntry.value !== null &&
    showZhuyinEntry.value !== undefined
  ) {
    legacyZhuyin = Boolean(showZhuyinEntry.value);
  }
  const rawSpeech = readSettingValue(settingsMapOrObj, "zh_speech_mode").value;
  if (typeof rawSpeech === "string" && VALID_ZH_SPEECH_MODES.has(rawSpeech)) {
    legacySpeech = rawSpeech;
  }

  const rawLang = readSettingValue(settingsMapOrObj, "ui_language").value;
  if (typeof rawLang === "string" && langMap.has(rawLang)) {
    globalUiLang = rawLang;
    hasUiLang = true;
  } else if (
    showZhuyinEntry.has &&
    showZhuyinEntry.value !== null &&
    showZhuyinEntry.value !== undefined
  ) {
    globalUiLang = languageFromLegacyZhuyin(legacyZhuyin, resolvedManifest);
  }

  const rawVoice = readSettingValue(settingsMapOrObj, "voice_locale").value;
  if (typeof rawVoice === "string" && voiceMap.has(rawVoice)) {
    globalVoice = rawVoice;
    hasVoice = true;
  } else if (typeof rawSpeech === "string" && VALID_ZH_SPEECH_MODES.has(rawSpeech)) {
    globalVoice = voiceFromLegacySpeech(legacySpeech, resolvedManifest);
  }

  if (hasUiLang) {
    legacyZhuyin = legacyZhuyinFromLanguage(globalUiLang, resolvedManifest);
  }
  if (hasVoice) {
    legacySpeech = legacySpeechFromVoice(globalVoice, resolvedManifest);
  }

  return {
    ui_language: globalUiLang,
    voice_locale: globalVoice,
    show_zhuyin: legacyZhuyin,
    zh_speech_mode: legacySpeech,
  };
}

export function decodeProfileOverrides(profile, manifest = BUILTIN_FALLBACK_MANIFEST) {
  const resolvedManifest = manifest || BUILTIN_FALLBACK_MANIFEST;
  const langMap = getLanguageRegistry(resolvedManifest);
  const voiceMap = getVoiceRegistry(resolvedManifest);

  let legacyZhuyinOvr = "inherit";
  if (VALID_ZHUYIN_OVERRIDES.has(profile?.show_zhuyin_override)) {
    legacyZhuyinOvr = profile.show_zhuyin_override;
  } else if (profile?.show_zhuyin !== undefined && profile?.show_zhuyin !== null) {
    legacyZhuyinOvr =
      profile.show_zhuyin === true || Number(profile.show_zhuyin) === 1 ? "on" : "off";
  }

  let legacySpeechOvr = "inherit";
  if (
    profile?.zh_speech_mode_override === "inherit" ||
    VALID_ZH_SPEECH_MODES.has(profile?.zh_speech_mode_override)
  ) {
    legacySpeechOvr = profile.zh_speech_mode_override;
  } else if (
    typeof profile?.zh_speech_mode === "string" &&
    VALID_ZH_SPEECH_MODES.has(profile.zh_speech_mode)
  ) {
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
    zhuyinOvr = legacyZhuyinFromLanguage(rawUiLang, resolvedManifest) ? "on" : "off";
  } else if (legacyZhuyinOvr !== "inherit" && profile?.ui_language_override !== "inherit") {
    uiLangOvr = languageFromLegacyZhuyin(legacyZhuyinOvr === "on", resolvedManifest);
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
    speechOvr = legacySpeechFromVoice(rawVoice, resolvedManifest);
  } else if (legacySpeechOvr !== "inherit" && profile?.voice_locale_override !== "inherit") {
    voiceOvr = voiceFromLegacySpeech(legacySpeechOvr, resolvedManifest);
    speechOvr = legacySpeechOvr;
  }

  return {
    ui_language_override: uiLangOvr,
    voice_locale_override: voiceOvr,
    show_zhuyin_override: zhuyinOvr,
    zh_speech_mode_override: speechOvr,
  };
}

export function resolveEffectiveDisplayPrefs(
  profile,
  settingsMapOrObj,
  manifest = BUILTIN_FALLBACK_MANIFEST
) {
  const resolvedManifest = manifest || BUILTIN_FALLBACK_MANIFEST;
  const globalPrefs = resolveGlobalDisplayPrefs(settingsMapOrObj, resolvedManifest);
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

export function mirrorGlobalLocaleSettings(patch, manifest = BUILTIN_FALLBACK_MANIFEST) {
  const resolvedManifest = manifest || BUILTIN_FALLBACK_MANIFEST;
  const body = patch && typeof patch === "object" ? patch : {};
  const langMap = getLanguageRegistry(resolvedManifest);
  const voiceMap = getVoiceRegistry(resolvedManifest);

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
    throw new LocaleValidationError(422, `Unknown ui_language '${body.ui_language}'.`);
  }
  if (hasVoice && !voiceMap.has(String(body.voice_locale))) {
    throw new LocaleValidationError(422, `Unknown voice_locale '${body.voice_locale}'.`);
  }
  if (hasSpeech && !VALID_ZH_SPEECH_MODES.has(String(body.zh_speech_mode))) {
    throw new LocaleValidationError(422, `Unknown zh_speech_mode '${body.zh_speech_mode}'.`);
  }

  const updates = {};
  if (hasUiLang) {
    const validLang = String(body.ui_language);
    updates.ui_language = validLang;
    if (!hasZhuyin) {
      updates.show_zhuyin = legacyZhuyinFromLanguage(validLang, resolvedManifest);
    }
  }
  if (hasZhuyin) {
    const boolZhuyin = Boolean(body.show_zhuyin);
    updates.show_zhuyin = boolZhuyin;
    if (!hasUiLang) {
      updates.ui_language = languageFromLegacyZhuyin(boolZhuyin, resolvedManifest);
    }
  }

  if (hasVoice) {
    const validVoice = String(body.voice_locale);
    updates.voice_locale = validVoice;
    if (!hasSpeech) {
      updates.zh_speech_mode = legacySpeechFromVoice(validVoice, resolvedManifest);
    }
  }
  if (hasSpeech) {
    const validSpeech = String(body.zh_speech_mode);
    updates.zh_speech_mode = validSpeech;
    if (!hasVoice) {
      updates.voice_locale = voiceFromLegacySpeech(validSpeech, resolvedManifest);
    }
  }

  return updates;
}

export function mirrorProfileLocaleOverrides(
  payload,
  existingOverrides = null,
  manifest = BUILTIN_FALLBACK_MANIFEST
) {
  const resolvedManifest = manifest || BUILTIN_FALLBACK_MANIFEST;
  const req = payload && typeof payload === "object" ? payload : {};
  const langMap = getLanguageRegistry(resolvedManifest);
  const voiceMap = getVoiceRegistry(resolvedManifest);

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

  if (
    hasUiLang &&
    req.ui_language_override !== "inherit" &&
    !langMap.has(String(req.ui_language_override))
  ) {
    throw new LocaleValidationError(422, `Unknown ui_language '${req.ui_language_override}'.`);
  }
  if (
    hasVoice &&
    req.voice_locale_override !== "inherit" &&
    !voiceMap.has(String(req.voice_locale_override))
  ) {
    throw new LocaleValidationError(422, `Unknown voice_locale '${req.voice_locale_override}'.`);
  }

  let uiLangOvr = existingOverrides?.ui_language_override || "inherit";
  let showZhuyinOvr = existingOverrides?.show_zhuyin_override || "inherit";
  const explicitNonInheritZhuyin = hasZhuyin && req.show_zhuyin_override !== "inherit";
  if (hasUiLang && (!explicitNonInheritZhuyin || req.ui_language_override !== "inherit")) {
    uiLangOvr = String(req.ui_language_override);
    if (explicitNonInheritZhuyin) {
      showZhuyinOvr = String(req.show_zhuyin_override);
    } else {
      showZhuyinOvr =
        uiLangOvr === "inherit"
          ? "inherit"
          : legacyZhuyinFromLanguage(uiLangOvr, resolvedManifest)
            ? "on"
            : "off";
    }
  } else if (hasZhuyin && VALID_ZHUYIN_OVERRIDES.has(req.show_zhuyin_override)) {
    showZhuyinOvr = String(req.show_zhuyin_override);
    uiLangOvr =
      showZhuyinOvr === "inherit"
        ? "inherit"
        : languageFromLegacyZhuyin(showZhuyinOvr === "on", resolvedManifest);
  }

  let voiceOvr = existingOverrides?.voice_locale_override || "inherit";
  let zhSpeechOvr = existingOverrides?.zh_speech_mode_override || "inherit";
  const explicitNonInheritSpeech =
    hasSpeech && VALID_ZH_SPEECH_MODES.has(req.zh_speech_mode_override);
  if (hasVoice && (!explicitNonInheritSpeech || req.voice_locale_override !== "inherit")) {
    voiceOvr = String(req.voice_locale_override);
    if (explicitNonInheritSpeech) {
      zhSpeechOvr = String(req.zh_speech_mode_override);
    } else {
      zhSpeechOvr =
        voiceOvr === "inherit"
          ? "inherit"
          : legacySpeechFromVoice(voiceOvr, resolvedManifest);
    }
  } else if (
    hasSpeech &&
    (req.zh_speech_mode_override === "inherit" ||
      VALID_ZH_SPEECH_MODES.has(req.zh_speech_mode_override))
  ) {
    zhSpeechOvr = String(req.zh_speech_mode_override);
    voiceOvr =
      zhSpeechOvr === "inherit"
        ? "inherit"
        : voiceFromLegacySpeech(zhSpeechOvr, resolvedManifest);
  }

  return {
    ui_language_override: uiLangOvr,
    voice_locale_override: voiceOvr,
    show_zhuyin_override: showZhuyinOvr,
    zh_speech_mode_override: zhSpeechOvr,
  };
}

export function resolveWorkspaceDisplayPrefs({
  prefs = null,
  profile = null,
  isLoginScreen = false,
  isDemo = false,
  quickLang = null,
  quickVoice = null,
  manifest = BUILTIN_FALLBACK_MANIFEST,
} = {}) {
  const resolvedManifest = manifest || BUILTIN_FALLBACK_MANIFEST;
  const langMap = getLanguageRegistry(resolvedManifest);
  const voiceMap = getVoiceRegistry(resolvedManifest);
  const validLang = (code) => Boolean(code && langMap.has(code));
  const validVoice = (code) => Boolean(code && voiceMap.has(code));

  let nextLang = prefs?.ui_language || null;
  if (!nextLang && prefs && typeof prefs.show_zhuyin === "boolean") {
    nextLang = languageFromLegacyZhuyin(prefs.show_zhuyin, resolvedManifest);
  }
  let nextVoice = prefs?.voice_locale || null;
  if (!nextVoice && prefs && typeof prefs.zh_speech_mode === "string") {
    nextVoice = voiceFromLegacySpeech(prefs.zh_speech_mode, resolvedManifest);
  }

  if (isLoginScreen) {
    if (isDemo) {
      const stored = readDemoLocaleOverrides();
      if (validLang(stored.language)) nextLang = stored.language;
      if (validVoice(stored.voice)) nextVoice = stored.voice;
    } else {
      if (validLang(quickLang)) nextLang = quickLang;
      if (validVoice(quickVoice)) nextVoice = quickVoice;
    }
  } else if (isDemo) {
    const stored = readDemoLocaleOverrides();
    const profLangOv = profile?.ui_language_override ?? prefs?.ui_language_override ?? null;
    const profVoiceOv = profile?.voice_locale_override ?? prefs?.voice_locale_override ?? null;
    if (profLangOv == null && validLang(stored.language)) nextLang = stored.language;
    if (profVoiceOv == null && validVoice(stored.voice)) nextVoice = stored.voice;
  }

  const defaultLang =
    resolvedManifest.active_global_language && validLang(resolvedManifest.active_global_language)
      ? resolvedManifest.active_global_language
      : validLang(resolvedManifest.default_language)
        ? resolvedManifest.default_language
        : FALLBACK_LANGUAGE_META.code;
  const defaultVoice =
    resolvedManifest.active_global_voice && validVoice(resolvedManifest.active_global_voice)
      ? resolvedManifest.active_global_voice
      : validVoice(resolvedManifest.default_voice)
        ? resolvedManifest.default_voice
        : FALLBACK_VOICE_META.code;

  return {
    ui_language: validLang(nextLang) ? nextLang : defaultLang,
    voice_locale: validVoice(nextVoice) ? nextVoice : defaultVoice,
  };
}
