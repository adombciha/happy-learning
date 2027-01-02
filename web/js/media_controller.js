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
    this._activeSource = null;
    this._activeSubtitleTimer = null;

    this.mediaStream = null;
    this._videoEl = null;
    this._canvasEl = null;
    this._captureInFlight = false;
    this._silentAudioFallbackPlayed = false;
  }

  attachElements(videoEl, canvasEl) {
    this._videoEl = videoEl;
    this._canvasEl = canvasEl;
  }

  async _ensureAudioContext() {
    if (!this.audioCtx) {
      const Ctx = globalThis.AudioContext || globalThis.webkitAudioContext;
      if (Ctx) {
        this.audioCtx = new Ctx();
      }
    }
    if (this.audioCtx && this.audioCtx.state === "suspended") {
      try {
        await this.audioCtx.resume();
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

    // iOS Safari fallback when navigator.audioSession is unavailable
    if (!this._silentAudioFallbackPlayed) {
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

    await this._ensureAudioContext();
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
        const resp = await fetch(url, { credentials: "same-origin" });
        if (!resp.ok) {
          throw new Error(`Audio fetch HTTP ${resp.status}`);
        }
        const arrBuf = await resp.arrayBuffer();
        const decoded = await this.audioCtx.decodeAudioData(arrBuf);
        targetMap.set(key, decoded);
      } catch (err) {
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
    this.stopCurrentCue();
    this._stageBuffers.clear();
    this._zhBuffers.clear();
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
        if (this.audioCtx.state === "suspended") {
          await this.audioCtx.resume();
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
      if (this.audioCtx.state === "suspended") {
        await this.audioCtx.resume();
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

  _reportIssue(kind, details) {
    if (typeof this.onHealthIssue === "function") {
      try {
        this.onHealthIssue(kind, details);
      } catch (_) {}
    }
  }
}
