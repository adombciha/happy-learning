/**
 * Meow Quest Offline — Profile CRUD, Starter Profile, Partner & Avatar Helpers
 */

import { ApiError } from "../api_client.js";
import {
  decodeProfileOverrides,
  LocaleValidationError,
  mirrorProfileLocaleOverrides,
  resolveEffectiveDisplayPrefs,
} from "../locale_prefs.js";
import {
  buildStageManifest,
  EncounterError,
  loadCheckpointWithFallback,
  normalizeCharactersMap,
  STATEFUL_PUZZLE_INTERACTION_TYPES,
} from "./encounter_engine.js";
import {
  buildQuotaSnapshot,
  computeProfileQuotaStatus,
  prepareLedgerForSessionStart,
  QuotaError,
} from "./quota_engine.js";
import {
  ensureDailyMissions,
  getProfileOutfits,
  getRewardMetaSummary,
  getSecretBase,
  getTodayLedger,
  parseUnlockedParts,
  RewardError,
  syncStarMilestones,
} from "./reward_engine.js";

function deepClone(val) {
  if (val === null || val === undefined) return val;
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

function randomHex(byteCount = 4) {
  const bytes = new Uint8Array(byteCount);
  if (globalThis.crypto && typeof globalThis.crypto.getRandomValues === "function") {
    globalThis.crypto.getRandomValues(bytes);
  } else {
    for (let i = 0; i < byteCount; i += 1) {
      bytes[i] = Math.floor(Math.random() * 256);
    }
  }
  return Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
}

function bytesToBase64(uint8) {
  if (typeof globalThis.Buffer === "function") {
    return globalThis.Buffer.from(uint8).toString("base64");
  }
  let binary = "";
  const chunk = 0x8000;
  for (let i = 0; i < uint8.length; i += chunk) {
    binary += String.fromCharCode(...uint8.subarray(i, i + chunk));
  }
  return globalThis.btoa(binary);
}

export function parseEquippedParts(profile) {
  if (!profile || typeof profile !== "object") {
    return {};
  }
  if (
    profile.equipped_parts &&
    typeof profile.equipped_parts === "object" &&
    !Array.isArray(profile.equipped_parts)
  ) {
    return Object.fromEntries(
      Object.entries(profile.equipped_parts).map(([k, v]) => [String(k), String(v)])
    );
  }
  if (typeof profile.equipped_parts_json === "string") {
    try {
      const parsed = JSON.parse(profile.equipped_parts_json);
      if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) {
        return Object.fromEntries(
          Object.entries(parsed).map(([k, v]) => [String(k), String(v)])
        );
      }
    } catch (_) {
      return {};
    }
  }
  return {};
}

export function clampAnchor(raw = {}) {
  const clampNum = (v, min, max, fallback) => {
    const n = Number(v);
    if (!Number.isFinite(n)) return fallback;
    return Math.max(min, Math.min(max, n));
  };
  return {
    cx: clampNum(raw.cx, 0.0, 1.0, 0.5),
    cy: clampNum(raw.cy, 0.0, 1.0, 0.48),
    scale: clampNum(raw.scale, 0.6, 1.5, 1.0),
    rot_deg: clampNum(raw.rot_deg, -20.0, 20.0, 0.0),
  };
}

export async function blobToDataUrl512SquareWebp(imageBlob) {
  const doc = globalThis.document;
  if (doc && typeof doc.createElement === "function") {
    try {
      let source = null;
      let width = 0;
      let height = 0;
      let closeBitmap = null;

      if (typeof globalThis.createImageBitmap === "function") {
        const bitmap = await globalThis.createImageBitmap(imageBlob);
        source = bitmap;
        width = bitmap.width || 512;
        height = bitmap.height || 512;
        closeBitmap = () => bitmap.close?.();
      } else if (typeof globalThis.Image === "function" && typeof URL?.createObjectURL === "function") {
        const objUrl = URL.createObjectURL(imageBlob);
        try {
          source = await new Promise((resolve, reject) => {
            const img = new globalThis.Image();
            img.onload = () => resolve(img);
            img.onerror = (err) => reject(err);
            img.src = objUrl;
          });
          width = source.naturalWidth || 512;
          height = source.naturalHeight || 512;
        } finally {
          URL.revokeObjectURL(objUrl);
        }
      }

      if (source) {
        try {
          const canvas = doc.createElement("canvas");
          canvas.width = 512;
          canvas.height = 512;
          const ctx = canvas.getContext("2d");
          if (ctx) {
            const side = Math.max(1, Math.min(width, height));
            const sx = Math.max(0, Math.floor((width - side) / 2));
            const sy = Math.max(0, Math.floor((height - side) / 2));
            ctx.drawImage(source, sx, sy, side, side, 0, 0, 512, 512);
            const webpUrl = canvas.toDataURL("image/webp", 0.85);
            if (typeof webpUrl === "string" && webpUrl.startsWith("data:")) {
              return webpUrl;
            }
          }
        } finally {
          closeBitmap?.();
        }
      }
    } catch (_) {
      // Fall through to raw base64 data URL fallback
    }
  }

  let bytes;
  if (imageBlob instanceof Uint8Array) {
    bytes = imageBlob;
  } else if (imageBlob && typeof imageBlob.arrayBuffer === "function") {
    bytes = new Uint8Array(await imageBlob.arrayBuffer());
  } else if (imageBlob instanceof ArrayBuffer) {
    bytes = new Uint8Array(imageBlob);
  } else {
    throw new ApiError(400, "Invalid avatar image payload.");
  }
  const mime =
    imageBlob && typeof imageBlob.type === "string" && imageBlob.type.startsWith("image/")
      ? imageBlob.type
      : "image/webp";
  return `data:${mime};base64,${bytesToBase64(bytes)}`;
}

function wrapLocaleError(err) {
  if (err instanceof LocaleValidationError) {
    return new ApiError(err.status || 422, err.detail || err.message);
  }
  return err;
}

export async function getProfilesSummary({
  storage,
  packStore,
  now,
  settingsMap,
  localeManifest,
  demoRelaxed,
  activeSessProfIds,
}) {
  const activeProfiles = await storage.getAllByIndex("profiles", "by_active", 1);
  activeProfiles.sort((a, b) => {
    const sa = Number(a.sort_order ?? 0);
    const sb = Number(b.sort_order ?? 0);
    if (sa !== sb) return sa - sb;
    const ca = Number(a.created_at ?? 0);
    const cb = Number(b.created_at ?? 0);
    if (ca !== cb) return ca - cb;
    return String(a.profile_id).localeCompare(String(b.profile_id));
  });

  const visibleParts = packStore.getVisibleAvatarParts();
  const summaries = [];
  for (const row of activeProfiles) {
    const pid = String(row.profile_id);
    const { ledger, cfg } = await getTodayLedger(storage, pid, now);
    const quotaStatus = computeProfileQuotaStatus(ledger, cfg, now, {
      demoRelaxedQuota: demoRelaxed,
      isActiveSameDevice: activeSessProfIds.has(pid),
    });
    const avatarRec = await storage.get("avatars", pid);
    const rawUnlocked = parseUnlockedParts(row);
    const rawEquipped = parseEquippedParts(row);
    const filteredUnlocked = rawUnlocked.filter((p) => p in visibleParts);
    const filteredEquipped = {};
    for (const [layer, partId] of Object.entries(rawEquipped)) {
      if (partId in visibleParts) {
        filteredEquipped[layer] = partId;
      }
    }
    const displayPrefs = resolveEffectiveDisplayPrefs(row, settingsMap, localeManifest);

    summaries.push({
      profile_id: pid,
      display_name: String(row.display_name),
      theme_color: String(row.theme_color || "#3B82F6"),
      partner_id: String(row.partner_id || "patrol_blue"),
      avatar_style: row.avatar_style || "default_partner",
      avatar_url: avatarRec?.data_url || null,
      avatar_anchor: row.avatar_anchor || null,
      status: quotaStatus.status,
      rest_remaining_sec: quotaStatus.rest_remaining_sec,
      unlocked_parts: filteredUnlocked,
      equipped_parts: filteredEquipped,
      show_zhuyin: Boolean(displayPrefs.show_zhuyin),
      zh_speech_mode: displayPrefs.zh_speech_mode,
      ui_language: displayPrefs.ui_language,
      voice_locale: displayPrefs.voice_locale,
    });
  }
  return { profiles: summaries };
}

export async function updatePartnerRecord({ storage, packStore }, profileId, partnerId) {
  const pid = String(profileId);
  const prof = await storage.get("profiles", pid);
  if (!prof) {
    throw new ApiError(404, `Profile '${pid}' not found.`);
  }
  const worldManifest = packStore.getWorldManifest() || {};
  const characters = normalizeCharactersMap(worldManifest.characters);
  const cleanPartnerId = String(partnerId || "");
  if (!(cleanPartnerId in characters)) {
    throw new ApiError(400, `Unknown partner_id '${cleanPartnerId}'.`);
  }
  const updated = { ...prof, partner_id: cleanPartnerId };
  await storage.put("profiles", updated);
  return {
    profile_id: pid,
    partner_id: cleanPartnerId,
    theme_color: String(updated.theme_color || "#3B82F6"),
  };
}

export async function createParentProfileRecord(
  { storage, packStore, localeManifest, now },
  payload
) {
  const req = payload && typeof payload === "object" ? payload : {};
  const cleanName = String(req.display_name ?? "").trim();
  if (!cleanName) {
    throw new ApiError(422, "display_name must not be empty.");
  }

  const worldManifest = packStore.getWorldManifest() || {};
  const validPartners = normalizeCharactersMap(worldManifest.characters);
  const partnerId = String(req.partner_id || "");
  if (!(partnerId in validPartners)) {
    throw new ApiError(422, `Unknown partner_id '${partnerId}'.`);
  }

  let mirrored;
  try {
    mirrored = mirrorProfileLocaleOverrides(req, null, localeManifest);
  } catch (err) {
    throw wrapLocaleError(err);
  }
  const {
    ui_language_override: uiLangOvr,
    voice_locale_override: voiceOvr,
    show_zhuyin_override: showZhuyinOvr,
    zh_speech_mode_override: zhSpeechOvr,
  } = mirrored;

  const allProfiles = await storage.getAll("profiles");
  let profileId = req.profile_id ? String(req.profile_id).trim() : "";
  if (profileId) {
    if (allProfiles.some((p) => String(p.profile_id) === profileId)) {
      throw new ApiError(409, `Profile '${profileId}' already exists.`);
    }
  } else {
    do {
      profileId = `child_${randomHex(4)}`;
    } while (allProfiles.some((p) => String(p.profile_id) === profileId));
  }

  const maxSort = allProfiles.reduce(
    (maxVal, p) => Math.max(maxVal, Number(p.sort_order ?? -1)),
    -1
  );

  const record = {
    profile_id: profileId,
    display_name: cleanName,
    theme_color: String(req.theme_color || "#3B82F6"),
    partner_id: partnerId,
    avatar_style: "default_partner",
    avatar_url: null,
    avatar_anchor: null,
    equipped_parts: {},
    unlocked_parts: [],
    is_active: 1,
    sort_order: maxSort + 1,
    show_zhuyin_override: showZhuyinOvr,
    zh_speech_mode_override: zhSpeechOvr,
    ui_language_override: uiLangOvr,
    voice_locale_override: voiceOvr,
    ui_language: uiLangOvr === "inherit" ? null : uiLangOvr,
    voice_locale: voiceOvr === "inherit" ? null : voiceOvr,
    created_at: now,
  };
  await storage.put("profiles", record);

  return {
    profile_id: profileId,
    display_name: cleanName,
    theme_color: record.theme_color,
    partner_id: partnerId,
    is_active: true,
    sort_order: record.sort_order,
    show_zhuyin_override: showZhuyinOvr,
    zh_speech_mode_override: zhSpeechOvr,
    ui_language_override: uiLangOvr,
    voice_locale_override: voiceOvr,
  };
}

export async function updateParentProfileRecord(
  { storage, packStore, localeManifest, onArchiveProfile },
  profileId,
  patch
) {
  const pid = String(profileId);
  const existing = await storage.get("profiles", pid);
  if (!existing) {
    throw new ApiError(404, `Profile '${pid}' not found.`);
  }

  const req = patch && typeof patch === "object" ? patch : {};
  const worldManifest = packStore.getWorldManifest() || {};
  const validPartners = normalizeCharactersMap(worldManifest.characters);

  if (req.partner_id !== undefined && req.partner_id !== null) {
    if (!(String(req.partner_id) in validPartners)) {
      throw new ApiError(422, `Unknown partner_id '${req.partner_id}'.`);
    }
  }

  let cleanName = String(existing.display_name);
  if (req.display_name !== undefined && req.display_name !== null) {
    cleanName = String(req.display_name).trim();
    if (!cleanName) {
      throw new ApiError(422, "display_name must not be empty.");
    }
  }

  const prevOvr = decodeProfileOverrides(existing, localeManifest);
  let mirrored;
  try {
    mirrored = mirrorProfileLocaleOverrides(req, prevOvr, localeManifest);
  } catch (err) {
    throw wrapLocaleError(err);
  }

  let isActive = existing.is_active !== 0 && existing.is_active !== false;
  if (req.is_active === false && isActive) {
    const activeRows = await storage.getAllByIndex("profiles", "by_active", 1);
    if (activeRows.length <= 1) {
      throw new ApiError(409, "Cannot archive the last active profile.");
    }
    isActive = false;
    onArchiveProfile?.(pid);
  } else if (req.is_active === true) {
    isActive = true;
  }

  const {
    ui_language_override: uiLangOvr,
    voice_locale_override: voiceOvr,
    show_zhuyin_override: showZhuyinOvr,
    zh_speech_mode_override: zhSpeechOvr,
  } = mirrored;

  const updated = {
    ...existing,
    display_name: cleanName,
    theme_color: req.theme_color !== undefined && req.theme_color !== null
      ? String(req.theme_color)
      : String(existing.theme_color || "#3B82F6"),
    partner_id: req.partner_id !== undefined && req.partner_id !== null
      ? String(req.partner_id)
      : String(existing.partner_id || "patrol_blue"),
    is_active: isActive ? 1 : 0,
    sort_order:
      req.sort_order !== undefined && req.sort_order !== null
        ? Number(req.sort_order)
        : Number(existing.sort_order ?? 0),
    show_zhuyin_override: showZhuyinOvr,
    zh_speech_mode_override: zhSpeechOvr,
    ui_language_override: uiLangOvr,
    voice_locale_override: voiceOvr,
    ui_language: uiLangOvr === "inherit" ? null : uiLangOvr,
    voice_locale: voiceOvr === "inherit" ? null : voiceOvr,
    show_zhuyin:
      showZhuyinOvr === "inherit" ? null : showZhuyinOvr === "on",
    zh_speech_mode: zhSpeechOvr === "inherit" ? null : zhSpeechOvr,
  };
  await storage.put("profiles", updated);

  return {
    profile_id: pid,
    display_name: updated.display_name,
    theme_color: updated.theme_color,
    partner_id: updated.partner_id,
    is_active: isActive,
    sort_order: updated.sort_order,
    show_zhuyin_override: showZhuyinOvr,
    zh_speech_mode_override: zhSpeechOvr,
    ui_language_override: uiLangOvr,
    voice_locale_override: voiceOvr,
  };
}

export async function createStarterProfileRecord({ storage, packStore, now }) {
  const existing = await storage.getAllByIndex("profiles", "by_active", 1);
  if (existing.length > 0) {
    return existing[0];
  }
  const worldManifest = packStore.getWorldManifest() || {};
  const validPartners = Object.keys(normalizeCharactersMap(worldManifest.characters));
  const partnerId = validPartners.includes("captain_milo")
    ? "captain_milo"
    : validPartners[0] || "patrol_blue";
  const starter = {
    profile_id: "starter_1",
    display_name: "冒險小隊長",
    display_name_en: "Adventure Captain",
    theme_color: "#FF8C42",
    partner_id: partnerId,
    avatar_style: "default_partner",
    avatar_url: null,
    avatar_anchor: null,
    equipped_parts: {},
    unlocked_parts: [],
    is_active: 1,
    sort_order: 0,
    show_zhuyin_override: "inherit",
    zh_speech_mode_override: "inherit",
    ui_language_override: "inherit",
    voice_locale_override: "inherit",
    created_at: now,
  };
  await storage.put("profiles", starter);
  return starter;
}

export async function uploadAvatarRecord(
  { storage, now },
  profileId,
  imageBlob,
  { style = "cartoon", cx = 0.5, cy = 0.48, scale = 1.0, rot_deg = 0.0 } = {}
) {
  const pid = String(profileId);
  const prof = await storage.get("profiles", pid);
  if (!prof) {
    throw new ApiError(404, `Profile '${pid}' not found.`);
  }
  if (!imageBlob) {
    throw new ApiError(400, "Missing avatar image payload.");
  }

  const dataUrl = await blobToDataUrl512SquareWebp(imageBlob);
  const avatarStyle = style === "original" ? "original" : "cartoon";
  const anchor = clampAnchor({ cx, cy, scale, rot_deg });

  await storage.put("avatars", {
    profile_id: pid,
    data_url: dataUrl,
    updated_at: now,
  });
  await storage.put("profiles", {
    ...prof,
    avatar_style: avatarStyle,
    avatar_anchor: anchor,
    avatar_url: dataUrl,
  });

  return {
    profile_id: pid,
    avatar_style: avatarStyle,
    avatar_url: dataUrl,
    anchor,
  };
}

export async function deleteAvatarRecord({ storage }, profileId) {
  const pid = String(profileId);
  const prof = await storage.get("profiles", pid);
  if (!prof) {
    throw new ApiError(404, `Profile '${pid}' not found.`);
  }
  await storage.delete("avatars", pid);
  await storage.put("profiles", {
    ...prof,
    avatar_style: "default_partner",
    avatar_url: null,
  });
  return {
    deleted: true,
    profile_id: pid,
    avatar_style: "default_partner",
  };
}

export async function startSessionPayload(
  {
    storage,
    packStore,
    packVersion,
    sessions,
    demoRelaxed,
    settingsMap,
    localeManifest,
    now,
  },
  profileId
) {
  const pid = String(profileId);
  const prof = await storage.get("profiles", pid);
  if (!prof) {
    throw new ApiError(404, `Profile '${pid}' not found.`);
  }
  if (prof.is_active === 0 || prof.is_active === false) {
    throw new ApiError(409, `Profile '${pid}' is archived.`);
  }

  const { ledger, cfg, ledgerKey } = await getTodayLedger(storage, pid, now);
  let preparedLedger;
  try {
    preparedLedger = prepareLedgerForSessionStart(ledger, cfg, now, {
      demoRelaxedQuota: demoRelaxed,
    });
  } catch (err) {
    if (err instanceof EncounterError || err instanceof QuotaError || err instanceof RewardError) {
      throw new ApiError(err.statusCode || err.status || 400, err.detail || err.message);
    }
    throw err;
  }
  await storage.put("parent_settings", { key: ledgerKey, value: preparedLedger });

  for (const sess of sessions.values()) {
    if (sess.status === "active") {
      sess.status = "ended";
    }
  }

  const sessionId = `off_${makeUuid()}`;
  sessions.set(sessionId, {
    session_id: sessionId,
    profile_id: pid,
    device_id: "offline_device",
    content_pack_version: packVersion || "",
    status: "active",
    last_heartbeat_ts: now,
    lease_expires_at: now + 45,
  });

  const checkpoint = await loadCheckpointWithFallback(storage, packStore, pid, {
    nowTs: now,
  });

  let isStatefulCheckpoint = false;
  if (checkpoint !== null) {
    const cpStage = packStore.getStageSpec(String(checkpoint.stage_id));
    const activeItype = String(checkpoint.active_variant?.interaction_type || "");
    isStatefulCheckpoint =
      STATEFUL_PUZZLE_INTERACTION_TYPES.has(activeItype) ||
      Boolean(
        cpStage &&
          Array.isArray(cpStage.slots) &&
          cpStage.slots.some((s) => STATEFUL_PUZZLE_INTERACTION_TYPES.has(s.interaction_type))
      );
  }

  const uiPhase = checkpoint === null || isStatefulCheckpoint ? "STAGE_MAP" : "ENCOUNTER";
  const stageManifest = await buildStageManifest(storage, packStore, pid);

  const worldManifest = deepClone(packStore.getWorldManifest() || {});
  const visibleParts = packStore.getVisibleAvatarParts();
  if (Array.isArray(worldManifest.avatar_parts)) {
    worldManifest.avatar_parts = worldManifest.avatar_parts.filter(
      (item) => item && item.part_id in visibleParts
    );
  } else if (worldManifest.avatar_parts && typeof worldManifest.avatar_parts === "object") {
    const filtered = {};
    for (const [k, v] of Object.entries(worldManifest.avatar_parts)) {
      if (k in visibleParts) {
        filtered[k] = v;
      }
    }
    worldManifest.avatar_parts = filtered;
  }

  const { total_stars, newly_unlocked: retroactive_star_unlocks } = await syncStarMilestones(
    storage,
    packStore,
    pid
  );
  const dailyMissions = await ensureDailyMissions(storage, packStore, pid, {
    nowTs: now,
  });
  const rewardMeta = await getRewardMetaSummary(storage, pid);

  const sfxEnabled = settingsMap.has("sfx_enabled") ? Boolean(settingsMap.get("sfx_enabled")) : true;
  const quota = buildQuotaSnapshot(preparedLedger, cfg, now);
  const displayPrefs = resolveEffectiveDisplayPrefs(prof, settingsMap, localeManifest);
  const outfits = await getProfileOutfits(storage, pid);
  const secretBase = await getSecretBase(storage, pid);

  return {
    sessionId,
    payload: {
      session_id: sessionId,
      ui_phase: uiPhase,
      checkpoint,
      stage_manifest: stageManifest,
      world_manifest: worldManifest,
      quota,
      display_prefs: displayPrefs,
      daily_missions: dailyMissions,
      unclaimed_gift_count: Number(rewardMeta.unclaimed_gift_count || 0),
      total_stars,
      retroactive_star_unlocks,
      reward_days_completed: Number(rewardMeta.reward_days_completed || 0),
      sfx_enabled: sfxEnabled,
      outfits,
      secret_base: secretBase,
    },
  };
}
