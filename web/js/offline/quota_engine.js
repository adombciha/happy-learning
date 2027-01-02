/**
 * Meow Quest Offline — Quota, Cooldown, Grace & 60s Gear Locker Engine
 * Constants and state transitions aligned with `app/config.py` and `app/services/quota_service.py`.
 * `demoRelaxedQuota` disables rest/cooldown/daily locks while keeping the 60s locker window
 * and 1-visit-per-turn guard active.
 */

export const TURN_SOFT_CAP_SEC = 600;
export const TURN_COOLDOWN_SEC = 600;
export const SINGLE_REST_SEC = 180;
export const DAILY_ACTIVE_QUOTA_SEC = 1800;
export const DAILY_WALL_CAP_SEC = 2700;
export const TWILIGHT_TURN_REMAINING_SEC = 120;
export const TWILIGHT_DAILY_REMAINING_SEC = 300;
export const GRACE_CAP_SEC = 90;
export const HEARTBEAT_DELTA_MAX_SEC = 30;
export const TOUCH_OVERRIDE_SEC = 20;

export const GEAR_LOCKER_MAX_VISITS_PER_TURN = 1;
export const GEAR_LOCKER_MAX_SEC = 60;

export const SESSION_LEASE_SEC = 45;
export const DEFAULT_TIMEZONE = "Asia/Taipei";

export class QuotaError extends Error {
  constructor(statusCode, detail) {
    super(detail);
    this.name = "QuotaError";
    this.statusCode = statusCode;
    this.status = statusCode;
    this.detail = detail;
  }
}

export function defaultQuotaConfig() {
  return {
    timezone: DEFAULT_TIMEZONE,
    turn_soft_cap_seconds: TURN_SOFT_CAP_SEC,
    turn_cooldown_seconds: TURN_COOLDOWN_SEC,
    single_child_rest_seconds: SINGLE_REST_SEC,
    daily_active_quota_seconds: DAILY_ACTIVE_QUOTA_SEC,
    daily_wall_cap_seconds: DAILY_WALL_CAP_SEC,
    demo_relaxed_quota: false,
  };
}

/**
 * Normalize quota configuration from `parent_settings` (array of `{ key, value }`, Map, or object).
 * @param {any} settingsInput
 * @param {{ demoRelaxedQuota?: boolean }} [overrides]
 */
export function resolveQuotaConfig(settingsInput = null, overrides = {}) {
  const cfg = defaultQuotaConfig();
  const entries = [];
  if (Array.isArray(settingsInput)) {
    for (const item of settingsInput) {
      if (item && typeof item === "object" && typeof item.key === "string") {
        entries.push([item.key, item.value]);
      }
    }
  } else if (settingsInput instanceof Map) {
    for (const [k, v] of settingsInput.entries()) {
      entries.push([k, v]);
    }
  } else if (settingsInput && typeof settingsInput === "object") {
    for (const [k, v] of Object.entries(settingsInput)) {
      entries.push([k, v]);
    }
  }

  for (const [key, val] of entries) {
    if (key === "timezone" && typeof val === "string" && val.trim()) {
      cfg.timezone = val.trim();
    } else if (key === "demo_relaxed_quota" && typeof val === "boolean") {
      cfg.demo_relaxed_quota = val;
    } else if (
      [
        "turn_soft_cap_seconds",
        "turn_cooldown_seconds",
        "single_child_rest_seconds",
        "daily_active_quota_seconds",
        "daily_wall_cap_seconds",
      ].includes(key) &&
      typeof val === "number" &&
      Number.isFinite(val) &&
      val > 0
    ) {
      cfg[key] = Math.trunc(val);
    }
  }

  if (typeof overrides.demoRelaxedQuota === "boolean") {
    cfg.demo_relaxed_quota = overrides.demoRelaxedQuota;
  }
  return cfg;
}

function formatZonedParts(epochSec, tzName) {
  let formatter;
  try {
    formatter = new Intl.DateTimeFormat("en-CA", {
      timeZone: tzName,
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
      second: "2-digit",
      hourCycle: "h23",
    });
  } catch (_) {
    formatter = new Intl.DateTimeFormat("en-CA", {
      timeZone: DEFAULT_TIMEZONE,
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
      second: "2-digit",
      hourCycle: "h23",
    });
  }
  const parts = {};
  for (const p of formatter.formatToParts(new Date(epochSec * 1000))) {
    if (p.type !== "literal") {
      parts[p.type] = Number(p.value);
    }
  }
  return {
    year: parts.year,
    month: parts.month,
    day: parts.day,
    hour: parts.hour === 24 ? 0 : parts.hour,
    minute: parts.minute,
    second: parts.second,
  };
}

/**
 * Compute `{ local_date: "YYYY-MM-DD", next_midnight_ts }` in the configured IANA timezone.
 * @param {string} [tzName]
 * @param {number} [nowTs]
 */
export function getLocalDateAndNextMidnight(tzName = DEFAULT_TIMEZONE, nowTs = undefined) {
  const now = Math.trunc(nowTs !== undefined && nowTs !== null ? nowTs : Date.now() / 1000);
  const p = formatZonedParts(now, tzName || DEFAULT_TIMEZONE);
  const pad2 = (n) => String(n).padStart(2, "0");
  const localDate = `${p.year}-${pad2(p.month)}-${pad2(p.day)}`;

  // Local wall clock expressed as UTC epoch seconds to derive exact timezone offset at `now`.
  const asUtcSec = Math.trunc(Date.UTC(p.year, p.month - 1, p.day, p.hour, p.minute, p.second) / 1000);
  const offsetSec = asUtcSec - now;
  const nextUtcMidnight = Math.trunc(Date.UTC(p.year, p.month - 1, p.day + 1, 0, 0, 0) / 1000);
  let nextMidnightTs = nextUtcMidnight - offsetSec;

  // Adjust if a DST transition occurs between `now` and local midnight.
  const check = formatZonedParts(nextMidnightTs, tzName || DEFAULT_TIMEZONE);
  const checkAsUtc = Math.trunc(
    Date.UTC(check.year, check.month - 1, check.day, check.hour, check.minute, check.second) / 1000
  );
  const drift = checkAsUtc - nextUtcMidnight;
  if (drift !== 0) {
    nextMidnightTs -= drift;
  }

  return {
    local_date: localDate,
    next_midnight_ts: nextMidnightTs,
  };
}

export function createEmptyLedger(profileId, localDate) {
  return {
    profile_id: String(profileId),
    local_date: String(localDate),
    turn_index: 0,
    active_seconds_used: 0,
    wall_seconds_used: 0,
    turn_active_seconds: 0,
    locker_visits_this_turn: 0,
    locker_opened_at_ts: null,
    grace_started_at_ts: null,
    turn_cooldown_until_ts: null,
    daily_locked_until_ts: null,
    status: "active",
  };
}

export function computeRestRemainingSec(ledger, nowTs) {
  if (!ledger) {
    return 0;
  }
  const now = Math.trunc(nowTs !== undefined && nowTs !== null ? nowTs : Date.now() / 1000);
  const status = ledger.status;
  if (status === "turn_cooldown" || status === "single_rest") {
    const until = ledger.turn_cooldown_until_ts;
    if (until !== null && until !== undefined) {
      return Math.max(0, Math.trunc(until) - now);
    }
  }
  if (status === "daily_locked") {
    const until = ledger.daily_locked_until_ts;
    if (until !== null && until !== undefined) {
      return Math.max(0, Math.trunc(until) - now);
    }
  }
  return 0;
}

export function buildQuotaSnapshot(ledger, quotaConfig = null, nowTs = undefined) {
  const cfg = { ...defaultQuotaConfig(), ...(quotaConfig || {}) };
  const now = Math.trunc(nowTs !== undefined && nowTs !== null ? nowTs : Date.now() / 1000);
  const activeUsed = Math.trunc(ledger?.active_seconds_used || 0);
  const wallUsed = Math.trunc(ledger?.wall_seconds_used || 0);
  const turnUsed = Math.trunc(ledger?.turn_active_seconds || 0);

  return {
    active_remaining_sec: Math.max(0, cfg.daily_active_quota_seconds - activeUsed),
    turn_remaining_sec: Math.max(0, cfg.turn_soft_cap_seconds - turnUsed),
    wall_remaining_sec: Math.max(0, cfg.daily_wall_cap_seconds - wallUsed),
    ledger_status: ledger?.status || "active",
    rest_remaining_sec: computeRestRemainingSec(ledger, now),
    locker_visits_this_turn: Math.trunc(ledger?.locker_visits_this_turn || 0),
  };
}

/**
 * Compute profile availability status for `/api/v1/profiles` parity.
 * When `demoRelaxedQuota` is true, cooldown and daily locks are bypassed.
 * @param {object | null} ledger
 * @param {object | null} quotaConfig
 * @param {number} [nowTs]
 * @param {{ demoRelaxedQuota?: boolean, isActiveSameDevice?: boolean }} [options]
 */
export function computeProfileQuotaStatus(
  ledger,
  quotaConfig = null,
  nowTs = undefined,
  options = {}
) {
  const cfg = { ...defaultQuotaConfig(), ...(quotaConfig || {}) };
  const demoRelaxed =
    typeof options.demoRelaxedQuota === "boolean"
      ? options.demoRelaxedQuota
      : Boolean(cfg.demo_relaxed_quota);

  if (demoRelaxed) {
    return {
      status: options.isActiveSameDevice ? "active_same_device" : "available",
      rest_remaining_sec: 0,
    };
  }

  const now = Math.trunc(nowTs !== undefined && nowTs !== null ? nowTs : Date.now() / 1000);
  const ledgerStatus = ledger?.status || "active";
  const restSec = computeRestRemainingSec(ledger, now);

  if (ledgerStatus === "daily_locked") {
    return { status: "daily_locked", rest_remaining_sec: restSec };
  }
  if ((ledgerStatus === "turn_cooldown" || ledgerStatus === "single_rest") && restSec > 0) {
    return { status: ledgerStatus, rest_remaining_sec: restSec };
  }
  if (options.isActiveSameDevice) {
    return { status: "active_same_device", rest_remaining_sec: 0 };
  }
  return { status: "available", rest_remaining_sec: 0 };
}

/**
 * Validate whether a profile can start a session, advancing to a new turn if rest expired.
 * @param {object} ledger
 * @param {object | null} quotaConfig
 * @param {number} [nowTs]
 * @param {{ demoRelaxedQuota?: boolean }} [options]
 */
export function prepareLedgerForSessionStart(
  ledger,
  quotaConfig = null,
  nowTs = undefined,
  options = {}
) {
  const cfg = { ...defaultQuotaConfig(), ...(quotaConfig || {}) };
  const demoRelaxed =
    typeof options.demoRelaxedQuota === "boolean"
      ? options.demoRelaxedQuota
      : Boolean(cfg.demo_relaxed_quota);
  const now = Math.trunc(nowTs !== undefined && nowTs !== null ? nowTs : Date.now() / 1000);
  const next = { ...ledger };

  if (demoRelaxed) {
    if (next.status !== "active") {
      next.status = "active";
      next.grace_started_at_ts = null;
      next.turn_cooldown_until_ts = null;
      next.daily_locked_until_ts = null;
    }
    return next;
  }

  if (next.status === "daily_locked") {
    const rem = computeRestRemainingSec(next, now);
    throw new QuotaError(409, `Daily quota reached; locked for ${rem}s.`);
  }

  if (next.status === "turn_cooldown" || next.status === "single_rest") {
    const until = next.turn_cooldown_until_ts;
    if (until !== null && until !== undefined && now < Math.trunc(until)) {
      const rem = Math.trunc(until) - now;
      throw new QuotaError(409, `Profile is resting (${next.status}) for ${rem}s.`);
    }
    const activeRem = Math.max(0, cfg.daily_active_quota_seconds - Math.trunc(next.active_seconds_used || 0));
    next.turn_index = Math.trunc(next.turn_index || 0) + 1;
    next.turn_active_seconds = 0;
    next.locker_visits_this_turn = 0;
    next.locker_opened_at_ts = null;
    next.grace_started_at_ts = null;
    next.turn_cooldown_until_ts = null;
    next.status = activeRem <= TWILIGHT_DAILY_REMAINING_SEC ? "twilight" : "active";
  }

  return next;
}

/**
 * Settle a grace/capped ledger into `daily_locked`, `turn_cooldown`, or `single_rest`.
 */
export function settleGraceOrCap(
  ledger,
  quotaConfig = null,
  nowTs = undefined,
  { siblingCanPlayToday = false, demoRelaxedQuota = undefined } = {}
) {
  const cfg = { ...defaultQuotaConfig(), ...(quotaConfig || {}) };
  const demoRelaxed =
    typeof demoRelaxedQuota === "boolean"
      ? demoRelaxedQuota
      : Boolean(cfg.demo_relaxed_quota);
  const now = Math.trunc(nowTs !== undefined && nowTs !== null ? nowTs : Date.now() / 1000);
  const next = { ...ledger };

  if (demoRelaxed) {
    next.status = "active";
    next.grace_started_at_ts = null;
    next.turn_cooldown_until_ts = null;
    next.daily_locked_until_ts = null;
    return next;
  }

  const activeUsed = Math.trunc(next.active_seconds_used || 0);
  const wallUsed = Math.trunc(next.wall_seconds_used || 0);
  const turnUsed = Math.trunc(next.turn_active_seconds || 0);

  const hitDaily =
    activeUsed >= cfg.daily_active_quota_seconds ||
    wallUsed >= cfg.daily_wall_cap_seconds;
  const hitTurn = turnUsed >= cfg.turn_soft_cap_seconds;

  if (!hitDaily && !hitTurn) {
    return next;
  }

  const { next_midnight_ts } = getLocalDateAndNextMidnight(cfg.timezone, now);
  if (hitDaily) {
    next.status = "daily_locked";
    next.turn_cooldown_until_ts = null;
    next.daily_locked_until_ts = next_midnight_ts;
  } else if (siblingCanPlayToday) {
    next.status = "turn_cooldown";
    next.turn_cooldown_until_ts = now + cfg.turn_cooldown_seconds;
    next.daily_locked_until_ts = null;
  } else {
    next.status = "single_rest";
    next.turn_cooldown_until_ts = now + cfg.single_child_rest_seconds;
    next.daily_locked_until_ts = null;
  }
  next.grace_started_at_ts = null;
  next.locker_opened_at_ts = null;
  return next;
}

/**
 * Evaluate heartbeat billing (`[0, 30]`s clamped delta) and quota state transitions.
 * Supports `{ ledger, session, lastTouchAgeSec, clientState, nowTs, quotaConfig, ... }`.
 */
export function evaluateHeartbeat(params, posTouchAgeSec = undefined, posNowTs = undefined, posSettings = undefined) {
  let opts = params;
  if (arguments.length > 1 || (params && !("ledger" in params))) {
    opts = {
      ledger: params?.ledger || params,
      session: params?.session || params,
      lastTouchAgeSec: posTouchAgeSec ?? 0,
      nowTs: posNowTs,
      quotaConfig: posSettings,
    };
  }

  const cfg = resolveQuotaConfig(opts.quotaConfig);
  const demoRelaxed =
    typeof opts.demoRelaxedQuota === "boolean"
      ? opts.demoRelaxedQuota
      : Boolean(cfg.demo_relaxed_quota);
  const now = Math.trunc(opts.nowTs !== undefined && opts.nowTs !== null ? opts.nowTs : Date.now() / 1000);
  const lastTouchAgeSec = Math.max(0, Number(opts.lastTouchAgeSec ?? 0) || 0);
  const clientState = String(opts.clientState || "STAGE_MAP");
  const attentionState = String(opts.attentionState || "SIGNAL_LOST");
  const siblingCanPlayToday = Boolean(opts.siblingCanPlayToday);
  const hasCheckpoint = Boolean(opts.hasCheckpoint);

  let ledger = { ...opts.ledger };
  const session = { ...opts.session };

  if (!demoRelaxed && (ledger.status === "turn_cooldown" || ledger.status === "single_rest")) {
    const until = ledger.turn_cooldown_until_ts;
    if (until !== null && until !== undefined && now >= Math.trunc(until)) {
      ledger = prepareLedgerForSessionStart(ledger, cfg, now, { demoRelaxedQuota: false });
    }
  }

  const lastHb = Math.trunc(session.last_heartbeat_ts ?? now);
  const rawDelta = now - lastHb;
  let delta = Math.max(0, Math.min(HEARTBEAT_DELTA_MAX_SEC, rawDelta));

  if (!demoRelaxed && (ledger.status === "turn_cooldown" || ledger.status === "single_rest" || ledger.status === "daily_locked")) {
    delta = 0;
  }

  const isActive =
    lastTouchAgeSec <= TOUCH_OVERRIDE_SEC ||
    attentionState === "ENGAGED" ||
    attentionState === "THINKING_DOWN";

  const newWall = Math.trunc(ledger.wall_seconds_used || 0) + delta;
  const newActive = Math.trunc(ledger.active_seconds_used || 0) + (isActive ? delta : 0);
  const newTurn = Math.trunc(ledger.turn_active_seconds || 0) + (isActive ? delta : 0);

  // Enforce the 60s gear locker window in both demo and full modes.
  let lockerOpenedAt = ledger.locker_opened_at_ts ?? null;
  if (lockerOpenedAt !== null && now - Math.trunc(lockerOpenedAt) >= GEAR_LOCKER_MAX_SEC) {
    lockerOpenedAt = null;
  }

  session.last_heartbeat_ts = now;
  session.lease_expires_at = now + SESSION_LEASE_SEC;

  ledger.wall_seconds_used = newWall;
  ledger.active_seconds_used = newActive;
  ledger.turn_active_seconds = newTurn;
  ledger.locker_opened_at_ts = lockerOpenedAt;

  if (demoRelaxed) {
    ledger.status = "active";
    ledger.grace_started_at_ts = null;
    ledger.turn_cooldown_until_ts = null;
    ledger.daily_locked_until_ts = null;
  } else {
    const activeRem = Math.max(0, cfg.daily_active_quota_seconds - newActive);
    const turnRem = Math.max(0, cfg.turn_soft_cap_seconds - newTurn);
    const capHit =
      newActive >= cfg.daily_active_quota_seconds ||
      newWall >= cfg.daily_wall_cap_seconds ||
      newTurn >= cfg.turn_soft_cap_seconds;

    if (ledger.status === "grace") {
      const graceStarted = ledger.grace_started_at_ts;
      if (graceStarted !== null && graceStarted !== undefined && now - Math.trunc(graceStarted) >= GRACE_CAP_SEC) {
        ledger = settleGraceOrCap(ledger, cfg, now, {
          siblingCanPlayToday,
          demoRelaxedQuota: false,
        });
      }
    } else if (ledger.status === "active" || ledger.status === "twilight") {
      if (capHit) {
        ledger.status = "grace";
        ledger.grace_started_at_ts = now;
      } else if (
        ledger.status !== "twilight" &&
        (turnRem <= TWILIGHT_TURN_REMAINING_SEC || activeRem <= TWILIGHT_DAILY_REMAINING_SEC)
      ) {
        ledger.status = "twilight";
      }
    }
  }

  const validActivePhases = new Set(["STAGE_MAP", "GEAR_LOCKER", "ENCOUNTER", "REWARD_EQUIP"]);
  let uiPhase;
  let nudgeReady = Boolean(opts.nudgeReady);
  if (ledger.status === "turn_cooldown" || ledger.status === "single_rest" || ledger.status === "daily_locked") {
    uiPhase = "LOCKED";
    nudgeReady = false;
  } else if (ledger.locker_opened_at_ts !== null && ledger.locker_opened_at_ts !== undefined) {
    uiPhase = "GEAR_LOCKER";
  } else if (validActivePhases.has(clientState)) {
    uiPhase = clientState;
  } else if (hasCheckpoint) {
    uiPhase = "ENCOUNTER";
  } else {
    uiPhase = "STAGE_MAP";
  }

  const response = {
    active_remaining_sec: Math.max(0, cfg.daily_active_quota_seconds - Math.trunc(ledger.active_seconds_used || 0)),
    turn_remaining_sec: Math.max(0, cfg.turn_soft_cap_seconds - Math.trunc(ledger.turn_active_seconds || 0)),
    wall_remaining_sec: Math.max(0, cfg.daily_wall_cap_seconds - Math.trunc(ledger.wall_seconds_used || 0)),
    ui_phase: uiPhase,
    ledger_status: ledger.status,
    nudge_ready: nudgeReady,
    rest_remaining_sec: computeRestRemainingSec(ledger, now),
  };

  return { ledger, session, response };
}

/**
 * Enforce max 1 gear locker visit per turn and start the 60s window.
 * Remains enforced even when `demoRelaxedQuota` is true.
 */
export function startLockerWindow(ledger, nowTs = undefined) {
  const now = Math.trunc(nowTs !== undefined && nowTs !== null ? nowTs : Date.now() / 1000);
  const next = { ...ledger };

  if (next.status === "turn_cooldown" || next.status === "single_rest" || next.status === "daily_locked") {
    throw new QuotaError(409, `Cannot enter gear locker while ${next.status}.`);
  }
  const visits = Math.trunc(next.locker_visits_this_turn || 0);
  if (visits >= GEAR_LOCKER_MAX_VISITS_PER_TURN) {
    throw new QuotaError(409, "Gear locker limit reached for this turn (1 visit per turn).");
  }

  next.locker_visits_this_turn = visits + 1;
  next.locker_opened_at_ts = now;

  return {
    ledger: next,
    response: {
      locker_visits_this_turn: next.locker_visits_this_turn,
      locker_remaining_sec: GEAR_LOCKER_MAX_SEC,
      active: true,
    },
  };
}

export function exitLockerWindow(ledger) {
  const next = { ...ledger, locker_opened_at_ts: null };
  return {
    ledger: next,
    response: {
      locker_visits_this_turn: Math.trunc(next.locker_visits_this_turn || 0),
      locker_remaining_sec: 0,
      active: false,
    },
  };
}

export function isLockerWindowActive(ledger, nowTs = undefined) {
  if (!ledger || ledger.locker_opened_at_ts === null || ledger.locker_opened_at_ts === undefined) {
    return false;
  }
  const now = Math.trunc(nowTs !== undefined && nowTs !== null ? nowTs : Date.now() / 1000);
  return now - Math.trunc(ledger.locker_opened_at_ts) <= GEAR_LOCKER_MAX_SEC;
}

export function assertLockerWindowActive(ledger, nowTs = undefined) {
  const now = Math.trunc(nowTs !== undefined && nowTs !== null ? nowTs : Date.now() / 1000);
  if (!ledger || ledger.locker_opened_at_ts === null || ledger.locker_opened_at_ts === undefined) {
    throw new QuotaError(403, "Gear locker window is not active.");
  }
  if (now - Math.trunc(ledger.locker_opened_at_ts) > GEAR_LOCKER_MAX_SEC) {
    throw new QuotaError(409, "Gear locker 60s time window has expired.");
  }
}

export function applyUnlockToday(
  ledger,
  quotaConfig = null,
  { extra_active_seconds = 900, reset_cooldown = true } = {},
  nowTs = undefined
) {
  const cfg = { ...defaultQuotaConfig(), ...(quotaConfig || {}) };
  const now = Math.trunc(nowTs !== undefined && nowTs !== null ? nowTs : Date.now() / 1000);
  const extra = Math.max(0, Math.trunc(extra_active_seconds || 0));

  const next = { ...ledger };
  next.active_seconds_used = Math.max(0, Math.trunc(next.active_seconds_used || 0) - extra);
  next.wall_seconds_used = Math.max(0, Math.trunc(next.wall_seconds_used || 0) - extra);

  if (reset_cooldown) {
    next.turn_active_seconds = 0;
    next.turn_index = Math.trunc(next.turn_index || 0) + 1;
    next.locker_visits_this_turn = 0;
    next.turn_cooldown_until_ts = null;
    next.status = "active";
  } else if (next.status === "daily_locked") {
    next.status = "active";
  }

  next.locker_opened_at_ts = null;
  next.grace_started_at_ts = null;
  next.daily_locked_until_ts = null;

  const activeRem = cfg.daily_active_quota_seconds - next.active_seconds_used;
  if (next.status === "active" && activeRem <= TWILIGHT_DAILY_REMAINING_SEC) {
    next.status = "twilight";
  }

  return {
    ledger: next,
    snapshot: buildQuotaSnapshot(next, cfg, now),
  };
}
