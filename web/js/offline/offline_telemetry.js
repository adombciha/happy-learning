/**
 * Meow Quest Offline — Telemetry Batching, Diagnostics, Chapter Progress,
 * Report Export (JSON/CSV), and Backup/Restore Helpers
 */

import { ApiError } from "../api_client.js";
import {
  DEFAULT_CHAPTER_TITLES,
  DEFAULT_CHAPTER_TITLES_EN,
} from "../chapter_defaults.js";
import {
  decodeProfileOverrides,
  getLanguageRegistry,
  LocaleValidationError,
  mirrorGlobalLocaleSettings,
  resolveGlobalDisplayPrefs,
} from "../locale_prefs.js";
import { normalizeCharactersMap } from "./encounter_engine.js";
import { parseEquippedParts } from "./offline_profiles.js";
import {
  applyUnlockToday,
  buildQuotaSnapshot,
  computeProfileQuotaStatus,
  QuotaError,
  resolveQuotaConfig,
} from "./quota_engine.js";
import {
  buildParentMissionSummary,
  getTodayLedger,
  loadRewardsCopy,
  parseUnlockedParts,
} from "./reward_engine.js";

export const LOCK2_LATENCY_CAP_SEC = 30.0;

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

function mean(nums) {
  if (!nums.length) return 0.0;
  return nums.reduce((a, b) => a + b, 0) / nums.length;
}

function median(nums) {
  if (!nums.length) return 0.0;
  const sorted = [...nums].sort((a, b) => a - b);
  const mid = Math.floor(sorted.length / 2);
  if (sorted.length % 2 === 1) {
    return sorted[mid];
  }
  return (sorted[mid - 1] + sorted[mid]) / 2;
}

export function csvCell(val) {
  const s = String(val ?? "");
  if (/[",\r\n]/.test(s)) {
    return `"${s.replace(/"/g, '""')}"`;
  }
  return s;
}

export async function sendTelemetryBatchRecords(
  { storage, packVersion, activeSession },
  events
) {
  if (!Array.isArray(events) || events.length === 0) {
    return { accepted: 0 };
  }
  const defaultProfileId =
    activeSession && activeSession.status === "active" ? activeSession.profile_id : null;
  let accepted = 0;
  for (const ev of events) {
    if (!ev || typeof ev !== "object" || !ev.event_type) continue;
    const uuid = String(ev.event_uuid || makeUuid());
    await storage.put("telemetry_events", {
      event_uuid: uuid,
      ts_ms: Number(ev.ts_ms || Date.now()),
      profile_id: ev.profile_id ?? defaultProfileId,
      device_id: "offline_device",
      session_id: activeSession?.session_id || null,
      content_version: packVersion || "",
      stage_id: ev.stage_id || null,
      slot_id: ev.slot_id || null,
      variant_id: ev.variant_id || null,
      event_type: String(ev.event_type),
      payload: ev.payload && typeof ev.payload === "object" ? deepClone(ev.payload) : {},
    });
    accepted += 1;
  }
  return { accepted };
}

export async function computeChapterProgress(storage, packStore, profileId) {
  const curriculum = packStore.getCurriculumGraph() || { chapters: [], stages: [] };
  const chapterDefs = [...(curriculum.chapters || [])].sort(
    (a, b) => Number(a.chapter_index) - Number(b.chapter_index)
  );
  const chapterIndices =
    chapterDefs.length > 0
      ? chapterDefs.map((c) => Number(c.chapter_index))
      : Object.keys(DEFAULT_CHAPTER_TITLES).map(Number);
  const chapterTitles = new Map();
  const chapterTitlesEn = new Map();
  const chapterI18n = new Map();
  if (chapterDefs.length > 0) {
    for (const c of chapterDefs) {
      const cidx = Number(c.chapter_index);
      chapterTitles.set(cidx, String(c.title_zh || `第 ${cidx} 章`));
      chapterTitlesEn.set(cidx, c.title_en || DEFAULT_CHAPTER_TITLES_EN[cidx] || null);
      if (c.i18n && typeof c.i18n === "object") {
        chapterI18n.set(cidx, c.i18n);
      }
    }
  } else {
    for (const [idx, title] of Object.entries(DEFAULT_CHAPTER_TITLES)) {
      const cidx = Number(idx);
      chapterTitles.set(cidx, title);
      chapterTitlesEn.set(cidx, DEFAULT_CHAPTER_TITLES_EN[cidx] || null);
    }
  }

  const stagesByChapter = new Map(chapterIndices.map((idx) => [idx, []]));
  const rows = await storage.getAllByIndex("stage_progress", "by_profile", profileId);
  const progressMap = new Map(rows.map((r) => [String(r.stage_id), r]));
  const minCh = chapterIndices[0] ?? 1;
  const maxCh = chapterIndices[chapterIndices.length - 1] ?? 10;

  const sortedStages = [...(curriculum.stages || [])].sort(
    (a, b) => Number(a.order || 0) - Number(b.order || 0)
  );
  for (const stage of sortedStages) {
    const sid = String(stage.stage_id);
    const row = progressMap.get(sid);
    let status;
    let stars;
    let independentRate;
    if (row) {
      status = String(row.status);
      stars = Number(row.stars || 0);
      independentRate = Number(row.independent_rate || 0.0);
    } else {
      if (!stage.unlock_after_stage_id) {
        status = "available";
      } else {
        const prereq = progressMap.get(String(stage.unlock_after_stage_id));
        status = prereq && prereq.status === "cleared" ? "available" : "locked";
      }
      stars = 0;
      independentRate = 0.0;
    }

    let chIdx;
    if (stage.chapter !== null && stage.chapter !== undefined && stagesByChapter.has(Number(stage.chapter))) {
      chIdx = Number(stage.chapter);
    } else {
      chIdx = Math.min(maxCh, Math.max(minCh, Math.floor((Number(stage.order || 1) - 1) / 5) + 1));
      if (!stagesByChapter.has(chIdx)) {
        chIdx = maxCh;
      }
    }

    stagesByChapter.get(chIdx)?.push({
      stage_id: sid,
      order: Number(stage.order || 0),
      title_zh: String(stage.title_zh || sid),
      title_en: stage.title_en ?? null,
      status,
      stars: Math.max(0, Math.min(3, stars)),
      independent_rate: Math.max(0.0, Math.min(1.0, Number(independentRate.toFixed(4)))),
      stage_track: stage.stage_track || "core",
      i18n: stage.i18n ?? null,
    });
  }

  return chapterIndices.map((chIdx) => {
    const chStages = stagesByChapter.get(chIdx) || [];
    const total = chStages.length;
    const cleared = chStages.filter((s) => s.status === "cleared").length;
    const starsEarned = chStages.reduce((acc, s) => acc + s.stars, 0);
    const starsMax = total * 3;
    const meanRate =
      total > 0
        ? Number((chStages.reduce((acc, s) => acc + s.independent_rate, 0) / total).toFixed(4))
        : 0.0;
    return {
      chapter_index: chIdx,
      title_zh: chapterTitles.get(chIdx) || `第 ${chIdx} 章`,
      title_en: chapterTitlesEn.get(chIdx) ?? null,
      stages_total: total,
      stages_cleared: cleared,
      stars_earned: starsEarned,
      stars_max: starsMax,
      mean_independent_rate: meanRate,
      stages: chStages,
      i18n: chapterI18n.get(chIdx) ?? null,
    };
  });
}

export function computeTwinTelemetryDiagnostics(telEvents) {
  let lock1FirstTotal = 0;
  let lock1FirstCorrect = 0;
  const lock2Latencies = [];
  let rapidTapCount = 0;
  let positionBiasCount = 0;
  let puzzleViolationTotal = 0;
  const violationByRule = {};
  let ruleCheckTotal = 0;
  let ruleCheckCorrect = 0;
  let loopRescueCount = 0;
  let deadEndCount = 0;

  for (const row of telEvents) {
    const etype = String(row.event_type || "");
    const payload = row.payload && typeof row.payload === "object" ? row.payload : {};

    if (etype === "attempt_lock1") {
      const isFirst = payload.is_first_attempt !== false;
      if (isFirst) {
        lock1FirstTotal += 1;
        if (payload.is_correct) {
          lock1FirstCorrect += 1;
        }
      }
    } else if (etype === "attempt_lock2") {
      const rawMs = payload.latency_ms;
      if (rawMs !== null && rawMs !== undefined) {
        const n = Number(rawMs);
        if (Number.isFinite(n)) {
          lock2Latencies.push(Math.max(0.0, Math.min(LOCK2_LATENCY_CAP_SEC, n / 1000.0)));
        }
      }
    } else if (etype === "rapid_tap_burst") {
      rapidTapCount += 1;
    } else if (etype === "position_bias") {
      positionBiasCount += 1;
    } else if (etype === "puzzle_step_violation") {
      puzzleViolationTotal += 1;
      const ruleId = String(payload.rule_id || "UNKNOWN");
      violationByRule[ruleId] = (violationByRule[ruleId] || 0) + 1;
    } else if (etype === "puzzle_rule_check") {
      ruleCheckTotal += 1;
      if (payload.is_correct) {
        ruleCheckCorrect += 1;
      }
    } else if (etype === "puzzle_loop_rescue") {
      if (String(payload.kind || "loop_rescue") === "dead_end") {
        deadEndCount += 1;
      } else {
        loopRescueCount += 1;
      }
    }
  }

  return {
    lock1_first_attempt_rate:
      lock1FirstTotal > 0 ? Number((lock1FirstCorrect / lock1FirstTotal).toFixed(4)) : 0.0,
    lock2_mean_sec: lock2Latencies.length > 0 ? Number(mean(lock2Latencies).toFixed(2)) : 0.0,
    lock2_median_sec:
      lock2Latencies.length > 0 ? Number(median(lock2Latencies).toFixed(2)) : 0.0,
    rapid_tap_burst_count: rapidTapCount,
    position_bias_count: positionBiasCount,
    reasoning_diagnostics: {
      total_violations: puzzleViolationTotal,
      violation_by_rule: violationByRule,
      rule_check_total: ruleCheckTotal,
      rule_check_first_try_correct: ruleCheckCorrect,
      rule_check_accuracy:
        ruleCheckTotal > 0 ? Number((ruleCheckCorrect / ruleCheckTotal).toFixed(4)) : 0.0,
      loop_rescue_count: loopRescueCount,
      dead_end_count: deadEndCount,
    },
  };
}

export async function exportReportDataPayload(
  { storage, packStore, localeManifest, settingsMap, now },
  format = "json",
  lang = null
) {
  const fmt = format === "csv" ? "csv" : "json";

  const curriculum = packStore.getCurriculumGraph() || { stages: [] };
  const stageTitlesMap = new Map();
  const stageTitlesEnMap = new Map();
  for (const stg of curriculum.stages || []) {
    if (stg && stg.stage_id) {
      if (stg.title_zh) stageTitlesMap.set(String(stg.stage_id), String(stg.title_zh));
      if (stg.title_en) stageTitlesEnMap.set(String(stg.stage_id), String(stg.title_en));
    }
  }

  const langMap = getLanguageRegistry(localeManifest);
  const globalPrefs = resolveGlobalDisplayPrefs(settingsMap, localeManifest);
  const activeLang = lang ? String(lang) : globalPrefs.ui_language || "";
  const langMeta = langMap.get(activeLang);
  const preferEn = Boolean(langMeta && langMeta.hide_zh_hints);

  const rawProfiles = await storage.getAll("profiles");
  rawProfiles.sort((a, b) => String(a.profile_id).localeCompare(String(b.profile_id)));
  const profiles = rawProfiles.map((r) => ({
    profile_id: String(r.profile_id),
    display_name: String(r.display_name),
    theme_color: String(r.theme_color || "#3B82F6"),
    partner_id: String(r.partner_id || "patrol_blue"),
    avatar_style: r.avatar_style || "default_partner",
    unlocked_parts: parseUnlockedParts(r),
    equipped_parts: parseEquippedParts(r),
  }));

  const stageProgress = (await storage.getAll("stage_progress"))
    .map((r) => {
      const sid = String(r.stage_id);
      const tZh = stageTitlesMap.get(sid) ?? null;
      const tEn = stageTitlesEnMap.get(sid) ?? null;
      let resolvedTitle = null;
      if (tZh !== null || tEn !== null) {
        if (preferEn) {
          resolvedTitle = tEn || tZh || sid;
        } else if (activeLang && tZh && tEn) {
          resolvedTitle = `${tZh} (${tEn})`;
        } else {
          resolvedTitle = tZh || tEn || sid;
        }
      }
      const entry = {
        profile_id: String(r.profile_id),
        stage_id: sid,
        status: String(r.status),
        stars: Number(r.stars || 0),
        independent_rate: Number(r.independent_rate || 0),
        cleared_at: r.cleared_at ?? null,
        updated_at: Number(r.updated_at || 0),
      };
      if (tZh !== null) entry.title_zh = tZh;
      if (tEn !== null) entry.title_en = tEn;
      if (resolvedTitle !== null) entry.stage_title = resolvedTitle;
      return entry;
    })
    .sort((a, b) =>
      `${a.profile_id}:${a.stage_id}`.localeCompare(`${b.profile_id}:${b.stage_id}`)
    );

  const allSettings = await storage.getAll("parent_settings");
  const dailyUsageLedger = [];
  const safeSettings = {};
  for (const entry of allSettings) {
    const k = String(entry?.key || "");
    if (k.startsWith("__ledger:") && entry.value && typeof entry.value === "object") {
      const l = entry.value;
      dailyUsageLedger.push({
        profile_id: String(l.profile_id),
        local_date: String(l.local_date),
        turn_index: Number(l.turn_index || 0),
        active_seconds_used: Number(l.active_seconds_used || 0),
        wall_seconds_used: Number(l.wall_seconds_used || 0),
        turn_active_seconds: Number(l.turn_active_seconds || 0),
        locker_visits_this_turn: Number(l.locker_visits_this_turn || 0),
        status: String(l.status || "active"),
      });
    } else if (
      k !== "pin_hash_sha256" &&
      k !== "recovery_code_hash_sha256" &&
      !k.startsWith("__")
    ) {
      safeSettings[k] = deepClone(entry.value);
    }
  }
  dailyUsageLedger.sort((a, b) =>
    b.local_date !== a.local_date
      ? b.local_date.localeCompare(a.local_date)
      : a.profile_id.localeCompare(b.profile_id)
  );

  const telRows = (await storage.getAll("telemetry_events"))
    .sort((a, b) => Number(b.ts_ms || 0) - Number(a.ts_ms || 0))
    .slice(0, 5000)
    .map((r) => ({
      event_uuid: String(r.event_uuid),
      ts_ms: Number(r.ts_ms || 0),
      profile_id: r.profile_id ?? null,
      content_version: String(r.content_version || ""),
      stage_id: r.stage_id ?? null,
      slot_id: r.slot_id ?? null,
      variant_id: r.variant_id ?? null,
      event_type: String(r.event_type),
      payload: r.payload && typeof r.payload === "object" ? deepClone(r.payload) : {},
    }));

  if (fmt === "csv") {
    const lines = [
      [
        "record_type",
        "profile_id",
        "date_or_stage",
        "status",
        "metric_1",
        "metric_2",
        "details",
      ]
        .map(csvCell)
        .join(","),
    ];
    for (const sp of stageProgress) {
      lines.push(
        [
          "stage_progress",
          sp.profile_id,
          sp.stage_id,
          sp.status,
          sp.stars,
          sp.independent_rate,
          sp.stage_title || "",
        ]
          .map(csvCell)
          .join(",")
      );
    }
    for (const dl of dailyUsageLedger) {
      lines.push(
        [
          "daily_usage",
          dl.profile_id,
          dl.local_date,
          dl.status,
          dl.active_seconds_used,
          dl.wall_seconds_used,
          `turn=${dl.turn_index}`,
        ]
          .map(csvCell)
          .join(",")
      );
    }
    for (const ev of telRows) {
      lines.push(
        [
          `telemetry:${ev.event_type}`,
          ev.profile_id || "",
          ev.stage_id || "",
          ev.content_version,
          ev.ts_ms,
          ev.variant_id || "",
          JSON.stringify(ev.payload),
        ]
          .map(csvCell)
          .join(",")
      );
    }
    return {
      filename: "meow_quest_report.csv",
      mimeType: "text/csv;charset=utf-8",
      content: `${lines.join("\n")}\n`,
    };
  }

  const report = {
    exported_at: now,
    redacted: true,
    profiles,
    stage_progress: stageProgress,
    daily_usage_ledger: dailyUsageLedger,
    parent_settings: safeSettings,
    telemetry_events: telRows,
  };
  if (activeLang) {
    report.locale = activeLang;
  }
  return {
    filename: "meow_quest_report.json",
    mimeType: "application/json;charset=utf-8",
    content: JSON.stringify(report, null, 2),
  };
}

export async function exportBackupPayload({ storage, mode }) {
  return storage.exportBackupJson({ mode });
}

export async function importBackupPayload({ storage }, payload) {
  try {
    await storage.importBackupJson(payload);
  } catch (err) {
    throw new ApiError(400, err?.message || "備份檔格式錯誤，無法還原。");
  }
  return { imported: true };
}

const ALLOWED_PARENT_SETTINGS_KEYS = new Set([
  "vision_enabled",
  "turn_soft_cap_seconds",
  "turn_cooldown_seconds",
  "single_child_rest_seconds",
  "daily_active_quota_seconds",
  "daily_wall_cap_seconds",
  "timezone",
  "show_zhuyin",
  "zh_speech_mode",
  "ui_language",
  "voice_locale",
  "sfx_enabled",
  "demo_relaxed_quota",
]);

function wrapSettingsError(err) {
  if (err instanceof ApiError) return err;
  if (err instanceof LocaleValidationError) {
    return new ApiError(err.status || 422, err.detail || err.message);
  }
  if (err instanceof QuotaError) {
    return new ApiError(err.statusCode || err.status || 400, err.detail || err.message);
  }
  return err;
}

export async function readParentSettingsPayload({
  settingsMap,
  localeManifest,
  configDemoRelaxedQuota,
  pinConfigured,
}) {
  const out = {};
  for (const [k, v] of settingsMap.entries()) {
    if (
      k === "pin_hash_sha256" ||
      k === "recovery_code_hash_sha256" ||
      k.startsWith("__")
    ) {
      continue;
    }
    out[k] = deepClone(v);
  }
  const defaults = resolveQuotaConfig(out, {
    demoRelaxedQuota:
      out.demo_relaxed_quota !== undefined
        ? Boolean(out.demo_relaxed_quota)
        : Boolean(configDemoRelaxedQuota),
  });
  out.timezone = out.timezone || defaults.timezone;
  out.turn_soft_cap_seconds = out.turn_soft_cap_seconds || defaults.turn_soft_cap_seconds;
  out.turn_cooldown_seconds = out.turn_cooldown_seconds || defaults.turn_cooldown_seconds;
  out.single_child_rest_seconds =
    out.single_child_rest_seconds || defaults.single_child_rest_seconds;
  out.daily_active_quota_seconds =
    out.daily_active_quota_seconds || defaults.daily_active_quota_seconds;
  out.daily_wall_cap_seconds = out.daily_wall_cap_seconds || defaults.daily_wall_cap_seconds;
  out.demo_relaxed_quota = defaults.demo_relaxed_quota;
  out.vision_enabled = false;
  out.calibration_mode_active = false;
  out.sfx_enabled = out.sfx_enabled === undefined ? true : Boolean(out.sfx_enabled);

  const globalPrefs = resolveGlobalDisplayPrefs(settingsMap, localeManifest);
  out.ui_language = globalPrefs.ui_language;
  out.voice_locale = globalPrefs.voice_locale;
  out.show_zhuyin = globalPrefs.show_zhuyin;
  out.zh_speech_mode = globalPrefs.zh_speech_mode;
  out.pin_configured = Boolean(pinConfigured);
  return { settings: out };
}

export async function applyParentSettingsUpdate(
  { storage, localeManifest, now },
  patch
) {
  const body = patch && typeof patch === "object" ? patch : {};
  if (body.vision_enabled === true) {
    throw new ApiError(400, "離線獨立版不支援啟用 M2 視覺辨識。");
  }

  let localeUpdates;
  try {
    localeUpdates = mirrorGlobalLocaleSettings(body, localeManifest);
  } catch (err) {
    throw wrapSettingsError(err);
  }

  if (body.unlock_today && typeof body.unlock_today === "object") {
    const targetPid = String(body.unlock_today.profile_id || "");
    const prof = await storage.get("profiles", targetPid);
    if (!prof) {
      throw new ApiError(404, `Profile '${targetPid}' not found.`);
    }
    const { ledger, cfg, ledgerKey } = await getTodayLedger(storage, targetPid, now);
    const { ledger: nextLedger } = applyUnlockToday(
      ledger,
      cfg,
      {
        extra_active_seconds: Number(body.unlock_today.extra_active_seconds ?? 600),
        reset_cooldown: body.unlock_today.reset_cooldown !== false,
      },
      now
    );
    await storage.put("parent_settings", { key: ledgerKey, value: nextLedger });
  }

  const updates = { ...localeUpdates };
  for (const [k, v] of Object.entries(body)) {
    if (v === undefined || v === null) continue;
    if (!ALLOWED_PARENT_SETTINGS_KEYS.has(k)) continue;
    if (k === "vision_enabled") continue;
    if (k === "ui_language" || k === "show_zhuyin" || k === "voice_locale" || k === "zh_speech_mode") {
      continue;
    }
    updates[k] = v;
  }

  for (const [k, v] of Object.entries(updates)) {
    await storage.put("parent_settings", { key: k, value: v });
  }
}

export async function buildParentOverviewPayload({
  storage,
  packStore,
  localeManifest,
  demoRelaxed,
  config,
  now,
}) {
  const allProfiles = await storage.getAll("profiles");
  allProfiles.sort((a, b) => {
    const sa = Number(a.sort_order ?? 0);
    const sb = Number(b.sort_order ?? 0);
    if (sa !== sb) return sa - sb;
    const ca = Number(a.created_at ?? 0);
    const cb = Number(b.created_at ?? 0);
    if (ca !== cb) return ca - cb;
    return String(a.profile_id).localeCompare(String(b.profile_id));
  });

  const activeProfiles = allProfiles.filter(
    (p) => p.is_active !== 0 && p.is_active !== false
  );
  const archivedRows = allProfiles.filter(
    (p) => p.is_active === 0 || p.is_active === false
  );

  const allTel = await storage.getAll("telemetry_events");
  const telByProfile = new Map();
  for (const evt of allTel) {
    const pid = evt?.profile_id ? String(evt.profile_id) : "";
    if (!pid) continue;
    if (!telByProfile.has(pid)) {
      telByProfile.set(pid, []);
    }
    telByProfile.get(pid).push(evt);
  }

  const twins = [];
  for (const prof of activeProfiles) {
    const pid = String(prof.profile_id);
    const { ledger, cfg } = await getTodayLedger(storage, pid, now);
    const snap = buildQuotaSnapshot(ledger, cfg, now);
    const quotaStatus = computeProfileQuotaStatus(ledger, cfg, now, {
      demoRelaxedQuota: demoRelaxed,
    });

    const quotaDict = {
      local_date: ledger.local_date,
      turn_index: Number(ledger.turn_index || 0),
      active_seconds_used: Number(ledger.active_seconds_used || 0),
      wall_seconds_used: Number(ledger.wall_seconds_used || 0),
      turn_active_seconds: Number(ledger.turn_active_seconds || 0),
      active_remaining_sec: snap.active_remaining_sec,
      turn_remaining_sec: snap.turn_remaining_sec,
      wall_remaining_sec: snap.wall_remaining_sec,
      status: demoRelaxed ? "active" : quotaStatus.status === "available" ? ledger.status : quotaStatus.status,
      rest_remaining_sec: snap.rest_remaining_sec,
      locker_visits_this_turn: snap.locker_visits_this_turn,
    };

    const avatarRec = await storage.get("avatars", pid);
    const {
      ui_language_override,
      voice_locale_override,
      show_zhuyin_override,
      zh_speech_mode_override,
    } = decodeProfileOverrides(prof, localeManifest);
    const chapterProgress = await computeChapterProgress(storage, packStore, pid);
    const dailyMissionsSummary = await buildParentMissionSummary(
      storage,
      packStore,
      pid,
      { nowTs: now }
    );
    const telDiag = computeTwinTelemetryDiagnostics(telByProfile.get(pid) || []);

    twins.push({
      profile_id: pid,
      display_name: String(prof.display_name),
      theme_color: String(prof.theme_color || "#3B82F6"),
      is_active: true,
      sort_order: Number(prof.sort_order ?? 0),
      show_zhuyin_override,
      zh_speech_mode_override,
      ui_language_override,
      voice_locale_override,
      lock1_first_attempt_rate: telDiag.lock1_first_attempt_rate,
      lock2_mean_sec: telDiag.lock2_mean_sec,
      lock2_median_sec: telDiag.lock2_median_sec,
      attention_score: 100.0,
      attention_breakdown: {
        ENGAGED: 0.0,
        THINKING_DOWN: 0.0,
        OFF_AXIS: 0.0,
        AWAY: 0.0,
        SIGNAL_LOST: 0.0,
      },
      rapid_tap_burst_count: telDiag.rapid_tap_burst_count,
      position_bias_count: telDiag.position_bias_count,
      face_scan_audit: {
        total_scans: 0,
        decisions: {},
        top1_cosine_samples: [],
        margin_samples: [],
        mean_top1_cosine: 0.0,
        mean_margin: 0.0,
        last_scan_ts_ms: null,
      },
      quota: quotaDict,
      chapter_progress: chapterProgress,
      reasoning_diagnostics: telDiag.reasoning_diagnostics,
      expression_diagnostics: {
        total_samples: 0,
        calibrated_counts: {},
        distribution: {
          FOCUSED: 0.0,
          HAPPY: 0.0,
          PUZZLED: 0.0,
          DISCOURAGED: 0.0,
          NEUTRAL: 0.0,
        },
        top_challenging_stages: [],
      },
      partner_id: String(prof.partner_id || "patrol_blue"),
      avatar_style: prof.avatar_style || "default_partner",
      avatar_url: avatarRec?.data_url || null,
      avatar_anchor: prof.avatar_anchor || null,
      daily_missions_summary: dailyMissionsSummary,
    });
  }

  const curriculum = packStore.getCurriculumGraph() || {};
  const audioManifest = packStore.getAudioManifest() || {};
  const worldManifest = packStore.getWorldManifest() || {};
  const audioFiles = audioManifest.files || {};
  const zhFiles = audioManifest.zh_files || {};

  const archivedProfiles = archivedRows.map((r) => {
    const ovr = decodeProfileOverrides(r, localeManifest);
    return {
      profile_id: String(r.profile_id),
      display_name: String(r.display_name),
      theme_color: String(r.theme_color || "#3B82F6"),
      partner_id: String(r.partner_id || "patrol_blue"),
      is_active: false,
      sort_order: Number(r.sort_order ?? 0),
      show_zhuyin_override: ovr.show_zhuyin_override,
      zh_speech_mode_override: ovr.zh_speech_mode_override,
      ui_language_override: ovr.ui_language_override,
      voice_locale_override: ovr.voice_locale_override,
    };
  });

  return {
    twins,
    system_health: {
      core_ready: true,
      vision_ready: false,
      vision_enabled: false,
      active_pack_version: config.packVersion || curriculum.pack_version || null,
      font_source: config.fontSource || "BpmfGenSenRounded-Regular",
      ivs_verified: Boolean(config.ivsVerified),
      tls_cert_days_remaining: null,
      backup_count: 0,
      last_backup_file: null,
      calibration_mode_active: false,
      calibration_remaining_sec: 0,
      audio_assets_count: typeof audioFiles === "object" ? Object.keys(audioFiles).length : 0,
      zh_audio_assets_count: typeof zhFiles === "object" ? Object.keys(zhFiles).length : 0,
    },
    available_partners: normalizeCharactersMap(worldManifest.characters),
    archived_profiles: archivedProfiles,
    rewards_copy: loadRewardsCopy(packStore),
  };
}
