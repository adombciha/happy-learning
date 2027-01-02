"""Idempotent seeding for twin profiles, default parent_settings, and scrypt PIN hashing."""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import sqlite3
import time
from typing import Any

from app.config import (
    DAILY_ACTIVE_QUOTA_SEC,
    DAILY_WALL_CAP_SEC,
    DEFAULT_TIMEZONE,
    SCRYPT_N,
    SCRYPT_P,
    SCRYPT_R,
    SFACE_MARGIN,
    SFACE_TOP1,
    SINGLE_REST_SEC,
    TELEMETRY_TTL_DAYS,
    TURN_COOLDOWN_SEC,
    TURN_SOFT_CAP_SEC,
    Settings,
)
from app.db.connection import transaction

DEFAULT_PROFILES: tuple[dict[str, str], ...] = (
    {
        "profile_id": "twin_a",
        "display_name": "哥哥",
        "theme_color": "#3B82F6",
        "partner_id": "patrol_blue",
    },
    {
        "profile_id": "twin_b",
        "display_name": "弟弟",
        "theme_color": "#EF4444",
        "partner_id": "fire_red",
    },
)


def hash_pin_scrypt(
    pin: str,
    *,
    salt_hex: str | None = None,
    n: int = SCRYPT_N,
    r: int = SCRYPT_R,
    p: int = SCRYPT_P,
) -> dict[str, Any]:
    """Hash a parent PIN with hashlib.scrypt and return JSON-serializable metadata."""
    if not pin:
        raise ValueError("PIN must not be empty.")
    salt_bytes = bytes.fromhex(salt_hex) if salt_hex is not None else secrets.token_bytes(16)
    derived = hashlib.scrypt(
        pin.encode("utf-8"),
        salt=salt_bytes,
        n=n,
        r=r,
        p=p,
        maxmem=64 * 1024 * 1024,
    )
    return {
        "salt": salt_bytes.hex(),
        "hash": derived.hex(),
        "n": n,
        "r": r,
        "p": p,
    }


def verify_pin_scrypt(pin: str, stored: dict[str, Any]) -> bool:
    """Verify a candidate parent PIN against stored scrypt hash dict in constant time."""
    salt_hex = str(stored.get("salt", ""))
    expected_hex = str(stored.get("hash", ""))
    if not pin or not salt_hex or not expected_hex:
        return False
    try:
        salt_bytes = bytes.fromhex(salt_hex)
        expected_bytes = bytes.fromhex(expected_hex)
        n = int(stored.get("n", SCRYPT_N))
        r = int(stored.get("r", SCRYPT_R))
        p = int(stored.get("p", SCRYPT_P))
        derived = hashlib.scrypt(
            pin.encode("utf-8"),
            salt=salt_bytes,
            n=n,
            r=r,
            p=p,
            maxmem=64 * 1024 * 1024,
        )
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(derived, expected_bytes)


def set_parent_pin(learning_conn: sqlite3.Connection, pin: str) -> dict[str, Any]:
    """Update pin_hash_scrypt and reset lockout counters inside a transaction."""
    hashed = hash_pin_scrypt(pin)
    with transaction(learning_conn):
        for key, value in (
            ("pin_hash_scrypt", hashed),
            ("pin_failed_attempts", 0),
            ("pin_locked_until_ts", 0),
        ):
            learning_conn.execute(
                """
                INSERT INTO parent_settings(key, value_json)
                VALUES (?, ?)
                ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json;
                """,
                (key, json.dumps(value)),
            )
    return hashed


def seed_database(
    learning_conn: sqlite3.Connection,
    settings: Settings,
    now_ts: int | None = None,
) -> None:
    """Idempotently seed twin profiles and default parent_settings."""
    now = int(now_ts if now_ts is not None else time.time())

    empty_pin_entry: dict[str, Any] = {
        "salt": "",
        "hash": "",
        "n": SCRYPT_N,
        "r": SCRYPT_R,
        "p": SCRYPT_P,
    }
    initial_pin = settings.parent_pin_initial.strip()

    default_settings: dict[str, Any] = {
        "pin_hash_scrypt": empty_pin_entry,
        "pin_failed_attempts": 0,
        "pin_locked_until_ts": 0,
        "vision_enabled": bool(settings.vision_enabled),
        "calibration_mode_until_ts": 0,
        "timezone": DEFAULT_TIMEZONE,
        "turn_soft_cap_seconds": TURN_SOFT_CAP_SEC,
        "turn_cooldown_seconds": TURN_COOLDOWN_SEC,
        "single_child_rest_seconds": SINGLE_REST_SEC,
        "daily_active_quota_seconds": DAILY_ACTIVE_QUOTA_SEC,
        "daily_wall_cap_seconds": DAILY_WALL_CAP_SEC,
        "sface_top1_threshold": SFACE_TOP1,
        "sface_margin_threshold": SFACE_MARGIN,
        "telemetry_ttl_days": TELEMETRY_TTL_DAYS,
        "show_zhuyin": True,
        "zh_speech_mode": "off",
        "ui_language": "zh-TW-bpmf",
        "voice_locale": "en-US",
    }

    with transaction(learning_conn):
        # Seed default profiles only on a fresh empty database so renamed or
        # archived profiles are never resurrected across server restarts.
        profile_count = int(learning_conn.execute("SELECT COUNT(*) FROM profiles;").fetchone()[0])
        if profile_count == 0:
            for sort_idx, profile in enumerate(DEFAULT_PROFILES):
                learning_conn.execute(
                    """
                    INSERT OR IGNORE INTO profiles (
                        profile_id,
                        display_name,
                        theme_color,
                        partner_id,
                        avatar_photo_path,
                        avatar_style,
                        avatar_anchor_json,
                        equipped_parts_json,
                        unlocked_parts_json,
                        is_active,
                        sort_order,
                        created_at
                    ) VALUES (?, ?, ?, ?, NULL, 'default_partner', NULL, '{}', '[]', 1, ?, ?);
                    """,
                    (
                        profile["profile_id"],
                        profile["display_name"],
                        profile["theme_color"],
                        profile["partner_id"],
                        sort_idx,
                        now,
                    ),
                )

        for key, value in default_settings.items():
            learning_conn.execute(
                """
                INSERT OR IGNORE INTO parent_settings (key, value_json)
                VALUES (?, ?);
                """,
                (key, json.dumps(value)),
            )

        # Populate scrypt PIN hash if PARENT_PIN_INITIAL is set and no PIN hash exists yet
        if initial_pin:
            row = learning_conn.execute(
                "SELECT value_json FROM parent_settings WHERE key = 'pin_hash_scrypt';"
            ).fetchone()
            should_set = True
            if row is not None:
                try:
                    existing = json.loads(row["value_json"])
                    if isinstance(existing, dict) and existing.get("hash"):
                        should_set = False
                except (ValueError, TypeError):
                    should_set = True
            if should_set:
                hashed = hash_pin_scrypt(initial_pin)
                learning_conn.execute(
                    "UPDATE parent_settings SET value_json = ? WHERE key = 'pin_hash_scrypt';",
                    (json.dumps(hashed),),
                )
