"""Centralized SQL ownership and canonical redaction for parent_settings."""

from __future__ import annotations

import json
import sqlite3
import time
from collections.abc import Iterable
from typing import Any

from app.config import (
    DAILY_ACTIVE_QUOTA_SEC,
    DAILY_WALL_CAP_SEC,
    DEFAULT_TIMEZONE,
    SFACE_MARGIN,
    SFACE_TOP1,
    SINGLE_REST_SEC,
    TELEMETRY_TTL_DAYS,
    TURN_COOLDOWN_SEC,
    TURN_SOFT_CAP_SEC,
)

REDACTED_SETTING_KEYS: frozenset[str] = frozenset(
    {
        "pin_hash_scrypt",
        "pin_failed_attempts",
        "pin_locked_until_ts",
    }
)


def _decode_json_value(raw_json: Any, default: Any = None) -> Any:
    try:
        return json.loads(raw_json)
    except (ValueError, TypeError):
        return default


def get_setting(
    conn: sqlite3.Connection,
    key: str,
    default: Any = None,
) -> Any:
    """Read and JSON-decode a single parent_settings entry."""
    row = conn.execute(
        "SELECT value_json FROM parent_settings WHERE key = ?;",
        (key,),
    ).fetchone()
    if row is None:
        return default
    return _decode_json_value(row["value_json"], default)


def get_settings_dict(
    conn: sqlite3.Connection,
    keys: Iterable[str] | None = None,
) -> dict[str, Any]:
    """Read and JSON-decode multiple (or all) parent_settings rows."""
    if keys is None:
        rows = conn.execute("SELECT key, value_json FROM parent_settings;").fetchall()
    else:
        key_list = list(keys)
        if not key_list:
            return {}
        placeholders = ", ".join("?" for _ in key_list)
        rows = conn.execute(
            f"SELECT key, value_json FROM parent_settings WHERE key IN ({placeholders});",
            tuple(key_list),
        ).fetchall()

    out: dict[str, Any] = {}
    for row in rows:
        key = str(row["key"])
        try:
            out[key] = json.loads(row["value_json"])
        except (ValueError, TypeError):
            out[key] = row["value_json"]
    return out


def upsert_setting(
    conn: sqlite3.Connection,
    key: str,
    value: Any,
    *,
    commit: bool = True,
) -> None:
    """Upsert a single parent_settings entry as JSON."""
    sql = """
        INSERT INTO parent_settings (key, value_json) VALUES (?, ?)
        ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json;
    """
    encoded = json.dumps(value)
    if commit:
        from app.db.connection import transaction

        with transaction(conn):
            conn.execute(sql, (key, encoded))
    else:
        conn.execute(sql, (key, encoded))


def upsert_settings(
    conn: sqlite3.Connection,
    mapping: dict[str, Any],
    *,
    commit: bool = True,
) -> None:
    """Upsert multiple parent_settings entries atomically."""
    if not mapping:
        return
    sql = """
        INSERT INTO parent_settings (key, value_json) VALUES (?, ?)
        ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json;
    """
    if commit:
        from app.db.connection import transaction

        with transaction(conn):
            for key, value in mapping.items():
                conn.execute(sql, (key, json.dumps(value)))
    else:
        for key, value in mapping.items():
            conn.execute(sql, (key, json.dumps(value)))


def is_pin_configured(conn: sqlite3.Connection) -> bool:
    """Return True when a non-empty scrypt PIN hash is stored."""
    stored = get_setting(conn, "pin_hash_scrypt", {})
    return bool(isinstance(stored, dict) and stored.get("hash"))


def seed_default_settings(
    conn: sqlite3.Connection,
    default_settings: dict[str, Any],
    *,
    initial_pin_hash: dict[str, Any] | None = None,
) -> None:
    """Idempotently seed default parent_settings and optionally populate initial PIN."""
    from app.db.connection import transaction

    with transaction(conn):
        for key, value in default_settings.items():
            conn.execute(
                """
                INSERT OR IGNORE INTO parent_settings (key, value_json)
                VALUES (?, ?);
                """,
                (key, json.dumps(value)),
            )
        if initial_pin_hash is not None and not is_pin_configured(conn):
            conn.execute(
                "UPDATE parent_settings SET value_json = ? WHERE key = 'pin_hash_scrypt';",
                (json.dumps(initial_pin_hash),),
            )


def get_pin_auth_state(conn: sqlite3.Connection) -> tuple[dict[str, Any], int, int]:
    """Return (pin_hash_dict, failed_attempts, locked_until_ts)."""
    values = get_settings_dict(
        conn, ("pin_hash_scrypt", "pin_failed_attempts", "pin_locked_until_ts")
    )
    raw_pin = values.get("pin_hash_scrypt")
    stored_pin = raw_pin if isinstance(raw_pin, dict) else {}
    try:
        failed = int(values.get("pin_failed_attempts", 0) or 0)
    except (ValueError, TypeError):
        failed = 0
    try:
        locked_until = int(values.get("pin_locked_until_ts", 0) or 0)
    except (ValueError, TypeError):
        locked_until = 0
    return stored_pin, failed, locked_until


def record_pin_failure(
    conn: sqlite3.Connection,
    attempts: int,
    locked_until_ts: int,
) -> None:
    """Persist incremented failed PIN attempts and optional lockout timestamp."""
    upsert_settings(
        conn,
        {
            "pin_failed_attempts": int(attempts),
            "pin_locked_until_ts": int(locked_until_ts),
        },
        commit=True,
    )


def reset_pin_failures(conn: sqlite3.Connection) -> None:
    """Clear failed PIN attempt counter and lockout timestamp."""
    upsert_settings(
        conn,
        {
            "pin_failed_attempts": 0,
            "pin_locked_until_ts": 0,
        },
        commit=True,
    )


def store_pin_hash(conn: sqlite3.Connection, hashed_dict: dict[str, Any]) -> None:
    """Store a new scrypt PIN hash and reset lockout counters atomically."""
    upsert_settings(
        conn,
        {
            "pin_hash_scrypt": hashed_dict,
            "pin_failed_attempts": 0,
            "pin_locked_until_ts": 0,
        },
        commit=True,
    )


def is_calibration_active(
    conn: sqlite3.Connection,
    now_ts: int | None = None,
) -> bool:
    """Return True if calibration_mode_until_ts is strictly in the future."""
    now = int(now_ts if now_ts is not None else time.time())
    raw = get_setting(conn, "calibration_mode_until_ts", 0)
    try:
        return int(raw or 0) > now
    except (ValueError, TypeError):
        return False


def get_sfx_enabled(conn: sqlite3.Connection) -> bool:
    """Return global sound-effects toggle (default True)."""
    raw = get_setting(conn, "sfx_enabled", True)
    return bool(raw) if raw is not None else True


def get_sface_thresholds(conn: sqlite3.Connection) -> tuple[float, float]:
    """Return (sface_top1_threshold, sface_margin_threshold) with config defaults."""
    values = get_settings_dict(conn, ("sface_top1_threshold", "sface_margin_threshold"))
    top1 = SFACE_TOP1
    margin = SFACE_MARGIN
    try:
        if "sface_top1_threshold" in values:
            top1 = float(values["sface_top1_threshold"])
    except (ValueError, TypeError):
        pass
    try:
        if "sface_margin_threshold" in values:
            margin = float(values["sface_margin_threshold"])
    except (ValueError, TypeError):
        pass
    return top1, margin


def get_quota_config(conn: sqlite3.Connection) -> dict[str, Any]:
    """Read quota configuration and timezone from parent_settings with defaults."""
    defaults: dict[str, Any] = {
        "timezone": DEFAULT_TIMEZONE,
        "turn_soft_cap_seconds": TURN_SOFT_CAP_SEC,
        "turn_cooldown_seconds": TURN_COOLDOWN_SEC,
        "single_child_rest_seconds": SINGLE_REST_SEC,
        "daily_active_quota_seconds": DAILY_ACTIVE_QUOTA_SEC,
        "daily_wall_cap_seconds": DAILY_WALL_CAP_SEC,
    }
    values = get_settings_dict(conn, tuple(defaults.keys()))
    for key, val in values.items():
        if key == "timezone":
            if isinstance(val, str) and val.strip():
                defaults["timezone"] = val.strip()
        elif isinstance(val, (int, float)) and not isinstance(val, bool) and val > 0:
            defaults[key] = int(val)
    return defaults


def get_timezone(conn: sqlite3.Connection) -> str:
    """Read configured IANA timezone from parent_settings if available."""
    try:
        val = get_setting(conn, "timezone")
        if isinstance(val, str) and val.strip():
            return val
    except (sqlite3.Error, ValueError, TypeError):
        pass
    return DEFAULT_TIMEZONE


def get_telemetry_ttl_days(conn: sqlite3.Connection) -> int:
    """Read configured telemetry TTL in days from parent_settings if valid."""
    try:
        parsed = get_setting(conn, "telemetry_ttl_days")
        if isinstance(parsed, int) and not isinstance(parsed, bool) and parsed > 0:
            return parsed
    except (sqlite3.Error, ValueError, TypeError):
        pass
    return TELEMETRY_TTL_DAYS


def get_global_locale_settings(conn: sqlite3.Connection) -> dict[str, Any]:
    """Read global locale and legacy display keys from parent_settings."""
    return get_settings_dict(
        conn, ("show_zhuyin", "zh_speech_mode", "ui_language", "voice_locale")
    )


def export_redacted_settings(conn: sqlite3.Connection) -> dict[str, Any]:
    """Return parent_settings for export with all PIN/lockout secrets redacted."""
    raw = get_settings_dict(conn)
    return {k: v for k, v in raw.items() if k not in REDACTED_SETTING_KEYS}


def read_all_safe_settings(
    conn: sqlite3.Connection,
    *,
    now_ts: int | None = None,
) -> dict[str, Any]:
    """Return safe parent_settings excluding sensitive PIN/lockout keys plus derived flags."""
    from app.services.locale_service import (
        load_locales_manifest,
        resolve_global_locale_prefs,
    )

    raw = get_settings_dict(conn)
    pin_val = raw.get("pin_hash_scrypt")
    pin_configured = bool(isinstance(pin_val, dict) and pin_val.get("hash"))

    out = {k: v for k, v in raw.items() if k not in REDACTED_SETTING_KEYS}

    now = int(now_ts if now_ts is not None else time.time())
    cal_until = int(out.get("calibration_mode_until_ts", 0) or 0)
    out["calibration_mode_active"] = cal_until > now
    out["pin_configured"] = pin_configured
    out["sfx_enabled"] = bool(out.get("sfx_enabled", True))

    manifest = load_locales_manifest()
    ui_lang, voice_loc, show_zhuyin, zh_speech_mode = resolve_global_locale_prefs(
        out, manifest
    )
    out["ui_language"] = ui_lang
    out["voice_locale"] = voice_loc
    out["show_zhuyin"] = show_zhuyin
    out["zh_speech_mode"] = zh_speech_mode
    return out
