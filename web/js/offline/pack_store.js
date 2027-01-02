/**
 * Meow Quest Offline — Static Content Pack & World Manifest Loader
 * Loads bootstrap manifests concurrently and lazy-loads variant pools with Map caching.
 */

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

function normalizeRuleFeedbackCatalog(raw) {
  const out = {};
  if (!raw || typeof raw !== "object") {
    return out;
  }
  let entries = raw;
  if (!Array.isArray(raw) && raw.cues && typeof raw.cues === "object") {
    entries = raw.cues;
  }
  if (Array.isArray(entries)) {
    for (const item of entries) {
      if (item && typeof item === "object" && item.rule_id) {
        out[String(item.rule_id)] = { ...item, rule_id: String(item.rule_id) };
      }
    }
    return out;
  }
  for (const [key, item] of Object.entries(entries)) {
    if (key === "schema_version" || !item || typeof item !== "object") {
      continue;
    }
    const ruleId = String(item.rule_id || key);
    out[ruleId] = { ...item, rule_id: ruleId };
  }
  return out;
}

function normalizeAvatarPartSpec(raw, fallbackId = undefined) {
  const partId = String(raw.part_id || fallbackId || "");
  return {
    ...raw,
    part_id: partId,
    unlock_stage_id: raw.unlock_stage_id ?? null,
    unlock_source: raw.unlock_source || "stage",
    star_cost: raw.star_cost ?? null,
    rarity: raw.rarity || "common",
  };
}

function normalizeAvatarPartsMap(rawParts) {
  const out = {};
  if (!rawParts) {
    return out;
  }
  if (Array.isArray(rawParts)) {
    for (const item of rawParts) {
      if (item && typeof item === "object" && item.part_id) {
        const spec = normalizeAvatarPartSpec(item);
        out[spec.part_id] = spec;
      }
    }
    return out;
  }
  if (typeof rawParts === "object") {
    if (Array.isArray(rawParts.parts)) {
      return normalizeAvatarPartsMap(rawParts.parts);
    }
    for (const [key, item] of Object.entries(rawParts)) {
      if (item && typeof item === "object") {
        const spec = normalizeAvatarPartSpec(item, key);
        out[spec.part_id] = spec;
      }
    }
  }
  return out;
}

function normalizePoolPayload(raw, requestedPoolId) {
  if (!raw || typeof raw !== "object") {
    throw new Error(`Invalid variant pool payload for '${requestedPoolId}'.`);
  }
  if (Array.isArray(raw)) {
    const matched = raw.find((item) => item && item.pool_id === requestedPoolId);
    if (!matched) {
      throw new Error(`Pool '${requestedPoolId}' not found in array payload.`);
    }
    return matched;
  }
  if (typeof raw.pool_id === "string") {
    return raw;
  }
  if (raw[requestedPoolId] && typeof raw[requestedPoolId] === "object") {
    return { pool_id: requestedPoolId, ...raw[requestedPoolId] };
  }
  throw new Error(`Unrecognized pool schema for '${requestedPoolId}'.`);
}

export class PackStore {
  /**
   * @param {{ config?: { assetBase?: string } | null, fetchFn?: typeof fetch }} [options]
   */
  constructor({ config = null, fetchFn = undefined } = {}) {
    this.config = config || {};
    this.assetBase = normalizeAssetBase(this.config);
    this._fetch = fetchFn || globalThis.fetch?.bind(globalThis);
    if (typeof this._fetch !== "function") {
      throw new Error("PackStore requires a fetch implementation.");
    }

    this._bootstrapPromise = null;
    this._curriculum = null;
    this._stagesById = new Map();
    this._audioManifest = null;
    this._ruleFeedbackCatalog = {};
    this._worldManifest = null;
    this._avatarPartsById = {};
    this._poolCache = new Map();
    this._poolPromises = new Map();
  }

  async _fetchJson(url) {
    const resp = await this._fetch(url, { method: "GET" });
    if (!resp || !resp.ok) {
      const status = resp ? resp.status : 0;
      throw new Error(`Failed to fetch '${url}' (HTTP ${status})`);
    }
    return resp.json();
  }

  async loadBootstrap() {
    if (this._curriculum && this._worldManifest && this._audioManifest) {
      return {
        curriculum: this._curriculum,
        audioManifest: this._audioManifest,
        ruleFeedbackCatalog: this._ruleFeedbackCatalog,
        worldManifest: this._worldManifest,
      };
    }
    if (this._bootstrapPromise) {
      return this._bootstrapPromise;
    }

    const base = this.assetBase;
    this._bootstrapPromise = (async () => {
      try {
        const [curriculum, audioManifest, rawCatalog, worldManifest] = await Promise.all([
          this._fetchJson(`${base}/pack-assets/curriculum_graph.json`),
          this._fetchJson(`${base}/pack-assets/audio_manifest.json`),
          this._fetchJson(`${base}/pack-assets/rule_feedback_catalog.json`),
          this._fetchJson(`${base}/world-assets/world_manifest.json`),
        ]);

        this._curriculum = curriculum || { schema_version: "1.0", chapters: [], stages: [] };
        this._stagesById = new Map();
        for (const stage of this._curriculum.stages || []) {
          if (stage && stage.stage_id) {
            this._stagesById.set(String(stage.stage_id), stage);
          }
        }

        this._audioManifest = audioManifest || { schema_version: "1.0", files: {}, zh_files: {} };
        this._ruleFeedbackCatalog = normalizeRuleFeedbackCatalog(rawCatalog);
        this._worldManifest = worldManifest || {};
        this._avatarPartsById = normalizeAvatarPartsMap(this._worldManifest.avatar_parts);

        return {
          curriculum: this._curriculum,
          audioManifest: this._audioManifest,
          ruleFeedbackCatalog: this._ruleFeedbackCatalog,
          worldManifest: this._worldManifest,
        };
      } catch (err) {
        this._bootstrapPromise = null;
        throw err;
      }
    })();

    return this._bootstrapPromise;
  }

  /**
   * Lazy-load and cache a variant pool JSON (`./pack-assets/pools/<pool_id>.json`).
   * @param {string} poolId
   */
  async getPool(poolId) {
    const cleanId = String(poolId || "").replace(/\.json$/, "");
    if (!cleanId) {
      throw new Error("getPool() requires a non-empty poolId.");
    }
    if (this._poolCache.has(cleanId)) {
      return this._poolCache.get(cleanId);
    }
    if (this._poolPromises.has(cleanId)) {
      return this._poolPromises.get(cleanId);
    }

    const url = `${this.assetBase}/pack-assets/pools/${encodeURIComponent(cleanId)}.json`;
    const promise = (async () => {
      try {
        const raw = await this._fetchJson(url);
        const pool = normalizePoolPayload(raw, cleanId);
        this._poolCache.set(cleanId, pool);
        return pool;
      } finally {
        this._poolPromises.delete(cleanId);
      }
    })();

    this._poolPromises.set(cleanId, promise);
    return promise;
  }

  getCurriculumGraph() {
    return this._curriculum;
  }

  getStageSpec(stageId) {
    return this._stagesById.get(String(stageId)) || null;
  }

  getWorldManifest() {
    return this._worldManifest;
  }

  getAudioManifest() {
    return this._audioManifest;
  }

  getRuleFeedbackCatalog() {
    return this._ruleFeedbackCatalog;
  }

  /**
   * Filter avatar parts identically to `app/services/encounter_service.py:visible_avatar_parts()`.
   * Always includes `daily_gift` and `star_milestone` parts plus `stage` parts whose
   * `unlock_stage_id` exists in the active curriculum.
   * @returns {Record<string, any>}
   */
  getVisibleAvatarParts() {
    if (!this._curriculum || !Array.isArray(this._curriculum.stages)) {
      return { ...this._avatarPartsById };
    }
    const validStageIds = new Set(
      this._curriculum.stages
        .map((s) => (s && s.stage_id ? String(s.stage_id) : ""))
        .filter(Boolean)
    );
    const visible = {};
    for (const [partId, spec] of Object.entries(this._avatarPartsById)) {
      if (
        spec.unlock_source === "daily_gift" ||
        spec.unlock_source === "star_milestone" ||
        (spec.unlock_stage_id !== null &&
          spec.unlock_stage_id !== undefined &&
          validStageIds.has(String(spec.unlock_stage_id)))
      ) {
        visible[partId] = spec;
      }
    }
    return visible;
  }
}
