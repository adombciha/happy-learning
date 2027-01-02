"""Server-authoritative active-time billing, twilight/grace, cooldowns, and gear locker."""

from __future__ import annotations

import json
import sqlite3
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from app.config import (
    BACKUP_RETENTION_COUNT,
    DAILY_ACTIVE_QUOTA_SEC,
    DAILY_WALL_CAP_SEC,
    DEFAULT_TIMEZONE,
    GEAR_LOCKER_MAX_SEC,
    GEAR_LOCKER_MAX_VISITS_PER_TURN,
    GRACE_CAP_SEC,
    HEARTBEAT_DELTA_MAX_SEC,
    SESSION_LEASE_SEC,
    SINGLE_REST_SEC,
    TOUCH_OVERRIDE_SEC,
    TURN_COOLDOWN_SEC,
    TURN_SOFT_CAP_SEC,
    TWILIGHT_DAILY_REMAINING_SEC,
    TWILIGHT_TURN_REMAINING_SEC,
)
from app.db.connection import backup_learning_db, purge_expired_records, transaction
from app.schemas import (
    AttentionState,
    HeartbeatResponse,
    LedgerStatus,
    LockerStatusResponse,
    QuotaSnapshot,
    UIStatus,
    UnlockTodayRequest,
)


class QuotaError(Exception):
    """Domain quota / cooldown violation mapped to HTTP status codes."""

    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def _read_quota_config(conn: sqlite3.Connection) -> dict[str, Any]:
    defaults: dict[str, Any] = {
        "timezone": DEFAULT_TIMEZONE,
        "turn_soft_cap_seconds": TURN_SOFT_CAP_SEC,
        "turn_cooldown_seconds": TURN_COOLDOWN_SEC,
        "single_child_rest_seconds": SINGLE_REST_SEC,
        "daily_active_quota_seconds": DAILY_ACTIVE_QUOTA_SEC,
        "daily_wall_cap_seconds": DAILY_WALL_CAP_SEC,
    }
    rows = conn.execute(
        """
        SELECT key, value_json FROM parent_settings
        WHERE key IN (
            'timezone',
            'turn_soft_cap_seconds',
            'turn_cooldown_seconds',
            'single_child_rest_seconds',
            'daily_active_quota_seconds',
            'daily_wall_cap_seconds'
        );
        """
    ).fetchall()
    for row in rows:
        try:
            val = json.loads(row["value_json"])
            if row["key"] == "timezone":
                if isinstance(val, str) and val.strip():
                    defaults["timezone"] = val.strip()
            elif isinstance(val, (int, float)) and val > 0:
                defaults[row["key"]] = int(val)
        except (ValueError, TypeError):
            continue
    return defaults


def _get_zoneinfo(tz_name: str) -> ZoneInfo:
    try:
        return ZoneInfo(tz_name)
    except Exception:
        return ZoneInfo(DEFAULT_TIMEZONE)


def get_local_date_and_next_midnight(
    tz_name: str, now_ts: int | None = None
) -> tuple[str, int]:
    """Return (YYYY-MM-DD, next_local_midnight_epoch) in configured timezone."""
    now = int(now_ts if now_ts is not None else time.time())
    tz = _get_zoneinfo(tz_name)
    dt = datetime.fromtimestamp(now, tz=tz)
    local_date = dt.strftime("%Y-%m-%d")
    next_day = dt.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
    return local_date, int(next_day.timestamp())


def ensure_today_ledger(
    conn: sqlite3.Connection,
    profile_id: str,
    now_ts: int | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Return (today_ledger_row, quota_config), resetting cleanly across midnight."""
    now = int(now_ts if now_ts is not None else time.time())
    cfg = _read_quota_config(conn)
    local_date, _ = get_local_date_and_next_midnight(cfg["timezone"], now)

    row = conn.execute(
        "SELECT * FROM daily_usage_ledger WHERE profile_id = ? AND local_date = ?;",
        (profile_id, local_date),
    ).fetchone()

    if row is None:
        with transaction(conn):
            # Settle any prior open days so old turn cooldowns never leak into today
            conn.execute(
                """
                UPDATE daily_usage_ledger
                SET grace_started_at_ts = NULL,
                    turn_cooldown_until_ts = NULL,
                    locker_opened_at_ts = NULL,
                    status = CASE
                        WHEN status = 'daily_locked' THEN 'daily_locked'
                        ELSE 'active'
                    END
                WHERE profile_id = ? AND local_date < ?;
                """,
                (profile_id, local_date),
            )
            conn.execute(
                """
                INSERT OR IGNORE INTO daily_usage_ledger (
                    profile_id, local_date, turn_index,
                    active_seconds_used, wall_seconds_used, turn_active_seconds,
                    locker_visits_this_turn, locker_opened_at_ts,
                    grace_started_at_ts, turn_cooldown_until_ts, daily_locked_until_ts,
                    status
                ) VALUES (?, ?, 0, 0, 0, 0, 0, NULL, NULL, NULL, NULL, 'active');
                """,
                (profile_id, local_date),
            )
        row = conn.execute(
            "SELECT * FROM daily_usage_ledger WHERE profile_id = ? AND local_date = ?;",
            (profile_id, local_date),
        ).fetchone()

    assert row is not None
    return dict(row), cfg


def compute_rest_remaining_sec(ledger: dict[str, Any], now: int) -> int:
    """Compute remaining seconds for turn_cooldown, single_rest, or daily_locked."""
    status = ledger["status"]
    if status in {"turn_cooldown", "single_rest"}:
        until = ledger.get("turn_cooldown_until_ts")
        if until is not None:
            return max(0, int(until) - now)
    if status == "daily_locked":
        until = ledger.get("daily_locked_until_ts")
        if until is not None:
            return max(0, int(until) - now)
    return 0


def build_quota_snapshot(
    ledger: dict[str, Any],
    cfg: dict[str, Any],
    now_ts: int | None = None,
) -> QuotaSnapshot:
    """Build QuotaSnapshot from ledger row and quota configuration."""
    now = int(now_ts if now_ts is not None else time.time())
    active_rem = max(0, cfg["daily_active_quota_seconds"] - int(ledger["active_seconds_used"]))
    wall_rem = max(0, cfg["daily_wall_cap_seconds"] - int(ledger["wall_seconds_used"]))
    turn_rem = max(0, cfg["turn_soft_cap_seconds"] - int(ledger["turn_active_seconds"]))
    status: LedgerStatus = ledger["status"]
    return QuotaSnapshot(
        active_remaining_sec=active_rem,
        turn_remaining_sec=turn_rem,
        wall_remaining_sec=wall_rem,
        ledger_status=status,
        rest_remaining_sec=compute_rest_remaining_sec(ledger, now),
        locker_visits_this_turn=int(ledger["locker_visits_this_turn"]),
    )


def prepare_ledger_for_session_start(
    conn: sqlite3.Connection,
    profile_id: str,
    now_ts: int | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Verify profile is allowed to start a session; advance turn if rest expired."""
    now = int(now_ts if now_ts is not None else time.time())
    with transaction(conn):
        ledger, cfg = ensure_today_ledger(conn, profile_id, now)
        status = ledger["status"]

        if status == "daily_locked":
            rem = compute_rest_remaining_sec(ledger, now)
            raise QuotaError(409, f"Daily quota reached; locked for {rem}s.")

        if status in {"turn_cooldown", "single_rest"}:
            until = ledger.get("turn_cooldown_until_ts")
            if until is not None and now < int(until):
                rem = int(until) - now
                raise QuotaError(409, f"Profile is resting ({status}) for {rem}s.")

            # Cooldown / single rest expired: start a new turn
            active_rem = max(
                0, cfg["daily_active_quota_seconds"] - int(ledger["active_seconds_used"])
            )
            new_status: LedgerStatus = (
                "twilight" if active_rem <= TWILIGHT_DAILY_REMAINING_SEC else "active"
            )
            conn.execute(
                """
                UPDATE daily_usage_ledger
                SET turn_index = turn_index + 1,
                    turn_active_seconds = 0,
                    locker_visits_this_turn = 0,
                    locker_opened_at_ts = NULL,
                    grace_started_at_ts = NULL,
                    turn_cooldown_until_ts = NULL,
                    status = ?
                WHERE profile_id = ? AND local_date = ?;
                """,
                (new_status, profile_id, ledger["local_date"]),
            )
            ledger, cfg = ensure_today_ledger(conn, profile_id, now)

    return ledger, cfg


def _sibling_can_play_today(
    conn: sqlite3.Connection,
    current_profile_id: str,
    cfg: dict[str, Any],
    now: int,
) -> bool:
    """Return True if another active profile exists and still has daily quota remaining."""
    siblings = conn.execute(
        "SELECT profile_id FROM profiles WHERE profile_id != ? AND is_active = 1;",
        (current_profile_id,),
    ).fetchall()
    for sib in siblings:
        sib_id = str(sib["profile_id"])
        sib_ledger, _ = ensure_today_ledger(conn, sib_id, now)
        if sib_ledger["status"] == "daily_locked":
            continue
        if int(sib_ledger["active_seconds_used"]) >= cfg["daily_active_quota_seconds"]:
            continue
        if int(sib_ledger["wall_seconds_used"]) >= cfg["daily_wall_cap_seconds"]:
            continue
        return True
    return False


def _maybe_backup_when_all_locked(
    conn: sqlite3.Connection,
    local_date: str,
    backup_dir: Path | None,
    now: int,
) -> None:
    """Trigger online backup + TTL purge if all active profiles are daily_locked today."""
    if backup_dir is None:
        return
    total_profiles = int(
        conn.execute("SELECT COUNT(*) FROM profiles WHERE is_active = 1;").fetchone()[0]
    )
    if total_profiles == 0:
        return
    locked_today = int(
        conn.execute(
            """
            SELECT COUNT(*) FROM daily_usage_ledger d
            INNER JOIN profiles p ON p.profile_id = d.profile_id
            WHERE d.local_date = ? AND d.status = 'daily_locked' AND p.is_active = 1;
            """,
            (local_date,),
        ).fetchone()[0]
    )
    if locked_today >= total_profiles:
        purge_expired_records(conn, now_ts=now)
        backup_learning_db(
            conn,
            backup_dir,
            retention_count=BACKUP_RETENTION_COUNT,
            force=True,
            unique=False,
            now_ts=now,
        )


def settle_grace_or_cap(
    conn: sqlite3.Connection,
    profile_id: str,
    *,
    now_ts: int | None = None,
    backup_dir: Path | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Deterministically settle a grace ledger into daily_locked, turn_cooldown, or single_rest."""
    now = int(now_ts if now_ts is not None else time.time())
    new_status: LedgerStatus | None = None
    local_date = ""

    with transaction(conn):
        ledger, cfg = ensure_today_ledger(conn, profile_id, now)
        local_date, next_midnight_ts = get_local_date_and_next_midnight(cfg["timezone"], now)

        active_used = int(ledger["active_seconds_used"])
        wall_used = int(ledger["wall_seconds_used"])
        turn_used = int(ledger["turn_active_seconds"])

        hit_daily = (
            active_used >= cfg["daily_active_quota_seconds"]
            or wall_used >= cfg["daily_wall_cap_seconds"]
        )
        hit_turn = turn_used >= cfg["turn_soft_cap_seconds"]

        if not hit_daily and not hit_turn:
            return ledger, cfg

        if hit_daily:
            new_status = "daily_locked"
            cooldown_until = None
            daily_until: int | None = next_midnight_ts
        else:
            has_sibling = _sibling_can_play_today(conn, profile_id, cfg, now)
            if has_sibling:
                new_status = "turn_cooldown"
                cooldown_until = now + cfg["turn_cooldown_seconds"]
            else:
                new_status = "single_rest"
                cooldown_until = now + cfg["single_child_rest_seconds"]
            daily_until = None

        conn.execute(
            """
            UPDATE daily_usage_ledger
            SET status = ?,
                grace_started_at_ts = NULL,
                turn_cooldown_until_ts = ?,
                daily_locked_until_ts = ?,
                locker_opened_at_ts = NULL
            WHERE profile_id = ? AND local_date = ?;
            """,
            (new_status, cooldown_until, daily_until, profile_id, local_date),
        )
        settled_ledger, settled_cfg = ensure_today_ledger(conn, profile_id, now)

    # Run backup outside active write transaction when possible
    if new_status == "daily_locked" and not conn.in_transaction:
        _maybe_backup_when_all_locked(conn, local_date, backup_dir, now)

    return settled_ledger, settled_cfg


def process_heartbeat(
    conn: sqlite3.Connection,
    session: dict[str, Any],
    *,
    last_touch_age_sec: float,
    client_state: str,
    attention_state: AttentionState = "SIGNAL_LOST",
    nudge_ready: bool = False,
    now_ts: int | None = None,
    backup_dir: Path | None = None,
) -> HeartbeatResponse:
    """Apply server-clock delta [0, 30] billing and return authoritative ui_phase & quota."""
    now = int(now_ts if now_ts is not None else time.time())
    profile_id = str(session["profile_id"])
    session_id = str(session["session_id"])

    should_backup_date: str | None = None

    with transaction(conn):
        ledger, cfg = ensure_today_ledger(conn, profile_id, now)
        local_date = str(ledger["local_date"])

        # Auto-expire expired turn_cooldown / single_rest if heartbeat arrives after rest
        if ledger["status"] in {"turn_cooldown", "single_rest"}:
            until = ledger.get("turn_cooldown_until_ts")
            if until is not None and now >= int(until):
                ledger, cfg = prepare_ledger_for_session_start(conn, profile_id, now)

        # Read fresh session last_heartbeat_ts inside transaction
        sess_row = conn.execute(
            "SELECT last_heartbeat_ts FROM sessions WHERE session_id = ?;",
            (session_id,),
        ).fetchone()
        last_hb = int(
            sess_row["last_heartbeat_ts"] if sess_row is not None else session["last_heartbeat_ts"]
        )

        # Server-clock delta clamped to [0, 30]
        raw_delta = now - last_hb
        delta = max(0, min(HEARTBEAT_DELTA_MAX_SEC, raw_delta))

        # Do not continue billing once locked/resting
        if ledger["status"] in {"turn_cooldown", "single_rest", "daily_locked"}:
            delta = 0

        is_active = (last_touch_age_sec <= TOUCH_OVERRIDE_SEC) or (
            attention_state in {"ENGAGED", "THINKING_DOWN"}
        )

        new_wall = int(ledger["wall_seconds_used"]) + delta
        new_active = int(ledger["active_seconds_used"]) + (delta if is_active else 0)
        new_turn = int(ledger["turn_active_seconds"]) + (delta if is_active else 0)

        # Clear expired gear locker window if > 60s
        locker_opened_at = ledger.get("locker_opened_at_ts")
        if locker_opened_at is not None and (now - int(locker_opened_at)) >= GEAR_LOCKER_MAX_SEC:
            locker_opened_at = None

        conn.execute(
            """
            UPDATE sessions
            SET last_heartbeat_ts = ?, lease_expires_at = ?
            WHERE session_id = ?;
            """,
            (now, now + SESSION_LEASE_SEC, session_id),
        )
        conn.execute(
            """
            UPDATE daily_usage_ledger
            SET active_seconds_used = ?,
                wall_seconds_used = ?,
                turn_active_seconds = ?,
                locker_opened_at_ts = ?
            WHERE profile_id = ? AND local_date = ?;
            """,
            (new_active, new_wall, new_turn, locker_opened_at, profile_id, local_date),
        )

        # Evaluate state transitions atomically
        ledger, cfg = ensure_today_ledger(conn, profile_id, now)
        status: LedgerStatus = ledger["status"]
        grace_started = ledger.get("grace_started_at_ts")

        active_rem = max(0, cfg["daily_active_quota_seconds"] - new_active)
        turn_rem = max(0, cfg["turn_soft_cap_seconds"] - new_turn)

        cap_hit = (
            new_active >= cfg["daily_active_quota_seconds"]
            or new_wall >= cfg["daily_wall_cap_seconds"]
            or new_turn >= cfg["turn_soft_cap_seconds"]
        )

        if status == "grace":
            if grace_started is not None and (now - int(grace_started)) >= GRACE_CAP_SEC:
                ledger, cfg = settle_grace_or_cap(conn, profile_id, now_ts=now, backup_dir=None)
                status = ledger["status"]
                if status == "daily_locked":
                    should_backup_date = local_date
        elif status in {"active", "twilight"}:
            if cap_hit:
                conn.execute(
                    """
                    UPDATE daily_usage_ledger
                    SET status = 'grace', grace_started_at_ts = ?
                    WHERE profile_id = ? AND local_date = ?;
                    """,
                    (now, profile_id, local_date),
                )
            elif status != "twilight" and (
                turn_rem <= TWILIGHT_TURN_REMAINING_SEC
                or active_rem <= TWILIGHT_DAILY_REMAINING_SEC
            ):
                conn.execute(
                    """
                    UPDATE daily_usage_ledger
                    SET status = 'twilight'
                    WHERE profile_id = ? AND local_date = ?;
                    """,
                    (profile_id, local_date),
                )

        ledger, cfg = ensure_today_ledger(conn, profile_id, now)
        status = ledger["status"]

    if should_backup_date is not None:
        _maybe_backup_when_all_locked(conn, should_backup_date, backup_dir, now)

    # Determine authoritative ui_phase
    valid_active_phases: set[str] = {
        "STAGE_MAP",
        "GEAR_LOCKER",
        "ENCOUNTER",
        "REWARD_EQUIP",
    }
    if status in {"turn_cooldown", "single_rest", "daily_locked"}:
        ui_phase: UIStatus = "LOCKED"
        nudge_ready = False
    else:
        has_checkpoint = (
            conn.execute(
                "SELECT 1 FROM active_encounter_checkpoint WHERE profile_id = ?;",
                (profile_id,),
            ).fetchone()
            is not None
        )
        if locker_opened_at is not None:
            ui_phase = "GEAR_LOCKER"
        elif client_state in valid_active_phases:
            ui_phase = client_state  # type: ignore[assignment]
        elif has_checkpoint:
            ui_phase = "ENCOUNTER"
        else:
            ui_phase = "STAGE_MAP"

    return HeartbeatResponse(
        active_remaining_sec=max(
            0, cfg["daily_active_quota_seconds"] - int(ledger["active_seconds_used"])
        ),
        turn_remaining_sec=max(
            0, cfg["turn_soft_cap_seconds"] - int(ledger["turn_active_seconds"])
        ),
        wall_remaining_sec=max(
            0, cfg["daily_wall_cap_seconds"] - int(ledger["wall_seconds_used"])
        ),
        ui_phase=ui_phase,
        ledger_status=status,
        nudge_ready=bool(nudge_ready),
        rest_remaining_sec=compute_rest_remaining_sec(ledger, now),
    )


def enter_gear_locker(
    conn: sqlite3.Connection,
    profile_id: str,
    now_ts: int | None = None,
) -> LockerStatusResponse:
    """Enforce max 1 gear locker visit per turn and start 60s window."""
    now = int(now_ts if now_ts is not None else time.time())
    with transaction(conn):
        ledger, _ = ensure_today_ledger(conn, profile_id, now)
        if ledger["status"] in {"turn_cooldown", "single_rest", "daily_locked"}:
            raise QuotaError(409, f"Cannot enter gear locker while {ledger['status']}.")
        visits = int(ledger["locker_visits_this_turn"])
        if visits >= GEAR_LOCKER_MAX_VISITS_PER_TURN:
            raise QuotaError(409, "Gear locker limit reached for this turn (1 visit per turn).")

        conn.execute(
            """
            UPDATE daily_usage_ledger
            SET locker_visits_this_turn = locker_visits_this_turn + 1,
                locker_opened_at_ts = ?
            WHERE profile_id = ? AND local_date = ?;
            """,
            (now, profile_id, ledger["local_date"]),
        )

    return LockerStatusResponse(
        locker_visits_this_turn=visits + 1,
        locker_remaining_sec=GEAR_LOCKER_MAX_SEC,
        active=True,
    )


def exit_gear_locker(
    conn: sqlite3.Connection,
    profile_id: str,
    now_ts: int | None = None,
) -> LockerStatusResponse:
    """Close active gear locker timer."""
    now = int(now_ts if now_ts is not None else time.time())
    with transaction(conn):
        ledger, _ = ensure_today_ledger(conn, profile_id, now)
        conn.execute(
            """
            UPDATE daily_usage_ledger
            SET locker_opened_at_ts = NULL
            WHERE profile_id = ? AND local_date = ?;
            """,
            (profile_id, ledger["local_date"]),
        )

    return LockerStatusResponse(
        locker_visits_this_turn=int(ledger["locker_visits_this_turn"]),
        locker_remaining_sec=0,
        active=False,
    )


def assert_gear_locker_window_active(
    conn: sqlite3.Connection,
    profile_id: str,
    now_ts: int | None = None,
) -> None:
    """Verify gear locker is open and within 60s window."""
    now = int(now_ts if now_ts is not None else time.time())
    ledger, _ = ensure_today_ledger(conn, profile_id, now)
    opened_at = ledger.get("locker_opened_at_ts")
    if opened_at is None:
        raise QuotaError(403, "Gear locker window is not active.")
    if (now - int(opened_at)) > GEAR_LOCKER_MAX_SEC:
        with transaction(conn):
            conn.execute(
                """
                UPDATE daily_usage_ledger
                SET locker_opened_at_ts = NULL
                WHERE profile_id = ? AND local_date = ?;
                """,
                (profile_id, ledger["local_date"]),
            )
        raise QuotaError(409, "Gear locker 60s time window has expired.")


def apply_unlock_today(
    conn: sqlite3.Connection,
    req: UnlockTodayRequest,
    now_ts: int | None = None,
) -> QuotaSnapshot:
    """Grant extra active seconds and optionally reset turn cooldown / single rest."""
    now = int(now_ts if now_ts is not None else time.time())
    with transaction(conn):
        profile_row = conn.execute(
            "SELECT profile_id FROM profiles WHERE profile_id = ?;",
            (req.profile_id,),
        ).fetchone()
        if profile_row is None:
            raise QuotaError(404, f"Profile '{req.profile_id}' not found.")

        ledger, cfg = ensure_today_ledger(conn, req.profile_id, now)
        new_active_used = max(0, int(ledger["active_seconds_used"]) - req.extra_active_seconds)
        new_wall_used = max(0, int(ledger["wall_seconds_used"]) - req.extra_active_seconds)

        new_turn_used = int(ledger["turn_active_seconds"])
        new_turn_index = int(ledger["turn_index"])
        new_locker_visits = int(ledger["locker_visits_this_turn"])
        new_cooldown_until = ledger.get("turn_cooldown_until_ts")
        new_status: LedgerStatus = ledger["status"]

        if req.reset_cooldown:
            new_turn_used = 0
            new_turn_index += 1
            new_locker_visits = 0
            new_cooldown_until = None
            new_status = "active"
        elif new_status == "daily_locked":
            new_status = "active"

        active_rem = cfg["daily_active_quota_seconds"] - new_active_used
        if new_status == "active" and active_rem <= TWILIGHT_DAILY_REMAINING_SEC:
            new_status = "twilight"

        conn.execute(
            """
            UPDATE daily_usage_ledger
            SET turn_index = ?,
                active_seconds_used = ?,
                wall_seconds_used = ?,
                turn_active_seconds = ?,
                locker_visits_this_turn = ?,
                locker_opened_at_ts = NULL,
                grace_started_at_ts = NULL,
                turn_cooldown_until_ts = ?,
                daily_locked_until_ts = NULL,
                status = ?
            WHERE profile_id = ? AND local_date = ?;
            """,
            (
                new_turn_index,
                new_active_used,
                new_wall_used,
                new_turn_used,
                new_locker_visits,
                new_cooldown_until,
                new_status,
                req.profile_id,
                ledger["local_date"],
            ),
        )
        updated, cfg = ensure_today_ledger(conn, req.profile_id, now)

    return build_quota_snapshot(updated, cfg, now)
