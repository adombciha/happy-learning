"""Healthcheck and unauthenticated locale registry routes (GET /healthz, GET /api/v1/locales)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse

from app.routes.deps import ContentLoaderDep, LearningConnDep, SettingsDep, VisionPortDep
from app.schemas import HealthResponse
from app.services.preflight import evaluate_preflight

router = APIRouter(tags=["health"])

WEB_DIR = Path(__file__).resolve().parent.parent.parent / "web"


def _load_locale_manifest() -> dict[str, Any]:
    manifest_path = WEB_DIR / "locales" / "index.json"
    if not manifest_path.is_file():
        raise HTTPException(status_code=404, detail="Locale manifest not found.")
    try:
        parsed = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise HTTPException(status_code=500, detail="Invalid locale manifest.") from exc
    if not isinstance(parsed, dict):
        raise HTTPException(status_code=500, detail="Invalid locale manifest structure.")
    return parsed


def _resolve_global_locale_prefs(
    learning_conn: LearningConnDep,
    manifest: dict[str, Any],
) -> tuple[str, str]:
    languages = [
        entry
        for entry in manifest.get("languages", [])
        if isinstance(entry, dict) and isinstance(entry.get("code"), str)
    ]
    voices = [
        entry
        for entry in manifest.get("voices", [])
        if isinstance(entry, dict) and isinstance(entry.get("code"), str)
    ]
    lang_codes = {entry["code"] for entry in languages}
    voice_codes = {entry["code"] for entry in voices}

    default_lang = str(
        manifest.get("default_language")
        or (languages[0]["code"] if languages else "zh-TW-bpmf")
    )
    default_voice = str(
        manifest.get("default_voice")
        or (voices[0]["code"] if voices else "en-US")
    )

    raw_settings: dict[str, Any] = {}
    rows = learning_conn.execute(
        """
        SELECT key, value_json FROM parent_settings
        WHERE key IN ('ui_language', 'voice_locale', 'show_zhuyin', 'zh_speech_mode');
        """
    ).fetchall()
    for row in rows:
        key = str(row["key"])
        try:
            raw_settings[key] = json.loads(row["value_json"])
        except (ValueError, TypeError):
            continue

    active_lang: str | None = None
    ui_lang_val = raw_settings.get("ui_language")
    if isinstance(ui_lang_val, str) and ui_lang_val in lang_codes:
        active_lang = ui_lang_val
    elif "show_zhuyin" in raw_settings:
        want_zhuyin = bool(raw_settings["show_zhuyin"])
        matched_lang = next(
            (
                entry["code"]
                for entry in languages
                if entry.get("base_locale") == "zh-TW"
                and bool(entry.get("show_zhuyin")) is want_zhuyin
            ),
            None,
        )
        if matched_lang:
            active_lang = str(matched_lang)
    if not active_lang:
        active_lang = default_lang

    active_voice: str | None = None
    voice_val = raw_settings.get("voice_locale")
    if isinstance(voice_val, str) and voice_val in voice_codes:
        active_voice = voice_val
    elif isinstance(raw_settings.get("zh_speech_mode"), str):
        legacy_mode = str(raw_settings["zh_speech_mode"])
        if legacy_mode == "off":
            active_voice = default_voice
        elif legacy_mode in {"on_tap", "auto"}:
            matched_voice = next(
                (
                    entry["code"]
                    for entry in voices
                    if entry.get("secondary_trigger") == legacy_mode
                ),
                None,
            )
            if matched_voice:
                active_voice = str(matched_voice)
    if not active_voice:
        active_voice = default_voice

    return active_lang, active_voice


@router.get("/healthz", response_model=HealthResponse)
def healthz(
    settings: SettingsDep,
    content_loader: ContentLoaderDep,
    vision_port: VisionPortDep,
) -> HealthResponse:
    """Return core readiness, vision readiness, active pack info, and TLS cert remaining days."""
    report = evaluate_preflight(settings)
    pack = content_loader.active_pack

    vision_ready = False
    if settings.vision_enabled:
        vp_status = vision_port.health_status()
        vision_ready = bool(report["vision_ready"] and vp_status.get("vision_ready", False))

    return HealthResponse(
        core_ready=bool(report["core_ready"]),
        vision_ready=vision_ready,
        active_pack_version=pack.pack_version if pack is not None else None,
        font_source=pack.manifest.font_source if pack is not None else None,
        ivs_verified=pack.manifest.ivs_verified if pack is not None else False,
        tls_cert_days_remaining=report["tls_cert_days_remaining"],
    )


@router.get("/api/v1/locales")
def get_locales(learning_conn: LearningConnDep) -> JSONResponse:
    """Return the dynamic locale/voice capability registry and active global defaults."""
    manifest = _load_locale_manifest()
    active_lang, active_voice = _resolve_global_locale_prefs(learning_conn, manifest)
    payload = {
        **manifest,
        "active_global_language": active_lang,
        "active_global_voice": active_voice,
    }
    return JSONResponse(
        content=payload,
        headers={"Cache-Control": "no-cache"},
    )
