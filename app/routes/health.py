"""Healthcheck and unauthenticated locale registry routes (GET /healthz, GET /api/v1/locales)."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse

from app.routes.deps import ContentLoaderDep, LearningConnDep, SettingsDep, VisionPortDep
from app.schemas import HealthResponse
from app.services.locale_service import (
    LocaleManifestError,
    load_locales_manifest,
    read_global_display_prefs,
)
from app.services.preflight import evaluate_preflight

router = APIRouter(tags=["health"])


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
    try:
        manifest = load_locales_manifest(strict=True)
    except LocaleManifestError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc

    active_lang, active_voice, _, _ = read_global_display_prefs(
        learning_conn, manifest=manifest
    )
    payload = {
        **manifest,
        "active_global_language": active_lang,
        "active_global_voice": active_voice,
    }
    return JSONResponse(
        content=payload,
        headers={"Cache-Control": "no-cache"},
    )
