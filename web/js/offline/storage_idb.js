/**
 * Meow Quest Offline — IndexedDB Storage Adapter & Web Crypto Security Helpers
 * Supports browser IndexedDB and an identical `{ inMemory: true }` adapter for Node.js tests.
 */

export const DB_NAME = "meow_quest_offline_v1";
export const DB_VERSION = 1;

export const STORE_NAMES = Object.freeze([
  "profiles",
  "stage_progress",
  "variant_exposure",
  "active_encounter_checkpoint",
  "daily_missions",
  "profile_reward_meta",
  "profile_outfits",
  "profile_secret_base",
  "telemetry_events",
  "parent_settings",
  "avatars",
]);

export const BACKUP_SCHEMA_VERSION = "mq_offline_backup_v1";

export const BACKUP_STORES = Object.freeze([
  "profiles",
  "stage_progress",
  "variant_exposure",
  "daily_missions",
  "profile_reward_meta",
  "profile_outfits",
  "profile_secret_base",
  "parent_settings",
  "avatars",
]);

export const STORE_SCHEMAS = Object.freeze({
  profiles: {
    keyPath: "profile_id",
    indexes: [{ name: "by_active", keyPath: "is_active" }],
  },
  stage_progress: {
    keyPath: ["profile_id", "stage_id"],
    indexes: [{ name: "by_profile", keyPath: "profile_id" }],
  },
  variant_exposure: {
    keyPath: ["profile_id", "pool_id", "variant_id"],
    indexes: [{ name: "by_profile_pool", keyPath: ["profile_id", "pool_id"] }],
  },
  active_encounter_checkpoint: {
    keyPath: "profile_id",
    indexes: [],
  },
  daily_missions: {
    keyPath: ["profile_id", "local_date"],
    indexes: [{ name: "by_profile", keyPath: "profile_id" }],
  },
  profile_reward_meta: {
    keyPath: "profile_id",
    indexes: [],
  },
  profile_outfits: {
    keyPath: ["profile_id", "slot_index"],
    indexes: [{ name: "by_profile", keyPath: "profile_id" }],
  },
  profile_secret_base: {
    keyPath: "profile_id",
    indexes: [],
  },
  telemetry_events: {
    keyPath: "event_uuid",
    indexes: [
      { name: "by_profile_ts", keyPath: ["profile_id", "ts_ms"] },
      { name: "by_type_ts", keyPath: ["event_type", "ts_ms"] },
    ],
  },
  parent_settings: {
    keyPath: "key",
    indexes: [],
  },
  avatars: {
    keyPath: "profile_id",
    indexes: [],
  },
});

const EXCLUDED_SETTING_KEYS = new Set([
  "pin_hash_sha256",
  "recovery_code_hash_sha256",
]);

const RECOVERY_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789";

function getCrypto() {
  const c = globalThis.crypto;
  if (!c || !c.subtle || typeof c.getRandomValues !== "function") {
    throw new Error("Web Crypto API (crypto.subtle) is unavailable in this environment.");
  }
  return c;
}

function bytesToHex(bytes) {
  return Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
}

/**
 * Hash a secret string with SHA-256 and a random (or provided) 16-byte hex salt.
 * @param {string} text
 * @param {string} [saltHex]
 * @returns {Promise<{ alg: "sha256", salt: string, hash: string }>}
 */
export async function hashSecret(text, saltHex = undefined) {
  const c = getCrypto();
  let salt = typeof saltHex === "string" && saltHex.length > 0 ? saltHex : "";
  if (!salt) {
    const saltBytes = new Uint8Array(16);
    c.getRandomValues(saltBytes);
    salt = bytesToHex(saltBytes);
  }
  const encoded = new TextEncoder().encode(`${salt}:${String(text)}`);
  const digest = await c.subtle.digest("SHA-256", encoded);
  return {
    alg: "sha256",
    salt,
    hash: bytesToHex(new Uint8Array(digest)),
  };
}

/**
 * Constant-time verification of plaintext against a stored `{ alg, salt, hash }` record.
 * @param {string} text
 * @param {{ alg?: string, salt?: string, hash?: string } | null | undefined} record
 * @returns {Promise<boolean>}
 */
export async function verifySecret(text, record) {
  if (!record || typeof record !== "object" || !record.salt || !record.hash) {
    return false;
  }
  const computed = await hashSecret(String(text), String(record.salt));
  const a = computed.hash;
  const b = String(record.hash);
  if (a.length !== b.length) {
    return false;
  }
  let diff = 0;
  for (let i = 0; i < a.length; i += 1) {
    diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
  }
  return diff === 0;
}

/**
 * Generate a single-use human-readable recovery code (`XXXX-XXXX`).
 * @returns {string}
 */
export function createRecoveryCode() {
  const c = getCrypto();
  const chars = [];
  // Unbiased rejection sampling over 32-character alphabet (256 % 32 === 0).
  const buf = new Uint8Array(8);
  c.getRandomValues(buf);
  for (let i = 0; i < 8; i += 1) {
    chars.push(RECOVERY_ALPHABET[buf[i] % RECOVERY_ALPHABET.length]);
  }
  return `${chars.slice(0, 4).join("")}-${chars.slice(4).join("")}`;
}

function cloneRecord(val) {
  if (val === null || val === undefined) {
    return val;
  }
  if (typeof globalThis.structuredClone === "function") {
    return globalThis.structuredClone(val);
  }
  return JSON.parse(JSON.stringify(val));
}

function extractKeyPathValue(record, keyPath) {
  if (!record || typeof record !== "object") {
    return undefined;
  }
  if (Array.isArray(keyPath)) {
    return keyPath.map((part) => record[part]);
  }
  return record[keyPath];
}

function isValidIdbKeyComponent(val) {
  if (typeof val === "number") {
    return !Number.isNaN(val);
  }
  if (typeof val === "string") {
    return true;
  }
  if (val instanceof Date) {
    return !Number.isNaN(val.getTime());
  }
  return false;
}

function isValidIdbKey(val) {
  if (Array.isArray(val)) {
    return val.every(isValidIdbKeyComponent);
  }
  return isValidIdbKeyComponent(val);
}

function serializeKey(key) {
  return JSON.stringify(key);
}

function compareIdbValues(a, b) {
  if (Array.isArray(a) && Array.isArray(b)) {
    const len = Math.min(a.length, b.length);
    for (let i = 0; i < len; i += 1) {
      const cmp = compareIdbValues(a[i], b[i]);
      if (cmp !== 0) {
        return cmp;
      }
    }
    return a.length - b.length;
  }
  const typeRank = (v) => {
    if (typeof v === "number") return 0;
    if (v instanceof Date) return 1;
    if (typeof v === "string") return 2;
    if (Array.isArray(v)) return 3;
    return 4;
  };
  const ra = typeRank(a);
  const rb = typeRank(b);
  if (ra !== rb) {
    return ra - rb;
  }
  if (typeof a === "number") {
    return a - b;
  }
  if (a instanceof Date) {
    return a.getTime() - b.getTime();
  }
  if (typeof a === "string") {
    return a < b ? -1 : a > b ? 1 : 0;
  }
  return 0;
}

function matchesQuery(candidateKey, query) {
  if (query === undefined || query === null) {
    return true;
  }
  if (
    typeof query === "object" &&
    !Array.isArray(query) &&
    !(query instanceof Date) &&
    ("lower" in query || "upper" in query)
  ) {
    if (query.lower !== undefined) {
      const cmp = compareIdbValues(candidateKey, query.lower);
      if (query.lowerOpen ? cmp <= 0 : cmp < 0) {
        return false;
      }
    }
    if (query.upper !== undefined) {
      const cmp = compareIdbValues(candidateKey, query.upper);
      if (query.upperOpen ? cmp >= 0 : cmp > 0) {
        return false;
      }
    }
    return true;
  }
  return compareIdbValues(candidateKey, query) === 0;
}

function toIdbIndexQuery(query) {
  if (query === undefined || query === null) {
    return undefined;
  }
  if (
    typeof query === "object" &&
    !Array.isArray(query) &&
    !(query instanceof Date) &&
    (!globalThis.IDBKeyRange || !(query instanceof globalThis.IDBKeyRange)) &&
    ("lower" in query || "upper" in query)
  ) {
    const keyRange = globalThis.IDBKeyRange;
    if (!keyRange) {
      throw new Error("IDBKeyRange is required for indexed range queries.");
    }
    const hasLower = query.lower !== undefined;
    const hasUpper = query.upper !== undefined;
    if (hasLower && hasUpper) {
      return keyRange.bound(
        query.lower,
        query.upper,
        Boolean(query.lowerOpen),
        Boolean(query.upperOpen)
      );
    }
    if (hasLower) {
      return keyRange.lowerBound(query.lower, Boolean(query.lowerOpen));
    }
    if (hasUpper) {
      return keyRange.upperBound(query.upper, Boolean(query.upperOpen));
    }
    return undefined;
  }
  return query;
}

function normalizeRecordForStore(storeName, value) {
  const rec = cloneRecord(value);
  if (storeName === "profiles" && rec && typeof rec === "object") {
    if (typeof rec.is_active === "boolean") {
      rec.is_active = rec.is_active ? 1 : 0;
    } else if (rec.is_active === undefined || rec.is_active === null) {
      rec.is_active = 1;
    }
  }
  return rec;
}

function normalizeParentSettingsEntries(rawSettings) {
  if (!rawSettings) {
    return [];
  }
  if (Array.isArray(rawSettings)) {
    return rawSettings
      .filter((entry) => entry && typeof entry === "object" && typeof entry.key === "string")
      .map((entry) => ({ key: entry.key, value: cloneRecord(entry.value) }));
  }
  if (typeof rawSettings === "object") {
    return Object.entries(rawSettings).map(([key, value]) => ({
      key,
      value: cloneRecord(value),
    }));
  }
  return [];
}

function assertValidStore(storeName) {
  if (!Object.prototype.hasOwnProperty.call(STORE_SCHEMAS, storeName)) {
    throw new Error(`Unknown IndexedDB object store: ${storeName}`);
  }
}

export class OfflineStorage {
  /**
   * @param {{ inMemory?: boolean, dbName?: string, mode?: string }} [options]
   */
  constructor({ inMemory = false, dbName = DB_NAME, mode = "offline" } = {}) {
    this._inMemory = Boolean(inMemory);
    this._dbName = dbName;
    this._mode = mode;
    this._db = null;
    this._openPromise = null;
    this._memStores = new Map();
    if (this._inMemory) {
      for (const name of STORE_NAMES) {
        this._memStores.set(name, new Map());
      }
    }
  }

  get storeNames() {
    return [...STORE_NAMES];
  }

  async open() {
    if (this._inMemory) {
      return this;
    }
    if (this._db) {
      return this;
    }
    if (this._openPromise) {
      return this._openPromise;
    }
    const idb = globalThis.indexedDB;
    if (!idb) {
      throw new Error("IndexedDB is not available; pass { inMemory: true } for Node tests.");
    }

    this._openPromise = new Promise((resolve, reject) => {
      const req = idb.open(this._dbName, DB_VERSION);
      req.onupgradeneeded = (event) => {
        const db = event.target.result;
        for (const storeName of STORE_NAMES) {
          const schema = STORE_SCHEMAS[storeName];
          let store;
          if (!db.objectStoreNames.contains(storeName)) {
            store = db.createObjectStore(storeName, { keyPath: schema.keyPath });
          } else {
            store = event.target.transaction.objectStore(storeName);
          }
          for (const idx of schema.indexes) {
            if (!store.indexNames.contains(idx.name)) {
              store.createIndex(idx.name, idx.keyPath, { unique: false });
            }
          }
        }
      };
      req.onsuccess = (event) => {
        this._db = event.target.result;
        this._db.onversionchange = () => {
          this._db.close();
          this._db = null;
          this._openPromise = null;
        };
        resolve(this);
      };
      req.onerror = () => {
        this._openPromise = null;
        reject(req.error || new Error("Failed to open IndexedDB"));
      };
    });

    return this._openPromise;
  }

  close() {
    if (this._db) {
      this._db.close();
      this._db = null;
    }
    this._openPromise = null;
  }

  async get(storeName, key) {
    assertValidStore(storeName);
    await this.open();
    if (this._inMemory) {
      const store = this._memStores.get(storeName);
      const found = store.get(serializeKey(key));
      return found === undefined ? null : cloneRecord(found);
    }
    return new Promise((resolve, reject) => {
      const tx = this._db.transaction(storeName, "readonly");
      const req = tx.objectStore(storeName).get(key);
      req.onsuccess = () => resolve(req.result === undefined ? null : req.result);
      req.onerror = () => reject(req.error);
    });
  }

  async put(storeName, value) {
    assertValidStore(storeName);
    await this.open();
    const record = normalizeRecordForStore(storeName, value);
    const schema = STORE_SCHEMAS[storeName];
    const keyVal = extractKeyPathValue(record, schema.keyPath);
    if (!isValidIdbKey(keyVal)) {
      throw new Error(`Invalid keyPath value for store '${storeName}'.`);
    }

    if (this._inMemory) {
      const store = this._memStores.get(storeName);
      store.set(serializeKey(keyVal), record);
      return cloneRecord(record);
    }
    return new Promise((resolve, reject) => {
      const tx = this._db.transaction(storeName, "readwrite");
      const req = tx.objectStore(storeName).put(record);
      tx.oncomplete = () => resolve(cloneRecord(record));
      tx.onerror = () => reject(tx.error || req.error);
    });
  }

  async delete(storeName, key) {
    assertValidStore(storeName);
    await this.open();
    if (this._inMemory) {
      this._memStores.get(storeName).delete(serializeKey(key));
      return;
    }
    return new Promise((resolve, reject) => {
      const tx = this._db.transaction(storeName, "readwrite");
      const req = tx.objectStore(storeName).delete(key);
      tx.oncomplete = () => resolve();
      tx.onerror = () => reject(tx.error || req.error);
    });
  }

  async getAll(storeName) {
    assertValidStore(storeName);
    await this.open();
    if (this._inMemory) {
      return Array.from(this._memStores.get(storeName).values(), cloneRecord);
    }
    return new Promise((resolve, reject) => {
      const tx = this._db.transaction(storeName, "readonly");
      const req = tx.objectStore(storeName).getAll();
      req.onsuccess = () => resolve(Array.isArray(req.result) ? req.result : []);
      req.onerror = () => reject(req.error);
    });
  }

  async getAllByIndex(storeName, indexName, query = undefined) {
    assertValidStore(storeName);
    const schema = STORE_SCHEMAS[storeName];
    const indexSpec = schema.indexes.find((idx) => idx.name === indexName);
    if (!indexSpec) {
      throw new Error(`Unknown index '${indexName}' on store '${storeName}'.`);
    }
    await this.open();

    if (this._inMemory) {
      const matches = [];
      for (const rec of this._memStores.get(storeName).values()) {
        const idxKey = extractKeyPathValue(rec, indexSpec.keyPath);
        if (!isValidIdbKey(idxKey)) {
          continue;
        }
        if (matchesQuery(idxKey, query)) {
          matches.push({ idxKey, rec });
        }
      }
      matches.sort((a, b) => compareIdbValues(a.idxKey, b.idxKey));
      return matches.map((entry) => cloneRecord(entry.rec));
    }

    const idbQuery = toIdbIndexQuery(query);
    return new Promise((resolve, reject) => {
      const tx = this._db.transaction(storeName, "readonly");
      const index = tx.objectStore(storeName).index(indexName);
      const req = idbQuery === undefined ? index.getAll() : index.getAll(idbQuery);
      req.onsuccess = () => resolve(Array.isArray(req.result) ? req.result : []);
      req.onerror = () => reject(req.error);
    });
  }

  async clear(storeName) {
    assertValidStore(storeName);
    await this.open();
    if (this._inMemory) {
      this._memStores.get(storeName).clear();
      return;
    }
    return new Promise((resolve, reject) => {
      const tx = this._db.transaction(storeName, "readwrite");
      tx.objectStore(storeName).clear();
      tx.oncomplete = () => resolve();
      tx.onerror = () => reject(tx.error);
    });
  }

  async _replaceStoresAtomically(storeRecordsMap) {
    await this.open();
    const targetStores = Object.keys(storeRecordsMap);
    const validatedStores = {};

    // Pre-validate every record across all stores before mutating any store.
    for (const storeName of targetStores) {
      assertValidStore(storeName);
      const schema = STORE_SCHEMAS[storeName];
      const rawList = storeRecordsMap[storeName];
      if (!Array.isArray(rawList)) {
        throw new Error(`Expected array of records for store '${storeName}'.`);
      }
      const validatedList = [];
      for (const rawItem of rawList) {
        const record = normalizeRecordForStore(storeName, rawItem);
        const keyVal = extractKeyPathValue(record, schema.keyPath);
        if (!isValidIdbKey(keyVal)) {
          throw new Error(`Invalid keyPath value for store '${storeName}'.`);
        }
        validatedList.push({ keyStr: serializeKey(keyVal), record });
      }
      validatedStores[storeName] = validatedList;
    }

    if (this._inMemory) {
      for (const storeName of targetStores) {
        const map = this._memStores.get(storeName);
        map.clear();
        for (const entry of validatedStores[storeName]) {
          map.set(entry.keyStr, entry.record);
        }
      }
      return;
    }

    return new Promise((resolve, reject) => {
      const tx = this._db.transaction(targetStores, "readwrite");
      let settled = false;
      const fail = (err) => {
        if (!settled) {
          settled = true;
          reject(err);
        }
      };
      tx.oncomplete = () => {
        if (!settled) {
          settled = true;
          resolve();
        }
      };
      tx.onerror = () => fail(tx.error || new Error("IndexedDB transaction failed"));
      tx.onabort = () => fail(tx.error || new Error("IndexedDB transaction aborted"));

      try {
        for (const storeName of targetStores) {
          const store = tx.objectStore(storeName);
          store.clear();
          for (const entry of validatedStores[storeName]) {
            store.put(entry.record);
          }
        }
      } catch (err) {
        try {
          tx.abort();
        } catch (_) {
          // Ignore abort errors if the transaction is already inactive.
        }
        fail(err);
      }
    });
  }

  async _populateFromSeed(seedData, { clearAllStores = false } = {}) {
    const seed = seedData && typeof seedData === "object" ? seedData : {};
    const storeMap = {};
    const targetStores = clearAllStores ? STORE_NAMES : Object.keys(seed).filter((k) => STORE_NAMES.includes(k));
    for (const storeName of targetStores) {
      if (storeName === "parent_settings") {
        storeMap[storeName] = normalizeParentSettingsEntries(seed.parent_settings);
      } else {
        const arr = Array.isArray(seed[storeName]) ? seed[storeName] : [];
        storeMap[storeName] = arr;
      }
    }
    if (!storeMap.parent_settings) {
      storeMap.parent_settings = [];
    }
    // Mark demo seed applied so deleted profiles do not auto-reseed unexpectedly.
    const hasSeededFlag = storeMap.parent_settings.some((e) => e.key === "__demo_seeded");
    if (!hasSeededFlag) {
      storeMap.parent_settings.push({ key: "__demo_seeded", value: true });
    }
    await this._replaceStoresAtomically(storeMap);
  }

  /**
   * Populate stores from `seedData` only when `profiles` is empty and `__demo_seeded` is absent.
   * @param {Record<string, any>} seedData
   * @returns {Promise<boolean>}
   */
  async seedIfEmpty(seedData) {
    await this.open();
    const existingProfiles = await this.getAll("profiles");
    const seededFlag = await this.get("parent_settings", "__demo_seeded");
    if (existingProfiles.length > 0 || seededFlag?.value === true) {
      return false;
    }
    await this._populateFromSeed(seedData, { clearAllStores: false });
    return true;
  }

  /**
   * Wipe all 11 stores and restore fresh demo seed data.
   * @param {Record<string, any>} seedData
   */
  async resetDemoData(seedData) {
    await this._populateFromSeed(seedData, { clearAllStores: true });
  }

  /**
   * Export portable backup JSON including `avatars` WebP data URLs and excluding
   * raw `telemetry_events`, PIN/recovery hashes, and `__receipts:*` entries.
   * @param {{ mode?: string }} [options]
   */
  async exportBackupJson(options = {}) {
    await this.open();
    const data = {};
    for (const storeName of BACKUP_STORES) {
      const rows = await this.getAll(storeName);
      if (storeName === "parent_settings") {
        data[storeName] = rows.filter((entry) => {
          const k = String(entry?.key || "");
          if (EXCLUDED_SETTING_KEYS.has(k)) {
            return false;
          }
          if (k.startsWith("__receipts:")) {
            return false;
          }
          return true;
        });
      } else {
        data[storeName] = rows;
      }
    }
    return {
      schema_version: BACKUP_SCHEMA_VERSION,
      exported_at: Date.now(),
      mode: options.mode || this._mode || "offline",
      data,
    };
  }

  /**
   * Validate and atomically restore a `mq_offline_backup_v1` JSON payload.
   * Preserves local PIN/recovery hashes if already configured.
   * @param {Record<string, any>} payload
   */
  async importBackupJson(payload) {
    if (!payload || typeof payload !== "object") {
      throw new Error("Invalid backup payload: expected JSON object.");
    }
    if (payload.schema_version !== BACKUP_SCHEMA_VERSION) {
      throw new Error(
        `Unsupported backup schema_version '${String(payload.schema_version)}'; expected '${BACKUP_SCHEMA_VERSION}'.`
      );
    }
    const data = payload.data;
    if (!data || typeof data !== "object") {
      throw new Error("Invalid backup payload: missing 'data' object.");
    }
    if (!Array.isArray(data.profiles)) {
      throw new Error("Invalid backup payload: 'data.profiles' must be an array.");
    }
    for (const prof of data.profiles) {
      if (
        !prof ||
        typeof prof !== "object" ||
        typeof prof.profile_id !== "string" ||
        !prof.profile_id.trim() ||
        typeof prof.display_name !== "string" ||
        !prof.display_name.trim()
      ) {
        throw new Error("Invalid backup payload: every profile must include profile_id and display_name.");
      }
    }

    const arrayStores = [
      "stage_progress",
      "variant_exposure",
      "daily_missions",
      "profile_reward_meta",
      "profile_outfits",
      "profile_secret_base",
      "avatars",
    ];
    for (const storeName of arrayStores) {
      if (data[storeName] !== undefined && !Array.isArray(data[storeName])) {
        throw new Error(`Invalid backup payload: 'data.${storeName}' must be an array.`);
      }
    }

    const settingsEntries = normalizeParentSettingsEntries(data.parent_settings);
    if (
      data.parent_settings !== undefined &&
      !Array.isArray(data.parent_settings) &&
      typeof data.parent_settings !== "object"
    ) {
      throw new Error("Invalid backup payload: 'data.parent_settings' must be an array or object.");
    }

    // Preserve local authentication credentials so restoring progress does not wipe the PIN lock.
    const existingPin = await this.get("parent_settings", "pin_hash_sha256");
    const existingRecovery = await this.get("parent_settings", "recovery_code_hash_sha256");
    const filteredSettings = settingsEntries.filter(
      (entry) =>
        !EXCLUDED_SETTING_KEYS.has(entry.key) &&
        !String(entry.key).startsWith("__receipts:")
    );
    if (existingPin) {
      filteredSettings.push(existingPin);
    }
    if (existingRecovery) {
      filteredSettings.push(existingRecovery);
    }

    const storeMap = {
      profiles: data.profiles,
      stage_progress: data.stage_progress || [],
      variant_exposure: data.variant_exposure || [],
      daily_missions: data.daily_missions || [],
      profile_reward_meta: data.profile_reward_meta || [],
      profile_outfits: data.profile_outfits || [],
      profile_secret_base: data.profile_secret_base || [],
      parent_settings: filteredSettings,
      avatars: data.avatars || [],
      active_encounter_checkpoint: [],
      telemetry_events: [],
    };

    await this._replaceStoresAtomically(storeMap);
  }
}

OfflineStorage.prototype.hashSecret = hashSecret;
OfflineStorage.prototype.verifySecret = verifySecret;
OfflineStorage.prototype.createRecoveryCode = createRecoveryCode;
