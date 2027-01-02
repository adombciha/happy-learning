/**
 * Meow Quest V1 — Media Controller (Web Audio + Camera Capture)
 *
 * Strict initialization order:
 *   1. getUserMedia({ video: { facingMode: 'user', width: { ideal: 480, max: 640 },
 *                      height: { ideal: 360, max: 480 }, frameRate: { ideal: 10, max: 15 } }, audio: false })
 *   2. await audioCtx.resume()
 *   3. if (navigator.audioSession) navigator.audioSession.type = 'playback'
 */

import { MAX_BINARY_BYTES } from "./api_client.js";
import { packAssetUrl, worldAssetUrl } from "./asset_urls.js";

/**
 * Resolve an audio file entry for an assetId and targetAudioLocale.
 * Checks future multi-locale audioManifest.locales[targetAudioLocale] first,
 * then falls back to legacy audioManifest.files (en-US) / audioManifest.zh_files (cmn-TW).
 */
export function resolveAudioFile(assetId, targetAudioLocale, audioManifest) {
  if (!assetId || !targetAudioLocale || !audioManifest || typeof audioManifest !== "object") {
    return null;
  }
  const localeMap = audioManifest.locales?.[targetAudioLocale];
  if (localeMap && typeof localeMap === "object" && localeMap[assetId]) {
    return { locale: targetAudioLocale, entry: localeMap[assetId] };
  }
  if (targetAudioLocale === "en-US") {
    const legacyEn = audioManifest.files?.[assetId] || audioManifest.assets?.[assetId];
    if (legacyEn) {
      return { locale: "en-US", entry: legacyEn };
    }
  }
  if (targetAudioLocale === "cmn-TW") {
    const legacyZh = audioManifest.zh_files?.[assetId];
    if (legacyZh) {
      return { locale: "cmn-TW", entry: legacyZh };
    }
  }
  return null;
}

/**
 * Pure playback-routing planner implementing the v0.23.0 cross-axis (language x voice) matrix.
 */
export function resolveCuePlaybackPlan({
  cue = null,
  voiceMeta = null,
  langMeta = null,
  interactionType = null,
  variantId = null,
  isClosure = false,
  audioManifest = null,
} = {}) {
  const voice = voiceMeta || {};
  const lang = langMeta || {};
  const assetId = cue?.audio?.asset_id || null;

  // Row 7: voice === "off" (primary_audio_locale === null)
  if (!voice.primary_audio_locale) {
    return {
      primaryKey: null,
      primaryLocale: null,
      secondaryKey: null,
      secondaryLocale: null,
      secondaryTrigger: "none",
      preloadEn: false,
      preloadZh: false,
    };
  }

  // Rows 1 & 2: english_quest_v1 target audio is ALWAYS locked to en-US
  if (interactionType === "english_quest_v1") {
    const hasSecondary =
      (voice.secondary_trigger === "on_tap" || voice.secondary_trigger === "auto") &&
      Boolean(voice.secondary_audio_locale);
    const secondaryLocale = hasSecondary ? voice.secondary_audio_locale : null;
    return {
      primaryKey: assetId,
      primaryLocale: "en-US",
      secondaryKey: hasSecondary ? assetId : null,
      secondaryLocale,
      secondaryTrigger: hasSecondary ? voice.secondary_trigger : "none",
      preloadEn: true,
      preloadZh: secondaryLocale === "cmn-TW",
    };
  }

  // Rows 3-6: chinese_quest_v1 respects allow_zh_story_audio for zh_story_* / zh_evidence_*
  if (interactionType === "chinese_quest_v1") {
    const allowZhStoryAudio = lang.allow_zh_story_audio !== false;
    const storyOrEvidenceKey = variantId
      ? isClosure
        ? `zh_evidence_${variantId}`
        : `zh_story_${variantId}`
      : assetId;

    if (allowZhStoryAudio) {
      if (voice.primary_audio_locale === "cmn-TW") {
        let primaryLocale = "cmn-TW";
        let primaryKey = storyOrEvidenceKey;
        if (
          audioManifest &&
          primaryKey &&
          !resolveAudioFile(primaryKey, "cmn-TW", audioManifest) &&
          voice.fallback_audio_locale &&
          assetId &&
          resolveAudioFile(assetId, voice.fallback_audio_locale, audioManifest)
        ) {
          primaryLocale = voice.fallback_audio_locale;
          primaryKey = assetId;
        }
        return {
          primaryKey,
          primaryLocale,
          secondaryKey: null,
          secondaryLocale: null,
          secondaryTrigger: "none",
          preloadEn: voice.fallback_audio_locale === "en-US",
          preloadZh: true,
        };
      }

      const hasSecondary =
        (voice.secondary_trigger === "on_tap" || voice.secondary_trigger === "auto") &&
        Boolean(voice.secondary_audio_locale);
      const secondaryLocale = hasSecondary ? voice.secondary_audio_locale : null;
      return {
        primaryKey: assetId,
        primaryLocale: voice.primary_audio_locale,
        secondaryKey: hasSecondary ? storyOrEvidenceKey : null,
        secondaryLocale,
        secondaryTrigger: hasSecondary ? voice.secondary_trigger : "none",
        preloadEn:
          voice.primary_audio_locale === "en-US" || voice.fallback_audio_locale === "en-US",
        preloadZh: secondaryLocale === "cmn-TW",
      };
    }

    // allow_zh_story_audio === false (e.g. en-US reading story_lines_en):
    // Block BOTH zh_story_* and zh_evidence_*; cmn-TW plays short instruction prompt_cue only.
    if (voice.primary_audio_locale === "cmn-TW") {
      let primaryLocale = "cmn-TW";
      if (
        audioManifest &&
        assetId &&
        !resolveAudioFile(assetId, "cmn-TW", audioManifest) &&
        voice.fallback_audio_locale &&
        resolveAudioFile(assetId, voice.fallback_audio_locale, audioManifest)
      ) {
        primaryLocale = voice.fallback_audio_locale;
      }
      return {
        primaryKey: assetId,
        primaryLocale,
        secondaryKey: null,
        secondaryLocale: null,
        secondaryTrigger: "none",
        preloadEn: voice.fallback_audio_locale === "en-US",
        preloadZh: true,
      };
    }

    return {
      primaryKey: assetId,
      primaryLocale: voice.primary_audio_locale,
      secondaryKey: null,
      secondaryLocale: null,
      secondaryTrigger: "none",
      preloadEn:
        voice.primary_audio_locale === "en-US" || voice.fallback_audio_locale === "en-US",
      preloadZh: false,
    };
  }

  // All other interaction types (math, logic, eco_comic, clock, fraction, dispatch)
  let primaryLocale = voice.primary_audio_locale;
  if (
    audioManifest &&
    assetId &&
    !resolveAudioFile(assetId, primaryLocale, audioManifest) &&
    voice.fallback_audio_locale &&
    resolveAudioFile(assetId, voice.fallback_audio_locale, audioManifest)
  ) {
    primaryLocale = voice.fallback_audio_locale;
  }

  const hasSecondary =
    (voice.secondary_trigger === "on_tap" || voice.secondary_trigger === "auto") &&
    Boolean(voice.secondary_audio_locale);
  const secondaryLocale = hasSecondary ? voice.secondary_audio_locale : null;

  return {
    primaryKey: assetId,
    primaryLocale,
    secondaryKey: hasSecondary ? assetId : null,
    secondaryLocale,
    secondaryTrigger: hasSecondary ? voice.secondary_trigger : "none",
    preloadEn:
      primaryLocale === "en-US" || voice.fallback_audio_locale === "en-US",
    preloadZh: primaryLocale === "cmn-TW" || secondaryLocale === "cmn-TW",
  };
}

export class MediaController {
  constructor({ onHealthIssue = null } = {}) {
    this.onHealthIssue = onHealthIssue;
    this.audioCtx = null;
    this._stageBuffers = new Map(); // asset_id -> AudioBuffer (en-US / default)
    this._zhBuffers = new Map(); // zh_key -> AudioBuffer (cmn-TW)
    this._localeBuffers = new Map(); // audioLocale -> Map(key -> AudioBuffer)
    this._sfxBuffers = new Map(); // sfx_id -> AudioBuffer
    this._sfxVolumes = new Map(); // sfx_id -> number (0..1)
    this._activeSource = null;
    this._activeSubtitleTimer = null;

    this.mediaStream = null;
    this._videoEl = null;
    this._canvasEl = null;
    this._captureInFlight = false;
    this._silentAudioFallbackPlayed = false;
    this._stagePreloadAbort = null;
    this._sfxPreloadAbort = null;
  }

  attachElements(videoEl, canvasEl) {
    this._videoEl = videoEl;
    this._canvasEl = canvasEl;
  }

  _isIosTouchDevice() {
    const ua = String(globalThis.navigator?.userAgent || "");
    return (
      /iPad|iPhone|iPod/.test(ua) ||
      (/Macintosh/.test(ua) && Number(globalThis.navigator?.maxTouchPoints || 0) > 1)
    );
  }

  async _ensureAudioContext({ unlockAudio = false } = {}) {
    if (!this.audioCtx) {
      const Ctx = globalThis.AudioContext || globalThis.webkitAudioContext;
      if (Ctx) {
        this.audioCtx = new Ctx();
      }
    }
    if (
      unlockAudio &&
      this._isIosTouchDevice() &&
      this.audioCtx &&
      this.audioCtx.state === "suspended" &&
      typeof this.audioCtx.resume === "function"
    ) {
      try {
        const p = this.audioCtx.resume();
        if (p && typeof p.catch === "function") {
          p.catch(() => {});
        }
      } catch (err) {
        this._reportIssue("audio_resume_failed", { message: err?.message || String(err) });
      }
    }
  }

  _configureAudioSession() {
    try {
      if (globalThis.navigator && "audioSession" in globalThis.navigator && globalThis.navigator.audioSession) {
        globalThis.navigator.audioSession.type = "playback";
        return;
      }
    } catch (_) {}

    // iOS/iPadOS Safari fallback when navigator.audioSession is unavailable
    if (!this._silentAudioFallbackPlayed && this._isIosTouchDevice()) {
      this._silentAudioFallbackPlayed = true;
      try {
        const el = document.createElement("audio");
        el.setAttribute("playsinline", "");
        el.muted = true;
        // Tiny valid silent WAV data URI
        el.src = "data:audio/wav;base64,UklGRigAAABXQVZFZm10IBIAAAABAAEARKwAAIhYAQACABAAAABkYXRhAgAAAAEA";
        const p = el.play();
        if (p && typeof p.catch === "function") {
          p.catch(() => {});
        }
      } catch (_) {}
    }
  }

  /**
   * Strict init order: getUserMedia (if camera enabled) -> AudioContext.resume() -> audioSession.
   */
  async initMedia({ useCamera = false } = {}) {
    if (useCamera && navigator.mediaDevices && typeof navigator.mediaDevices.getUserMedia === "function") {
      if (!this.mediaStream) {
        try {
          this.mediaStream = await navigator.mediaDevices.getUserMedia({
            video: {
              facingMode: "user",
              width: { ideal: 480, max: 640 },
              height: { ideal: 360, max: 480 },
              frameRate: { ideal: 10, max: 15 },
            },
            audio: false,
          });
          if (this._videoEl) {
            this._videoEl.srcObject = this.mediaStream;
            await this._videoEl.play().catch(() => {});
          }
        } catch (err) {
          this._reportIssue("camera_init_failed", {
            name: err?.name || "Error",
            message: err?.message || String(err),
          });
          this.mediaStream = null;
        }
      }
    }

    await this._ensureAudioContext({ unlockAudio: true });
    this._configureAudioSession();
  }

  stopCamera() {
    if (this.mediaStream) {
      for (const track of this.mediaStream.getTracks()) {
        try {
          track.stop();
        } catch (_) {}
      }
      this.mediaStream = null;
    }
    if (this._videoEl) {
      this._videoEl.srcObject = null;
    }
  }

  /**
   * Capture a single unmirrored JPEG frame <= 100 KB using a reused canvas with in_flight mutex.
   */
  async captureJpegFrame({ targetVideoEl = null, maxDim = 480 } = {}) {
    const video = targetVideoEl || this._videoEl;
    if (!video || !this._canvasEl || !video.srcObject || video.readyState < 2) {
      return null;
    }
    if (this._captureInFlight) {
      return null;
    }
    this._captureInFlight = true;
    try {
      const vw = video.videoWidth || 480;
      const vh = video.videoHeight || 360;
      const scale = Math.min(1, maxDim / Math.max(vw, vh));
      const w = Math.max(1, Math.round(vw * scale));
      const h = Math.max(1, Math.round(vh * scale));

      this._canvasEl.width = w;
      this._canvasEl.height = h;
      const ctx = this._canvasEl.getContext("2d");
      if (!ctx) return null;
      // Always unmirrored drawImage for backend ML
      ctx.drawImage(video, 0, 0, w, h);

      for (const quality of [0.78, 0.6, 0.45, 0.32]) {
        const blob = await new Promise((resolve) =>
          this._canvasEl.toBlob((b) => resolve(b), "image/jpeg", quality)
        );
        if (blob && blob.size <= MAX_BINARY_BYTES) {
          return blob;
        }
      }
      return null;
    } finally {
      this._captureInFlight = false;
    }
  }

  /**
   * Collect audio assetIds and cmn-TW zhKeys from a stage/variant payload object.
   */
  _extractCuesFromStageData(stageData) {
    const assetIds = [];
    const zhKeys = [];
    if (!stageData || typeof stageData !== "object") {
      return { assetIds, zhKeys };
    }

    const pushCue = (cue) => {
      if (cue?.audio?.asset_id) {
        assetIds.push(cue.audio.asset_id);
        zhKeys.push(cue.audio.asset_id);
      }
    };

    const visitVariant = (v) => {
      if (!v || typeof v !== "object") return;
      for (const p of v.story_panels || []) {
        pushCue(p?.cue);
      }
      pushCue(v.payload?.prompt_cue);
      pushCue(v.payload?.question_cue);
      pushCue(v.payload?.closure_cue);
      for (const ob of v.payload?.onboarding_cues || []) {
        pushCue(ob);
      }
      for (const rc of v.payload?.rule_check_templates || []) {
        pushCue(rc?.prompt_cue);
      }
      if (v.interaction_type === "chinese_quest_v1" && v.variant_id) {
        zhKeys.push(`zh_story_${v.variant_id}`);
        zhKeys.push(`zh_evidence_${v.variant_id}`);
      }
    };

    pushCue(stageData.dispatch_cue);
    pushCue(stageData.victory_cue);
    for (const slot of stageData.slots || []) {
      if (!slot || typeof slot !== "object") continue;
      if (slot.variant) {
        visitVariant(slot.variant);
      } else {
        visitVariant(slot);
      }
    }
    if (stageData.variant) {
      visitVariant(stageData.variant);
    }
    if (stageData.payload || stageData.story_panels) {
      visitVariant(stageData);
    }
    return { assetIds, zhKeys };
  }

  /**
   * Preload and decode stage .m4a AudioBuffers (and optional cmn-TW / locale buffers);
   * clears previous stage cache first.
   * Supports both:
   *   - preloadStageAudio(packVersion, audioManifest, assetIds = [], zhKeys = [], options = {})
   *   - preloadStageAudio(stageData, audioManifest, { packVersion, voiceMeta, langMeta, assetIds, zhKeys })
   * Respects voiceMeta (skips preload when voice === "off") and langMeta.allow_zh_story_audio.
   */
  async preloadStageAudio(
    packVersionOrStage,
    audioManifest,
    assetIdsOrOptions = [],
    zhKeysArg = [],
    optionsArg = {}
  ) {
    this.releaseStageAudio();
    if (!packVersionOrStage || !audioManifest) {
      return;
    }

    let packVersion = "";
    let enList = [];
    let rawZhList = [];
    let options = {};

    if (typeof packVersionOrStage === "object") {
      options =
        assetIdsOrOptions && !Array.isArray(assetIdsOrOptions) ? assetIdsOrOptions : {};
      packVersion = options.packVersion || packVersionOrStage.pack_version || "";
      const extracted = this._extractCuesFromStageData(packVersionOrStage);
      enList = Array.isArray(options.assetIds) ? options.assetIds : extracted.assetIds;
      rawZhList = Array.isArray(options.zhKeys) ? options.zhKeys : extracted.zhKeys;
    } else {
      packVersion = packVersionOrStage;
      enList = Array.isArray(assetIdsOrOptions) ? assetIdsOrOptions : [];
      rawZhList = Array.isArray(zhKeysArg) ? zhKeysArg : [];
      options = optionsArg && typeof optionsArg === "object" ? optionsArg : {};
    }

    if (!packVersion) {
      return;
    }

    const { voiceMeta = null, langMeta = null } = options;
    if (voiceMeta && !voiceMeta.primary_audio_locale) {
      return;
    }

    const allowZhStory = langMeta ? langMeta.allow_zh_story_audio !== false : true;
    const zhList = allowZhStory
      ? rawZhList
      : rawZhList.filter(
          (k) => !String(k).startsWith("zh_story_") && !String(k).startsWith("zh_evidence_")
        );

    const uniqueIds = [...new Set(enList.filter(Boolean))];
    const wantZh =
      !voiceMeta ||
      voiceMeta.primary_audio_locale === "cmn-TW" ||
      voiceMeta.secondary_audio_locale === "cmn-TW";
    const zhCandidates = wantZh
      ? [
          ...new Set([
            ...zhList.filter(Boolean),
            ...(voiceMeta?.primary_audio_locale === "cmn-TW" ? uniqueIds : []),
          ]),
        ]
      : [];

    const extraPrimaryLocale =
      voiceMeta?.primary_audio_locale &&
      voiceMeta.primary_audio_locale !== "en-US" &&
      voiceMeta.primary_audio_locale !== "cmn-TW"
        ? voiceMeta.primary_audio_locale
        : null;

    if (uniqueIds.length === 0 && zhCandidates.length === 0) {
      return;
    }
    await this._ensureAudioContext();
    if (!this.audioCtx) return;

    try {
      this._stagePreloadAbort?.abort();
    } catch (_) {}
    const controller = new AbortController();
    this._stagePreloadAbort = controller;

    const getLocaleMap = (loc) => {
      if (!this._localeBuffers.has(loc)) {
        this._localeBuffers.set(loc, new Map());
      }
      return this._localeBuffers.get(loc);
    };

    const decodeInto = async (targetMap, localeName, key, entry) => {
      if (!entry) return;
      const relPath =
        typeof entry === "string"
          ? entry
          : entry?.file || entry?.rel_path || entry?.path || `${key}.m4a`;
      const url = packAssetUrl(packVersion, relPath);
      try {
        const resp = await fetch(url, {
          credentials: "same-origin",
          signal: controller.signal,
        });
        if (!resp.ok) {
          throw new Error(`Audio fetch HTTP ${resp.status}`);
        }
        const arrBuf = await resp.arrayBuffer();
        if (controller.signal.aborted || !this.audioCtx) return;
        let timer = null;
        let decoded;
        try {
          decoded = await Promise.race([
            this.audioCtx.decodeAudioData(arrBuf),
            new Promise((_, reject) => {
              timer = setTimeout(() => reject(new Error("Audio decode timeout")), 1500);
            }),
          ]);
        } finally {
          if (timer !== null) clearTimeout(timer);
        }
        if (controller.signal.aborted || !this.audioCtx) return;
        targetMap.set(key, decoded);
        if (localeName) {
          getLocaleMap(localeName).set(key, decoded);
        }
      } catch (err) {
        if (err?.name === "AbortError" || controller.signal.aborted) return;
        this._reportIssue("audio_decode_fallback", {
          asset_id: key,
          url,
          message: err?.message || String(err),
        });
      }
    };

    const tasks = [];
    const needEn =
      !voiceMeta ||
      voiceMeta.primary_audio_locale === "en-US" ||
      voiceMeta.fallback_audio_locale === "en-US";
    if (needEn) {
      for (const assetId of uniqueIds) {
        const resolved = resolveAudioFile(assetId, "en-US", audioManifest);
        const fallbackEntry =
          resolved?.entry || audioManifest?.files?.[assetId] || audioManifest?.assets?.[assetId];
        if (fallbackEntry) {
          tasks.push(decodeInto(this._stageBuffers, "en-US", assetId, fallbackEntry));
        }
      }
    }

    if (wantZh) {
      for (const zk of zhCandidates) {
        const resolved = resolveAudioFile(zk, "cmn-TW", audioManifest);
        if (resolved?.entry) {
          tasks.push(decodeInto(this._zhBuffers, "cmn-TW", zk, resolved.entry));
        }
      }
    }

    if (extraPrimaryLocale) {
      const locMap = getLocaleMap(extraPrimaryLocale);
      for (const assetId of uniqueIds) {
        const resolved = resolveAudioFile(assetId, extraPrimaryLocale, audioManifest);
        if (resolved?.entry) {
          tasks.push(decodeInto(locMap, extraPrimaryLocale, assetId, resolved.entry));
        }
      }
    }

    await Promise.all(tasks);
  }

  hasZhAudio(zhKey) {
    return Boolean(zhKey && this._zhBuffers.has(zhKey));
  }

  _getBufferForLocale(key, audioLocale = "en-US") {
    if (!key) return null;
    if (audioLocale === "cmn-TW") {
      return this._zhBuffers.get(key) || this._localeBuffers.get("cmn-TW")?.get(key) || null;
    }
    if (audioLocale === "en-US") {
      return this._stageBuffers.get(key) || this._localeBuffers.get("en-US")?.get(key) || null;
    }
    return this._localeBuffers.get(audioLocale)?.get(key) || null;
  }

  releaseStageAudio() {
    try {
      this._stagePreloadAbort?.abort();
    } catch (_) {}
    this._stagePreloadAbort = null;
    this.stopCurrentCue();
    this._stageBuffers.clear();
    this._zhBuffers.clear();
    this._localeBuffers.clear();
  }

  releaseAll() {
    try {
      this._sfxPreloadAbort?.abort();
    } catch (_) {}
    this._sfxPreloadAbort = null;
    this.releaseStageAudio();
    this._sfxBuffers.clear();
    if (this.audioCtx && typeof this.audioCtx.close === "function") {
      try {
        const p = this.audioCtx.close();
        if (p && typeof p.catch === "function") p.catch(() => {});
      } catch (_) {}
      this.audioCtx = null;
    }
  }

  stopCurrentCue() {
    if (this._activeSubtitleTimer !== null) {
      clearTimeout(this._activeSubtitleTimer);
      this._activeSubtitleTimer = null;
    }
    if (this._activeSource) {
      try {
        this._activeSource.onended = null;
        this._activeSource.stop();
        this._activeSource.disconnect();
      } catch (_) {}
      this._activeSource = null;
    }
  }

  /**
   * Play an audio cue and fire onSubtitleReveal on AudioBufferSourceNode.onended
   * OR guaranteed fallback max(1200, durationMs + 300) ms.
   */
  async playCue(assetId, durationMs = 0, { onAudioStart = null, onSubtitleReveal = null } = {}) {
    this.stopCurrentCue();
    if (typeof onAudioStart === "function") {
      onAudioStart();
    }

    let revealed = false;
    const revealOnce = () => {
      if (revealed) return;
      revealed = true;
      if (this._activeSubtitleTimer !== null) {
        clearTimeout(this._activeSubtitleTimer);
        this._activeSubtitleTimer = null;
      }
      if (typeof onSubtitleReveal === "function") {
        onSubtitleReveal();
      }
    };

    const buffer = assetId ? this._stageBuffers.get(assetId) : null;
    const bufferDurationMs = buffer ? Math.round(buffer.duration * 1000) : 0;
    const effectiveDurationMs = Math.max(Number(durationMs) || 0, bufferDurationMs);
    const fallbackMs = Math.max(1200, effectiveDurationMs + 300);

    this._activeSubtitleTimer = setTimeout(revealOnce, fallbackMs);

    if (buffer && this.audioCtx) {
      try {
        if (
          this.audioCtx.state === "suspended" &&
          typeof this.audioCtx.resume === "function"
        ) {
          const res = this.audioCtx.resume();
          if (res && typeof res.catch === "function") res.catch(() => {});
        }
        const source = this.audioCtx.createBufferSource();
        source.buffer = buffer;
        source.connect(this.audioCtx.destination);
        source.onended = () => {
          if (this._activeSource === source) {
            this._activeSource = null;
          }
          revealOnce();
        };
        this._activeSource = source;
        source.start(0);
      } catch (err) {
        this._reportIssue("audio_playback_fallback", {
          asset_id: assetId,
          message: err?.message || String(err),
        });
      }
    }
  }

  /**
   * Play a preloaded cmn-TW Mandarin audio buffer by zhKey.
   */
  async playZhCue(zhKey, { onAudioStart = null, onEnded = null } = {}) {
    const buffer = zhKey ? this._zhBuffers.get(zhKey) : null;
    if (!buffer || !this.audioCtx) {
      if (typeof onEnded === "function") onEnded();
      return false;
    }
    this.stopCurrentCue();
    if (typeof onAudioStart === "function") {
      onAudioStart();
    }
    try {
      if (
        this.audioCtx.state === "suspended" &&
        typeof this.audioCtx.resume === "function"
      ) {
        const res = this.audioCtx.resume();
        if (res && typeof res.catch === "function") res.catch(() => {});
      }
      const source = this.audioCtx.createBufferSource();
      source.buffer = buffer;
      source.connect(this.audioCtx.destination);
      source.onended = () => {
        if (this._activeSource === source) {
          this._activeSource = null;
        }
        if (typeof onEnded === "function") onEnded();
      };
      this._activeSource = source;
      source.start(0);
      return true;
    } catch (err) {
      this._reportIssue("zh_audio_playback_fallback", {
        zh_key: zhKey,
        message: err?.message || String(err),
      });
      if (typeof onEnded === "function") onEnded();
      return false;
    }
  }

  /**
   * Play an English cue and optionally chain the paired cmn-TW Mandarin cue in auto mode.
   */
  async playCueWithOptionalZh(
    assetId,
    durationMs = 0,
    { zhKey = null, zhMode = "off", onAudioStart = null, onSubtitleReveal = null } = {}
  ) {
    const shouldChainZh = zhMode === "auto" && Boolean(zhKey && this._zhBuffers.has(zhKey));
    return this.playCue(assetId, durationMs, {
      onAudioStart,
      onSubtitleReveal: () => {
        if (typeof onSubtitleReveal === "function") {
          onSubtitleReveal();
        }
        if (shouldChainZh) {
          this.playZhCue(zhKey);
        }
      },
    });
  }

  /**
   * Play a preloaded buffer for a specific audio locale with guaranteed onSubtitleReveal timing.
   */
  async _playBuffer(buffer, assetId, durationMs = 0, { onAudioStart = null, onSubtitleReveal = null } = {}) {
    this.stopCurrentCue();
    if (typeof onAudioStart === "function") {
      onAudioStart();
    }

    let revealed = false;
    const revealOnce = () => {
      if (revealed) return;
      revealed = true;
      if (this._activeSubtitleTimer !== null) {
        clearTimeout(this._activeSubtitleTimer);
        this._activeSubtitleTimer = null;
      }
      if (typeof onSubtitleReveal === "function") {
        onSubtitleReveal();
      }
    };

    const bufferDurationMs = buffer ? Math.round(buffer.duration * 1000) : 0;
    const effectiveDurationMs = Math.max(Number(durationMs) || 0, bufferDurationMs);
    const fallbackMs = Math.max(1200, effectiveDurationMs + 300);

    this._activeSubtitleTimer = setTimeout(revealOnce, fallbackMs);

    if (buffer && this.audioCtx) {
      try {
        if (
          this.audioCtx.state === "suspended" &&
          typeof this.audioCtx.resume === "function"
        ) {
          const res = this.audioCtx.resume();
          if (res && typeof res.catch === "function") res.catch(() => {});
        }
        const source = this.audioCtx.createBufferSource();
        source.buffer = buffer;
        source.connect(this.audioCtx.destination);
        source.onended = () => {
          if (this._activeSource === source) {
            this._activeSource = null;
          }
          revealOnce();
        };
        this._activeSource = source;
        source.start(0);
      } catch (err) {
        this._reportIssue("audio_playback_fallback", {
          asset_id: assetId,
          message: err?.message || String(err),
        });
      }
    }
  }

  /**
   * Play a cue according to the dual-axis (language x voice) routing matrix.
   */
  async playCueForVoice(
    cue,
    voiceMeta,
    {
      langMeta = null,
      interactionType = null,
      variantId = null,
      isClosure = false,
      audioManifest = null,
      onAudioStart = null,
      onSubtitleReveal = null,
    } = {}
  ) {
    const plan = resolveCuePlaybackPlan({
      cue,
      voiceMeta,
      langMeta,
      interactionType,
      variantId,
      isClosure,
      audioManifest,
    });
    const durationMs = Number(cue?.audio?.duration_ms || 0);

    if (!plan.primaryKey || !plan.primaryLocale) {
      await this._playBuffer(null, null, durationMs, { onAudioStart, onSubtitleReveal });
      return plan;
    }

    let primaryBuf = this._getBufferForLocale(plan.primaryKey, plan.primaryLocale);
    if (!primaryBuf && voiceMeta?.fallback_audio_locale) {
      const fallbackKey = cue?.audio?.asset_id || plan.primaryKey;
      primaryBuf = this._getBufferForLocale(fallbackKey, voiceMeta.fallback_audio_locale);
    }

    const secondaryBuf =
      plan.secondaryTrigger === "auto" && plan.secondaryKey && plan.secondaryLocale
        ? this._getBufferForLocale(plan.secondaryKey, plan.secondaryLocale)
        : null;

    await this._playBuffer(primaryBuf, plan.primaryKey, durationMs, {
      onAudioStart,
      onSubtitleReveal: () => {
        if (typeof onSubtitleReveal === "function") {
          onSubtitleReveal();
        }
        if (secondaryBuf && plan.secondaryTrigger === "auto") {
          if (plan.secondaryLocale === "cmn-TW") {
            this.playZhCue(plan.secondaryKey);
          } else {
            this._playBuffer(secondaryBuf, plan.secondaryKey, 0);
          }
        }
      },
    });
    return plan;
  }

  /**
   * Preload and decode world SFX .wav buffers into an independent SFX map.
   * Safe to call on session start; never clears or interrupts stage voice cues.
   */
  async preloadSfx(worldManifest) {
    const rawSfx = worldManifest?.sfx;
    if (!rawSfx) return;
    const entries = Array.isArray(rawSfx) ? rawSfx : Object.values(rawSfx);
    if (entries.length === 0) return;

    await this._ensureAudioContext();
    if (!this.audioCtx) return;

    const sha8 = worldManifest?.world_assets_sha8 || "";
    try {
      this._sfxPreloadAbort?.abort();
    } catch (_) {}
    const controller = new AbortController();
    this._sfxPreloadAbort = controller;

    await Promise.all(
      entries.map(async (entry) => {
        if (!entry || typeof entry !== "object") return;
        const sfxId = entry.sfx_id;
        const assetPath = entry.asset_path;
        if (!sfxId || !assetPath) return;

        const vol = Number.isFinite(Number(entry.volume))
          ? Math.max(0, Math.min(1, Number(entry.volume)))
          : 0.75;
        this._sfxVolumes.set(sfxId, vol);

        if (this._sfxBuffers.has(sfxId)) return;

        const url = worldAssetUrl(assetPath, sha8);
        try {
          const resp = await fetch(url, {
            credentials: "same-origin",
            signal: controller.signal,
          });
          if (!resp.ok) {
            throw new Error(`SFX fetch HTTP ${resp.status}`);
          }
          const arrBuf = await resp.arrayBuffer();
          if (controller.signal.aborted || !this.audioCtx) return;
          let timer = null;
          let decoded;
          try {
            decoded = await Promise.race([
              this.audioCtx.decodeAudioData(arrBuf),
              new Promise((_, reject) => {
                timer = setTimeout(() => reject(new Error("SFX decode timeout")), 1500);
              }),
            ]);
          } finally {
            if (timer !== null) clearTimeout(timer);
          }
          if (controller.signal.aborted || !this.audioCtx) return;
          this._sfxBuffers.set(sfxId, decoded);
        } catch (err) {
          if (err?.name === "AbortError" || controller.signal.aborted) return;
          this._reportIssue("sfx_decode_fallback", {
            sfx_id: sfxId,
            url,
            message: err?.message || String(err),
          });
        }
      })
    );
  }

  /**
   * Play a short UI/reward sound effect on an independent GainNode channel.
   * NEVER calls stopCurrentCue() or touches _activeSource (voice cues keep playing).
   */
  playSfx(sfxId, { enabled = true } = {}) {
    if (!enabled || !sfxId || !this.audioCtx) {
      return false;
    }
    const buffer = this._sfxBuffers.get(sfxId);
    if (!buffer) {
      return false;
    }
    try {
      if (this.audioCtx.state === "suspended" && typeof this.audioCtx.resume === "function") {
        const res = this.audioCtx.resume();
        if (res && typeof res.catch === "function") {
          res.catch(() => {});
        }
      }
      const source = this.audioCtx.createBufferSource();
      source.buffer = buffer;
      const gain = this.audioCtx.createGain();
      const volume = this._sfxVolumes.get(sfxId);
      gain.gain.value = Number.isFinite(volume) ? volume : 0.75;
      source.connect(gain);
      gain.connect(this.audioCtx.destination);
      source.onended = () => {
        try {
          source.disconnect();
          gain.disconnect();
        } catch (_) {}
      };
      source.start(0);
      return true;
    } catch (err) {
      this._reportIssue("sfx_playback_fallback", {
        sfx_id: sfxId,
        message: err?.message || String(err),
      });
      return false;
    }
  }

  _reportIssue(kind, details) {
    if (typeof this.onHealthIssue === "function") {
      try {
        this.onHealthIssue(kind, details);
      } catch (_) {}
    }
  }
}
