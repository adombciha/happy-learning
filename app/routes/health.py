"""Healthcheck route (GET /healthz)."""

from __future__ import annotations

from fastapi import APIRouter

from app.routes.deps import ContentLoaderDep, SettingsDep, VisionPortDep
from app.schemas import HealthResponse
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
