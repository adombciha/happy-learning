/**
 * Meow Quest Offline — Daily Missions, Weak-Spot Waterfall, Gifts, Star Milestones,
 * Favorite Outfits, and Secret Base Validation Engine
 * Mirrors `app/services/reward_service.py` with identical deterministic rules.
 */

import {
  assertLockerWindowActive,
  createEmptyLedger,
  getLocalDateAndNextMidnight,
  resolveQuotaConfig,
} from "./quota_engine.js";

export const WISHLIST_PET_PART_IDS = Object.freeze([
  "pet_eagle",
  "pet_panda",
  "pet_sheep",
  "pet_polar_bear",
  "pet_penguin",
  "pet_taiwan_black_bear",
  "pet_reindeer",
]);

const WISHLIST_PET_SET = new Set(WISHLIST_PET_PART_IDS);

export const ALLOWED_SECRET_BASE_LAYERS = new Set([
  "pet_companion",
  "hand_prop",
  "chest_badge",
]);

export const DEFAULT_REWARDS_COPY = Object.freeze({
  missions: {
    explore_new: {
      title_zh: "今天完成一關冒險",
      title_ivs: "今天完成一關冒險",
      title_en: "Complete 1 adventure stage today",
    },
    animal_helper_review: {
      title_zh: "小動物需要你幫忙再巡邏一次",
      title_ivs: "小動物需要你幫忙再巡邏一次",
      title_en: "An animal friend needs your patrol help again",
    },
    earn_stars: {
      title_zh: "收集閃亮星星或完成兩關",
      title_ivs: "收集閃亮星星或完成兩關",
      title_en: "Collect 3 bright stars or clear 2 stages",
    },
  },
  unlock_hints: {
    daily_gift: {
      text_zh: "完成今日禮盒解鎖",
      text_ivs: "完成今日禮盒解鎖",
      text_en: "Unlock with today's gift box",
    },
    star_milestone: {
      text_zh: "累積星星解鎖",
      text_ivs: "累積星星解鎖",
      text_en: "Unlock by collecting stars",
    },
    stage: {
      text_zh: "過關解鎖",
      text_ivs: "過關解鎖",
      text_en: "Clear stage to unlock",
    },
  },
  gift_unbox: {
    heading_zh: "打開今日可愛禮盒",
    heading_ivs: "打開今日可愛禮盒",
    heading_en: "Open Today's Cute Gift Box",
    title_zh: "今日驚喜禮盒",
    title_ivs: "今日驚喜禮盒",
    title_en: "Today's Surprise Gift Box",
    subtitle_zh: "可愛的新夥伴來找你玩囉",
    subtitle_ivs: "可愛的新夥伴來找你玩囉",
    subtitle_en: "A cute new friend is here to play!",
    collected_all_zh: "全部可愛夥伴都收集齊全了",
    collected_all_ivs: "全部可愛夥伴都收集齊全了",
    collected_all_en: "You have collected all the cute partners!",
    equip_btn_zh: "馬上帶在身邊",
    equip_btn_ivs: "馬上帶在身邊",
    equip_btn_en: "Equip Right Now",
    stash_btn_zh: "收進裝備櫃",
    stash_btn_ivs: "收進裝備櫃",
    stash_btn_en: "Put in Gear Locker",
    done_btn_zh: "完成",
    done_btn_ivs: "完成",
    done_btn_en: "Done",
  },
});

export class RewardError extends Error {
  constructor(statusCode, detail) {
    super(detail);
    this.name = "RewardError";
    this.statusCode = statusCode;
    this.status = statusCode;
    this.detail = detail;
  }
}

export function normalizeCharactersMap(characters) {
  if (!characters) {
    return {};
  }
  if (!Array.isArray(characters) && typeof characters === "object") {
    return { ...characters };
  }
  const out = {};
  if (Array.isArray(characters)) {
    for (const entry of characters) {
      if (entry && typeof entry === "object") {
        const cid = entry.character_id || entry.partner_id || entry.id;
        if (typeof cid === "string" && cid) {
          out[cid] = entry;
        }
      }
    }
  }
  return out;
}

function resolveProfileId(profileOrId) {
  if (typeof profileOrId === "string") {
    return profileOrId;
  }
  if (profileOrId && typeof profileOrId === "object" && profileOrId.profile_id) {
    return String(profileOrId.profile_id);
  }
  throw new RewardError(400, "Invalid profile reference.");
}

export function parseUnlockedParts(profile) {
  if (!profile || typeof profile !== "object") {
    return [];
  }
  if (Array.isArray(profile.unlocked_parts)) {
    return profile.unlocked_parts.map((x) => String(x));
  }
  if (typeof profile.unlocked_parts_json === "string") {
    try {
      const parsed = JSON.parse(profile.unlocked_parts_json);
      if (Array.isArray(parsed)) {
        return parsed.map((x) => String(x));
      }
    } catch (_) {
      return [];
    }
  }
  return [];
}

function parseEquippedParts(profile) {
  if (!profile || typeof profile !== "object") {
    return {};
  }
  if (profile.equipped_parts && typeof profile.equipped_parts === "object" && !Array.isArray(profile.equipped_parts)) {
    return Object.fromEntries(
      Object.entries(profile.equipped_parts).map(([k, v]) => [String(k), String(v)])
    );
  }
  if (typeof profile.equipped_parts_json === "string") {
    try {
      const parsed = JSON.parse(profile.equipped_parts_json);
      if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) {
        return Object.fromEntries(Object.entries(parsed).map(([k, v]) => [String(k), String(v)]));
      }
    } catch (_) {
      return {};
    }
  }
  return {};
}

async function ensurePackBootstrap(packStore) {
  if (!packStore.getCurriculumGraph() || !packStore.getWorldManifest()) {
    await packStore.loadBootstrap();
  }
}

export function loadRewardsCopy(packStore) {
  const worldManifest = packStore?.getWorldManifest?.() || {};
  const loaded = worldManifest.rewards_copy;
  if (!loaded || typeof loaded !== "object") {
    return DEFAULT_REWARDS_COPY;
  }
  const merged = {
    missions: { ...DEFAULT_REWARDS_COPY.missions },
    unlock_hints: { ...DEFAULT_REWARDS_COPY.unlock_hints },
    gift_unbox: { ...DEFAULT_REWARDS_COPY.gift_unbox },
  };
  for (const section of ["missions", "unlock_hints"]) {
    const rawSec = loaded[section];
    if (rawSec && typeof rawSec === "object") {
      for (const [k, v] of Object.entries(rawSec)) {
        if (v && typeof v === "object" && merged[section][k]) {
          merged[section][k] = { ...merged[section][k], ...v };
        } else {
          merged[section][k] = v;
        }
      }
    }
  }
  if (loaded.gift_unbox && typeof loaded.gift_unbox === "object") {
    merged.gift_unbox = { ...merged.gift_unbox, ...loaded.gift_unbox };
  }
  return merged;
}

async function getQuotaConfigAndToday(storage, nowTs) {
  const now = Math.trunc(nowTs !== undefined && nowTs !== null ? nowTs : Date.now() / 1000);
  const settingsEntries = await storage.getAll("parent_settings");
  const cfg = resolveQuotaConfig(settingsEntries);
  const { local_date, next_midnight_ts } = getLocalDateAndNextMidnight(cfg.timezone, now);
  return { now, cfg, local_date, next_midnight_ts, settingsEntries };
}

export async function getTodayLedger(storage, profileId, nowTs = undefined) {
  const { now, cfg, local_date } = await getQuotaConfigAndToday(storage, nowTs);
  const key = `__ledger:${profileId}:${local_date}`;
  const existing = await storage.get("parent_settings", key);
  if (existing && existing.value && typeof existing.value === "object") {
    return { ledger: existing.value, cfg, local_date, now, ledgerKey: key };
  }
  const fresh = createEmptyLedger(profileId, local_date);
  await storage.put("parent_settings", { key, value: fresh });
  return { ledger: fresh, cfg, local_date, now, ledgerKey: key };
}

async function ensureRewardMeta(storage, profileId) {
  const existing = await storage.get("profile_reward_meta", profileId);
  if (existing) {
    return {
      profile_id: profileId,
      reward_days_completed: Number(existing.reward_days_completed || 0) || 0,
      last_reward_date: existing.last_reward_date ?? null,
      unclaimed_gift_dates: Array.isArray(existing.unclaimed_gift_dates)
        ? existing.unclaimed_gift_dates.map((d) => String(d))
        : [],
    };
  }
  const fresh = {
    profile_id: profileId,
    reward_days_completed: 0,
    last_reward_date: null,
    unclaimed_gift_dates: [],
  };
  await storage.put("profile_reward_meta", fresh);
  return fresh;
}

export async function getRewardMetaSummary(storage, profileOrId) {
  const profileId = resolveProfileId(profileOrId);
  const meta = await ensureRewardMeta(storage, profileId);
  const unclaimed = meta.unclaimed_gift_dates || [];
  return {
    reward_days_completed: Number(meta.reward_days_completed || 0) || 0,
    last_reward_date: meta.last_reward_date ?? null,
    unclaimed_gift_dates: unclaimed,
    unclaimed_gift_count: unclaimed.length,
  };
}

function decodeMissionsStorage(row) {
  if (!row || typeof row !== "object") {
    return { items: [], stars_earned_today: 0, clears_today: 0 };
  }
  if (Array.isArray(row.missions)) {
    return {
      items: row.missions.map((m) => ({ ...m })),
      stars_earned_today: Number(row.stars_earned_today || 0) || 0,
      clears_today: Number(row.clears_today || 0) || 0,
    };
  }
  if (typeof row.missions_json === "string") {
    try {
      const parsed = JSON.parse(row.missions_json);
      if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) {
        return {
          items: Array.isArray(parsed.missions) ? parsed.missions.map((m) => ({ ...m })) : [],
          stars_earned_today: Number(parsed.stars_earned_today || 0) || 0,
          clears_today: Number(parsed.clears_today || 0) || 0,
        };
      }
      if (Array.isArray(parsed)) {
        let starsToday = 0;
        let clearsToday = 0;
        for (const item of parsed) {
          if (item && item.kind === "earn_stars") {
            starsToday = Number(item.stars_earned_today ?? item.current_count ?? 0) || 0;
            clearsToday = Number(item.clears_today || 0) || 0;
          }
        }
        return { items: parsed.map((m) => ({ ...m })), stars_earned_today: starsToday, clears_today: clearsToday };
      }
    } catch (_) {
      // Ignore malformed JSON
    }
  }
  return { items: [], stars_earned_today: 0, clears_today: 0 };
}

function resolveMissionCopy(kind, storedItem, copyDict) {
  const missionsCopy = (copyDict || DEFAULT_REWARDS_COPY).missions || {};
  const kindCopy =
    missionsCopy && typeof missionsCopy === "object" ? missionsCopy[kind] : null;
  const kindObj = kindCopy && typeof kindCopy === "object" ? kindCopy : {};

  const titleZh = String(storedItem.title_zh || kindObj.title_zh || "");
  const titleIvs = String(storedItem.title_ivs || kindObj.title_ivs || titleZh);
  const rawEn = kindObj.title_en || storedItem.title_en || null;
  const titleEn = rawEn ? String(rawEn) : null;
  const rawI18n = kindObj.i18n || storedItem.i18n || null;
  const i18n = rawI18n && typeof rawI18n === "object" ? rawI18n : null;
  return { titleZh, titleIvs, titleEn, i18n };
}

function toChildSnapshot(row, copyDict = null, packStore = null) {
  const resolvedCopy =
    copyDict || (packStore ? loadRewardsCopy(packStore) : DEFAULT_REWARDS_COPY);
  const { items } = decodeMissionsStorage(row);
  return {
    local_date: String(row.local_date),
    missions: items.map((m) => {
      const kind = String(m.kind);
      const { titleZh, titleIvs, titleEn, i18n } = resolveMissionCopy(
        kind,
        m,
        resolvedCopy
      );
      return {
        mission_id: String(m.mission_id),
        kind: m.kind,
        title_zh: titleZh,
        title_ivs: titleIvs,
        title_en: titleEn,
        target_count: Number(m.target_count),
        current_count: Number(m.current_count),
        completed: Boolean(m.completed),
        target_stage_id: m.target_stage_id ?? null,
        i18n,
      };
    }),
    completed_count: Number(row.completed_count || 0),
    gift_earned: Boolean(row.gift_earned),
    gift_claimed: row.gift_claimed_at !== null && row.gift_claimed_at !== undefined,
  };
}

function compareTuples(a, b) {
  const len = Math.min(a.length, b.length);
  for (let i = 0; i < len; i += 1) {
    if (a[i] < b[i]) return -1;
    if (a[i] > b[i]) return 1;
  }
  return a.length - b.length;
}

/**
 * Run the 4-tier silent weak-spot waterfall across active-pack unlocked/cleared stages:
 * 1. expression_puzzled (14d telemetry)
 * 2. low_mastery (independent_rate < 0.75 || stars <= 1)
 * 3. spaced_review (cleared > 5 days ago)
 * 4. track_variety (different stage_track from most recent stage)
 */
export async function selectHelperReviewStage(storage, packStore, profileOrId, nowTs = undefined) {
  await ensurePackBootstrap(packStore);
  const profileId = resolveProfileId(profileOrId);
  const now = Math.trunc(nowTs !== undefined && nowTs !== null ? nowTs : Date.now() / 1000);
  const curriculum = packStore.getCurriculumGraph();
  const rawStages = curriculum?.stages || [];
  if (rawStages.length === 0) {
    return { target_stage_id: null, reason_code: "track_variety" };
  }

  const stagesSorted = [...rawStages].sort((a, b) => Number(a.order || 0) - Number(b.order || 0));
  const stageById = new Map(stagesSorted.map((s) => [String(s.stage_id), s]));

  const progRows = await storage.getAllByIndex("stage_progress", "by_profile", profileId);
  const progMap = new Map(progRows.map((r) => [String(r.stage_id), r]));

  const eligibleIds = new Set();
  for (const stg of stagesSorted) {
    const sid = String(stg.stage_id);
    const row = progMap.get(sid);
    if (row) {
      if (row.status === "available" || row.status === "in_progress" || row.status === "cleared") {
        eligibleIds.add(sid);
      }
    } else if (!stg.unlock_after_stage_id) {
      eligibleIds.add(sid);
    } else {
      const prereq = progMap.get(String(stg.unlock_after_stage_id));
      if (prereq && prereq.status === "cleared") {
        eligibleIds.add(sid);
      }
    }
  }
  if (eligibleIds.size === 0) {
    eligibleIds.add(String(stagesSorted[0].stage_id));
  }

  // Tier 1: expression_puzzled in past 14 days
  const cutoffMs = (now - 14 * 86400) * 1000;
  const telEvents = await storage.getAllByIndex("telemetry_events", "by_profile_ts", {
    lower: [profileId, cutoffMs],
    upper: [profileId, Number.MAX_SAFE_INTEGER],
  });
  const exprCounts = new Map();
  for (const evt of telEvents) {
    if (evt.event_type !== "expression_reaction" || !evt.stage_id) {
      continue;
    }
    const label = evt.payload?.label;
    if (label !== "PUZZLED" && label !== "DISCOURAGED") {
      continue;
    }
    const sid = String(evt.stage_id);
    exprCounts.set(sid, (exprCounts.get(sid) || 0) + 1);
  }
  const tier1 = [];
  for (const [sid, cnt] of exprCounts.entries()) {
    if (!eligibleIds.has(sid) || !stageById.has(sid)) {
      continue;
    }
    const p = progMap.get(sid) || {};
    tier1.push([
      -cnt,
      Number(p.independent_rate ?? 0.0),
      Number(p.updated_at ?? 0),
      Number(stageById.get(sid).order || 0),
      sid,
    ]);
  }
  if (tier1.length > 0) {
    tier1.sort(compareTuples);
    return { target_stage_id: tier1[0][4], reason_code: "expression_puzzled" };
  }

  // Tier 2: low_mastery (cleared or in_progress with independent_rate < 0.75 or stars <= 1)
  const tier2 = [];
  for (const sid of eligibleIds) {
    const p = progMap.get(sid);
    if (!p || (p.status !== "cleared" && p.status !== "in_progress")) {
      continue;
    }
    const indep = Number(p.independent_rate ?? 0.0);
    const stars = Number(p.stars ?? 0);
    if (indep < 0.75 || stars <= 1) {
      tier2.push([indep, stars, Number(p.updated_at ?? 0), Number(stageById.get(sid).order || 0), sid]);
    }
  }
  if (tier2.length > 0) {
    tier2.sort(compareTuples);
    return { target_stage_id: tier2[0][4], reason_code: "low_mastery" };
  }

  // Tier 3: spaced_review (cleared > 5 days ago)
  const spacedCutoff = now - 5 * 86400;
  const tier3 = [];
  for (const sid of eligibleIds) {
    const p = progMap.get(sid);
    if (!p || p.status !== "cleared") {
      continue;
    }
    const updatedAt = Number(p.updated_at ?? 0);
    if (updatedAt < spacedCutoff) {
      tier3.push([updatedAt, Number(stageById.get(sid).order || 0), sid]);
    }
  }
  if (tier3.length > 0) {
    tier3.sort(compareTuples);
    return { target_stage_id: tier3[0][2], reason_code: "spaced_review" };
  }

  // Tier 4: track_variety
  let recentStageId = null;
  let recentUpdated = -1;
  for (const [sid, p] of progMap.entries()) {
    if (stageById.has(sid) && Number(p.updated_at ?? 0) >= recentUpdated) {
      recentUpdated = Number(p.updated_at ?? 0);
      recentStageId = sid;
    }
  }
  if (recentStageId !== null) {
    const recentTrack = stageById.get(recentStageId).stage_track || "core";
    const varietyCandidates = [];
    for (const sid of eligibleIds) {
      const stg = stageById.get(sid);
      if ((stg.stage_track || "core") !== recentTrack) {
        varietyCandidates.push(stg);
      }
    }
    if (varietyCandidates.length > 0) {
      varietyCandidates.sort((a, b) => {
        const ca = progMap.get(a.stage_id)?.status === "cleared" ? 1 : 0;
        const cb = progMap.get(b.stage_id)?.status === "cleared" ? 1 : 0;
        if (ca !== cb) return ca - cb;
        return Number(a.order || 0) - Number(b.order || 0);
      });
      return { target_stage_id: String(varietyCandidates[0].stage_id), reason_code: "track_variety" };
    }
  }

  const fallbackStages = Array.from(eligibleIds, (sid) => stageById.get(sid))
    .filter(Boolean)
    .sort((a, b) => Number(a.order || 0) - Number(b.order || 0));
  return {
    target_stage_id: fallbackStages.length > 0 ? String(fallbackStages[0].stage_id) : null,
    reason_code: "track_variety",
  };
}

async function ensureDailyMissionsRow(storage, packStore, profileId, nowTs = undefined) {
  await ensurePackBootstrap(packStore);
  const { now, local_date } = await getQuotaConfigAndToday(storage, nowTs);
  const existing = await storage.get("daily_missions", [profileId, local_date]);
  if (existing) {
    await ensureRewardMeta(storage, profileId);
    return existing;
  }

  const copyDict = loadRewardsCopy(packStore);
  const missionsCopy = copyDict.missions || {};
  const m1 = missionsCopy.explore_new || DEFAULT_REWARDS_COPY.missions.explore_new;
  const m2 = missionsCopy.animal_helper_review || DEFAULT_REWARDS_COPY.missions.animal_helper_review;
  const m3 = missionsCopy.earn_stars || DEFAULT_REWARDS_COPY.missions.earn_stars;

  const { target_stage_id: helperStageId, reason_code: reasonCode } = await selectHelperReviewStage(
    storage,
    packStore,
    profileId,
    now
  );

  const row = {
    profile_id: profileId,
    local_date,
    missions: [
      {
        mission_id: "explore_new",
        kind: "explore_new",
        title_zh: String(m1.title_zh || "今天完成一關冒險"),
        title_ivs: String(m1.title_ivs || "今天完成一關冒險"),
        target_count: 1,
        current_count: 0,
        completed: false,
        target_stage_id: null,
      },
      {
        mission_id: "animal_helper_review",
        kind: "animal_helper_review",
        title_zh: String(m2.title_zh || "小動物需要你幫忙再巡邏一次"),
        title_ivs: String(m2.title_ivs || "小動物需要你幫忙再巡邏一次"),
        target_count: 1,
        current_count: 0,
        completed: false,
        target_stage_id: helperStageId,
        reason_code: reasonCode,
      },
      {
        mission_id: "earn_stars",
        kind: "earn_stars",
        title_zh: String(m3.title_zh || "收集閃亮星星或完成兩關"),
        title_ivs: String(m3.title_ivs || "收集閃亮星星或完成兩關"),
        target_count: 3,
        current_count: 0,
        completed: false,
        target_stage_id: null,
        stars_earned_today: 0,
        clears_today: 0,
      },
    ],
    stars_earned_today: 0,
    clears_today: 0,
    completed_count: 0,
    gift_earned: false,
    gift_claimed_at: null,
    gift_part_id: null,
    created_at: now,
    updated_at: now,
  };

  await storage.put("daily_missions", row);
  await ensureRewardMeta(storage, profileId);
  return row;
}

/**
 * Lazily create or load today's deterministic 3 daily missions for profile_id.
 */
export async function ensureDailyMissions(storage, packStore, profileOrId, { nowTs } = {}) {
  const profileId = resolveProfileId(profileOrId);
  const row = await ensureDailyMissionsRow(storage, packStore, profileId, nowTs);
  return toChildSnapshot(row, loadRewardsCopy(packStore), packStore);
}

/**
 * Build parent-only daily mission summary including Mission 2 `reason_code`.
 */
export async function buildParentMissionSummary(storage, packStore, profileOrId, { nowTs } = {}) {
  const profileId = resolveProfileId(profileOrId);
  const row = await ensureDailyMissionsRow(storage, packStore, profileId, nowTs);
  const meta = await ensureRewardMeta(storage, profileId);
  const copyDict = loadRewardsCopy(packStore);
  const { items } = decodeMissionsStorage(row);

  const parentItems = items.map((m) => {
    const kind = String(m.kind);
    const { titleZh, titleEn, i18n } = resolveMissionCopy(kind, m, copyDict);
    return {
      mission_id: String(m.mission_id),
      kind: m.kind,
      title_zh: titleZh,
      title_en: titleEn,
      target_count: Number(m.target_count),
      current_count: Number(m.current_count),
      completed: Boolean(m.completed),
      target_stage_id: m.target_stage_id ?? null,
      reason_code: m.reason_code ?? null,
      i18n,
    };
  });

  const unclaimed = meta.unclaimed_gift_dates || [];
  return {
    local_date: String(row.local_date),
    missions: parentItems,
    completed_count: Number(row.completed_count || 0),
    gift_earned: Boolean(row.gift_earned),
    gift_claimed: row.gift_claimed_at !== null && row.gift_claimed_at !== undefined,
    reward_days_completed: Number(meta.reward_days_completed || 0) || 0,
    unclaimed_gift_count: unclaimed.length,
  };
}

/**
 * Idempotently unlock all visible `star_milestone` parts whose `star_cost <= total_stars`.
 */
export async function syncStarMilestones(storage, packStore, profileOrId) {
  await ensurePackBootstrap(packStore);
  const profileId = resolveProfileId(profileOrId);
  const progRows = await storage.getAllByIndex("stage_progress", "by_profile", profileId);
  const totalStars = progRows.reduce((acc, r) => acc + (Number(r.stars || 0) || 0), 0);

  const prof = await storage.get("profiles", profileId);
  if (!prof) {
    return { total_stars: totalStars, newly_unlocked: [] };
  }

  const unlockedList = parseUnlockedParts(prof);
  const unlockedSet = new Set(unlockedList);
  const visibleParts = packStore.getVisibleAvatarParts();

  const eligible = Object.values(visibleParts)
    .filter(
      (spec) =>
        spec.unlock_source === "star_milestone" &&
        spec.star_cost !== null &&
        spec.star_cost !== undefined &&
        Number(spec.star_cost) <= totalStars
    )
    .sort((a, b) => {
      const ca = Number(a.star_cost || 0);
      const cb = Number(b.star_cost || 0);
      if (ca !== cb) return ca - cb;
      return a.part_id < b.part_id ? -1 : a.part_id > b.part_id ? 1 : 0;
    });

  const newlyUnlocked = [];
  for (const spec of eligible) {
    if (!unlockedSet.has(spec.part_id)) {
      unlockedList.push(spec.part_id);
      unlockedSet.add(spec.part_id);
      newlyUnlocked.push(spec.part_id);
    }
  }

  if (newlyUnlocked.length > 0) {
    const updatedProf = { ...prof, unlocked_parts: unlockedList };
    if ("unlocked_parts_json" in updatedProf) {
      updatedProf.unlocked_parts_json = JSON.stringify(unlockedList);
    }
    await storage.put("profiles", updatedProf);
  }

  return { total_stars: totalStars, newly_unlocked: newlyUnlocked };
}

/**
 * Update daily missions, gift readiness, `reward_days_completed`, and star milestones on stage clear.
 */
export async function recordStageClearForRewards(
  storage,
  packStore,
  profileOrId,
  stageId,
  starsThisClear,
  { nowTs } = {}
) {
  const profileId = resolveProfileId(profileOrId);
  const now = Math.trunc(nowTs !== undefined && nowTs !== null ? nowTs : Date.now() / 1000);
  const row = await ensureDailyMissionsRow(storage, packStore, profileId, now);
  const localDate = String(row.local_date);
  const decoded = decodeMissionsStorage(row);

  const items = decoded.items;
  const starsToday = decoded.stars_earned_today + Math.max(0, Math.trunc(starsThisClear || 0));
  const clearsToday = decoded.clears_today + 1;

  for (const item of items) {
    if (item.kind === "explore_new") {
      item.current_count = 1;
      item.completed = true;
    } else if (item.kind === "animal_helper_review") {
      if (item.target_stage_id === null || item.target_stage_id === undefined || String(item.target_stage_id) === String(stageId)) {
        item.current_count = 1;
        item.completed = true;
      }
    } else if (item.kind === "earn_stars") {
      const done = starsToday >= 3 || clearsToday >= 2;
      item.stars_earned_today = starsToday;
      item.clears_today = clearsToday;
      item.completed = done;
      item.current_count = done ? 3 : Math.min(3, starsToday);
    }
  }

  const completedCount = items.reduce((acc, item) => acc + (item.completed ? 1 : 0), 0);
  let giftEarned = Boolean(row.gift_earned);

  const meta = await ensureRewardMeta(storage, profileId);
  const unclaimedDates = [...(meta.unclaimed_gift_dates || [])];
  let rewardDaysCompleted = Number(meta.reward_days_completed || 0) || 0;
  let lastRewardDate = meta.last_reward_date ?? null;

  if (completedCount >= 3 && !giftEarned) {
    giftEarned = true;
    if (!unclaimedDates.includes(localDate)) {
      unclaimedDates.push(localDate);
    }
    if (lastRewardDate !== localDate) {
      rewardDaysCompleted += 1;
      lastRewardDate = localDate;
    }
    await storage.put("profile_reward_meta", {
      profile_id: profileId,
      reward_days_completed: rewardDaysCompleted,
      last_reward_date: lastRewardDate,
      unclaimed_gift_dates: unclaimedDates,
    });
  }

  const updatedRow = {
    ...row,
    missions: items,
    stars_earned_today: starsToday,
    clears_today: clearsToday,
    completed_count: completedCount,
    gift_earned: giftEarned,
    updated_at: now,
  };
  await storage.put("daily_missions", updatedRow);

  const { newly_unlocked: newlyUnlockedStarParts } = await syncStarMilestones(
    storage,
    packStore,
    profileId
  );

  const unclaimedCount = unclaimedDates.length;
  return {
    daily_missions: toChildSnapshot(updatedRow, loadRewardsCopy(packStore), packStore),
    newly_unlocked_star_parts: newlyUnlockedStarParts,
    daily_gift_ready: unclaimedCount > 0,
    unclaimed_gift_count: unclaimedCount,
    reward_days_completed: rewardDaysCompleted,
  };
}

async function sha256BigInt(text) {
  const c = globalThis.crypto;
  if (!c || !c.subtle) {
    throw new Error("Web Crypto API (crypto.subtle) is unavailable.");
  }
  const encoded = new TextEncoder().encode(text);
  const digest = await c.subtle.digest("SHA-256", encoded);
  const bytes = new Uint8Array(digest);
  const hex = Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
  return BigInt(`0x${hex}`);
}

/**
 * Idempotently claim the oldest unclaimed daily gift for profile_id.
 */
export async function claimDailyGift(storage, packStore, profileOrId, { nowTs } = {}) {
  await ensurePackBootstrap(packStore);
  const profileId = resolveProfileId(profileOrId);
  const now = Math.trunc(nowTs !== undefined && nowTs !== null ? nowTs : Date.now() / 1000);
  const meta = await ensureRewardMeta(storage, profileId);
  const unclaimedDates = [...(meta.unclaimed_gift_dates || [])];
  const rewardDaysCompleted = Number(meta.reward_days_completed || 0) || 0;

  const prof = await storage.get("profiles", profileId);
  const unlockedList = parseUnlockedParts(prof);
  const unlockedSet = new Set(unlockedList);

  if (unclaimedDates.length === 0) {
    return {
      claimed_part_id: null,
      claimed_date: null,
      already_claimed: true,
      already_collected_all: false,
      remaining_unclaimed_gifts: 0,
      unlocked_parts: unlockedList,
      reward_days_completed: rewardDaysCompleted,
    };
  }

  const claimDate = unclaimedDates.shift();
  const missionRows = await storage.getAllByIndex("daily_missions", "by_profile", profileId);
  const claimedCount = missionRows.filter(
    (r) => r.gift_claimed_at !== null && r.gift_claimed_at !== undefined
  ).length;
  const claimNumber = 1 + claimedCount;

  const visibleParts = packStore.getVisibleAvatarParts();
  const unownedDaily = Object.values(visibleParts)
    .filter((spec) => spec.unlock_source === "daily_gift" && !unlockedSet.has(spec.part_id))
    .sort((a, b) => (a.part_id < b.part_id ? -1 : a.part_id > b.part_id ? 1 : 0));
  const unownedWishlist = unownedDaily.filter((spec) => WISHLIST_PET_SET.has(spec.part_id));
  const unownedStar = Object.values(visibleParts)
    .filter((spec) => spec.unlock_source === "star_milestone" && !unlockedSet.has(spec.part_id))
    .sort((a, b) => (a.part_id < b.part_id ? -1 : a.part_id > b.part_id ? 1 : 0));

  let pool = [];
  if (claimNumber % 2 === 1 && unownedWishlist.length > 0) {
    pool = unownedWishlist;
  } else if (unownedDaily.length > 0) {
    pool = unownedDaily;
  } else if (unownedStar.length > 0) {
    pool = unownedStar;
  }

  let claimedPartId = null;
  let alreadyCollectedAll = false;
  if (pool.length > 0) {
    const hashVal = await sha256BigInt(`${profileId}:${claimDate}`);
    const idx = Number(hashVal % BigInt(pool.length));
    claimedPartId = pool[idx].part_id;
    unlockedList.push(claimedPartId);
    if (prof) {
      const updatedProf = { ...prof, unlocked_parts: unlockedList };
      if ("unlocked_parts_json" in updatedProf) {
        updatedProf.unlocked_parts_json = JSON.stringify(unlockedList);
      }
      await storage.put("profiles", updatedProf);
    }
  } else {
    alreadyCollectedAll = true;
  }

  await storage.put("profile_reward_meta", {
    profile_id: profileId,
    reward_days_completed: rewardDaysCompleted,
    last_reward_date: meta.last_reward_date ?? null,
    unclaimed_gift_dates: unclaimedDates,
  });

  const missionRow = await storage.get("daily_missions", [profileId, claimDate]);
  if (missionRow) {
    await storage.put("daily_missions", {
      ...missionRow,
      gift_claimed_at: now,
      gift_part_id: claimedPartId,
      updated_at: now,
    });
  }

  return {
    claimed_part_id: claimedPartId,
    claimed_date: claimDate,
    already_claimed: false,
    already_collected_all: alreadyCollectedAll,
    remaining_unclaimed_gifts: unclaimedDates.length,
    unlocked_parts: unlockedList,
    reward_days_completed: rewardDaysCompleted,
  };
}

export async function getProfileOutfits(storage, profileOrId) {
  const profileId = resolveProfileId(profileOrId);
  const rows = await storage.getAllByIndex("profile_outfits", "by_profile", profileId);
  rows.sort((a, b) => Number(a.slot_index) - Number(b.slot_index));
  return rows.map((row) => ({
    slot_index: Number(row.slot_index),
    label: String(row.label),
    partner_id: String(row.partner_id),
    equipped_parts: parseEquippedParts(row),
    updated_at: Number(row.updated_at || 0),
  }));
}

/**
 * Validate IDOR, 60s locker window, partner, ownership, layer match, and save an outfit (slots 1..3).
 */
export async function validateAndSaveOutfit(
  storage,
  packStore,
  profileOrId,
  slotIndex,
  payload,
  { nowTs = undefined, sessionProfileId = undefined } = {}
) {
  await ensurePackBootstrap(packStore);
  const profileId = resolveProfileId(profileOrId);
  if (sessionProfileId !== undefined && sessionProfileId !== null && String(sessionProfileId) !== profileId) {
    throw new RewardError(403, "Forbidden: cannot modify another profile's outfits.");
  }

  const slotIdx = Math.trunc(Number(slotIndex));
  if (!Number.isInteger(slotIdx) || slotIdx < 1 || slotIdx > 3) {
    throw new RewardError(400, "Outfit slot_index must be between 1 and 3.");
  }

  const now = Math.trunc(nowTs !== undefined && nowTs !== null ? nowTs : Date.now() / 1000);
  const source = String(payload?.source || "gear_locker");
  if (source === "gear_locker") {
    const { ledger } = await getTodayLedger(storage, profileId, now);
    assertLockerWindowActive(ledger, now);
  }

  const prof = await storage.get("profiles", profileId);
  if (!prof) {
    throw new RewardError(404, `Profile '${profileId}' not found.`);
  }

  const worldManifest = packStore.getWorldManifest() || {};
  const validPartnerIds = new Set(Object.keys(normalizeCharactersMap(worldManifest.characters)));
  const partnerId = String(payload?.partner_id || "");
  if (!validPartnerIds.has(partnerId)) {
    throw new RewardError(400, `Unknown partner_id '${partnerId}'.`);
  }

  const unlocked = new Set(parseUnlockedParts(prof));
  const visibleParts = packStore.getVisibleAvatarParts();
  const allParts = worldManifest.avatar_parts || {};
  const rawEquipped = payload?.equipped_parts || {};
  const validatedEquipped = {};

  for (const [layer, rawPartId] of Object.entries(rawEquipped)) {
    const partId = String(rawPartId);
    if (!unlocked.has(partId)) {
      throw new RewardError(403, `Part '${partId}' is not unlocked for '${profileId}'.`);
    }
    const partSpec = visibleParts[partId];
    if (!partSpec) {
      if (allParts[partId]) {
        throw new RewardError(400, `Avatar part '${partId}' is not available in active content pack.`);
      }
      throw new RewardError(400, `Unknown avatar part '${partId}'.`);
    }
    if (partSpec.layer !== layer) {
      throw new RewardError(400, `Part '${partId}' belongs to layer '${partSpec.layer}', not '${layer}'.`);
    }
    validatedEquipped[layer] = partId;
  }

  const cleanLabel = String(payload?.label || "").trim();
  if (!cleanLabel) {
    throw new RewardError(400, "Outfit label must not be empty.");
  }

  const record = {
    profile_id: profileId,
    slot_index: slotIdx,
    label: cleanLabel,
    partner_id: partnerId,
    equipped_parts: validatedEquipped,
    updated_at: now,
  };
  await storage.put("profile_outfits", record);

  return {
    slot_index: slotIdx,
    label: cleanLabel,
    partner_id: partnerId,
    equipped_parts: validatedEquipped,
    updated_at: now,
  };
}

export async function getSecretBase(storage, profileOrId) {
  const profileId = resolveProfileId(profileOrId);
  const row = await storage.get("profile_secret_base", profileId);
  if (!row) {
    return {
      scene_bg_part_id: null,
      placed_items: [],
      updated_at: 0,
    };
  }
  let placed = [];
  if (Array.isArray(row.placed_items)) {
    placed = row.placed_items.map((item) => ({
      part_id: String(item.part_id),
      slot_index: Number(item.slot_index),
    }));
  } else if (typeof row.placed_items_json === "string") {
    try {
      const parsed = JSON.parse(row.placed_items_json);
      if (Array.isArray(parsed)) {
        placed = parsed.map((item) => ({
          part_id: String(item.part_id),
          slot_index: Number(item.slot_index),
        }));
      }
    } catch (_) {
      placed = [];
    }
  }
  return {
    scene_bg_part_id: row.scene_bg_part_id ?? null,
    placed_items: placed,
    updated_at: Number(row.updated_at || 0),
  };
}

/**
 * Validate IDOR, 60s locker window, scene_bg, slot bounds (0..4), uniqueness, max 5 items,
 * and allowed layers (`pet_companion`, `hand_prop`, `chest_badge`).
 */
export async function validateAndSaveSecretBase(
  storage,
  packStore,
  profileOrId,
  payload,
  { nowTs = undefined, sessionProfileId = undefined, requireLocker = true } = {}
) {
  await ensurePackBootstrap(packStore);
  const profileId = resolveProfileId(profileOrId);
  if (sessionProfileId !== undefined && sessionProfileId !== null && String(sessionProfileId) !== profileId) {
    throw new RewardError(403, "Forbidden: cannot modify another profile's secret base.");
  }

  const now = Math.trunc(nowTs !== undefined && nowTs !== null ? nowTs : Date.now() / 1000);
  if (requireLocker) {
    const { ledger } = await getTodayLedger(storage, profileId, now);
    assertLockerWindowActive(ledger, now);
  }

  const prof = await storage.get("profiles", profileId);
  if (!prof) {
    throw new RewardError(404, `Profile '${profileId}' not found.`);
  }

  const unlocked = new Set(parseUnlockedParts(prof));
  const visibleParts = packStore.getVisibleAvatarParts();
  const worldManifest = packStore.getWorldManifest() || {};
  const allParts = worldManifest.avatar_parts || {};

  const sceneBgId =
    payload?.scene_bg_part_id !== undefined && payload?.scene_bg_part_id !== null
      ? String(payload.scene_bg_part_id)
      : null;

  if (sceneBgId !== null) {
    if (!unlocked.has(sceneBgId)) {
      throw new RewardError(403, `Part '${sceneBgId}' is not unlocked for '${profileId}'.`);
    }
    const bgSpec = visibleParts[sceneBgId];
    if (!bgSpec) {
      if (allParts[sceneBgId]) {
        throw new RewardError(400, `Avatar part '${sceneBgId}' is not available in active content pack.`);
      }
      throw new RewardError(400, `Unknown avatar part '${sceneBgId}'.`);
    }
    if (bgSpec.layer !== "scene_bg") {
      throw new RewardError(400, `Part '${sceneBgId}' belongs to layer '${bgSpec.layer}', not 'scene_bg'.`);
    }
  }

  const rawItems = Array.isArray(payload?.placed_items) ? payload.placed_items : [];
  if (rawItems.length > 5) {
    throw new RewardError(400, "Secret base supports at most 5 placed items.");
  }

  const seenParts = new Set();
  const seenSlots = new Set();
  const validatedItems = [];

  for (const item of rawItems) {
    const partId = String(item?.part_id || "");
    const slotIdx = Number(item?.slot_index);
    if (!Number.isInteger(slotIdx) || slotIdx < 0 || slotIdx > 4) {
      throw new RewardError(400, `Secret base slot_index ${item?.slot_index} must be in 0..4.`);
    }
    if (seenParts.has(partId)) {
      throw new RewardError(400, `Duplicate part_id '${partId}' in secret base.`);
    }
    if (seenSlots.has(slotIdx)) {
      throw new RewardError(400, `Duplicate slot_index ${slotIdx} in secret base.`);
    }
    seenParts.add(partId);
    seenSlots.add(slotIdx);

    if (!unlocked.has(partId)) {
      throw new RewardError(403, `Part '${partId}' is not unlocked for '${profileId}'.`);
    }
    const partSpec = visibleParts[partId];
    if (!partSpec) {
      if (allParts[partId]) {
        throw new RewardError(400, `Avatar part '${partId}' is not available in active content pack.`);
      }
      throw new RewardError(400, `Unknown avatar part '${partId}'.`);
    }
    if (!ALLOWED_SECRET_BASE_LAYERS.has(partSpec.layer)) {
      throw new RewardError(400, `Layer '${partSpec.layer}' is not allowed in secret base slots.`);
    }
    validatedItems.push({ part_id: partId, slot_index: slotIdx });
  }

  const record = {
    profile_id: profileId,
    scene_bg_part_id: sceneBgId,
    placed_items: validatedItems,
    updated_at: now,
  };
  await storage.put("profile_secret_base", record);

  return {
    scene_bg_part_id: sceneBgId,
    placed_items: validatedItems,
    updated_at: now,
  };
}
