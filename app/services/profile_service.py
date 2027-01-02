"""Dynamic child profile CRUD, soft-archiving, and per-profile display preferences."""

from __future__ import annotations

import json
import secrets
import sqlite3
import time
from typing import Any, cast

from app.db.connection import transaction
from app.schemas import (
    ProfileCreateRequest,
    ProfileManageResponse,
    ProfileUpdateRequest,
    ZhSpeechMode,
    ZhSpeechOverride,
    ZhuyinOverride,
)

_VALID_ZH_SPEECH_MODES = frozenset({"off", "on_tap", "auto"})


class ProfileError(Exception):
    """Domain error for profile management operations mapped to HTTP status codes."""

    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def encode_override_columns(
    *,
    show_zhuyin_override: ZhuyinOverride | None = None,
    zh_speech_mode_override: ZhSpeechOverride | None = None,
) -> tuple[int | None, str | None]:
    """Encode API override literals to nullable SQLite column values."""
    zhuyin_col: int | None = None
    if show_zhuyin_override == "on":
        zhuyin_col = 1
    elif show_zhuyin_override == "off":
        zhuyin_col = 0

    speech_col: str | None = None
    if zh_speech_mode_override in _VALID_ZH_SPEECH_MODES:
        speech_col = zh_speech_mode_override
    return zhuyin_col, speech_col


def decode_override_columns(
    row: sqlite3.Row | dict[str, Any],
) -> tuple[ZhuyinOverride, ZhSpeechOverride]:
    """Decode nullable SQLite columns into API override literals."""
    try:
        raw_zhuyin = row["show_zhuyin"]
    except (KeyError, IndexError):
        raw_zhuyin = None
    if raw_zhuyin is None:
        zhuyin_ovr: ZhuyinOverride = "inherit"
    elif int(raw_zhuyin) == 1:
        zhuyin_ovr = "on"
    else:
        zhuyin_ovr = "off"

    try:
        raw_speech = row["zh_speech_mode"]
    except (KeyError, IndexError):
        raw_speech = None
    if isinstance(raw_speech, str) and raw_speech in _VALID_ZH_SPEECH_MODES:
        speech_ovr = cast(ZhSpeechOverride, raw_speech)
    else:
        speech_ovr = "inherit"
    return zhuyin_ovr, speech_ovr


def _read_global_display_prefs(conn: sqlite3.Connection) -> tuple[bool, ZhSpeechMode]:
    show_zhuyin = True
    zh_speech_mode: ZhSpeechMode = "off"
    rows = conn.execute(
        """
        SELECT key, value_json FROM parent_settings
        WHERE key IN ('show_zhuyin', 'zh_speech_mode');
        """
    ).fetchall()
    for row in rows:
        key = str(row["key"])
        try:
            val = json.loads(row["value_json"])
        except (ValueError, TypeError):
            continue
        if key == "show_zhuyin":
            show_zhuyin = bool(val)
        elif key == "zh_speech_mode" and isinstance(val, str) and val in _VALID_ZH_SPEECH_MODES:
            zh_speech_mode = cast(ZhSpeechMode, val)
    return show_zhuyin, zh_speech_mode


def resolve_effective_display_prefs(
    conn: sqlite3.Connection,
    profile_row: sqlite3.Row | dict[str, Any],
) -> dict[str, Any]:
    """Resolve effective show_zhuyin and zh_speech_mode combining global defaults and overrides."""
    global_zhuyin, global_speech = _read_global_display_prefs(conn)
    zhuyin_ovr, speech_ovr = decode_override_columns(profile_row)

    effective_zhuyin = global_zhuyin if zhuyin_ovr == "inherit" else (zhuyin_ovr == "on")
    effective_speech: ZhSpeechMode = (
        global_speech if speech_ovr == "inherit" else cast(ZhSpeechMode, speech_ovr)
    )
    return {
        "show_zhuyin": effective_zhuyin,
        "zh_speech_mode": effective_speech,
        "show_zhuyin_override": zhuyin_ovr,
        "zh_speech_mode_override": speech_ovr,
    }


def _row_to_manage_response(row: sqlite3.Row) -> ProfileManageResponse:
    zhuyin_ovr, speech_ovr = decode_override_columns(row)
    return ProfileManageResponse(
        profile_id=str(row["profile_id"]),
        display_name=str(row["display_name"]),
        theme_color=str(row["theme_color"]),
        partner_id=str(row["partner_id"]),
        is_active=bool(int(row["is_active"])),
        sort_order=int(row["sort_order"]),
        show_zhuyin_override=zhuyin_ovr,
        zh_speech_mode_override=speech_ovr,
    )


def list_archived_profiles(conn: sqlite3.Connection) -> list[ProfileManageResponse]:
    """Return archived (soft-deleted) child profiles in deterministic order."""
    rows = conn.execute(
        """
        SELECT profile_id, display_name, theme_color, partner_id,
               is_active, sort_order, show_zhuyin, zh_speech_mode
        FROM profiles
        WHERE is_active = 0
        ORDER BY sort_order ASC, created_at ASC, profile_id ASC;
        """
    ).fetchall()
    return [_row_to_manage_response(r) for r in rows]


def _generate_unique_profile_id(conn: sqlite3.Connection) -> str:
    for _ in range(16):
        candidate = f"child_{secrets.token_hex(4)}"
        exists = conn.execute(
            "SELECT 1 FROM profiles WHERE profile_id = ?;",
            (candidate,),
        ).fetchone()
        if exists is None:
            return candidate
    raise ProfileError(500, "Failed to allocate unique profile_id.")


def create_profile(
    conn: sqlite3.Connection,
    req: ProfileCreateRequest,
    *,
    valid_partner_ids: set[str],
    now_ts: int | None = None,
) -> ProfileManageResponse:
    """Create a new active child profile with validation and safe defaults."""
    clean_name = req.display_name.strip()
    if not clean_name:
        raise ProfileError(422, "display_name must not be empty.")
    if req.partner_id not in valid_partner_ids:
        raise ProfileError(422, f"Unknown partner_id '{req.partner_id}'.")

    now = int(now_ts if now_ts is not None else time.time())
    zhuyin_col, speech_col = encode_override_columns(
        show_zhuyin_override=req.show_zhuyin_override,
        zh_speech_mode_override=req.zh_speech_mode_override,
    )

    with transaction(conn):
        if req.profile_id:
            profile_id = req.profile_id.strip()
            existing = conn.execute(
                "SELECT 1 FROM profiles WHERE profile_id = ?;",
                (profile_id,),
            ).fetchone()
            if existing is not None:
                raise ProfileError(409, f"Profile '{profile_id}' already exists.")
        else:
            profile_id = _generate_unique_profile_id(conn)

        max_sort_row = conn.execute(
            "SELECT COALESCE(MAX(sort_order), -1) FROM profiles;"
        ).fetchone()
        next_sort = int(max_sort_row[0]) + 1

        conn.execute(
            """
            INSERT INTO profiles (
                profile_id, display_name, theme_color, partner_id,
                avatar_photo_path, avatar_style, avatar_anchor_json,
                equipped_parts_json, unlocked_parts_json,
                is_active, sort_order, show_zhuyin, zh_speech_mode, created_at
            ) VALUES (?, ?, ?, ?, NULL, 'default_partner', NULL, '{}', '[]', 1, ?, ?, ?, ?);
            """,
            (
                profile_id,
                clean_name,
                req.theme_color,
                req.partner_id,
                next_sort,
                zhuyin_col,
                speech_col,
                now,
            ),
        )
        row = conn.execute(
            """
            SELECT profile_id, display_name, theme_color, partner_id,
                   is_active, sort_order, show_zhuyin, zh_speech_mode
            FROM profiles WHERE profile_id = ?;
            """,
            (profile_id,),
        ).fetchone()
    assert row is not None
    return _row_to_manage_response(row)


def update_profile(
    conn: sqlite3.Connection,
    profile_id: str,
    req: ProfileUpdateRequest,
    *,
    valid_partner_ids: set[str],
) -> ProfileManageResponse:
    """Partially update a child profile, enforcing the last-active-profile invariant."""
    if req.partner_id is not None and req.partner_id not in valid_partner_ids:
        raise ProfileError(422, f"Unknown partner_id '{req.partner_id}'.")

    clean_name: str | None = None
    if req.display_name is not None:
        clean_name = req.display_name.strip()
        if not clean_name:
            raise ProfileError(422, "display_name must not be empty.")

    with transaction(conn):
        existing = conn.execute(
            """
            SELECT profile_id, display_name, theme_color, partner_id,
                   is_active, sort_order, show_zhuyin, zh_speech_mode
            FROM profiles WHERE profile_id = ?;
            """,
            (profile_id,),
        ).fetchone()
        if existing is None:
            raise ProfileError(404, f"Profile '{profile_id}' not found.")

        new_is_active = int(existing["is_active"])
        if req.is_active is False and new_is_active == 1:
            active_count = int(
                conn.execute("SELECT COUNT(*) FROM profiles WHERE is_active = 1;").fetchone()[0]
            )
            if active_count <= 1:
                raise ProfileError(409, "Cannot archive the last active profile.")
            new_is_active = 0
            # End any active session immediately when archiving a child profile
            conn.execute(
                "UPDATE sessions SET status = 'ended' WHERE profile_id = ? AND status = 'active';",
                (profile_id,),
            )
        elif req.is_active is True:
            new_is_active = 1

        updates: list[str] = ["is_active = ?"]
        params: list[Any] = [new_is_active]

        if clean_name is not None:
            updates.append("display_name = ?")
            params.append(clean_name)
        if req.theme_color is not None:
            updates.append("theme_color = ?")
            params.append(req.theme_color)
        if req.partner_id is not None:
            updates.append("partner_id = ?")
            params.append(req.partner_id)
        if req.sort_order is not None:
            updates.append("sort_order = ?")
            params.append(int(req.sort_order))
        if req.show_zhuyin_override is not None:
            zhuyin_col, _ = encode_override_columns(show_zhuyin_override=req.show_zhuyin_override)
            updates.append("show_zhuyin = ?")
            params.append(zhuyin_col)
        if req.zh_speech_mode_override is not None:
            _, speech_col = encode_override_columns(
                zh_speech_mode_override=req.zh_speech_mode_override
            )
            updates.append("zh_speech_mode = ?")
            params.append(speech_col)

        params.append(profile_id)
        conn.execute(
            f"UPDATE profiles SET {', '.join(updates)} WHERE profile_id = ?;",
            tuple(params),
        )
        updated = conn.execute(
            """
            SELECT profile_id, display_name, theme_color, partner_id,
                   is_active, sort_order, show_zhuyin, zh_speech_mode
            FROM profiles WHERE profile_id = ?;
            """,
            (profile_id,),
        ).fetchone()
    assert updated is not None
    return _row_to_manage_response(updated)


def archive_profile(
    conn: sqlite3.Connection,
    profile_id: str,
    *,
    valid_partner_ids: set[str],
) -> ProfileManageResponse:
    """Soft-archive a child profile while preserving all learning history."""
    return update_profile(
        conn,
        profile_id,
        ProfileUpdateRequest(
            display_name=None,
            theme_color=None,
            partner_id=None,
            is_active=False,
            sort_order=None,
            show_zhuyin_override=None,
            zh_speech_mode_override=None,
        ),
        valid_partner_ids=valid_partner_ids,
    )
