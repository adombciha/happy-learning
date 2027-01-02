"""Dynamic child profile CRUD, soft-archiving, and dual-axis display preferences."""

from __future__ import annotations

import copy
import json
import secrets
import sqlite3
import time
from pathlib import Path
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
DEFAULT_LOCALES_DIR = Path(__file__).resolve().parent.parent.parent / "web" / "locales"

_BUILTIN_FALLBACK_MANIFEST: dict[str, Any] = {
    "schema_version": 1,
    "default_language": "zh-TW-bpmf",
    "default_voice": "en-US",
    "languages": [
        {
            "code": "zh-TW-bpmf",
            "base_locale": "zh-TW",
            "writing_mode": "vertical-zh",
            "show_zhuyin": True,
            "show_en_subtitle": False,
            "hide_zh_hints": False,
            "allow_zh_story_audio": True,
            "is_default": True,
        },
        {
            "code": "zh-TW",
            "base_locale": "zh-TW",
            "writing_mode": "vertical-zh",
            "show_zhuyin": False,
            "show_en_subtitle": False,
            "hide_zh_hints": False,
            "allow_zh_story_audio": True,
            "is_default": False,
        },
        {
            "code": "en-US",
            "base_locale": "en-US",
            "writing_mode": "horizontal",
            "show_zhuyin": False,
            "show_en_subtitle": True,
            "hide_zh_hints": True,
            "allow_zh_story_audio": False,
            "is_default": False,
        },
    ],
    "voices": [
        {
            "code": "en-US",
            "primary_audio_locale": "en-US",
            "secondary_audio_locale": None,
            "secondary_trigger": "none",
            "fallback_audio_locale": None,
            "is_default": True,
        },
        {
            "code": "cmn-TW",
            "primary_audio_locale": "cmn-TW",
            "secondary_audio_locale": None,
            "secondary_trigger": "none",
            "fallback_audio_locale": "en-US",
            "is_default": False,
        },
        {
            "code": "en-US+cmn-TW-tap",
            "primary_audio_locale": "en-US",
            "secondary_audio_locale": "cmn-TW",
            "secondary_trigger": "on_tap",
            "fallback_audio_locale": None,
            "is_default": False,
        },
        {
            "code": "en-US+cmn-TW-auto",
            "primary_audio_locale": "en-US",
            "secondary_audio_locale": "cmn-TW",
            "secondary_trigger": "auto",
            "fallback_audio_locale": None,
            "is_default": False,
        },
        {
            "code": "off",
            "primary_audio_locale": None,
            "secondary_audio_locale": None,
            "secondary_trigger": "none",
            "fallback_audio_locale": None,
            "is_default": False,
        },
    ],
}


class ProfileError(Exception):
    """Domain error for profile management operations mapped to HTTP status codes."""

    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def load_locales_manifest(locales_dir: Path | None = None) -> dict[str, Any]:
    """Load locale registry dynamically from web/locales/index.json with safe fallback."""
    target_dir = locales_dir if locales_dir is not None else DEFAULT_LOCALES_DIR
    index_path = target_dir / "index.json"
    if index_path.is_file():
        try:
            loaded = json.loads(index_path.read_text(encoding="utf-8"))
            if (
                isinstance(loaded, dict)
                and isinstance(loaded.get("languages"), list)
                and isinstance(loaded.get("voices"), list)
            ):
                return loaded
        except (OSError, ValueError, TypeError):
            pass
    return copy.deepcopy(_BUILTIN_FALLBACK_MANIFEST)


def get_language_registry(manifest: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Return mapping of language code -> capability dict from manifest."""
    out: dict[str, dict[str, Any]] = {}
    for entry in manifest.get("languages", []):
        if isinstance(entry, dict) and isinstance(entry.get("code"), str):
            out[entry["code"]] = entry
    return out


def get_voice_registry(manifest: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Return mapping of voice code -> capability dict from manifest."""
    out: dict[str, dict[str, Any]] = {}
    for entry in manifest.get("voices", []):
        if isinstance(entry, dict) and isinstance(entry.get("code"), str):
            out[entry["code"]] = entry
    return out


def validate_ui_language(
    code: str,
    *,
    allow_inherit: bool = False,
    locales_dir: Path | None = None,
) -> str:
    """Validate ui_language code against registered languages in web/locales/index.json."""
    if allow_inherit and code == "inherit":
        return "inherit"
    manifest = load_locales_manifest(locales_dir)
    if code not in get_language_registry(manifest):
        raise ProfileError(422, f"Unknown ui_language '{code}'.")
    return code


def validate_voice_locale(
    code: str,
    *,
    allow_inherit: bool = False,
    locales_dir: Path | None = None,
) -> str:
    """Validate voice_locale code against registered voices in web/locales/index.json."""
    if allow_inherit and code == "inherit":
        return "inherit"
    manifest = load_locales_manifest(locales_dir)
    if code not in get_voice_registry(manifest):
        raise ProfileError(422, f"Unknown voice_locale '{code}'.")
    return code


def language_from_legacy_zhuyin(show_zhuyin: bool, manifest: dict[str, Any]) -> str:
    """Map legacy show_zhuyin bool to a registered language code using manifest flags."""
    langs = [e for e in manifest.get("languages", []) if isinstance(e, dict) and e.get("code")]
    if show_zhuyin:
        for entry in langs:
            if bool(entry.get("show_zhuyin")) and bool(entry.get("is_default")):
                return str(entry["code"])
        for entry in langs:
            if bool(entry.get("show_zhuyin")):
                return str(entry["code"])
    else:
        for entry in langs:
            if not bool(entry.get("show_zhuyin")) and entry.get("base_locale") == "zh-TW":
                return str(entry["code"])
        for entry in langs:
            if not bool(entry.get("show_zhuyin")):
                return str(entry["code"])
    return str(manifest.get("default_language", "zh-TW-bpmf"))


def voice_from_legacy_speech(zh_speech_mode: str, manifest: dict[str, Any]) -> str:
    """Map legacy zh_speech_mode ('off'|'on_tap'|'auto') to a registered voice code."""
    voices = [e for e in manifest.get("voices", []) if isinstance(e, dict) and e.get("code")]
    if zh_speech_mode in {"on_tap", "auto"}:
        for entry in voices:
            if entry.get("secondary_trigger") == zh_speech_mode:
                return str(entry["code"])
    for entry in voices:
        if (
            entry.get("primary_audio_locale") == "en-US"
            and entry.get("secondary_trigger") == "none"
        ):
            return str(entry["code"])
    for entry in voices:
        if entry.get("secondary_trigger") == "none" and bool(entry.get("is_default")):
            return str(entry["code"])
    return str(manifest.get("default_voice", "en-US"))


def legacy_zhuyin_from_language(ui_language: str, manifest: dict[str, Any]) -> bool:
    """Project legacy show_zhuyin bool from language manifest capabilities."""
    lang_map = get_language_registry(manifest)
    entry = lang_map.get(ui_language)
    if entry is not None:
        return bool(entry.get("show_zhuyin", True))
    return True


def legacy_speech_from_voice(voice_locale: str, manifest: dict[str, Any]) -> ZhSpeechMode:
    """Project legacy zh_speech_mode from voice manifest secondary_trigger capability."""
    voice_map = get_voice_registry(manifest)
    entry = voice_map.get(voice_locale)
    if entry is not None:
        trigger = str(entry.get("secondary_trigger", "none"))
        if trigger == "on_tap":
            return "on_tap"
        if trigger == "auto":
            return "auto"
    return "off"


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
    """Decode nullable SQLite columns into legacy API override literals."""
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


def decode_locale_override_columns(
    row: sqlite3.Row | dict[str, Any],
    *,
    locales_dir: Path | None = None,
) -> tuple[str, str, ZhuyinOverride, ZhSpeechOverride]:
    """Decode nullable ui_language/voice_locale and legacy override columns together."""
    manifest = load_locales_manifest(locales_dir)
    lang_map = get_language_registry(manifest)
    voice_map = get_voice_registry(manifest)
    legacy_zhuyin_ovr, legacy_speech_ovr = decode_override_columns(row)

    try:
        raw_ui_lang = row["ui_language"]
    except (KeyError, IndexError):
        raw_ui_lang = None
    if isinstance(raw_ui_lang, str) and raw_ui_lang in lang_map:
        ui_lang_ovr = raw_ui_lang
        zhuyin_ovr: ZhuyinOverride = (
            "on" if legacy_zhuyin_from_language(raw_ui_lang, manifest) else "off"
        )
    elif legacy_zhuyin_ovr != "inherit":
        ui_lang_ovr = language_from_legacy_zhuyin(legacy_zhuyin_ovr == "on", manifest)
        zhuyin_ovr = legacy_zhuyin_ovr
    else:
        ui_lang_ovr = "inherit"
        zhuyin_ovr = "inherit"

    try:
        raw_voice = row["voice_locale"]
    except (KeyError, IndexError):
        raw_voice = None
    if isinstance(raw_voice, str) and raw_voice in voice_map:
        voice_ovr = raw_voice
        speech_ovr: ZhSpeechOverride = legacy_speech_from_voice(raw_voice, manifest)
    elif legacy_speech_ovr != "inherit":
        voice_ovr = voice_from_legacy_speech(legacy_speech_ovr, manifest)
        speech_ovr = legacy_speech_ovr
    else:
        voice_ovr = "inherit"
        speech_ovr = "inherit"

    return ui_lang_ovr, voice_ovr, zhuyin_ovr, speech_ovr


def _read_global_display_prefs(
    conn: sqlite3.Connection,
    *,
    locales_dir: Path | None = None,
) -> tuple[str, str, bool, ZhSpeechMode]:
    manifest = load_locales_manifest(locales_dir)
    lang_map = get_language_registry(manifest)
    voice_map = get_voice_registry(manifest)

    has_ui_lang = False
    has_voice = False
    global_ui_lang = str(manifest.get("default_language", "zh-TW-bpmf"))
    global_voice = str(manifest.get("default_voice", "en-US"))
    legacy_zhuyin = True
    legacy_speech: ZhSpeechMode = "off"

    rows = conn.execute(
        """
        SELECT key, value_json FROM parent_settings
        WHERE key IN ('show_zhuyin', 'zh_speech_mode', 'ui_language', 'voice_locale');
        """
    ).fetchall()
    parsed: dict[str, Any] = {}
    for row in rows:
        key = str(row["key"])
        try:
            parsed[key] = json.loads(row["value_json"])
        except (ValueError, TypeError):
            continue

    if "show_zhuyin" in parsed:
        legacy_zhuyin = bool(parsed["show_zhuyin"])
    raw_speech_mode = parsed.get("zh_speech_mode")
    if isinstance(raw_speech_mode, str) and raw_speech_mode in _VALID_ZH_SPEECH_MODES:
        legacy_speech = cast(ZhSpeechMode, raw_speech_mode)

    raw_lang = parsed.get("ui_language")
    if isinstance(raw_lang, str) and raw_lang in lang_map:
        global_ui_lang = raw_lang
        has_ui_lang = True
    elif "show_zhuyin" in parsed:
        global_ui_lang = language_from_legacy_zhuyin(legacy_zhuyin, manifest)

    raw_voice = parsed.get("voice_locale")
    if isinstance(raw_voice, str) and raw_voice in voice_map:
        global_voice = raw_voice
        has_voice = True
    elif isinstance(raw_speech_mode, str) and raw_speech_mode in _VALID_ZH_SPEECH_MODES:
        global_voice = voice_from_legacy_speech(legacy_speech, manifest)

    if has_ui_lang:
        legacy_zhuyin = legacy_zhuyin_from_language(global_ui_lang, manifest)
    if has_voice:
        legacy_speech = legacy_speech_from_voice(global_voice, manifest)

    return global_ui_lang, global_voice, legacy_zhuyin, legacy_speech


def resolve_effective_display_prefs(
    conn: sqlite3.Connection,
    profile_row: sqlite3.Row | dict[str, Any],
    *,
    locales_dir: Path | None = None,
) -> dict[str, Any]:
    """Resolve independent ui_language and voice_locale plus legacy projected prefs."""
    manifest = load_locales_manifest(locales_dir)
    global_ui_lang, global_voice, _, _ = _read_global_display_prefs(conn, locales_dir=locales_dir)
    ui_lang_ovr, voice_ovr, zhuyin_ovr, speech_ovr = decode_locale_override_columns(
        profile_row, locales_dir=locales_dir
    )

    effective_ui_lang = global_ui_lang if ui_lang_ovr == "inherit" else ui_lang_ovr
    effective_voice = global_voice if voice_ovr == "inherit" else voice_ovr
    effective_zhuyin = legacy_zhuyin_from_language(effective_ui_lang, manifest)
    effective_speech = legacy_speech_from_voice(effective_voice, manifest)

    return {
        "ui_language": effective_ui_lang,
        "voice_locale": effective_voice,
        "ui_language_override": ui_lang_ovr,
        "voice_locale_override": voice_ovr,
        "show_zhuyin": effective_zhuyin,
        "zh_speech_mode": effective_speech,
        "show_zhuyin_override": zhuyin_ovr,
        "zh_speech_mode_override": speech_ovr,
    }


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

    manifest = load_locales_manifest(locales_dir)
    now = int(now_ts if now_ts is not None else time.time())

    fields_set = req.model_fields_set
    has_ui_lang = "ui_language_override" in fields_set and req.ui_language_override is not None
    has_zhuyin = "show_zhuyin_override" in fields_set and req.show_zhuyin_override is not None
    has_voice = "voice_locale_override" in fields_set and req.voice_locale_override is not None
    has_speech = "zh_speech_mode_override" in fields_set and req.zh_speech_mode_override is not None

    zhuyin_col: int | None = None
    ui_lang_col: str | None = None
    if has_ui_lang:
        valid_lang = validate_ui_language(
            cast(str, req.ui_language_override), allow_inherit=True, locales_dir=locales_dir
        )
        ui_lang_col = None if valid_lang == "inherit" else valid_lang
        if not has_zhuyin:
            zhuyin_col = (
                None
                if ui_lang_col is None
                else (1 if legacy_zhuyin_from_language(ui_lang_col, manifest) else 0)
            )
    if has_zhuyin or (not has_ui_lang and req.show_zhuyin_override != "inherit"):
        zhuyin_col, _ = encode_override_columns(show_zhuyin_override=req.show_zhuyin_override)
        if not has_ui_lang:
            ui_lang_col = (
                None
                if req.show_zhuyin_override == "inherit"
                else language_from_legacy_zhuyin(zhuyin_col == 1, manifest)
            )

    speech_col: str | None = None
    voice_col: str | None = None
    if has_voice:
        valid_voice = validate_voice_locale(
            cast(str, req.voice_locale_override), allow_inherit=True, locales_dir=locales_dir
        )
        voice_col = None if valid_voice == "inherit" else valid_voice
        if not has_speech:
            speech_col = (
                None
                if voice_col is None
                else legacy_speech_from_voice(voice_col, manifest)
            )
    if has_speech or (not has_voice and req.zh_speech_mode_override != "inherit"):
        _, speech_col = encode_override_columns(
            zh_speech_mode_override=req.zh_speech_mode_override
        )
        if not has_voice:
            voice_col = (
                None
                if req.zh_speech_mode_override == "inherit"
                else voice_from_legacy_speech(req.zh_speech_mode_override, manifest)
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
                zhuyin_col,
                speech_col,
                ui_lang_col,
                voice_col,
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

    manifest = load_locales_manifest(locales_dir)
    fields_set = req.model_fields_set
    has_ui_lang = "ui_language_override" in fields_set and req.ui_language_override is not None
    has_zhuyin = "show_zhuyin_override" in fields_set and req.show_zhuyin_override is not None
    has_voice = "voice_locale_override" in fields_set and req.voice_locale_override is not None
    has_speech = "zh_speech_mode_override" in fields_set and req.zh_speech_mode_override is not None

    # Validate before starting SQL transaction
    validated_ui_lang: str | None = None
    if has_ui_lang:
        validated_ui_lang = validate_ui_language(
            cast(str, req.ui_language_override), allow_inherit=True, locales_dir=locales_dir
        )
    validated_voice: str | None = None
    if has_voice:
        validated_voice = validate_voice_locale(
            cast(str, req.voice_locale_override), allow_inherit=True, locales_dir=locales_dir
        )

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

        if has_ui_lang:
            ui_lang_col = None if validated_ui_lang == "inherit" else validated_ui_lang
            updates.append("ui_language = ?")
            params.append(ui_lang_col)
            if not has_zhuyin:
                zhuyin_col = (
                    None
                    if ui_lang_col is None
                    else (1 if legacy_zhuyin_from_language(ui_lang_col, manifest) else 0)
                )
                updates.append("show_zhuyin = ?")
                params.append(zhuyin_col)
        if has_zhuyin:
            zhuyin_col, _ = encode_override_columns(
                show_zhuyin_override=req.show_zhuyin_override
            )
            updates.append("show_zhuyin = ?")
            params.append(zhuyin_col)
            if not has_ui_lang:
                ui_lang_col = (
                    None
                    if req.show_zhuyin_override == "inherit"
                    else language_from_legacy_zhuyin(zhuyin_col == 1, manifest)
                )
                updates.append("ui_language = ?")
                params.append(ui_lang_col)

        if has_voice:
            voice_col = None if validated_voice == "inherit" else validated_voice
            updates.append("voice_locale = ?")
            params.append(voice_col)
            if not has_speech:
                speech_col = (
                    None
                    if voice_col is None
                    else legacy_speech_from_voice(voice_col, manifest)
                )
                updates.append("zh_speech_mode = ?")
                params.append(speech_col)
        if has_speech:
            _, speech_col = encode_override_columns(
                zh_speech_mode_override=req.zh_speech_mode_override
            )
            updates.append("zh_speech_mode = ?")
            params.append(speech_col)
            if not has_voice:
                voice_col = (
                    None
                    if req.zh_speech_mode_override == "inherit"
                    else voice_from_legacy_speech(
                        cast(str, req.zh_speech_mode_override), manifest
                    )
                )
                updates.append("voice_locale = ?")
                params.append(voice_col)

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
