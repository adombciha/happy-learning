"""Dynamic child profile CRUD, soft-archiving, and dual-axis display preferences."""

from __future__ import annotations

import secrets
import sqlite3
import time
from pathlib import Path
from typing import Any

from app.db.connection import transaction
from app.schemas import (
    ProfileCreateRequest,
    ProfileManageResponse,
    ProfileUpdateRequest,
)
from app.services.locale_service import (
    DEFAULT_LOCALES_DIR,
    LocaleValidationError,
    decode_locale_override_columns,
    decode_override_columns,
    encode_override_columns,
    get_language_registry,
    get_voice_registry,
    language_from_legacy_zhuyin,
    legacy_speech_from_voice,
    legacy_zhuyin_from_language,
    load_locales_manifest,
    mirror_profile_locale_overrides,
    resolve_effective_display_prefs,
    voice_from_legacy_speech,
)
from app.services.locale_service import (
    validate_ui_language as _validate_ui_language,
)
from app.services.locale_service import (
    validate_voice_locale as _validate_voice_locale,
)

__all__ = [
    "DEFAULT_LOCALES_DIR",
    "ProfileError",
    "archive_profile",
    "create_profile",
    "decode_locale_override_columns",
    "decode_override_columns",
    "encode_override_columns",
    "get_language_registry",
    "get_voice_registry",
    "language_from_legacy_zhuyin",
    "legacy_speech_from_voice",
    "legacy_zhuyin_from_language",
    "list_archived_profiles",
    "load_locales_manifest",
    "resolve_effective_display_prefs",
    "update_profile",
    "validate_ui_language",
    "validate_voice_locale",
    "voice_from_legacy_speech",
]


class ProfileError(Exception):
    """Domain error for profile management operations mapped to HTTP status codes."""

    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def validate_ui_language(
    code: str,
    *,
    allow_inherit: bool = False,
    locales_dir: Path | None = None,
) -> str:
    """Validate ui_language code against registered languages in web/locales/index.json."""
    try:
        return _validate_ui_language(
            code, allow_inherit=allow_inherit, locales_dir=locales_dir
        )
    except LocaleValidationError as exc:
        raise ProfileError(exc.status_code, exc.detail) from exc


def validate_voice_locale(
    code: str,
    *,
    allow_inherit: bool = False,
    locales_dir: Path | None = None,
) -> str:
    """Validate voice_locale code against registered voices in web/locales/index.json."""
    try:
        return _validate_voice_locale(
            code, allow_inherit=allow_inherit, locales_dir=locales_dir
        )
    except LocaleValidationError as exc:
        raise ProfileError(exc.status_code, exc.detail) from exc


def _row_to_manage_response(
    row: sqlite3.Row,
    *,
    locales_dir: Path | None = None,
) -> ProfileManageResponse:
    ui_lang_ovr, voice_ovr, zhuyin_ovr, speech_ovr = decode_locale_override_columns(
        row, locales_dir=locales_dir
    )
    return ProfileManageResponse(
        profile_id=str(row["profile_id"]),
        display_name=str(row["display_name"]),
        theme_color=str(row["theme_color"]),
        partner_id=str(row["partner_id"]),
        is_active=bool(int(row["is_active"])),
        sort_order=int(row["sort_order"]),
        show_zhuyin_override=zhuyin_ovr,
        zh_speech_mode_override=speech_ovr,
        ui_language_override=ui_lang_ovr,
        voice_locale_override=voice_ovr,
    )


def list_archived_profiles(
    conn: sqlite3.Connection,
    *,
    locales_dir: Path | None = None,
) -> list[ProfileManageResponse]:
    """Return archived (soft-deleted) child profiles in deterministic order."""
    rows = conn.execute(
        """
        SELECT profile_id, display_name, theme_color, partner_id,
               is_active, sort_order, show_zhuyin, zh_speech_mode,
               ui_language, voice_locale
        FROM profiles
        WHERE is_active = 0
        ORDER BY sort_order ASC, created_at ASC, profile_id ASC;
        """
    ).fetchall()
    return [_row_to_manage_response(r, locales_dir=locales_dir) for r in rows]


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
    locales_dir: Path | None = None,
) -> ProfileManageResponse:
    """Create a new active child profile with validation, safe defaults, and write mirroring."""
    clean_name = req.display_name.strip()
    if not clean_name:
        raise ProfileError(422, "display_name must not be empty.")
    if req.partner_id not in valid_partner_ids:
        raise ProfileError(422, f"Unknown partner_id '{req.partner_id}'.")

    now = int(now_ts if now_ts is not None else time.time())
    try:
        locale_cols = mirror_profile_locale_overrides(
            req.model_fields_set,
            ui_language_override=req.ui_language_override,
            show_zhuyin_override=req.show_zhuyin_override,
            voice_locale_override=req.voice_locale_override,
            zh_speech_mode_override=req.zh_speech_mode_override,
            default_legacy_if_unset=True,
            locales_dir=locales_dir,
        )
    except LocaleValidationError as exc:
        raise ProfileError(exc.status_code, exc.detail) from exc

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
                is_active, sort_order, show_zhuyin, zh_speech_mode,
                ui_language, voice_locale, created_at
            ) VALUES (?, ?, ?, ?, NULL, 'default_partner', NULL, '{}', '[]', 1, ?, ?, ?, ?, ?, ?);
            """,
            (
                profile_id,
                clean_name,
                req.theme_color,
                req.partner_id,
                next_sort,
                locale_cols["show_zhuyin"],
                locale_cols["zh_speech_mode"],
                locale_cols["ui_language"],
                locale_cols["voice_locale"],
                now,
            ),
        )
        row = conn.execute(
            """
            SELECT profile_id, display_name, theme_color, partner_id,
                   is_active, sort_order, show_zhuyin, zh_speech_mode,
                   ui_language, voice_locale
            FROM profiles WHERE profile_id = ?;
            """,
            (profile_id,),
        ).fetchone()
    assert row is not None
    return _row_to_manage_response(row, locales_dir=locales_dir)


def update_profile(
    conn: sqlite3.Connection,
    profile_id: str,
    req: ProfileUpdateRequest,
    *,
    valid_partner_ids: set[str],
    locales_dir: Path | None = None,
) -> ProfileManageResponse:
    """Partially update a child profile, enforcing last-active guard and write mirroring."""
    if req.partner_id is not None and req.partner_id not in valid_partner_ids:
        raise ProfileError(422, f"Unknown partner_id '{req.partner_id}'.")

    clean_name: str | None = None
    if req.display_name is not None:
        clean_name = req.display_name.strip()
        if not clean_name:
            raise ProfileError(422, "display_name must not be empty.")

    # Validate before starting SQL transaction
    try:
        locale_cols = mirror_profile_locale_overrides(
            req.model_fields_set,
            ui_language_override=req.ui_language_override,
            show_zhuyin_override=req.show_zhuyin_override,
            voice_locale_override=req.voice_locale_override,
            zh_speech_mode_override=req.zh_speech_mode_override,
            default_legacy_if_unset=False,
            locales_dir=locales_dir,
        )
    except LocaleValidationError as exc:
        raise ProfileError(exc.status_code, exc.detail) from exc

    with transaction(conn):
        existing = conn.execute(
            """
            SELECT profile_id, display_name, theme_color, partner_id,
                   is_active, sort_order, show_zhuyin, zh_speech_mode,
                   ui_language, voice_locale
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

        for col_name in ("ui_language", "show_zhuyin", "voice_locale", "zh_speech_mode"):
            if col_name in locale_cols:
                updates.append(f"{col_name} = ?")
                params.append(locale_cols[col_name])

        params.append(profile_id)
        conn.execute(
            f"UPDATE profiles SET {', '.join(updates)} WHERE profile_id = ?;",
            tuple(params),
        )
        updated = conn.execute(
            """
            SELECT profile_id, display_name, theme_color, partner_id,
                   is_active, sort_order, show_zhuyin, zh_speech_mode,
                   ui_language, voice_locale
            FROM profiles WHERE profile_id = ?;
            """,
            (profile_id,),
        ).fetchone()
    assert updated is not None
    return _row_to_manage_response(updated, locales_dir=locales_dir)


def archive_profile(
    conn: sqlite3.Connection,
    profile_id: str,
    *,
    valid_partner_ids: set[str],
    locales_dir: Path | None = None,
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
            ui_language_override=None,
            voice_locale_override=None,
        ),
        valid_partner_ids=valid_partner_ids,
        locales_dir=locales_dir,
    )
