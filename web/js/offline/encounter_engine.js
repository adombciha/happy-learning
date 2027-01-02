/**
 * Meow Quest Offline — Encounter State Machine
 * Mirrors `app/services/encounter_service.py` for Shuffle-Bag variant draw,
 * Two-Lock math/clock/fraction, micro-comic, English/Chinese quests,
 * stateful puzzles (`tower_hanoi_v1`, `rule_grid_v1`, `math_path_v1`),
 * L0 -> L2 -> guided_completion escalation, boss_armor recharge subround,
 * FIFO 100-entry receipt idempotency, and reasoning telemetry emission.
 */

import {
  applyPuzzleMove,
  computeLogicSlotScore,
  initPuzzleState,
  sanitizeVariantForClient,
} from "./puzzle_engine.js";
import {
  buildQuotaSnapshot,
  computeProfileQuotaStatus,
  computeRestRemainingSec,
  getLocalDateAndNextMidnight,
  prepareLedgerForSessionStart,
  resolveQuotaConfig,
  settleGraceOrCap,
} from "./quota_engine.js";
import {
  getTodayLedger,
  normalizeCharactersMap,
  parseUnlockedParts,
  recordStageClearForRewards,
} from "./reward_engine.js";

export const CLOSURE_DEMO_DURATION_MS = 2000;
export const MAX_ATTEMPT_RECEIPTS = 100;

export const STATEFUL_PUZZLE_INTERACTION_TYPES = new Set([
  "tower_hanoi_v1",
  "rule_grid_v1",
  "math_path_v1",
]);

export const TWO_LOCK_INTERACTION_TYPES = new Set([
  "two_lock_math_v1",
  "clock_face_v1",
  "fraction_v1",
]);

export class EncounterError extends Error {
  constructor(statusCode, detail) {
    super(detail);
    this.name = "EncounterError";
    this.statusCode = statusCode;
    this.status = statusCode;
    this.detail = detail;
  }
}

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

async function ensurePackBootstrap(packStore) {
  if (!packStore.getCurriculumGraph() || !packStore.getWorldManifest()) {
    await packStore.loadBootstrap();
  }
}

/**
 * CPython-compatible MT19937 PRNG seeded with SHA-256(seedStr) as a 256-bit big-endian integer.
 * Matches `random.Random(int.from_bytes(hashlib.sha256(seed_str.encode()).digest(), "big"))`.
 */
class SeededPythonRandom {
  constructor(seedBigInt) {
    this.N = 624;
    this.M = 397;
    this.MATRIX_A = 0x9908b0df;
    this.UPPER_MASK = 0x80000000;
    this.LOWER_MASK = 0x7fffffff;
    this.mt = new Uint32Array(this.N);
    this.mti = this.N + 1;
    this._initByBigInt(seedBigInt);
  }

  _initGenrand(s) {
    this.mt[0] = s >>> 0;
    for (let mti = 1; mti < this.N; mti += 1) {
      const prev = this.mt[mti - 1] ^ (this.mt[mti - 1] >>> 30);
      this.mt[mti] = (Math.imul(1812433253, prev) + mti) >>> 0;
    }
    this.mti = this.N;
  }

  _initByArray(initKey) {
    this._initGenrand(19650218);
    let i = 1;
    let j = 0;
    let k = this.N > initKey.length ? this.N : initKey.length;
    for (; k > 0; k -= 1) {
      const prev = this.mt[i - 1] ^ (this.mt[i - 1] >>> 30);
      this.mt[i] =
        ((this.mt[i] ^ Math.imul(prev, 1664525)) + initKey[j] + j) >>> 0;
      i += 1;
      j += 1;
      if (i >= this.N) {
        this.mt[0] = this.mt[this.N - 1];
        i = 1;
      }
      if (j >= initKey.length) {
        j = 0;
      }
    }
    for (k = this.N - 1; k > 0; k -= 1) {
      const prev = this.mt[i - 1] ^ (this.mt[i - 1] >>> 30);
      this.mt[i] = ((this.mt[i] ^ Math.imul(prev, 1566083941)) - i) >>> 0;
      i += 1;
      if (i >= this.N) {
        this.mt[0] = this.mt[this.N - 1];
        i = 1;
      }
    }
    this.mt[0] = 0x80000000;
  }

  _initByBigInt(seedBigInt) {
    let n = seedBigInt < 0n ? -seedBigInt : seedBigInt;
    const key = [];
    while (n > 0n) {
      key.push(Number(n & 0xffffffffn));
      n >>= 32n;
    }
    if (key.length === 0) {
      key.push(0);
    }
    this._initByArray(key);
  }

  genrandUint32() {
    let y;
    if (this.mti >= this.N) {
      let kk = 0;
      for (; kk < this.N - this.M; kk += 1) {
        y = (this.mt[kk] & this.UPPER_MASK) | (this.mt[kk + 1] & this.LOWER_MASK);
        this.mt[kk] =
          this.mt[kk + this.M] ^ (y >>> 1) ^ (y & 1 ? this.MATRIX_A : 0);
      }
      for (; kk < this.N - 1; kk += 1) {
        y = (this.mt[kk] & this.UPPER_MASK) | (this.mt[kk + 1] & this.LOWER_MASK);
        this.mt[kk] =
          this.mt[kk + (this.M - this.N)] ^ (y >>> 1) ^ (y & 1 ? this.MATRIX_A : 0);
      }
      y = (this.mt[this.N - 1] & this.UPPER_MASK) | (this.mt[0] & this.LOWER_MASK);
      this.mt[this.N - 1] =
        this.mt[this.M - 1] ^ (y >>> 1) ^ (y & 1 ? this.MATRIX_A : 0);
      this.mti = 0;
    }
    y = this.mt[this.mti];
    this.mti += 1;
    y ^= y >>> 11;
    y ^= (y << 7) & 0x9d2c5680;
    y ^= (y << 15) & 0xefc60000;
    y ^= y >>> 18;
    return y >>> 0;
  }

  getrandbits(k) {
    if (k <= 0) {
      return 0;
    }
    if (k <= 32) {
      return this.genrandUint32() >>> (32 - k);
    }
    // Not needed for small shuffle arrays, but safe fallback.
    let acc = 0;
    let rem = k;
    let shift = 0;
    while (rem > 0) {
      const take = Math.min(32, rem);
      const bits = this.genrandUint32() >>> (32 - take);
      acc += bits * 2 ** shift;
      shift += take;
      rem -= take;
    }
    return acc;
  }

  randbelow(n) {
    if (n <= 1) {
      return 0;
    }
    const k = n.toString(2).length;
    let r = this.getrandbits(k);
    while (r >= n) {
      r = this.getrandbits(k);
    }
    return r;
  }

  shuffle(arr) {
    for (let i = arr.length - 1; i >= 1; i -= 1) {
      const j = this.randbelow(i + 1);
      const tmp = arr[i];
      arr[i] = arr[j];
      arr[j] = tmp;
    }
    return arr;
  }
}

async function seededRng(seedStr) {
  const c = globalThis.crypto;
  if (!c || !c.subtle) {
    throw new Error("Web Crypto API (crypto.subtle) is unavailable.");
  }
  const encoded = new TextEncoder().encode(String(seedStr));
  const digest = await c.subtle.digest("SHA-256", encoded);
  const bytes = new Uint8Array(digest);
  const hex = Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
  return new SeededPythonRandom(BigInt(`0x${hex}`));
}

function resolveProfileId(profileOrId) {
  if (typeof profileOrId === "string") {
    return profileOrId;
  }
  if (profileOrId && typeof profileOrId === "object" && profileOrId.profile_id) {
    return String(profileOrId.profile_id);
  }
  throw new EncounterError(400, "Invalid profile reference.");
}

async function resolveProfileRecord(storage, profileOrId) {
  const profileId = resolveProfileId(profileOrId);
  const stored = await storage.get("profiles", profileId);
  if (stored) {
    return stored;
  }
  if (profileOrId && typeof profileOrId === "object" && profileOrId.profile_id) {
    return profileOrId;
  }
  return null;
}

async function isDemoRelaxedQuota(storage) {
  const setting = await storage.get("parent_settings", "demo_relaxed_quota");
  if (setting && typeof setting.value === "boolean") {
    return setting.value;
  }
  return false;
}

async function getStagesProgressMap(storage, profileId) {
  const rows = await storage.getAllByIndex("stage_progress", "by_profile", profileId);
  const map = new Map();
  for (const r of rows) {
    map.set(String(r.stage_id), r);
  }
  return map;
}

/**
 * Build stage_manifest with resolved unlock/cleared progress for profile_id.
 */
export async function buildStageManifest(storage, packStore, profileOrId) {
  await ensurePackBootstrap(packStore);
  const profileId = resolveProfileId(profileOrId);
  const curriculum = packStore.getCurriculumGraph() || { stages: [], chapters: [] };
  const progressMap = await getStagesProgressMap(storage, profileId);
  const sortedStages = [...(curriculum.stages || [])].sort(
    (a, b) => Number(a.order || 0) - Number(b.order || 0)
  );

  const stagesOut = [];
  for (const stage of sortedStages) {
    const row = progressMap.get(String(stage.stage_id));
    let prog;
    if (row) {
      prog = {
        status: row.status,
        stars: Number(row.stars || 0),
        independent_rate: Number(row.independent_rate || 0.0),
      };
    } else {
      let status = "locked";
      if (!stage.unlock_after_stage_id) {
        status = "available";
      } else {
        const prereq = progressMap.get(String(stage.unlock_after_stage_id));
        if (prereq && prereq.status === "cleared") {
          status = "available";
        }
      }
      prog = { status, stars: 0, independent_rate: 0.0 };
    }
    const clonedStage = deepClone(stage);
    if (!("title_en" in clonedStage)) {
      clonedStage.title_en = stage.title_en ?? null;
    }
    stagesOut.push({ ...clonedStage, progress: prog });
  }

  const chaptersOut = (curriculum.chapters || []).map((ch) => {
    const cloned = deepClone(ch);
    if (!("title_en" in cloned)) {
      cloned.title_en = ch?.title_en ?? null;
    }
    return cloned;
  });

  return {
    pack_version: packStore.config?.packVersion || "",
    chapters: chaptersOut,
    stages: stagesOut,
    audio_manifest: deepClone(packStore.getAudioManifest() || {}),
    rule_feedback_catalog: deepClone(packStore.getRuleFeedbackCatalog() || {}),
  };
}

function getLocalStartOfDaySec(timezone, nowSec) {
  const { local_date } = getLocalDateAndNextMidnight(timezone, nowSec);
  const { next_midnight_ts: prevMidnight } = getLocalDateAndNextMidnight(
    timezone,
    nowSec - 86400
  );
  const prevCheck = getLocalDateAndNextMidnight(timezone, prevMidnight);
  if (prevCheck.local_date === local_date) {
    return prevMidnight;
  }
  const { next_midnight_ts } = getLocalDateAndNextMidnight(timezone, nowSec);
  return next_midnight_ts - 86400;
}

async function isFirstStageEntryToday(storage, profileId, stageId, now) {
  const settings = await storage.getAll("parent_settings");
  const cfg = resolveQuotaConfig(settings);
  const startOfDaySec = getLocalStartOfDaySec(cfg.timezone, now);
  const events = await storage.getAllByIndex("telemetry_events", "by_profile_ts", {
    lower: [profileId, startOfDaySec * 1000],
    upper: [profileId, Number.MAX_SAFE_INTEGER],
  });
  return !events.some((evt) => String(evt.stage_id || "") === String(stageId));
}

async function drawVariantFromPool(
  storage,
  packStore,
  {
    profileId,
    stageId,
    slotId,
    poolId,
    excludeVariantId = null,
    shuffleSeedExtra = "",
  }
) {
  const pool = await packStore.getPool(poolId);
  if (!pool) {
    throw new EncounterError(500, `Variant pool '${poolId}' missing from pack.`);
  }
  const activeVariants = (pool.variants || [])
    .filter((v) => v && v.active !== false)
    .map((v) => deepClone(v));
  if (activeVariants.length === 0) {
    throw new EncounterError(500, `Variant pool '${poolId}' has no active variants.`);
  }

  const exposureRows = await storage.getAllByIndex("variant_exposure", "by_profile_pool", [
    profileId,
    poolId,
  ]);
  const expByVid = new Map(exposureRows.map((r) => [String(r.variant_id), r]));
  let maxSeq = 0;
  for (const r of exposureRows) {
    const seq = Number(r.last_seen_seq || 0);
    if (seq > maxSeq) maxSeq = seq;
  }

  const seenCounts = activeVariants.map((v) => {
    const row = expByVid.get(String(v.variant_id));
    return row ? Number(row.seen_count || 0) : 0;
  });
  let currentCycle = Math.min(...seenCounts);

  // Check sibling first draw only if cycle === 0 and all seenCounts === 0
  let siblingFirstVid = null;
  if (currentCycle === 0 && activeVariants.length >= 2 && seenCounts.every((c) => c === 0)) {
    const allExp = await storage.getAll("variant_exposure");
    const sibRows = allExp
      .filter(
        (r) =>
          String(r.profile_id) !== String(profileId) &&
          String(r.pool_id) === String(poolId) &&
          Number(r.seen_count || 0) > 0
      )
      .sort((a, b) => Number(a.last_seen_seq || 0) - Number(b.last_seen_seq || 0));
    if (sibRows.length > 0) {
      siblingFirstVid = String(sibRows[0].variant_id);
    }
  }

  async function shuffledForCycle(cycle) {
    const ordered = [...activeVariants].sort((a, b) => {
      const sa = String(a.variant_id);
      const sb = String(b.variant_id);
      return sa < sb ? -1 : sa > sb ? 1 : 0;
    });
    const rng = await seededRng(`${profileId}|${stageId}|${slotId}|${cycle}`);
    rng.shuffle(ordered);
    if (
      cycle === 0 &&
      ordered.length >= 2 &&
      siblingFirstVid !== null &&
      String(ordered[0].variant_id) === siblingFirstVid
    ) {
      const tmp = ordered[0];
      ordered[0] = ordered[1];
      ordered[1] = tmp;
    }
    return ordered;
  }

  const ordered = await shuffledForCycle(currentCycle);
  let candidates = ordered.filter((v) => {
    const seen = Number(expByVid.get(String(v.variant_id))?.seen_count || 0);
    return seen === currentCycle && String(v.variant_id) !== String(excludeVariantId);
  });

  if (candidates.length === 0) {
    const nextCycle = currentCycle + 1;
    const orderedNext = await shuffledForCycle(nextCycle);
    candidates = orderedNext.filter(
      (v) => String(v.variant_id) !== String(excludeVariantId)
    );
    if (candidates.length === 0) {
      candidates = orderedNext;
    }
    currentCycle = nextCycle;
  }

  const chosen = deepClone(candidates[0]);
  const chosenVid = String(chosen.variant_id);
  const nextSeq = maxSeq + 1;

  const prevRow = expByVid.get(chosenVid);
  await storage.put("variant_exposure", {
    profile_id: profileId,
    pool_id: poolId,
    variant_id: chosenVid,
    seen_count: (prevRow ? Number(prevRow.seen_count || 0) : 0) + 1,
    pool_cycle: currentCycle,
    last_seen_seq: nextSeq,
    last_outcome: "served",
  });

  const payload = chosen.payload;
  if (payload && typeof payload === "object") {
    if (Array.isArray(payload.lock2_options)) {
      const optRng = await seededRng(
        `${profileId}|${chosenVid}|${nextSeq}|${shuffleSeedExtra}`
      );
      const opts = [...payload.lock2_options];
      optRng.shuffle(opts);
      payload.lock2_options = opts;
    } else if (
      pool.interaction_type === "english_quest_v1" &&
      Array.isArray(payload.options)
    ) {
      const optRng = await seededRng(
        `${profileId}|${chosenVid}|${nextSeq}|${shuffleSeedExtra}`
      );
      const opts = [...payload.options];
      optRng.shuffle(opts);
      payload.options = opts;
    } else if (pool.interaction_type === "chinese_quest_v1") {
      const optRng = await seededRng(
        `${profileId}|${chosenVid}|${nextSeq}|${shuffleSeedExtra}`
      );
      if (Array.isArray(payload.blocks) && payload.blocks.length > 1) {
        const blks = [...payload.blocks];
        optRng.shuffle(blks);
        payload.blocks = blks;
      }
      if (Array.isArray(payload.action_options) && payload.action_options.length > 1) {
        const aopts = [...payload.action_options];
        optRng.shuffle(aopts);
        payload.action_options = aopts;
      }
    }
  }

  return chosen;
}

async function findVariantInPool(packStore, poolId, variantId) {
  let pool;
  try {
    pool = await packStore.getPool(poolId);
  } catch (_) {
    return null;
  }
  if (!pool) {
    return null;
  }
  for (const v of pool.variants || []) {
    if (v && v.variant_id === variantId && v.active !== false) {
      return deepClone(v);
    }
  }
  return null;
}

function formatVariantResponse(
  rawVariant,
  {
    slotId,
    slotKind,
    interactionType,
    scaffoldLevel,
    currentLockStep,
    lock1Passed,
    isFirstStageEntryToday = false,
  }
) {
  const cleaned = sanitizeVariantForClient(rawVariant);
  return {
    variant_id: cleaned.variant_id,
    pool_id: cleaned.pool_id,
    slot_id: slotId,
    slot_kind: slotKind,
    interaction_type: interactionType,
    layout_frame: cleaned.layout_frame ?? null,
    scaffold_level: scaffoldLevel,
    current_lock_step: currentLockStep ?? null,
    lock1_passed: Boolean(lock1Passed),
    story_panels: cleaned.story_panels || [],
    payload: cleaned.payload || {},
    is_first_stage_entry_today: Boolean(isFirstStageEntryToday),
  };
}

function findSlot(stage, slotId) {
  const found = (stage.slots || []).find((s) => String(s.slot_id) === String(slotId));
  if (!found) {
    throw new EncounterError(404, `Slot '${slotId}' not found in stage '${stage.stage_id}'.`);
  }
  return deepClone(found);
}

function decodeCpFrame(cp, field, jsonField) {
  if (cp[field] && typeof cp[field] === "object") {
    return deepClone(cp[field]);
  }
  if (typeof cp[jsonField] === "string" && cp[jsonField]) {
    try {
      return JSON.parse(cp[jsonField]);
    } catch (_) {
      return null;
    }
  }
  return null;
}

/**
 * Load `active_encounter_checkpoint` and perform Missing-ID fallback if the stage or variant vanished.
 */
export async function loadCheckpointWithFallback(
  storage,
  packStore,
  profile,
  stageManifestOrOpts = null,
  maybeOpts = {}
) {
  await ensurePackBootstrap(packStore);
  const profileId = resolveProfileId(profile);

  let stageManifest = stageManifestOrOpts;
  let opts = maybeOpts || {};
  if (
    stageManifestOrOpts &&
    typeof stageManifestOrOpts === "object" &&
    !("stages" in stageManifestOrOpts) &&
    ("nowTs" in stageManifestOrOpts || Object.keys(stageManifestOrOpts).length === 0)
  ) {
    opts = stageManifestOrOpts;
    stageManifest = null;
  }

  const now = Math.trunc(
    opts.nowTs !== undefined && opts.nowTs !== null ? opts.nowTs : Date.now() / 1000
  );

  const cp = await storage.get("active_encounter_checkpoint", profileId);
  if (!cp) {
    return null;
  }

  const cpStageId = String(cp.stage_id);
  const activePackVersion = packStore.config?.packVersion || String(cp.content_pack_version || "");
  const packVersion = String(cp.content_pack_version || activePackVersion);

  let stage = null;
  if (stageManifest && Array.isArray(stageManifest.stages)) {
    stage = stageManifest.stages.find((s) => String(s.stage_id) === cpStageId) || null;
  } else {
    stage = packStore.getStageSpec(cpStageId);
  }

  if (!stage) {
    await storage.delete("active_encounter_checkpoint", profileId);
    return null;
  }

  const bossFrame = decodeCpFrame(cp, "boss_frame", "boss_frame_json");
  const rechargeFrame = decodeCpFrame(cp, "recharge_frame", "recharge_frame_json");
  if (!bossFrame) {
    await storage.delete("active_encounter_checkpoint", profileId);
    return null;
  }

  const isRecharge = cp.phase === "recharge_subround" && rechargeFrame !== null;
  const activeFrame = isRecharge ? rechargeFrame : bossFrame;
  let slot;
  try {
    slot = findSlot(stage, String(bossFrame.slot_id));
  } catch (_) {
    await storage.delete("active_encounter_checkpoint", profileId);
    return null;
  }

  const poolId = String(isRecharge ? rechargeFrame.pool_id : slot.pool_ref);
  const activeVid = String(activeFrame.active_variant_id || "");
  let foundVariant = await findVariantInPool(packStore, poolId, activeVid);

  if (!foundVariant) {
    foundVariant = await drawVariantFromPool(storage, packStore, {
      profileId,
      stageId: stage.stage_id,
      slotId: String(slot.slot_id),
      poolId,
      excludeVariantId: null,
    });
    activeFrame.active_variant_id = foundVariant.variant_id;
    activeFrame.last_served_variant_id = foundVariant.variant_id;
    activeFrame.lock1_passed = false;
    activeFrame.current_lock_step =
      TWO_LOCK_INTERACTION_TYPES.has(slot.interaction_type) || isRecharge ? 1 : null;

    if (!isRecharge && STATEFUL_PUZZLE_INTERACTION_TYPES.has(String(slot.interaction_type))) {
      bossFrame.scaffold_level = "L0";
      bossFrame.puzzle_state = initPuzzleState({
        ...foundVariant,
        interaction_type: String(slot.interaction_type),
      });
    }

    await storage.put("active_encounter_checkpoint", {
      ...cp,
      content_pack_version: packVersion,
      boss_frame: bossFrame,
      recharge_frame: rechargeFrame,
      updated_at: now,
    });
  }

  const interactionType = isRecharge ? "two_lock_math_v1" : String(slot.interaction_type);
  const slotKind = isRecharge ? "diagnostic_recharge" : String(slot.slot_kind);
  const formattedVariant = formatVariantResponse(foundVariant, {
    slotId: String(slot.slot_id),
    slotKind,
    interactionType,
    scaffoldLevel: String(activeFrame.scaffold_level || "L0"),
    currentLockStep: activeFrame.current_lock_step ?? null,
    lock1Passed: Boolean(activeFrame.lock1_passed),
    isFirstStageEntryToday: false,
  });

  return {
    profile_id: profileId,
    checkpoint_schema_version: Number(cp.checkpoint_schema_version || 1),
    content_pack_version: packVersion,
    stage_id: String(cp.stage_id),
    phase: String(cp.phase),
    boss_hp_current: Number(cp.boss_hp_current || 0),
    boss_hp_max: Number(cp.boss_hp_max || 0),
    recharge_charges: Number(cp.recharge_charges || 0),
    boss_frame: bossFrame,
    recharge_frame: rechargeFrame,
    last_turn_seq: Number(cp.last_turn_seq || 0),
    active_variant: formattedVariant,
  };
}

/**
 * Validate quota & unlock rules, initialize or resume checkpoint, and serve variant.
 */
export async function startEncounter(
  storage,
  packStore,
  profile,
  stageId,
  { resume = true, nowTs = undefined, packVersion = undefined } = {}
) {
  await ensurePackBootstrap(packStore);
  const profileId = resolveProfileId(profile);
  const now = Math.trunc(nowTs !== undefined && nowTs !== null ? nowTs : Date.now() / 1000);
  const demoRelaxed = await isDemoRelaxedQuota(storage);
  const { ledger, cfg } = await getTodayLedger(storage, profileId, now);

  if (!demoRelaxed) {
    if (["turn_cooldown", "single_rest", "daily_locked"].includes(ledger.status)) {
      throw new EncounterError(
        409,
        `Cannot start new stage while quota status is '${ledger.status}'.`
      );
    }
    if (ledger.status === "twilight" || ledger.status === "grace") {
      const existingCp = await loadCheckpointWithFallback(storage, packStore, profileId, {
        nowTs: now,
      });
      if (resume && existingCp && String(existingCp.stage_id) === String(stageId)) {
        const variantOut = { ...existingCp.active_variant };
        const checkpointOut = { ...existingCp };
        delete checkpointOut.active_variant;
        return {
          checkpoint: checkpointOut,
          variant: variantOut,
          ui_phase: "ENCOUNTER",
        };
      }
      throw new EncounterError(
        409,
        `Cannot start new stage while quota status is '${ledger.status}'.`
      );
    }
  }

  const stage = packStore.getStageSpec(stageId);
  if (!stage) {
    throw new EncounterError(404, `Stage '${stageId}' not found.`);
  }
  if (!Array.isArray(stage.slots) || stage.slots.length === 0) {
    throw new EncounterError(500, `Stage '${stageId}' has no slots.`);
  }

  const isStatefulStage = stage.slots.some((s) =>
    STATEFUL_PUZZLE_INTERACTION_TYPES.has(s.interaction_type)
  );
  if (resume && isStatefulStage) {
    const existingCp = await loadCheckpointWithFallback(storage, packStore, profileId, {
      nowTs: now,
    });
    if (existingCp && String(existingCp.stage_id) === String(stageId)) {
      const variantOut = { ...existingCp.active_variant };
      const checkpointOut = { ...existingCp };
      delete checkpointOut.active_variant;
      return {
        checkpoint: checkpointOut,
        variant: variantOut,
        ui_phase: "ENCOUNTER",
      };
    }
  }

  const progressMap = await getStagesProgressMap(storage, profileId);
  const existingProg = progressMap.get(String(stageId)) || null;
  if (stage.unlock_after_stage_id && !existingProg) {
    const prereq = progressMap.get(String(stage.unlock_after_stage_id));
    if (!prereq || prereq.status !== "cleared") {
      throw new EncounterError(
        409,
        `Stage '${stageId}' requires clearing '${stage.unlock_after_stage_id}' first.`
      );
    }
  }
  if (existingProg && existingProg.status === "locked") {
    throw new EncounterError(409, `Stage '${stageId}' is currently locked.`);
  }

  const firstSlot = stage.slots[0];
  const isStatefulFirst = STATEFUL_PUZZLE_INTERACTION_TYPES.has(firstSlot.interaction_type);
  const schemaVersion = isStatefulFirst ? 2 : 1;
  const bossHpMax = stage.slots
    .filter((s) => s.slot_kind === "boss_armor")
    .reduce((acc, s) => acc + Number(s.boss_damage_weight ?? 1), 0);
  const bossHpCurrent = bossHpMax;
  const firstEntryToday = await isFirstStageEntryToday(storage, profileId, stageId, now);
  const effectivePackVersion = String(packVersion || packStore.config?.packVersion || "");

  const drawn = await drawVariantFromPool(storage, packStore, {
    profileId,
    stageId: String(stageId),
    slotId: String(firstSlot.slot_id),
    poolId: String(firstSlot.pool_ref),
  });

  const lockStep = TWO_LOCK_INTERACTION_TYPES.has(firstSlot.interaction_type) ? 1 : null;
  const bossFrame = {
    slot_id: firstSlot.slot_id,
    slot_index: 0,
    completed_slot_ids: [],
    independent_slot_ids: [],
    assisted_slot_ids: [],
    active_variant_id: drawn.variant_id,
    current_lock_step: lockStep,
    lock1_passed: false,
    last_served_variant_id: drawn.variant_id,
    last_failed_variant_id: null,
    consecutive_misses: 0,
    scaffold_level: "L0",
  };
  if (isStatefulFirst) {
    bossFrame.slot_scores = {};
    bossFrame.puzzle_state = initPuzzleState({
      ...drawn,
      interaction_type: firstSlot.interaction_type,
    });
  }

  const checkpointRecord = {
    profile_id: profileId,
    checkpoint_schema_version: schemaVersion,
    content_pack_version: effectivePackVersion,
    stage_id: String(stageId),
    phase: "boss_frame",
    boss_hp_current: bossHpCurrent,
    boss_hp_max: bossHpMax,
    recharge_charges: 0,
    boss_frame: bossFrame,
    recharge_frame: null,
    last_turn_seq: 0,
    updated_at: now,
  };
  await storage.put("active_encounter_checkpoint", checkpointRecord);

  if (!existingProg) {
    await storage.put("stage_progress", {
      profile_id: profileId,
      stage_id: String(stageId),
      status: "in_progress",
      stars: 0,
      independent_rate: 0.0,
      cleared_at: null,
      updated_at: now,
    });
  } else if (existingProg.status === "available") {
    await storage.put("stage_progress", {
      ...existingProg,
      status: "in_progress",
      updated_at: now,
    });
  }

  const variantOut = formatVariantResponse(drawn, {
    slotId: String(firstSlot.slot_id),
    slotKind: String(firstSlot.slot_kind),
    interactionType: String(firstSlot.interaction_type),
    scaffoldLevel: "L0",
    currentLockStep: lockStep,
    lock1Passed: false,
    isFirstStageEntryToday: firstEntryToday,
  });
  const checkpointOut = { ...checkpointRecord };
  delete checkpointOut.updated_at;

  return {
    checkpoint: checkpointOut,
    variant: variantOut,
    ui_phase: "ENCOUNTER",
  };
}

function extractAnswerValue(answerPayload, interactionType, lockStep) {
  if (answerPayload && typeof answerPayload === "object" && !Array.isArray(answerPayload)) {
    if (interactionType === "two_lock_math_v1") {
      if (lockStep === 1) {
        for (const key of ["op", "value"]) {
          if (key in answerPayload && answerPayload[key] !== null && answerPayload[key] !== undefined) {
            return answerPayload[key];
          }
        }
        return null;
      }
      for (const key of ["answer", "value"]) {
        if (key in answerPayload && answerPayload[key] !== null && answerPayload[key] !== undefined) {
          return answerPayload[key];
        }
      }
      return null;
    }
    if (interactionType === "clock_face_v1") {
      if (lockStep === 1) {
        for (const key of ["hour", "answer", "value"]) {
          if (key in answerPayload && answerPayload[key] !== null && answerPayload[key] !== undefined) {
            return answerPayload[key];
          }
        }
        return null;
      }
      for (const key of ["minute", "time", "answer", "value"]) {
        if (key in answerPayload && answerPayload[key] !== null && answerPayload[key] !== undefined) {
          return answerPayload[key];
        }
      }
      return null;
    }
    if (interactionType === "fraction_v1") {
      for (const key of ["fraction", "answer", "value"]) {
        if (key in answerPayload && answerPayload[key] !== null && answerPayload[key] !== undefined) {
          return answerPayload[key];
        }
      }
      return null;
    }
    return "option_id" in answerPayload ? answerPayload.option_id : answerPayload.value;
  }
  return answerPayload;
}

function parseIntCandidate(val) {
  if (typeof val === "boolean" || val === null || val === undefined) {
    return null;
  }
  if (typeof val === "number") {
    return Number.isInteger(val) ? val : null;
  }
  if (typeof val === "string") {
    const trimmed = val.trim();
    if (!/^[+-]?\d+$/.test(trimmed)) {
      return null;
    }
    return Number.parseInt(trimmed, 10);
  }
  return null;
}

function buildClosureSpec(variant, interactionType) {
  const payload = variant?.payload || {};
  const layoutFrame = String(variant?.layout_frame || "");
  let mode = "compare_demo";
  let groups = [];

  if (interactionType === "two_lock_math_v1") {
    if (layoutFrame === "coin_purse_v1") {
      mode = "coin_demo";
    } else if (layoutFrame === "ruler_measure_v1") {
      mode = "ruler_demo";
    } else {
      const op = String(payload.op || "add");
      const modeMap = {
        add: "merge_demo",
        sub: "take_demo",
        cmp_diff: "compare_demo",
        mul: "group_demo",
        missing_mul: "group_demo",
        mul_add: "group_demo",
        mul_sub: "group_demo",
        div: "share_demo",
        div_rem: "share_demo",
      };
      mode = modeMap[op] || "merge_demo";
    }
    groups = (payload.visual_groups || []).map((x) => Number(x));
  } else if (interactionType === "clock_face_v1") {
    mode = "clock_demo";
    groups = (payload.visual_groups || []).map((x) => Number(x));
  } else if (interactionType === "fraction_v1") {
    mode = "fraction_demo";
    groups = (payload.visual_groups || []).map((x) => Number(x));
  } else if (interactionType === "english_quest_v1") {
    mode = "english_demo";
    groups = [];
  } else if (interactionType === "chinese_quest_v1") {
    mode = "chinese_demo";
    groups = [];
  }

  return {
    mode,
    highlight_groups: groups,
    duration_ms: CLOSURE_DEMO_DURATION_MS,
  };
}

function evaluateChineseQuestAnswer(payload, answerPayload) {
  const mode = String(payload?.mode || "");
  if (mode === "block_build") {
    if (!answerPayload || typeof answerPayload !== "object" || Array.isArray(answerPayload)) {
      return false;
    }
    const placements = answerPayload.placements;
    const expected = payload.expected_placements;
    if (
      !placements ||
      typeof placements !== "object" ||
      Array.isArray(placements) ||
      !expected ||
      typeof expected !== "object" ||
      Array.isArray(expected)
    ) {
      return false;
    }
    const expKeys = Object.keys(expected);
    if (expKeys.length === 0 || Object.keys(placements).length !== expKeys.length) {
      return false;
    }
    for (const bid of expKeys) {
      const got = placements[bid];
      const expPos = expected[bid];
      if (!Array.isArray(got) || got.length !== 2) {
        return false;
      }
      const g0 = parseIntCandidate(got[0]);
      const g1 = parseIntCandidate(got[1]);
      if (g0 === null || g1 === null || g0 !== Number(expPos[0]) || g1 !== Number(expPos[1])) {
        return false;
      }
    }
    return true;
  }
  if (mode === "order_blocks") {
    if (!answerPayload || typeof answerPayload !== "object" || Array.isArray(answerPayload)) {
      return false;
    }
    const gotOrder = answerPayload.order;
    const expOrder = payload.expected_order;
    if (!Array.isArray(gotOrder) || !Array.isArray(expOrder) || expOrder.length === 0) {
      return false;
    }
    if (gotOrder.length !== expOrder.length) {
      return false;
    }
    return gotOrder.every((x, idx) => String(x) === String(expOrder[idx]));
  }
  if (mode === "condition_pick") {
    if (!answerPayload || typeof answerPayload !== "object" || Array.isArray(answerPayload)) {
      return false;
    }
    const gotIds = answerPayload.selected_ids;
    const expIds = payload.expected_ids;
    if (!Array.isArray(gotIds) || !Array.isArray(expIds) || expIds.length === 0) {
      return false;
    }
    const gotSet = new Set(gotIds.map((x) => String(x)));
    const expSet = new Set(expIds.map((x) => String(x)));
    if (gotIds.length !== expIds.length || gotSet.size !== expSet.size) {
      return false;
    }
    for (const id of expSet) {
      if (!gotSet.has(id)) {
        return false;
      }
    }
    return true;
  }
  if (mode === "body_action") {
    const expAct = String(payload.expected_action || "");
    if (!expAct) {
      return false;
    }
    const gotAct =
      answerPayload && typeof answerPayload === "object" && !Array.isArray(answerPayload)
        ? answerPayload.action
        : answerPayload;
    return gotAct !== null && gotAct !== undefined && String(gotAct) === expAct;
  }
  return false;
}

async function getAttemptReceipts(storage, profileId) {
  const rec = await storage.get("parent_settings", `__receipts:${profileId}`);
  if (rec && Array.isArray(rec.value)) {
    return rec.value;
  }
  return [];
}

async function saveAttemptReceipt(storage, profileId, attemptId, responseObj, now) {
  const key = `__receipts:${profileId}`;
  const receipts = await getAttemptReceipts(storage, profileId);
  if (receipts.some((r) => r && r.attempt_id === attemptId)) {
    return;
  }
  const next = [...receipts, { attempt_id: attemptId, response: responseObj, created_at: now }];
  const capped = next.length > MAX_ATTEMPT_RECEIPTS ? next.slice(-MAX_ATTEMPT_RECEIPTS) : next;
  await storage.put("parent_settings", { key, value: capped });
}

async function updateVariantOutcome(storage, profileId, poolId, variantId, outcomeLabel) {
  const existing = await storage.get("variant_exposure", [profileId, poolId, variantId]);
  if (existing) {
    await storage.put("variant_exposure", {
      ...existing,
      last_outcome: outcomeLabel,
    });
  }
}

/**
 * Process one encounter attempt with FIFO-100 idempotency, Two-Lock gate, L0/L2/Recharge,
 * stateful puzzles, stage clear rewards, and reasoning telemetry emission.
 */
export async function submitAttempt(
  storage,
  packStore,
  profile,
  attemptPayload,
  { nowTs = undefined, sessionId = "offline_session", deviceId = "offline_device" } = {}
) {
  await ensurePackBootstrap(packStore);
  const profileId = resolveProfileId(profile);
  const now = Math.trunc(nowTs !== undefined && nowTs !== null ? nowTs : Date.now() / 1000);
  const req = attemptPayload || {};
  const attemptId = String(req.attempt_id || "");

  // 1. Idempotency check via FIFO-100 __receipts:<profile_id>
  if (attemptId) {
    const receipts = await getAttemptReceipts(storage, profileId);
    const existing = receipts.find((r) => r && r.attempt_id === attemptId);
    if (existing && existing.response) {
      return deepClone(existing.response);
    }
  }

  // 2. Load active checkpoint
  const cp = await storage.get("active_encounter_checkpoint", profileId);
  if (!cp) {
    throw new EncounterError(404, "No active encounter checkpoint found.");
  }
  if (String(cp.stage_id) !== String(req.stage_id)) {
    throw new EncounterError(
      409,
      `Active encounter is for stage '${cp.stage_id}', not '${req.stage_id}'.`
    );
  }

  const packVersion = String(cp.content_pack_version || packStore.config?.packVersion || "");
  const stage = packStore.getStageSpec(req.stage_id);
  if (!stage) {
    throw new EncounterError(404, `Stage '${req.stage_id}' not found.`);
  }

  const bossFrame = decodeCpFrame(cp, "boss_frame", "boss_frame_json");
  let rechargeFrame = decodeCpFrame(cp, "recharge_frame", "recharge_frame_json");
  let phase = String(cp.phase);
  const isRecharge = phase === "recharge_subround" && rechargeFrame !== null;
  const activeFrame = isRecharge ? rechargeFrame : bossFrame;

  const slot = findSlot(stage, String(bossFrame.slot_id));
  if (String(bossFrame.slot_id) !== String(req.slot_id)) {
    throw new EncounterError(
      409,
      `Expected slot_id '${bossFrame.slot_id}', got '${req.slot_id}'.`
    );
  }
  if (String(activeFrame.active_variant_id) !== String(req.variant_id)) {
    throw new EncounterError(
      409,
      `Expected active_variant_id '${activeFrame.active_variant_id}', got '${req.variant_id}'.`
    );
  }

  const interactionType = isRecharge ? "two_lock_math_v1" : String(slot.interaction_type);
  const poolId = String(isRecharge ? rechargeFrame.pool_id : slot.pool_ref);
  const currentVariant = await findVariantInPool(packStore, poolId, String(req.variant_id));
  if (!currentVariant) {
    throw new EncounterError(409, `Variant '${req.variant_id}' missing from active pack.`);
  }

  let bossHpCurrent = Number(cp.boss_hp_current || 0);
  const bossHpMax = Number(cp.boss_hp_max || 0);
  let rechargeCharges = Number(cp.recharge_charges || 0);

  let isCorrect = false;
  let closureSpec = null;
  let nextVariantOut = null;
  let stageCleared = false;
  const newlyUnlockedParts = [];
  let stars = 0;
  let uiPhase = "ENCOUNTER";
  let responseScaffold = String(activeFrame.scaffold_level || "L0");
  let dailyMissionsOut = null;
  let newlyUnlockedStarPartsOut = [];
  let dailyGiftReadyOut = false;
  let unclaimedGiftCountOut = 0;
  let rewardDaysCompletedOut = 0;

  let stepStatusOut = null;
  let boardStateOut = null;
  let boardStepSeqOut = null;
  let violatedRuleIdOut = null;
  let conflictTargetsOut = [];
  let ruleExplanationCueOut = null;
  let ruleCheckPromptOut = null;
  let hintSpecOut = null;
  let boardSolvableOut = null;

  const curriculum = packStore.getCurriculumGraph() || { stages: [] };
  const ruleCatalog = packStore.getRuleFeedbackCatalog() || {};
  const demoRelaxed = await isDemoRelaxedQuota(storage);

  async function advanceOrClearBossSlot({ independent }) {
    const sid = String(bossFrame.slot_id);
    if (!bossFrame.completed_slot_ids.includes(sid)) {
      bossFrame.completed_slot_ids.push(sid);
    }
    if (independent) {
      if (!bossFrame.independent_slot_ids.includes(sid)) {
        bossFrame.independent_slot_ids.push(sid);
      }
    } else if (!bossFrame.assisted_slot_ids.includes(sid)) {
      bossFrame.assisted_slot_ids.push(sid);
    }

    const nextIdx = Number(bossFrame.slot_index) + 1;
    if (bossHpMax > 0 && bossHpCurrent <= 0) {
      return true;
    }
    if (nextIdx >= stage.slots.length) {
      if (bossHpMax > 0 && bossHpCurrent > 0) {
        const lastSlot = stage.slots[stage.slots.length - 1];
        bossFrame.slot_index = stage.slots.length - 1;
        bossFrame.slot_id = lastSlot.slot_id;
      } else {
        return true;
      }
    } else {
      const nextSlot = stage.slots[nextIdx];
      bossFrame.slot_index = nextIdx;
      bossFrame.slot_id = nextSlot.slot_id;
    }

    const targetSlot = stage.slots[Number(bossFrame.slot_index)];
    const drawn = await drawVariantFromPool(storage, packStore, {
      profileId,
      stageId: stage.stage_id,
      slotId: targetSlot.slot_id,
      poolId: targetSlot.pool_ref,
      excludeVariantId: bossFrame.last_served_variant_id,
      shuffleSeedExtra: attemptId,
    });
    bossFrame.active_variant_id = drawn.variant_id;
    bossFrame.last_served_variant_id = drawn.variant_id;
    bossFrame.last_failed_variant_id = null;
    bossFrame.consecutive_misses = 0;
    bossFrame.scaffold_level = "L0";
    bossFrame.lock1_passed = false;
    bossFrame.current_lock_step = TWO_LOCK_INTERACTION_TYPES.has(targetSlot.interaction_type)
      ? 1
      : null;
    if (STATEFUL_PUZZLE_INTERACTION_TYPES.has(targetSlot.interaction_type)) {
      bossFrame.puzzle_state = initPuzzleState({
        ...drawn,
        interaction_type: targetSlot.interaction_type,
      });
    }
    nextVariantOut = formatVariantResponse(drawn, {
      slotId: targetSlot.slot_id,
      slotKind: targetSlot.slot_kind,
      interactionType: targetSlot.interaction_type,
      scaffoldLevel: "L0",
      currentLockStep: bossFrame.current_lock_step,
      lock1Passed: false,
    });
    return false;
  }

  // 3. Evaluate stateful puzzle step or classic encounter answer
  if (STATEFUL_PUZZLE_INTERACTION_TYPES.has(interactionType)) {
    if (req.lock_step !== null && req.lock_step !== undefined) {
      throw new EncounterError(400, `${interactionType} requires lock_step=null.`);
    }
    if (req.expected_step_seq === null || req.expected_step_seq === undefined) {
      throw new EncounterError(400, "expected_step_seq is required for stateful puzzle attempts.");
    }

    const variantForEngine = { ...currentVariant, interaction_type: interactionType };
    let puzzleState = bossFrame.puzzle_state;
    if (!puzzleState || typeof puzzleState !== "object") {
      puzzleState = initPuzzleState(variantForEngine);
      bossFrame.puzzle_state = puzzleState;
    }

    const serverStepSeq = Number(puzzleState.board_step_seq || 0);
    if (Number(req.expected_step_seq) !== serverStepSeq) {
      const { ledger } = await getTodayLedger(storage, profileId, now);
      return {
        is_correct: false,
        boss_hp_current: bossHpCurrent,
        boss_hp_max: bossHpMax,
        recharge_charges: rechargeCharges,
        scaffold_level: String(puzzleState.max_scaffold_used || "L0"),
        closure_spec: null,
        next_variant: null,
        stage_cleared: false,
        newly_unlocked_parts: [],
        ui_phase: "ENCOUNTER",
        stars: 0,
        ledger_status: ledger.status,
        rest_remaining_sec: computeRestRemainingSec(ledger, now),
        step_status: "stale_seq_sync",
        board_state: deepClone(puzzleState.board_state),
        board_step_seq: serverStepSeq,
        client_sync_needed: true,
        violated_rule_id: null,
        conflict_targets: [],
        rule_explanation_cue: null,
        rule_check_prompt: null,
        hint_spec: null,
        board_solvable: null,
        daily_missions: null,
        newly_unlocked_star_parts: [],
        daily_gift_ready: false,
        unclaimed_gift_count: 0,
        reward_days_completed: 0,
      };
    }

    if (!req.answer_payload || typeof req.answer_payload !== "object" || Array.isArray(req.answer_payload)) {
      throw new EncounterError(400, "Stateful puzzle attempts require a JSON object answer_payload.");
    }

    let stepRes;
    try {
      stepRes = applyPuzzleMove(variantForEngine, puzzleState, req.answer_payload, ruleCatalog);
    } catch (err) {
      throw new EncounterError(400, err?.message || "Invalid puzzle action.");
    }

    isCorrect = Boolean(stepRes.is_correct);
    bossFrame.puzzle_state = stepRes.puzzle_state;
    bossFrame.scaffold_level = stepRes.scaffold_level;
    responseScaffold = stepRes.scaffold_level;
    stepStatusOut = stepRes.step_status;
    boardStateOut = stepRes.board_state;
    boardStepSeqOut = stepRes.board_step_seq;
    violatedRuleIdOut = stepRes.violated_rule_id;
    conflictTargetsOut = stepRes.conflict_targets;
    ruleExplanationCueOut = stepRes.rule_explanation_cue;
    ruleCheckPromptOut = stepRes.rule_check_prompt;
    hintSpecOut = stepRes.hint_spec;
    boardSolvableOut = stepRes.board_solvable;

    // Emit dedicated reasoning telemetry events into IDB telemetry_events
    const actionName = String(req.answer_payload.action || "").trim();
    const telTsMs = now * 1000;
    const emitPuzzleTel = async (eventType, telPayload) => {
      await storage.put("telemetry_events", {
        event_uuid: makeUuid(),
        ts_ms: telTsMs,
        profile_id: profileId,
        device_id: deviceId || "offline_device",
        session_id: sessionId || "offline_session",
        content_version: packVersion,
        stage_id: String(req.stage_id),
        slot_id: String(req.slot_id),
        variant_id: String(req.variant_id),
        event_type: eventType,
        payload: telPayload,
      });
    };

    if (stepRes.step_status === "illegal_reverted" || stepRes.step_status === "rule_check_required") {
      await emitPuzzleTel("puzzle_step_violation", {
        rule_id: stepRes.violated_rule_id || "UNKNOWN",
        step_status: stepRes.step_status,
        interaction_type: interactionType,
      });
    }
    if (actionName === "rule_check_answer") {
      await emitPuzzleTel("puzzle_rule_check", {
        is_correct: Boolean(stepRes.is_correct),
        rule_id: stepRes.violated_rule_id || "",
        interaction_type: interactionType,
      });
    }
    if (
      actionName === "move" &&
      stepRes.step_status === "applied" &&
      stepRes.hint_spec !== null
    ) {
      await emitPuzzleTel("puzzle_loop_rescue", {
        kind: "loop_rescue",
        scaffold_level: stepRes.scaffold_level,
        interaction_type: interactionType,
      });
    } else if (
      (actionName === "place" || actionName === "choose_node") &&
      stepRes.board_solvable === false
    ) {
      await emitPuzzleTel("puzzle_loop_rescue", {
        kind: "dead_end",
        interaction_type: interactionType,
      });
    }

    if (stepRes.step_status === "solved" || stepRes.step_status === "illegal_reverted") {
      await updateVariantOutcome(
        storage,
        profileId,
        poolId,
        String(req.variant_id),
        stepRes.step_status === "solved" ? "correct" : "wrong"
      );
    }

    if (stepRes.step_status === "solved") {
      if (!bossFrame.slot_scores || typeof bossFrame.slot_scores !== "object") {
        bossFrame.slot_scores = {};
      }
      bossFrame.slot_scores[String(slot.slot_id)] = Number(
        stepRes.slot_score !== null && stepRes.slot_score !== undefined
          ? stepRes.slot_score
          : computeLogicSlotScore(stepRes.puzzle_state)
      );
      const isIndep = String(stepRes.puzzle_state?.max_scaffold_used || "L0") === "L0";
      stageCleared = await advanceOrClearBossSlot({ independent: isIndep });
    }
  } else {
    if (TWO_LOCK_INTERACTION_TYPES.has(interactionType)) {
      if (req.lock_step !== 1 && req.lock_step !== 2) {
        throw new EncounterError(400, `${interactionType} requires lock_step=1 or lock_step=2.`);
      }
      if (req.lock_step === 2 && !activeFrame.lock1_passed) {
        throw new EncounterError(409, "Lock 1 must be passed before submitting Lock 2.");
      }
      if (req.lock_step === 1 && activeFrame.lock1_passed) {
        throw new EncounterError(409, "Lock 1 is already passed for this variant.");
      }

      const val = extractAnswerValue(req.answer_payload, interactionType, req.lock_step);
      const payload = currentVariant.payload || {};
      if (req.lock_step === 1) {
        const expectedL1 = payload.lock1_answer;
        if (typeof expectedL1 === "number" && Number.isInteger(expectedL1)) {
          const parsedVal = parseIntCandidate(val);
          isCorrect = parsedVal !== null && parsedVal === expectedL1;
        } else {
          isCorrect = val !== null && val !== undefined && String(val) === String(expectedL1);
        }
      } else {
        const expectedL2 = payload.lock2_answer;
        if (typeof expectedL2 === "number" && Number.isInteger(expectedL2)) {
          const parsedVal = parseIntCandidate(val);
          isCorrect = parsedVal !== null && parsedVal === expectedL2;
        } else {
          isCorrect =
            val !== null &&
            val !== undefined &&
            String(val).trim() === String(expectedL2).trim();
        }
      }
    } else {
      if (req.lock_step !== null && req.lock_step !== undefined) {
        throw new EncounterError(400, `${interactionType} requires lock_step=null.`);
      }
      const payload = currentVariant.payload || {};
      if (interactionType === "chinese_quest_v1") {
        isCorrect = evaluateChineseQuestAnswer(payload, req.answer_payload);
      } else {
        const val = extractAnswerValue(req.answer_payload, interactionType, null);
        isCorrect = String(val) === String(payload.correct_option_id);
      }
    }

    const isTwoLockL1 =
      isCorrect && TWO_LOCK_INTERACTION_TYPES.has(interactionType) && req.lock_step === 1;
    const outcomeLabel = isTwoLockL1 ? "lock1_ok" : isCorrect ? "correct" : "wrong";
    await updateVariantOutcome(storage, profileId, poolId, String(req.variant_id), outcomeLabel);

    if (isCorrect) {
      if (TWO_LOCK_INTERACTION_TYPES.has(interactionType) && req.lock_step === 1) {
        activeFrame.lock1_passed = true;
        activeFrame.current_lock_step = 2;
        const l2Variant = deepClone(currentVariant);
        if (
          l2Variant.payload &&
          typeof l2Variant.payload === "object" &&
          Array.isArray(l2Variant.payload.lock2_options)
        ) {
          const optRng = await seededRng(
            `${profileId}|${req.variant_id}|${req.turn_seq}|${attemptId}`
          );
          const opts = [...l2Variant.payload.lock2_options];
          optRng.shuffle(opts);
          l2Variant.payload.lock2_options = opts;
        }
        nextVariantOut = formatVariantResponse(l2Variant, {
          slotId: String(slot.slot_id),
          slotKind: isRecharge ? "diagnostic_recharge" : String(slot.slot_kind),
          interactionType,
          scaffoldLevel: String(activeFrame.scaffold_level || "L0"),
          currentLockStep: 2,
          lock1Passed: true,
        });
      } else if (isRecharge && rechargeFrame !== null) {
        rechargeFrame.questions_completed = Number(rechargeFrame.questions_completed || 0) + 1;
        if (rechargeFrame.questions_completed < Number(rechargeFrame.questions_target || 1)) {
          const drawn = await drawVariantFromPool(storage, packStore, {
            profileId,
            stageId: stage.stage_id,
            slotId: String(slot.slot_id),
            poolId: String(rechargeFrame.pool_id),
            excludeVariantId: rechargeFrame.last_served_variant_id,
            shuffleSeedExtra: attemptId,
          });
          rechargeFrame.active_variant_id = drawn.variant_id;
          rechargeFrame.last_served_variant_id = drawn.variant_id;
          rechargeFrame.lock1_passed = false;
          rechargeFrame.current_lock_step = 1;
          rechargeFrame.consecutive_misses = 0;
          rechargeFrame.scaffold_level = "L0";
          nextVariantOut = formatVariantResponse(drawn, {
            slotId: String(slot.slot_id),
            slotKind: "diagnostic_recharge",
            interactionType: "two_lock_math_v1",
            scaffoldLevel: "L0",
            currentLockStep: 1,
            lock1Passed: false,
          });
        } else {
          rechargeCharges += 1;
          phase = "boss_frame";
          rechargeFrame = null;
          if (rechargeCharges >= 2) {
            bossHpCurrent = Math.max(0, bossHpCurrent - Number(slot.boss_damage_weight ?? 1));
            rechargeCharges = 0;
            bossFrame.consecutive_misses = 0;
            bossFrame.scaffold_level = "L0";
            stageCleared = await advanceOrClearBossSlot({ independent: false });
          } else {
            let resumed = await findVariantInPool(
              packStore,
              String(slot.pool_ref),
              String(bossFrame.active_variant_id)
            );
            if (!resumed) {
              resumed = await drawVariantFromPool(storage, packStore, {
                profileId,
                stageId: stage.stage_id,
                slotId: String(slot.slot_id),
                poolId: String(slot.pool_ref),
                shuffleSeedExtra: attemptId,
              });
              bossFrame.active_variant_id = resumed.variant_id;
              bossFrame.last_served_variant_id = resumed.variant_id;
            }
            nextVariantOut = formatVariantResponse(resumed, {
              slotId: String(slot.slot_id),
              slotKind: String(slot.slot_kind),
              interactionType: String(slot.interaction_type),
              scaffoldLevel: String(bossFrame.scaffold_level),
              currentLockStep: bossFrame.current_lock_step ?? null,
              lock1Passed: Boolean(bossFrame.lock1_passed),
            });
          }
        }
      } else {
        const scaffoldUsed = String(bossFrame.scaffold_level || "L0");
        if (slot.slot_kind === "boss_armor") {
          if (scaffoldUsed === "L0") {
            bossHpCurrent = Math.max(0, bossHpCurrent - Number(slot.boss_damage_weight ?? 1));
            stageCleared = await advanceOrClearBossSlot({ independent: true });
          } else {
            rechargeCharges += 1;
            if (rechargeCharges >= 2) {
              bossHpCurrent = Math.max(0, bossHpCurrent - Number(slot.boss_damage_weight ?? 1));
              rechargeCharges = 0;
              stageCleared = await advanceOrClearBossSlot({ independent: false });
            } else {
              const drawn = await drawVariantFromPool(storage, packStore, {
                profileId,
                stageId: stage.stage_id,
                slotId: String(slot.slot_id),
                poolId: String(slot.pool_ref),
                excludeVariantId: req.variant_id,
                shuffleSeedExtra: attemptId,
              });
              bossFrame.active_variant_id = drawn.variant_id;
              bossFrame.last_served_variant_id = drawn.variant_id;
              bossFrame.lock1_passed = false;
              bossFrame.current_lock_step = 1;
              bossFrame.consecutive_misses = 0;
              nextVariantOut = formatVariantResponse(drawn, {
                slotId: String(slot.slot_id),
                slotKind: String(slot.slot_kind),
                interactionType: String(slot.interaction_type),
                scaffoldLevel: scaffoldUsed,
                currentLockStep: 1,
                lock1Passed: false,
              });
            }
          }
        } else {
          const isIndep = scaffoldUsed === "L0";
          stageCleared = await advanceOrClearBossSlot({ independent: isIndep });
        }
      }
    } else {
      closureSpec = buildClosureSpec(currentVariant, interactionType);
      activeFrame.consecutive_misses = Number(activeFrame.consecutive_misses || 0) + 1;
      activeFrame.last_failed_variant_id = req.variant_id;
      const misses = Number(activeFrame.consecutive_misses);

      if (isRecharge && rechargeFrame !== null) {
        if (misses >= 2) {
          rechargeFrame.scaffold_level = "L2";
        }
        responseScaffold = String(rechargeFrame.scaffold_level);
        const drawn = await drawVariantFromPool(storage, packStore, {
          profileId,
          stageId: stage.stage_id,
          slotId: String(slot.slot_id),
          poolId: String(rechargeFrame.pool_id),
          excludeVariantId: req.variant_id,
          shuffleSeedExtra: attemptId,
        });
        rechargeFrame.active_variant_id = drawn.variant_id;
        rechargeFrame.last_served_variant_id = drawn.variant_id;
        rechargeFrame.lock1_passed = false;
        rechargeFrame.current_lock_step = 1;
        nextVariantOut = formatVariantResponse(drawn, {
          slotId: String(slot.slot_id),
          slotKind: "diagnostic_recharge",
          interactionType: "two_lock_math_v1",
          scaffoldLevel: responseScaffold,
          currentLockStep: 1,
          lock1Passed: false,
        });
      } else if (slot.slot_kind === "boss_armor" && misses === 2 && slot.recharge_pool_ref) {
        bossFrame.scaffold_level = "L2";
        bossFrame.lock1_passed = false;
        bossFrame.current_lock_step = 1;
        const outerNext = await drawVariantFromPool(storage, packStore, {
          profileId,
          stageId: stage.stage_id,
          slotId: String(slot.slot_id),
          poolId: String(slot.pool_ref),
          excludeVariantId: req.variant_id,
          shuffleSeedExtra: `${attemptId}_outer`,
        });
        bossFrame.active_variant_id = outerNext.variant_id;
        bossFrame.last_served_variant_id = outerNext.variant_id;

        const rechargePoolId = String(slot.recharge_pool_ref);
        const rDrawn = await drawVariantFromPool(storage, packStore, {
          profileId,
          stageId: stage.stage_id,
          slotId: String(slot.slot_id),
          poolId: rechargePoolId,
          shuffleSeedExtra: attemptId,
        });
        phase = "recharge_subround";
        rechargeFrame = {
          pool_id: rechargePoolId,
          active_variant_id: rDrawn.variant_id,
          current_lock_step: 1,
          lock1_passed: false,
          last_served_variant_id: rDrawn.variant_id,
          last_failed_variant_id: null,
          consecutive_misses: 0,
          scaffold_level: "L0",
          questions_completed: 0,
          questions_target: 1,
        };
        responseScaffold = "L0";
        nextVariantOut = formatVariantResponse(rDrawn, {
          slotId: String(slot.slot_id),
          slotKind: "diagnostic_recharge",
          interactionType: "two_lock_math_v1",
          scaffoldLevel: "L0",
          currentLockStep: 1,
          lock1Passed: false,
        });
      } else {
        if (misses >= 5) {
          bossFrame.scaffold_level = "guided_completion";
        } else if (misses >= 2) {
          bossFrame.scaffold_level = "L2";
        }
        responseScaffold = String(bossFrame.scaffold_level);

        const drawn = await drawVariantFromPool(storage, packStore, {
          profileId,
          stageId: stage.stage_id,
          slotId: String(slot.slot_id),
          poolId: String(slot.pool_ref),
          excludeVariantId: req.variant_id,
          shuffleSeedExtra: attemptId,
        });
        bossFrame.active_variant_id = drawn.variant_id;
        bossFrame.last_served_variant_id = drawn.variant_id;
        bossFrame.lock1_passed = false;
        bossFrame.current_lock_step = TWO_LOCK_INTERACTION_TYPES.has(slot.interaction_type)
          ? 1
          : null;
        nextVariantOut = formatVariantResponse(drawn, {
          slotId: String(slot.slot_id),
          slotKind: String(slot.slot_kind),
          interactionType: String(slot.interaction_type),
          scaffoldLevel: responseScaffold,
          currentLockStep: bossFrame.current_lock_step,
          lock1Passed: false,
        });
      }
    }
  }

  if (stageCleared) {
    const totalSlots = Math.max(1, (stage.slots || []).length);
    const stageTrack = String(stage.stage_track || "core");
    let indepRate;
    if (stageTrack === "logic_challenge") {
      const slotScoresMap = bossFrame.slot_scores || {};
      const sumScores = Object.values(slotScoresMap).reduce((acc, v) => acc + Number(v || 0), 0);
      indepRate = Math.max(0.0, Math.min(1.0, sumScores / totalSlots));
      stars = indepRate >= 0.85 ? 3 : indepRate >= 0.5 ? 2 : 1;
    } else if (stageTrack === "english_quest" || stageTrack === "chinese_quest") {
      const indepCount = (bossFrame.independent_slot_ids || []).length;
      indepRate = Math.max(0.0, Math.min(1.0, indepCount / totalSlots));
      stars = indepRate >= 0.85 ? 3 : indepRate >= 0.5 ? 2 : 1;
    } else {
      const indepCount = (bossFrame.independent_slot_ids || []).length;
      indepRate = Math.max(0.0, Math.min(1.0, indepCount / totalSlots));
      stars = indepRate >= 0.9 ? 3 : indepRate >= 0.75 ? 2 : 1;
    }

    const prevProg = await storage.get("stage_progress", [profileId, stage.stage_id]);
    const bestStars = prevProg ? Math.max(stars, Number(prevProg.stars || 0)) : stars;
    const bestRate = prevProg
      ? Math.max(indepRate, Number(prevProg.independent_rate || 0))
      : indepRate;

    await storage.put("stage_progress", {
      profile_id: profileId,
      stage_id: stage.stage_id,
      status: "cleared",
      stars: bestStars,
      independent_rate: bestRate,
      cleared_at: prevProg?.cleared_at ?? now,
      updated_at: now,
    });

    // Unlock downstream stages whose prerequisite is this stage
    for (const candidateStage of curriculum.stages || []) {
      if (candidateStage.unlock_after_stage_id === stage.stage_id) {
        const candProg = await storage.get("stage_progress", [
          profileId,
          candidateStage.stage_id,
        ]);
        if (!candProg) {
          await storage.put("stage_progress", {
            profile_id: profileId,
            stage_id: candidateStage.stage_id,
            status: "available",
            stars: 0,
            independent_rate: 0.0,
            cleared_at: null,
            updated_at: now,
          });
        } else if (candProg.status === "locked") {
          await storage.put("stage_progress", {
            ...candProg,
            status: "available",
            updated_at: now,
          });
        }
      }
    }

    // Unlock reward parts idempotently
    const prof = await resolveProfileRecord(storage, profileId);
    if (prof) {
      const unlockedList = parseUnlockedParts(prof);
      for (const partId of stage.reward_part_ids || []) {
        if (!unlockedList.includes(partId)) {
          unlockedList.push(partId);
          newlyUnlockedParts.push(partId);
        }
      }
      const updatedProf = { ...prof, unlocked_parts: unlockedList };
      if ("unlocked_parts_json" in updatedProf) {
        updatedProf.unlocked_parts_json = JSON.stringify(unlockedList);
      }
      await storage.put("profiles", updatedProf);
    }

    await storage.delete("active_encounter_checkpoint", profileId);

    const rewardOutcome = await recordStageClearForRewards(
      storage,
      packStore,
      profileId,
      stage.stage_id,
      stars,
      { nowTs: now }
    );
    dailyMissionsOut = rewardOutcome.daily_missions;
    newlyUnlockedStarPartsOut = rewardOutcome.newly_unlocked_star_parts;
    dailyGiftReadyOut = rewardOutcome.daily_gift_ready;
    unclaimedGiftCountOut = rewardOutcome.unclaimed_gift_count;
    rewardDaysCompletedOut = rewardOutcome.reward_days_completed;

    for (const starPartId of newlyUnlockedStarPartsOut) {
      if (!newlyUnlockedParts.includes(starPartId)) {
        newlyUnlockedParts.push(starPartId);
      }
    }

    uiPhase = "REWARD_EQUIP";
    nextVariantOut = null;
  } else {
    const nextSlotType = stage.slots[Number(bossFrame.slot_index)].interaction_type;
    const nextSchemaVer = STATEFUL_PUZZLE_INTERACTION_TYPES.has(nextSlotType) ? 2 : 1;
    await storage.put("active_encounter_checkpoint", {
      profile_id: profileId,
      checkpoint_schema_version: nextSchemaVer,
      content_pack_version: packVersion,
      stage_id: stage.stage_id,
      phase,
      boss_hp_current: bossHpCurrent,
      boss_hp_max: bossHpMax,
      recharge_charges: rechargeCharges,
      boss_frame: bossFrame,
      recharge_frame: rechargeFrame,
      last_turn_seq: Number(req.turn_seq || 0),
      updated_at: now,
    });
  }

  let questionFinished;
  if (STATEFUL_PUZZLE_INTERACTION_TYPES.has(interactionType)) {
    questionFinished = stepStatusOut === "solved" || stepStatusOut === "milestone_reached";
  } else {
    questionFinished =
      isCorrect && (!TWO_LOCK_INTERACTION_TYPES.has(interactionType) || req.lock_step === 2);
  }

  const ledgerInfo = await getTodayLedger(storage, profileId, now);
  let currentLedger = ledgerInfo.ledger;
  if (!demoRelaxed && questionFinished && currentLedger.status === "grace") {
    const allProfs = await storage.getAllByIndex("profiles", "by_active", 1);
    let siblingCanPlay = false;
    for (const sib of allProfs) {
      if (String(sib.profile_id) === profileId) continue;
      const { ledger: sibLedger } = await getTodayLedger(storage, String(sib.profile_id), now);
      if (
        sibLedger.status !== "daily_locked" &&
        Number(sibLedger.active_seconds_used || 0) < ledgerInfo.cfg.daily_active_quota_seconds &&
        Number(sibLedger.wall_seconds_used || 0) < ledgerInfo.cfg.daily_wall_cap_seconds
      ) {
        siblingCanPlay = true;
        break;
      }
    }
    currentLedger = settleGraceOrCap(currentLedger, ledgerInfo.cfg, now, {
      siblingCanPlayToday: siblingCanPlay,
      demoRelaxedQuota: false,
    });
    await storage.put("parent_settings", {
      key: ledgerInfo.ledgerKey,
      value: currentLedger,
    });
    if (["turn_cooldown", "single_rest", "daily_locked"].includes(currentLedger.status)) {
      uiPhase = "LOCKED";
    }
  }

  const responseObj = {
    is_correct: isCorrect,
    boss_hp_current: bossHpCurrent,
    boss_hp_max: bossHpMax,
    recharge_charges: rechargeCharges,
    scaffold_level: responseScaffold,
    closure_spec: closureSpec,
    next_variant: nextVariantOut,
    stage_cleared: stageCleared,
    newly_unlocked_parts: newlyUnlockedParts,
    ui_phase: uiPhase,
    stars,
    ledger_status: currentLedger.status,
    rest_remaining_sec: computeRestRemainingSec(currentLedger, now),
    step_status: stepStatusOut,
    board_state: boardStateOut,
    board_step_seq: boardStepSeqOut,
    client_sync_needed: false,
    violated_rule_id: violatedRuleIdOut,
    conflict_targets: conflictTargetsOut,
    rule_explanation_cue: ruleExplanationCueOut,
    rule_check_prompt: ruleCheckPromptOut,
    hint_spec: hintSpecOut,
    board_solvable: boardSolvableOut,
    daily_missions: dailyMissionsOut,
    newly_unlocked_star_parts: newlyUnlockedStarPartsOut,
    daily_gift_ready: dailyGiftReadyOut,
    unclaimed_gift_count: unclaimedGiftCountOut,
    reward_days_completed: rewardDaysCompletedOut,
  };

  if (attemptId) {
    await saveAttemptReceipt(storage, profileId, attemptId, responseObj, now);
  }

  return responseObj;
}

/**
 * Validate IDOR, unlocked ownership, layer slot matching, and gear locker 60s window
 * when updating equipped paper-doll parts.
 */
export async function validateAndUpdateEquipment(
  storage,
  packStore,
  profile,
  equippedParts,
  source,
  { nowTs = undefined, sessionProfileId = undefined } = {}
) {
  await ensurePackBootstrap(packStore);
  const profileId = resolveProfileId(profile);
  if (sessionProfileId !== undefined && sessionProfileId !== null && String(sessionProfileId) !== profileId) {
    throw new EncounterError(403, "Forbidden: cannot modify another profile's equipment.");
  }

  const now = Math.trunc(nowTs !== undefined && nowTs !== null ? nowTs : Date.now() / 1000);
  if (String(source) === "gear_locker") {
    const { ledger } = await getTodayLedger(storage, profileId, now);
    const { assertLockerWindowActive } = await import("./quota_engine.js");
    assertLockerWindowActive(ledger, now);
  }

  const prof = await storage.get("profiles", profileId);
  if (!prof) {
    throw new EncounterError(404, `Profile '${profileId}' not found.`);
  }

  const unlocked = new Set(parseUnlockedParts(prof));
  const existingEquipped =
    prof.equipped_parts && typeof prof.equipped_parts === "object" ? prof.equipped_parts : {};
  const visibleParts = packStore.getVisibleAvatarParts();
  const allParts = packStore.getWorldManifest()?.avatar_parts || {};

  const validated = {};
  for (const [layer, rawPartId] of Object.entries(equippedParts || {})) {
    const partId = String(rawPartId);
    if (!unlocked.has(partId)) {
      throw new EncounterError(403, `Part '${partId}' is not unlocked for '${profileId}'.`);
    }
    const partSpec = visibleParts[partId];
    if (!partSpec) {
      if (allParts[partId]) {
        throw new EncounterError(400, `Avatar part '${partId}' is not available in active content pack.`);
      }
      throw new EncounterError(400, `Unknown avatar part '${partId}'.`);
    }
    if (partSpec.layer !== layer) {
      throw new EncounterError(400, `Part '${partId}' belongs to layer '${partSpec.layer}', not '${layer}'.`);
    }
    validated[layer] = partId;
  }

  const persisted = { ...validated };
  for (const [layerKey, existingPartId] of Object.entries(existingEquipped)) {
    if (!(layerKey in persisted) && !(existingPartId in visibleParts)) {
      persisted[layerKey] = existingPartId;
    }
  }

  const updatedProf = { ...prof, equipped_parts: persisted };
  if ("equipped_parts_json" in updatedProf) {
    updatedProf.equipped_parts_json = JSON.stringify(persisted);
  }
  await storage.put("profiles", updatedProf);

  return {
    profile_id: profileId,
    equipped_parts: validated,
  };
}

export { buildQuotaSnapshot, computeProfileQuotaStatus, normalizeCharactersMap, prepareLedgerForSessionStart };
