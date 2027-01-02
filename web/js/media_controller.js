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

export class MediaController {
  constructor({ onHealthIssue = null } = {}) {
    this.onHealthIssue = onHealthIssue;
    this.audioCtx = null;
    this._stageBuffers = new Map(); // asset_id -> AudioBuffer
    this._zhBuffers = new Map(); // zh_key -> AudioBuffer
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
   * Preload and decode stage .m4a AudioBuffers (and optional cmn-TW buffers);
   * clears previous stage cache first.
   */
  async preloadStageAudio(packVersion, audioManifest, assetIds = [], zhKeys = []) {
    this.releaseStageAudio();
    if (!packVersion || !audioManifest) {
      return;
    }
    const enList = Array.isArray(assetIds) ? assetIds : [];
    const zhList = Array.isArray(zhKeys) ? zhKeys : [];
    if (enList.length === 0 && zhList.length === 0) {
      return;
    }
    await this._ensureAudioContext();
    if (!this.audioCtx) return;

    const filesMap = audioManifest.files || audioManifest.assets || audioManifest;
    const zhFilesMap = audioManifest.zh_files || {};
    const uniqueIds = [...new Set(enList.filter(Boolean))];
    const uniqueZhKeys = [...new Set(zhList.filter((k) => k && zhFilesMap[k]))];

    try {
      this._stagePreloadAbort?.abort();
    } catch (_) {}
    const controller = new AbortController();
    this._stagePreloadAbort = controller;

    const decodeInto = async (targetMap, key, entry) => {
      const relPath =
        typeof entry === "string"
          ? entry
          : entry?.file || entry?.rel_path || entry?.path || `${key}.m4a`;
      const cleanRel = String(relPath).replace(/^\/+/, "");
      const url = cleanRel.startsWith("assets/")
        ? `/${cleanRel}`
        : `/assets/${encodeURIComponent(packVersion)}/${cleanRel}`;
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
      } catch (err) {
        if (err?.name === "AbortError" || controller.signal.aborted) return;
        this._reportIssue("audio_decode_fallback", {
          asset_id: key,
          url,
          message: err?.message || String(err),
        });
      }
    };

    await Promise.all([
      ...uniqueIds.map((assetId) => decodeInto(this._stageBuffers, assetId, filesMap?.[assetId])),
      ...uniqueZhKeys.map((zk) => decodeInto(this._zhBuffers, zk, zhFilesMap[zk])),
    ]);
  }

  hasZhAudio(zhKey) {
    return Boolean(zhKey && this._zhBuffers.has(zhKey));
  }

  releaseStageAudio() {
    try {
      this._stagePreloadAbort?.abort();
    } catch (_) {}
    this._stagePreloadAbort = null;
    this.stopCurrentCue();
    this._stageBuffers.clear();
    this._zhBuffers.clear();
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

    const sha8 = worldManifest?.world_assets_sha8;
    const suffix = sha8 ? `?v=${encodeURIComponent(sha8)}` : "";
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

        const cleanRel = String(assetPath).replace(/^\/+/, "");
        const url = cleanRel.startsWith("world-assets/")
          ? `/${cleanRel}${suffix}`
          : `/world-assets/${cleanRel}${suffix}`;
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
