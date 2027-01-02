/**
 * Meow Quest V1 — REST & Binary API Client
 * Uses native fetch with credentials: 'same-origin', bounded retries,
 * raw application/octet-stream image uploads, and client_health telemetry.
 */

import { getOfflineConfig, isOfflineMode } from "./asset_urls.js";
import { TelemetryQueue } from "./telemetry_queue.js";

export const MAX_BINARY_BYTES = 100 * 1024; // 102,400 bytes

export function buildCapabilitiesFromOfflineConfig(cfg = null) {
  if (!cfg || typeof cfg !== "object") {
    return {
      mode: "online",
      isOffline: false,
      requiresDevicePair: true,
      supportsVision: true,
      supportsBiometricEnroll: true,
      supportsFontAudit: true,
      supportsPairCode: true,
      supportsPinSetup: false,
      supportsPinRecovery: false,
      supportsBackupRestore: false,
      supportsPrecache: false,
      supportsDemoReset: false,
      supportsStarterProfile: false,
      showDemoBanner: false,
      showDemoPinHint: false,
      routeMode: "history",
      parentHref: "/parent",
      childHref: "/",
    };
  }
  const isFull = cfg.mode === "full";
  return {
    mode: isFull ? "offline_full" : "offline_demo",
    isOffline: true,
    requiresDevicePair: false,
    supportsVision: false,
    supportsBiometricEnroll: false,
    supportsFontAudit: false,
    supportsPairCode: false,
    supportsPinSetup: isFull,
    supportsPinRecovery: isFull,
    supportsBackupRestore: true,
    supportsPrecache: true,
    supportsDemoReset: !isFull,
    supportsStarterProfile: true,
    showDemoBanner:
      cfg.showDemoBanner === undefined ? !isFull : Boolean(cfg.showDemoBanner),
    showDemoPinHint: !isFull,
    routeMode: "hash",
    parentHref: "./parent.html",
    childHref: "./index.html",
  };
}

export function getTransportCapabilities() {
  return buildCapabilitiesFromOfflineConfig(getOfflineConfig());
}

export function triggerUrlDownload(url, filename = "") {
  const doc = globalThis.document;
  if (!doc || typeof doc.createElement !== "function") return;
  const a = doc.createElement("a");
  a.href = url;
  if (filename) {
    a.download = filename;
  }
  doc.body?.appendChild(a);
  a.click();
  a.remove();
}

export function triggerBlobDownload(filename, mimeType, content) {
  const doc = globalThis.document;
  if (!doc || typeof doc.createElement !== "function" || typeof Blob !== "function") return;
  const blob = new Blob([content], { type: mimeType });
  const url = URL.createObjectURL(blob);
  triggerUrlDownload(url, filename);
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export class ApiError extends Error {
  constructor(status, detail, data = null) {
    super(typeof detail === "string" ? detail : `HTTP ${status}`);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
    this.data = data;
  }
}

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

export class ApiClient {
  constructor() {
    this._telemetry = new TelemetryQueue({
      sendBatchFn: (batch) => this.sendTelemetryBatch(batch),
      batchSize: 20,
    });
    this._telemetryQueue = this._telemetry.queue;
  }

  getCapabilities() {
    return buildCapabilitiesFromOfflineConfig(null);
  }

  async _fetchJson(path, options = {}, { retries = 0 } = {}) {
    const method = (options.method || "GET").toUpperCase();
    const headers = {
      ...(options.headers || {}),
    };
    if (options.body && typeof options.body === "string" && !headers["Content-Type"]) {
      headers["Content-Type"] = "application/json";
    }

    let lastErr = null;
    for (let attempt = 0; attempt <= retries; attempt += 1) {
      try {
        const resp = await fetch(path, {
          ...options,
          method,
          headers,
          credentials: "same-origin",
        });

        const contentType = resp.headers.get("content-type") || "";
        let parsed = null;
        if (contentType.includes("application/json")) {
          try {
            parsed = await resp.json();
          } catch (_) {
            parsed = null;
          }
        }

        if (!resp.ok) {
          const detail = parsed?.detail || resp.statusText || `HTTP ${resp.status}`;
          const err = new ApiError(resp.status, detail, parsed);
          // Only retry gateway errors
          if (attempt < retries && (resp.status === 502 || resp.status === 504)) {
            await sleep(300 * (attempt + 1));
            lastErr = err;
            continue;
          }
          throw err;
        }
        return parsed;
      } catch (err) {
        if (err instanceof ApiError) {
          throw err;
        }
        lastErr = err;
        if (attempt < retries) {
          await sleep(300 * (attempt + 1));
          continue;
        }
        throw new ApiError(0, err?.message || "Network error");
      }
    }
    throw lastErr || new ApiError(0, "Request failed");
  }

  async _postBinary(path, blobOrBytes) {
    if (!blobOrBytes) {
      throw new ApiError(400, "Missing binary image payload");
    }
    const size = blobOrBytes.size ?? blobOrBytes.byteLength ?? 0;
    if (size > MAX_BINARY_BYTES) {
      throw new ApiError(413, `Payload exceeds ${MAX_BINARY_BYTES} bytes (${size})`);
    }
    return this._fetchJson(path, {
      method: "POST",
      headers: {
        "Content-Type": "application/octet-stream",
      },
      body: blobOrBytes,
    });
  }

  // ---- Health & Auth ----
  getLocales() {
    return this._fetchJson("/api/v1/locales", { method: "GET" }, { retries: 1 });
  }

  getHealth() {
    return this._fetchJson("/healthz", { method: "GET" }, { retries: 1 });
  }

  pairDevice(pairCode, uaFamily = navigator.userAgent.slice(0, 120) || "browser") {
    return this._fetchJson("/api/v1/auth/pair-device", {
      method: "POST",
      body: JSON.stringify({
        pair_code: String(pairCode).trim(),
        ua_family: String(uaFamily),
      }),
    });
  }

  getProfiles() {
    return this._fetchJson("/api/v1/profiles", { method: "GET" }, { retries: 1 });
  }

  faceScan(jpegBlob) {
    return this._postBinary("/api/v1/auth/face-scan", jpegBlob);
  }

  // ---- Session & Quota ----
  startSession(profileId, loginMethod, baselineYaw = null, baselinePitch = null) {
    return this._fetchJson("/api/v1/sessions/start", {
      method: "POST",
      body: JSON.stringify({
        profile_id: profileId,
        login_method: loginMethod,
        baseline_yaw: baselineYaw,
        baseline_pitch: baselinePitch,
      }),
    });
  }

  endSession(sessionId) {
    return this._fetchJson(`/api/v1/sessions/${encodeURIComponent(sessionId)}/end`, {
      method: "POST",
    });
  }

  heartbeat(sessionId, lastTouchAgeSec, clientState = "active") {
    return this._fetchJson(
      `/api/v1/sessions/${encodeURIComponent(sessionId)}/heartbeat`,
      {
        method: "POST",
        body: JSON.stringify({
          last_touch_age_sec: Math.max(0, Number(lastTouchAgeSec) || 0),
          client_state: clientState,
        }),
      },
      { retries: 1 }
    );
  }

  enterLocker(sessionId) {
    return this._fetchJson(`/api/v1/sessions/${encodeURIComponent(sessionId)}/locker/enter`, {
      method: "POST",
    });
  }

  exitLocker(sessionId) {
    return this._fetchJson(`/api/v1/sessions/${encodeURIComponent(sessionId)}/locker/exit`, {
      method: "POST",
    });
  }

  claimDailyGift(sessionId) {
    return this._fetchJson(`/api/v1/sessions/${encodeURIComponent(sessionId)}/daily-gift/claim`, {
      method: "POST",
    });
  }

  // ---- Encounters & Equipment ----
  startEncounter(stageId, { resume = true } = {}) {
    return this._fetchJson("/api/v1/encounters/start", {
      method: "POST",
      body: JSON.stringify({
        stage_id: stageId,
        resume: Boolean(resume),
      }),
    });
  }

  submitAttempt(attemptPayload) {
    return this._fetchJson(
      "/api/v1/encounters/attempt",
      {
        method: "POST",
        body: JSON.stringify(attemptPayload),
      },
      { retries: 2 } // Idempotent via attempt_id
    );
  }

  /**
   * Persist equipped paper-doll parts.
   * @param {string} profileId
   * @param {Record<string, string>} equippedParts
   * @param {"reward_equip" | "gear_locker" | "daily_gift"} source
   */
  updateEquipment(profileId, equippedParts, source) {
    return this._fetchJson(`/api/v1/profiles/${encodeURIComponent(profileId)}/equipment`, {
      method: "PUT",
      body: JSON.stringify({
        equipped_parts: equippedParts,
        source,
      }),
    });
  }

  updateProfilePartner(profileId, partnerId) {
    return this._fetchJson(`/api/v1/profiles/${encodeURIComponent(profileId)}/partner`, {
      method: "PUT",
      body: JSON.stringify({
        partner_id: String(partnerId),
      }),
    });
  }

  saveOutfit(profileId, slotIndex, payload) {
    return this._fetchJson(
      `/api/v1/profiles/${encodeURIComponent(profileId)}/outfits/${encodeURIComponent(slotIndex)}`,
      {
        method: "PUT",
        body: JSON.stringify(payload),
      }
    );
  }

  saveSecretBase(profileId, payload) {
    return this._fetchJson(
      `/api/v1/profiles/${encodeURIComponent(profileId)}/secret-base`,
      {
        method: "PUT",
        body: JSON.stringify(payload),
      }
    );
  }

  // ---- Vision & Telemetry ----
  sendVisionFrame(jpegBlob, gamePhase, lastTouchAgeSec, context = {}) {
    const params = new URLSearchParams({
      game_phase: String(gamePhase || "ENCOUNTER"),
      last_touch_age_sec: String(Math.max(0, Math.round(lastTouchAgeSec || 0))),
    });
    if (context?.stage_id) params.set("stage_id", String(context.stage_id));
    if (context?.slot_id) params.set("slot_id", String(context.slot_id));
    if (context?.variant_id) params.set("variant_id", String(context.variant_id));
    if (context?.question_age_sec !== undefined && context?.question_age_sec !== null) {
      params.set("question_age_sec", String(Math.max(0, Number(context.question_age_sec) || 0).toFixed(1)));
    }
    return this._postBinary(`/api/v1/vision/frame?${params.toString()}`, jpegBlob);
  }

  sendVisionAction(jpegBlob, expectedAction) {
    const params = new URLSearchParams({
      expected_action: String(expectedAction || ""),
    });
    return this._postBinary(`/api/v1/vision/action?${params.toString()}`, jpegBlob);
  }

  sendTelemetryBatch(events) {
    if (!Array.isArray(events) || events.length === 0) {
      return Promise.resolve({ accepted: 0 });
    }
    return this._fetchJson("/api/v1/telemetry/batch", {
      method: "POST",
      body: JSON.stringify({ events }),
    });
  }

  async reportClientHealth(kind, details = {}, context = {}) {
    return this._telemetry.enqueueHealth(kind, details, context);
  }

  async reportBehaviorTelemetry(eventType, payload = {}, context = {}) {
    return this._telemetry.enqueueBehavior(eventType, payload, context);
  }

  async flushTelemetry() {
    return this._telemetry.flush();
  }

  // ---- Parent Dashboard APIs ----
  parentLogin(pin) {
    return this._fetchJson("/api/v1/parent/login", {
      method: "POST",
      body: JSON.stringify({ pin: String(pin) }),
    });
  }

  parentLogout() {
    return this._fetchJson("/api/v1/parent/logout", { method: "POST" });
  }

  createPairCode() {
    return this._fetchJson("/api/v1/parent/devices/pair-code", { method: "POST" });
  }

  getParentSettings() {
    return this._fetchJson("/api/v1/parent/settings", { method: "GET" });
  }

  updateParentSettings(patch) {
    return this._fetchJson("/api/v1/parent/settings", {
      method: "POST",
      body: JSON.stringify(patch),
    });
  }

  getParentOverview() {
    return this._fetchJson("/api/v1/parent/overview", { method: "GET" });
  }

  createParentProfile(payload) {
    return this._fetchJson("/api/v1/parent/profiles", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  }

  updateParentProfile(profileId, patch) {
    return this._fetchJson(`/api/v1/parent/profiles/${encodeURIComponent(profileId)}`, {
      method: "PATCH",
      body: JSON.stringify(patch),
    });
  }

  archiveParentProfile(profileId) {
    return this._fetchJson(`/api/v1/parent/profiles/${encodeURIComponent(profileId)}`, {
      method: "DELETE",
    });
  }

  getFontAuditData() {
    return this._fetchJson("/api/v1/parent/font-audit", { method: "GET" });
  }

  enrollFacePhoto(profileId, jpegBlob, lightingTag = "normal", reset = false) {
    const params = new URLSearchParams({
      lighting_tag: String(lightingTag || "normal"),
      reset: reset ? "true" : "false",
    });
    return this._postBinary(
      `/api/v1/parent/enroll/${encodeURIComponent(profileId)}?${params.toString()}`,
      jpegBlob
    );
  }

  uploadAvatar(
    profileId,
    imageBlob,
    { style = "cartoon", cx = 0.5, cy = 0.48, scale = 1.0, rot_deg = 0.0, auto_align = false } = {}
  ) {
    const params = new URLSearchParams({
      style: String(style),
      cx: String(cx),
      cy: String(cy),
      scale: String(scale),
      rot_deg: String(rot_deg),
      auto_align: auto_align ? "true" : "false",
    });
    return this._postBinary(
      `/api/v1/parent/avatar/${encodeURIComponent(profileId)}?${params.toString()}`,
      imageBlob
    );
  }

  autoAnchorAvatar(imageBlob) {
    return this._postBinary("/api/v1/parent/avatar/auto-anchor", imageBlob);
  }

  parentUpdateProfilePartner(profileId, partnerId) {
    return this._fetchJson(`/api/v1/parent/profiles/${encodeURIComponent(profileId)}/partner`, {
      method: "PUT",
      body: JSON.stringify({
        partner_id: String(partnerId),
      }),
    });
  }

  deleteAvatar(profileId) {
    return this._fetchJson(`/api/v1/parent/avatar/${encodeURIComponent(profileId)}`, {
      method: "DELETE",
    });
  }

  deleteBiometrics() {
    return this._fetchJson("/api/v1/parent/biometrics", {
      method: "DELETE",
    });
  }

  enrollExpressionSample(profileId, label, jpegBlob, reset = false) {
    const params = new URLSearchParams({
      label: String(label),
      reset: reset ? "true" : "false",
    });
    return this._postBinary(
      `/api/v1/parent/expressions/${encodeURIComponent(profileId)}?${params.toString()}`,
      jpegBlob
    );
  }

  deleteExpressionSamples(profileId, label = null) {
    const params = label ? `?label=${encodeURIComponent(String(label))}` : "";
    return this._fetchJson(
      `/api/v1/parent/expressions/${encodeURIComponent(profileId)}${params}`,
      { method: "DELETE" }
    );
  }

  async isPinConfigured() {
    return true;
  }

  async getPrecacheGroups() {
    return [];
  }

  getExportUrl(format = "json", lang = null) {
    const fmt = format === "csv" ? "csv" : "json";
    const params = new URLSearchParams({ format: fmt });
    if (lang) {
      params.set("lang", String(lang));
    }
    return `/api/v1/parent/export?${params.toString()}`;
  }

  async downloadReport(format = "json", lang = null) {
    const fmt = format === "csv" ? "csv" : "json";
    const url = this.getExportUrl(fmt, lang);
    triggerUrlDownload(url, fmt === "csv" ? "meow_quest_report.csv" : "meow_quest_report.json");
    return { url, format: fmt };
  }
}

export async function createApiClient() {
  if (isOfflineMode()) {
    const { OfflineApiClient } = await import("./offline/offline_api_client.js");
    return new OfflineApiClient(getOfflineConfig());
  }
  return new ApiClient();
}
