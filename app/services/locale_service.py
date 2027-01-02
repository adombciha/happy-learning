"""Canonical dual-axis locale registry, legacy projections, precedence, and mirroring."""

from __future__ import annotations

import copy
import json
import sqlite3
from pathlib import Path
from typing import Any, cast

from app.schemas import ZhSpeechMode, ZhSpeechOverride, ZhuyinOverride

VALID_ZH_SPEECH_MODES = frozenset({"off", "on_tap", "auto"})
DEFAULT_LOCALES_DIR = Path(__file__).resolve().parent.parent.parent / "web" / "locales"

BUILTIN_FALLBACK_MANIFEST: dict[str, Any] = {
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


class LocaleManifestError(Exception):
    """Raised in strict manifest-loading mode (e.g. GET /api/v1/locales)."""

    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


class LocaleValidationError(Exception):
    """Raised when an unknown language or voice code is supplied."""

    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def load_locales_manifest(
    locales_dir: Path | None = None,
    *,
    strict: bool = False,
) -> dict[str, Any]:
    """Load locale registry from web/locales/index.json with optional strict error mode."""
    target_dir = locales_dir if locales_dir is not None else DEFAULT_LOCALES_DIR
    index_path = target_dir / "index.json"
    if not index_path.is_file():
        if strict:
            raise LocaleManifestError(404, "Locale manifest not found.")
        return copy.deepcopy(BUILTIN_FALLBACK_MANIFEST)

    try:
        loaded = json.loads(index_path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError) as exc:
        if strict:
            raise LocaleManifestError(500, "Invalid locale manifest.") from exc
        return copy.deepcopy(BUILTIN_FALLBACK_MANIFEST)

    if (
        not isinstance(loaded, dict)
        or not isinstance(loaded.get("languages"), list)
        or not isinstance(loaded.get("voices"), list)
    ):
        if strict:
            raise LocaleManifestError(500, "Invalid locale manifest structure.")
        return copy.deepcopy(BUILTIN_FALLBACK_MANIFEST)

    return loaded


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
    manifest: dict[str, Any] | None = None,
) -> str:
    """Validate ui_language code against registered languages in web/locales/index.json."""
    if allow_inherit and code == "inherit":
        return "inherit"
    resolved_manifest = (
        manifest if manifest is not None else load_locales_manifest(locales_dir)
    )
    if code not in get_language_registry(resolved_manifest):
        raise LocaleValidationError(422, f"Unknown ui_language '{code}'.")
    return code


def validate_voice_locale(
    code: str,
    *,
    allow_inherit: bool = False,
    locales_dir: Path | None = None,
    manifest: dict[str, Any] | None = None,
) -> str:
    """Validate voice_locale code against registered voices in web/locales/index.json."""
    if allow_inherit and code == "inherit":
        return "inherit"
    resolved_manifest = (
        manifest if manifest is not None else load_locales_manifest(locales_dir)
    )
    if code not in get_voice_registry(resolved_manifest):
        raise LocaleValidationError(422, f"Unknown voice_locale '{code}'.")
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
    if zh_speech_mode_override in VALID_ZH_SPEECH_MODES:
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
    if isinstance(raw_speech, str) and raw_speech in VALID_ZH_SPEECH_MODES:
        speech_ovr = cast(ZhSpeechOverride, raw_speech)
    else:
        speech_ovr = "inherit"
    return zhuyin_ovr, speech_ovr


def decode_locale_override_columns(
    row: sqlite3.Row | dict[str, Any],
    *,
    locales_dir: Path | None = None,
    manifest: dict[str, Any] | None = None,
) -> tuple[str, str, ZhuyinOverride, ZhSpeechOverride]:
    """Decode nullable ui_language/voice_locale and legacy override columns together."""
    resolved_manifest = (
        manifest if manifest is not None else load_locales_manifest(locales_dir)
    )
    lang_map = get_language_registry(resolved_manifest)
    voice_map = get_voice_registry(resolved_manifest)
    legacy_zhuyin_ovr, legacy_speech_ovr = decode_override_columns(row)

    try:
        raw_ui_lang = row["ui_language"]
    except (KeyError, IndexError):
        raw_ui_lang = None
    if isinstance(raw_ui_lang, str) and raw_ui_lang in lang_map:
        ui_lang_ovr = raw_ui_lang
        zhuyin_ovr: ZhuyinOverride = (
            "on"
            if legacy_zhuyin_from_language(raw_ui_lang, resolved_manifest)
            else "off"
        )
    elif legacy_zhuyin_ovr != "inherit":
        ui_lang_ovr = language_from_legacy_zhuyin(
            legacy_zhuyin_ovr == "on", resolved_manifest
        )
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
        speech_ovr: ZhSpeechOverride = legacy_speech_from_voice(
            raw_voice, resolved_manifest
        )
    elif legacy_speech_ovr != "inherit":
        voice_ovr = voice_from_legacy_speech(legacy_speech_ovr, resolved_manifest)
        speech_ovr = legacy_speech_ovr
    else:
        voice_ovr = "inherit"
        speech_ovr = "inherit"

    return ui_lang_ovr, voice_ovr, zhuyin_ovr, speech_ovr


def resolve_global_locale_prefs(
    settings_values: dict[str, Any],
    manifest: dict[str, Any],
) -> tuple[str, str, bool, ZhSpeechMode]:
    """Resolve global (ui_language, voice_locale, show_zhuyin, zh_speech_mode) with precedence."""
    lang_map = get_language_registry(manifest)
    voice_map = get_voice_registry(manifest)

    has_ui_lang = False
    has_voice = False
    global_ui_lang = str(manifest.get("default_language") or "zh-TW-bpmf")
    global_voice = str(manifest.get("default_voice") or "en-US")
    legacy_zhuyin = True
    legacy_speech: ZhSpeechMode = "off"

    if "show_zhuyin" in settings_values and settings_values["show_zhuyin"] is not None:
        legacy_zhuyin = bool(settings_values["show_zhuyin"])
    raw_speech_mode = settings_values.get("zh_speech_mode")
    if isinstance(raw_speech_mode, str) and raw_speech_mode in VALID_ZH_SPEECH_MODES:
        legacy_speech = cast(ZhSpeechMode, raw_speech_mode)

    raw_lang = settings_values.get("ui_language")
    if isinstance(raw_lang, str) and raw_lang in lang_map:
        global_ui_lang = raw_lang
        has_ui_lang = True
    elif "show_zhuyin" in settings_values and settings_values["show_zhuyin"] is not None:
        global_ui_lang = language_from_legacy_zhuyin(legacy_zhuyin, manifest)

    raw_voice = settings_values.get("voice_locale")
    if isinstance(raw_voice, str) and raw_voice in voice_map:
        global_voice = raw_voice
        has_voice = True
    elif isinstance(raw_speech_mode, str) and raw_speech_mode in VALID_ZH_SPEECH_MODES:
        global_voice = voice_from_legacy_speech(legacy_speech, manifest)

    if has_ui_lang:
        legacy_zhuyin = legacy_zhuyin_from_language(global_ui_lang, manifest)
    if has_voice:
        legacy_speech = legacy_speech_from_voice(global_voice, manifest)

    return global_ui_lang, global_voice, legacy_zhuyin, legacy_speech


def read_global_display_prefs(
    conn: sqlite3.Connection,
    *,
    locales_dir: Path | None = None,
    manifest: dict[str, Any] | None = None,
) -> tuple[str, str, bool, ZhSpeechMode]:
    """Read global locale settings from parent_settings and apply precedence."""
    from app.services.settings_service import get_global_locale_settings

    resolved_manifest = (
        manifest if manifest is not None else load_locales_manifest(locales_dir)
    )
    parsed = get_global_locale_settings(conn)
    return resolve_global_locale_prefs(parsed, resolved_manifest)


def resolve_effective_display_prefs(
    conn: sqlite3.Connection,
    profile_row: sqlite3.Row | dict[str, Any],
    *,
    locales_dir: Path | None = None,
) -> dict[str, Any]:
    """Resolve independent ui_language and voice_locale plus legacy projected prefs."""
    manifest = load_locales_manifest(locales_dir)
    global_ui_lang, global_voice, _, _ = read_global_display_prefs(
        conn, locales_dir=locales_dir, manifest=manifest
    )
    ui_lang_ovr, voice_ovr, zhuyin_ovr, speech_ovr = decode_locale_override_columns(
        profile_row, locales_dir=locales_dir, manifest=manifest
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


def mirror_global_locale_updates(
    fields_set: set[str] | frozenset[str],
    *,
    ui_language: str | None = None,
    show_zhuyin: bool | None = None,
    voice_locale: str | None = None,
    zh_speech_mode: str | None = None,
    manifest: dict[str, Any] | None = None,
    locales_dir: Path | None = None,
) -> dict[str, Any]:
    """Validate and bidirectionally mirror global parent_settings locale updates."""
    resolved_manifest = (
        manifest if manifest is not None else load_locales_manifest(locales_dir)
    )
    has_ui_lang = "ui_language" in fields_set and ui_language is not None
    has_zhuyin = "show_zhuyin" in fields_set and show_zhuyin is not None
    has_voice = "voice_locale" in fields_set and voice_locale is not None
    has_speech = "zh_speech_mode" in fields_set and zh_speech_mode is not None

    updates: dict[str, Any] = {}
    if has_ui_lang:
        valid_lang = validate_ui_language(str(ui_language), manifest=resolved_manifest)
        updates["ui_language"] = valid_lang
        if not has_zhuyin:
            updates["show_zhuyin"] = legacy_zhuyin_from_language(
                valid_lang, resolved_manifest
            )
    if has_zhuyin:
        bool_zhuyin = bool(show_zhuyin)
        updates["show_zhuyin"] = bool_zhuyin
        if not has_ui_lang:
            updates["ui_language"] = language_from_legacy_zhuyin(
                bool_zhuyin, resolved_manifest
            )

    if has_voice:
        valid_voice = validate_voice_locale(
            str(voice_locale), manifest=resolved_manifest
        )
        updates["voice_locale"] = valid_voice
        if not has_speech:
            updates["zh_speech_mode"] = legacy_speech_from_voice(
                valid_voice, resolved_manifest
            )
    if has_speech:
        updates["zh_speech_mode"] = zh_speech_mode
        if not has_voice:
            updates["voice_locale"] = voice_from_legacy_speech(
                str(zh_speech_mode), resolved_manifest
            )

    return updates


def mirror_profile_locale_overrides(
    fields_set: set[str] | frozenset[str],
    *,
    ui_language_override: str | None = None,
    show_zhuyin_override: ZhuyinOverride | None = None,
    voice_locale_override: str | None = None,
    zh_speech_mode_override: ZhSpeechOverride | None = None,
    default_legacy_if_unset: bool = False,
    locales_dir: Path | None = None,
) -> dict[str, Any]:
    """Validate and bidirectionally mirror per-profile locale override columns."""
    manifest = load_locales_manifest(locales_dir)
    has_ui_lang = "ui_language_override" in fields_set and ui_language_override is not None
    has_zhuyin = "show_zhuyin_override" in fields_set and show_zhuyin_override is not None
    has_voice = "voice_locale_override" in fields_set and voice_locale_override is not None
    has_speech = (
        "zh_speech_mode_override" in fields_set and zh_speech_mode_override is not None
    )

    validated_ui_lang: str | None = None
    if has_ui_lang:
        validated_ui_lang = validate_ui_language(
            str(ui_language_override), allow_inherit=True, manifest=manifest
        )
    validated_voice: str | None = None
    if has_voice:
        validated_voice = validate_voice_locale(
            str(voice_locale_override), allow_inherit=True, manifest=manifest
        )

    cols: dict[str, Any] = {}
    if has_ui_lang:
        ui_lang_col = None if validated_ui_lang == "inherit" else validated_ui_lang
        cols["ui_language"] = ui_lang_col
        if not has_zhuyin:
            cols["show_zhuyin"] = (
                None
                if ui_lang_col is None
                else (1 if legacy_zhuyin_from_language(ui_lang_col, manifest) else 0)
            )
    if has_zhuyin or (
        default_legacy_if_unset
        and not has_ui_lang
        and show_zhuyin_override is not None
        and show_zhuyin_override != "inherit"
    ):
        zhuyin_col, _ = encode_override_columns(show_zhuyin_override=show_zhuyin_override)
        cols["show_zhuyin"] = zhuyin_col
        if not has_ui_lang:
            cols["ui_language"] = (
                None
                if show_zhuyin_override == "inherit"
                else language_from_legacy_zhuyin(zhuyin_col == 1, manifest)
            )

    if has_voice:
        voice_col = None if validated_voice == "inherit" else validated_voice
        cols["voice_locale"] = voice_col
        if not has_speech:
            cols["zh_speech_mode"] = (
                None
                if voice_col is None
                else legacy_speech_from_voice(voice_col, manifest)
            )
    if has_speech or (
        default_legacy_if_unset
        and not has_voice
        and zh_speech_mode_override is not None
        and zh_speech_mode_override != "inherit"
    ):
        _, speech_col = encode_override_columns(
            zh_speech_mode_override=zh_speech_mode_override
        )
        cols["zh_speech_mode"] = speech_col
        if not has_voice:
            cols["voice_locale"] = (
                None
                if zh_speech_mode_override == "inherit"
                else voice_from_legacy_speech(str(zh_speech_mode_override), manifest)
            )

    if default_legacy_if_unset:
        cols.setdefault("ui_language", None)
        cols.setdefault("show_zhuyin", None)
        cols.setdefault("voice_locale", None)
        cols.setdefault("zh_speech_mode", None)

    return cols
