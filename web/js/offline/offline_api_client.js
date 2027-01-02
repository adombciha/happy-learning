/**
 * Meow Quest Offline — Zero-Server IndexedDB + Pure-JS API Client
 *
 * Coordinates OfflineStorage, PackStore, TelemetryQueue, and modular parity
 * engines (offline_profiles, offline_telemetry, offline_auth) while preserving
 * 100% method-name parity with `ApiClient.prototype`.
 */

import {
  ApiError,
  buildCapabilitiesFromOfflineConfig,
  triggerBlobDownload,
} from "../api_client.js";
import { getOfflineConfig } from "../asset_urls.js";
import {
  BUILTIN_FALLBACK_MANIFEST,
  LocaleValidationError,
  resolveEffectiveDisplayPrefs,
  resolveGlobalDisplayPrefs,
} from "../locale_prefs.js";
import { TelemetryQueue } from "../telemetry_queue.js";
import {
  EncounterError,
  startEncounter as engineStartEncounter,
  submitAttempt as engineSubmitAttempt,
  validateAndUpdateEquipment,
} from "./encounter_engine.js";
import {
  DEFAULT_DEMO_PIN,
  OfflineParentAuthManager,
  PARENT_SESSION_TTL_SEC,
  PIN_LOCKOUT_SEC,
  PIN_MAX_FAILED_ATTEMPTS,
} from "./offline_auth.js";
import {
  createParentProfileRecord,
  createStarterProfileRecord,
  deleteAvatarRecord,
  getProfilesSummary,
  startSessionPayload,
  updateParentProfileRecord,
  updatePartnerRecord,
  uploadAvatarRecord,
} from "./offline_profiles.js";
import {
  applyParentSettingsUpdate,
  buildParentOverviewPayload,
  exportBackupPayload,
  exportReportDataPayload,
  importBackupPayload,
  LOCK2_LATENCY_CAP_SEC,
  readParentSettingsPayload,
  sendTelemetryBatchRecords,
} from "./offline_telemetry.js";
import { PackStore } from "./pack_store.js";
import {
  evaluateHeartbeat,
  exitLockerWindow,
  QuotaError,
  startLockerWindow,
} from "./quota_engine.js";
import {
  claimDailyGift as engineClaimDailyGift,
  getTodayLedger,
  RewardError,
  validateAndSaveOutfit,
  validateAndSaveSecretBase,
} from "./reward_engine.js";
import { OfflineStorage } from "./storage_idb.js";

export {
  DEFAULT_DEMO_PIN,
  LOCK2_LATENCY_CAP_SEC,
  PARENT_SESSION_TTL_SEC,
  PIN_LOCKOUT_SEC,
  PIN_MAX_FAILED_ATTEMPTS,
};

function deepClone(val) {
  if (val === null || val === undefined) {
    return val;
  }
  if (typeof globalThis.structuredClone === "function") {
    return globalThis.structuredClone(val);
  }
  return JSON.parse(JSON.stringify(val));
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

function wrapEngineError(err) {
  if (err instanceof ApiError) {
    return err;
  }
  if (err instanceof LocaleValidationError) {
    return new ApiError(err.status || 422, err.detail || err.message);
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

    const sessionStorageRef =
      options.sessionStorage !== undefined
        ? options.sessionStorage
        : globalThis.sessionStorage || null;

    this._auth = new OfflineParentAuthManager({
      storage: this.storage,
      ensureReady: () => this.ensureReady(),
      nowFn: this._nowFn,
      mode: this.config.mode,
      sessionStorage: sessionStorageRef,
    });

    this._telemetry = new TelemetryQueue({
      sendBatchFn: (batch) => this.sendTelemetryBatch(batch),
      batchSize: 20,
    });
    this._telemetryQueue = this._telemetry.queue;

    this._sessions = new Map();
    this._activeSessionId = null;
    this._readyPromise = null;
    this._localeManifest = null;
  }

  getCapabilities() {
    return buildCapabilitiesFromOfflineConfig(this.config);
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
    return resolveEffectiveDisplayPrefs(profile, map, resolvedManifest);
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
    const activeSessProfIds = new Set();
    for (const s of this._sessions.values()) {
      if (s.status === "active" && Number(s.lease_expires_at || 0) > now) {
        activeSessProfIds.add(String(s.profile_id));
      }
    }
    return getProfilesSummary({
      storage: this.storage,
      packStore: this.packStore,
      now,
      settingsMap: await this._getSettingsMap(),
      localeManifest: await this._getLocaleManifest(),
      demoRelaxed: await this._isDemoRelaxedQuota(),
      activeSessProfIds,
    });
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
    const { sessionId, payload } = await startSessionPayload(
      {
        storage: this.storage,
        packStore: this.packStore,
        packVersion: this.config.packVersion,
        sessions: this._sessions,
        demoRelaxed: await this._isDemoRelaxedQuota(),
        settingsMap: await this._getSettingsMap(),
        localeManifest: await this._getLocaleManifest(),
        now: this._now(),
      },
      profileId
    );
    this._activeSessionId = sessionId;
    return payload;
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

  async updateProfilePartner(profileId, partnerId) {
    await this.ensureReady();
    const sess = this._getActiveSession();
    if (String(sess.profile_id) !== String(profileId)) {
      throw new ApiError(403, "Cannot modify another twin's partner.");
    }
    return updatePartnerRecord({ storage: this.storage, packStore: this.packStore }, profileId, partnerId);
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
    const sess = this._activeSessionId ? this._sessions.get(this._activeSessionId) : null;
    return sendTelemetryBatchRecords(
      {
        storage: this.storage,
        packVersion: this.config.packVersion,
        activeSession: sess,
      },
      events
    );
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

  // ---- Parent Auth & Offline PIN / Recovery ----
  isPinConfigured() {
    return this._auth.isPinConfigured();
  }

  setupInitialPin(pin) {
    return this._auth.setupInitialPin(pin);
  }

  resetPinWithRecoveryCode(code, newPin) {
    return this._auth.resetPinWithRecoveryCode(code, newPin);
  }

  parentLogin(pin) {
    return this._auth.parentLogin(pin);
  }

  parentLogout() {
    return this._auth.parentLogout();
  }

  createPairCode() {
    return this._auth.createPairCode();
  }

  async getParentSettings() {
    await this.ensureReady();
    this._auth.requireAuth();
    return readParentSettingsPayload({
      settingsMap: await this._getSettingsMap(),
      localeManifest: await this._getLocaleManifest(),
      configDemoRelaxedQuota: this.config.demoRelaxedQuota,
      pinConfigured: await this.isPinConfigured(),
    });
  }

  async updateParentSettings(patch) {
    await this.ensureReady();
    this._auth.requireAuth();
    await applyParentSettingsUpdate(
      {
        storage: this.storage,
        localeManifest: await this._getLocaleManifest(),
        now: this._now(),
      },
      patch
    );
    return this.getParentSettings();
  }

  async getParentOverview() {
    await this.ensureReady();
    this._auth.requireAuth();
    return buildParentOverviewPayload({
      storage: this.storage,
      packStore: this.packStore,
      localeManifest: await this._getLocaleManifest(),
      demoRelaxed: await this._isDemoRelaxedQuota(),
      config: this.config,
      now: this._now(),
    });
  }

  async createParentProfile(payload) {
    await this.ensureReady();
    this._auth.requireAuth();
    return createParentProfileRecord(
      {
        storage: this.storage,
        packStore: this.packStore,
        localeManifest: await this._getLocaleManifest(),
        now: this._now(),
      },
      payload
    );
  }

  async updateParentProfile(profileId, patch) {
    await this.ensureReady();
    this._auth.requireAuth();
    return updateParentProfileRecord(
      {
        storage: this.storage,
        packStore: this.packStore,
        localeManifest: await this._getLocaleManifest(),
        onArchiveProfile: (pid) => {
          for (const sess of this._sessions.values()) {
            if (String(sess.profile_id) === pid && sess.status === "active") {
              sess.status = "ended";
            }
          }
        },
      },
      profileId,
      patch
    );
  }

  async archiveParentProfile(profileId) {
    return this.updateParentProfile(profileId, { is_active: false });
  }

  async getFontAuditData() {
    await this.ensureReady();
    this._auth.requireAuth();
    return { pack_version: null, strings: [], stages: [], watchlist: [] };
  }

  async enrollFacePhoto(_profileId, _jpegBlob, _lightingTag = "normal", _reset = false) {
    await this.ensureReady();
    this._auth.requireAuth();
    throw new ApiError(400, "Offline mode does not support biometric enrollment.");
  }

  async uploadAvatar(profileId, imageBlob, options = {}) {
    await this.ensureReady();
    this._auth.requireAuth();
    return uploadAvatarRecord(
      { storage: this.storage, now: this._now() },
      profileId,
      imageBlob,
      options
    );
  }

  async autoAnchorAvatar(_imageBlob) {
    await this.ensureReady();
    this._auth.requireAuth();
    return {
      detected: false,
      anchor: { cx: 0.5, cy: 0.48, scale: 1.0, rot_deg: 0.0 },
    };
  }

  async parentUpdateProfilePartner(profileId, partnerId) {
    await this.ensureReady();
    this._auth.requireAuth();
    return updatePartnerRecord({ storage: this.storage, packStore: this.packStore }, profileId, partnerId);
  }

  async deleteAvatar(profileId) {
    await this.ensureReady();
    this._auth.requireAuth();
    return deleteAvatarRecord({ storage: this.storage }, profileId);
  }

  async deleteBiometrics() {
    await this.ensureReady();
    this._auth.requireAuth();
    return { deleted: true, scrubbed_telemetry_rows: 0 };
  }

  async enrollExpressionSample(_profileId, _label, _jpegBlob, _reset = false) {
    await this.ensureReady();
    this._auth.requireAuth();
    throw new ApiError(400, "Offline mode does not support expression calibration.");
  }

  async deleteExpressionSamples(profileId, _label = null) {
    await this.ensureReady();
    this._auth.requireAuth();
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

  async downloadReport(format = "json", lang = null) {
    const res = await this.exportReportData(format, lang);
    triggerBlobDownload(res.filename, res.mimeType, res.content);
    return res;
  }

  // ---- Offline-Only Methods ----
  async exportReportData(format = "json", lang = null) {
    await this.ensureReady();
    this._auth.requireAuth();
    return exportReportDataPayload(
      {
        storage: this.storage,
        packStore: this.packStore,
        localeManifest: await this._getLocaleManifest(),
        settingsMap: await this._getSettingsMap(),
        now: this._now(),
      },
      format,
      lang
    );
  }

  async exportBackup() {
    await this.ensureReady();
    this._auth.requireAuth();
    return exportBackupPayload({
      storage: this.storage,
      mode: this.config.mode,
    });
  }

  async importBackup(payload) {
    await this.ensureReady();
    this._auth.requireAuth();
    const res = await importBackupPayload({ storage: this.storage }, payload);
    this._sessions.clear();
    this._activeSessionId = null;
    return res;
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
    return createStarterProfileRecord({
      storage: this.storage,
      packStore: this.packStore,
      now: this._now(),
    });
  }

  async getPrecacheGroups() {
    await this.ensureReady();
    const url = `${this.config.assetBase}/precache_manifest.json`;
    const parsed = await this._fetchJsonOptional(url);
    return Array.isArray(parsed?.groups) ? parsed.groups : [];
  }
}
