"""Thin HTTP adapters for parent auth, settings, diagnostics, enrollment, avatar, and export."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException, Query, Request, Response
from pydantic import ValidationError

from app.routes.deps import (
    AuthServiceDep,
    BinaryBodyDep,
    BiometricsConnDep,
    ContentLoaderDep,
    LearningConnDep,
    ParentAuthDep,
    SettingsDep,
    VisionPortDep,
    is_secure_cookie,
)
from app.schemas import (
    AvatarAnchor,
    AvatarAutoAnchorResponse,
    AvatarStyle,
    AvatarUploadResponse,
    CalibratableExpressionLabel,
    EnrollResponse,
    ExpressionEnrollResponse,
    PairCodeResponse,
    ParentLoginRequest,
    ParentLoginResponse,
    ParentOverviewResponse,
    ParentSettingsResponse,
    ParentSettingsUpdate,
    PartnerUpdateRequest,
    PartnerUpdateResponse,
    ProfileCreateRequest,
    ProfileManageResponse,
    ProfileUpdateRequest,
)
from app.services import parent_service
from app.services.auth_service import AuthError
from app.services.avatar_service import (
    AvatarError,
    delete_avatar,
    normalize_characters_map,
    process_and_save_avatar,
    update_profile_partner,
)
from app.services.parent_service import ParentServiceError
from app.services.profile_service import (
    ProfileError,
    archive_profile,
    create_profile,
    update_profile,
)
from app.services.settings_service import read_all_safe_settings

router = APIRouter(prefix="/api/v1/parent", tags=["parent"])


def _raise_http(exc: ParentServiceError) -> HTTPException:
    return HTTPException(
        status_code=exc.status_code, detail=exc.detail, headers=exc.headers
    )


@router.post("/login", response_model=ParentLoginResponse)
def parent_login(
    body: ParentLoginRequest,
    request: Request,
    response: Response,
    learning_conn: LearningConnDep,
    auth_service: AuthServiceDep,
    settings: SettingsDep,
) -> ParentLoginResponse:
    """Verify parent PIN with scrypt & 5-fail lockout, setting 15-min parent_session cookie."""
    try:
        raw_token, ttl_sec = auth_service.verify_parent_pin(learning_conn, body.pin)
    except AuthError as exc:
        raise HTTPException(
            status_code=exc.status_code, detail=exc.detail, headers=exc.headers
        ) from exc

    response.set_cookie(
        key="parent_session",
        value=raw_token,
        httponly=True,
        samesite="lax",
        secure=is_secure_cookie(request, settings),
        path="/",
        max_age=ttl_sec,
    )
    return ParentLoginResponse(authenticated=True, expires_in_sec=ttl_sec)


@router.post("/logout")
def parent_logout(
    request: Request,
    response: Response,
    _: ParentAuthDep,
    auth_service: AuthServiceDep,
) -> dict[str, bool]:
    """Revoke parent_session cookie."""
    auth_service.revoke_parent_session(request.cookies.get("parent_session"))
    response.delete_cookie(key="parent_session", path="/")
    return {"authenticated": False}


@router.post("/devices/pair-code", response_model=PairCodeResponse)
def create_pair_code(
    _: ParentAuthDep,
    auth_service: AuthServiceDep,
) -> PairCodeResponse:
    """Generate a single-use 6-digit device pairing code valid for 300s."""
    code, ttl = auth_service.generate_pair_code()
    return PairCodeResponse(pair_code=code, expires_in_sec=ttl)


@router.get("/settings", response_model=ParentSettingsResponse)
def get_parent_settings(
    _: ParentAuthDep,
    learning_conn: LearningConnDep,
) -> ParentSettingsResponse:
    """Return adjustable parent_settings excluding sensitive PIN/lockout keys."""
    return ParentSettingsResponse(settings=read_all_safe_settings(learning_conn))


@router.post("/settings", response_model=ParentSettingsResponse)
def update_parent_settings(
    body: ParentSettingsUpdate,
    request: Request,
    _: ParentAuthDep,
    learning_conn: LearningConnDep,
    settings: SettingsDep,
) -> ParentSettingsResponse:
    """Partially update parent_settings, vision toggle, calibration mode, or unlock_today."""
    try:
        safe_settings, next_vp = parent_service.update_parent_settings_and_vision(
            learning_conn,
            body,
            settings=settings,
            current_vision_port=request.app.state.vision_port,
        )
    except ParentServiceError as exc:
        raise _raise_http(exc) from exc
    request.app.state.vision_port = next_vp
    return ParentSettingsResponse(settings=safe_settings)


@router.get("/overview", response_model=ParentOverviewResponse)
def get_parent_overview(
    _: ParentAuthDep,
    learning_conn: LearningConnDep,
    biometrics_conn: BiometricsConnDep,
    content_loader: ContentLoaderDep,
    vision_port: VisionPortDep,
    settings: SettingsDep,
) -> ParentOverviewResponse:
    """Return per-child isolated diagnostic metrics, archived profiles, and system health."""
    return parent_service.build_parent_overview(
        learning_conn,
        biometrics_conn,
        content_loader,
        vision_port,
        settings,
    )


@router.post("/profiles", response_model=ProfileManageResponse, status_code=201)
def parent_create_profile(
    body: ProfileCreateRequest,
    _: ParentAuthDep,
    learning_conn: LearningConnDep,
    content_loader: ContentLoaderDep,
) -> ProfileManageResponse:
    """Create a new dynamic child profile from the parent dashboard."""
    valid_ids = set(normalize_characters_map(content_loader.world.characters).keys())
    try:
        return create_profile(learning_conn, body, valid_partner_ids=valid_ids)
    except ProfileError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.patch("/profiles/{profile_id}", response_model=ProfileManageResponse)
def parent_update_profile(
    profile_id: str,
    body: ProfileUpdateRequest,
    _: ParentAuthDep,
    learning_conn: LearningConnDep,
    content_loader: ContentLoaderDep,
) -> ProfileManageResponse:
    """Update child profile name, color, partner, active flag, sort order, or display overrides."""
    valid_ids = set(normalize_characters_map(content_loader.world.characters).keys())
    try:
        return update_profile(learning_conn, profile_id, body, valid_partner_ids=valid_ids)
    except ProfileError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.delete("/profiles/{profile_id}", response_model=ProfileManageResponse)
def parent_archive_profile(
    profile_id: str,
    _: ParentAuthDep,
    learning_conn: LearningConnDep,
    content_loader: ContentLoaderDep,
) -> ProfileManageResponse:
    """Soft-archive a child profile while preserving all learning history."""
    valid_ids = set(normalize_characters_map(content_loader.world.characters).keys())
    try:
        return archive_profile(learning_conn, profile_id, valid_partner_ids=valid_ids)
    except ProfileError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.get("/font-audit")
def get_font_audit_data(
    _: ParentAuthDep,
    content_loader: ContentLoaderDep,
) -> dict[str, Any]:
    """Return active-pack BpmfIVS strings, watchlist, and local overrides for audit."""
    return parent_service.get_font_audit_data(content_loader)


@router.post("/enroll/{profile_id}", response_model=EnrollResponse)
def enroll_face_embedding(
    profile_id: str,
    _: ParentAuthDep,
    raw_bytes: BinaryBodyDep,
    learning_conn: LearningConnDep,
    biometrics_conn: BiometricsConnDep,
    vision_port: VisionPortDep,
    settings: SettingsDep,
    lighting_tag: Annotated[str, Query(min_length=1, max_length=64)] = "normal",
    reset: Annotated[bool, Query()] = False,
) -> EnrollResponse:
    """Extract and store a 512-byte SFace embedding in biometrics.db."""
    try:
        return parent_service.enroll_face_embedding(
            learning_conn,
            biometrics_conn,
            vision_port,
            settings,
            profile_id=profile_id,
            raw_bytes=raw_bytes,
            lighting_tag=lighting_tag,
            reset=reset,
        )
    except ParentServiceError as exc:
        raise _raise_http(exc) from exc


@router.post("/expressions/{profile_id}", response_model=ExpressionEnrollResponse)
def enroll_expression_sample(
    profile_id: str,
    _: ParentAuthDep,
    raw_bytes: BinaryBodyDep,
    learning_conn: LearningConnDep,
    biometrics_conn: BiometricsConnDep,
    vision_port: VisionPortDep,
    settings: SettingsDep,
    label: Annotated[CalibratableExpressionLabel, Query()],
    reset: Annotated[bool, Query()] = False,
) -> ExpressionEnrollResponse:
    """Extract and store a pure 208-byte 52-d blendshapes vector in biometrics.db."""
    try:
        return parent_service.enroll_expression_sample(
            learning_conn,
            biometrics_conn,
            vision_port,
            settings,
            profile_id=profile_id,
            raw_bytes=raw_bytes,
            label=label,
            reset=reset,
        )
    except ParentServiceError as exc:
        raise _raise_http(exc) from exc


@router.delete("/expressions/{profile_id}")
def delete_expression_samples(
    profile_id: str,
    _: ParentAuthDep,
    biometrics_conn: BiometricsConnDep,
    label: Annotated[CalibratableExpressionLabel | None, Query()] = None,
) -> dict[str, Any]:
    """Delete personalized expression prototype vectors for a profile (optionally one label)."""
    return parent_service.delete_expression_samples(
        biometrics_conn, profile_id=profile_id, label=label
    )


@router.post("/avatar/auto-anchor", response_model=AvatarAutoAnchorResponse)
def auto_anchor_avatar(
    _: ParentAuthDep,
    raw_bytes: BinaryBodyDep,
    vision_port: VisionPortDep,
) -> AvatarAutoAnchorResponse:
    """Detect face landmarks locally via YuNet and return suggested paper-doll anchor."""
    try:
        return parent_service.auto_anchor_avatar(vision_port, raw_bytes)
    except ParentServiceError as exc:
        raise _raise_http(exc) from exc


@router.put("/profiles/{profile_id}/partner", response_model=PartnerUpdateResponse)
def parent_update_profile_partner(
    profile_id: str,
    body: PartnerUpdateRequest,
    _: ParentAuthDep,
    learning_conn: LearningConnDep,
    content_loader: ContentLoaderDep,
) -> PartnerUpdateResponse:
    """Allow parent dashboard to update either twin's paper-doll animal partner."""
    valid_ids = set(normalize_characters_map(content_loader.world.characters).keys())
    try:
        return update_profile_partner(
            learning_conn,
            profile_id=profile_id,
            partner_id=body.partner_id,
            valid_partner_ids=valid_ids,
        )
    except AvatarError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.post("/avatar/{profile_id}", response_model=AvatarUploadResponse)
def upload_profile_avatar(
    profile_id: str,
    _: ParentAuthDep,
    raw_bytes: BinaryBodyDep,
    learning_conn: LearningConnDep,
    vision_port: VisionPortDep,
    settings: SettingsDep,
    style: Annotated[AvatarStyle, Query()] = "cartoon",
    cx: Annotated[float, Query()] = 0.50,
    cy: Annotated[float, Query()] = 0.48,
    scale: Annotated[float, Query()] = 1.0,
    rot_deg: Annotated[float, Query()] = 0.0,
    auto_align: Annotated[bool, Query()] = False,
) -> AvatarUploadResponse:
    """Validate, transpose EXIF, crop, strip EXIF, and store single-twin WebP portrait."""
    try:
        anchor = AvatarAnchor(cx=cx, cy=cy, scale=scale, rot_deg=rot_deg)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    try:
        return process_and_save_avatar(
            learning_conn,
            avatar_dir=settings.avatar_dir,
            vision_port=vision_port,
            profile_id=profile_id,
            raw_bytes=raw_bytes,
            style=style,
            anchor=anchor,
            auto_align=auto_align,
        )
    except AvatarError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.delete("/avatar/{profile_id}")
def remove_profile_avatar(
    profile_id: str,
    _: ParentAuthDep,
    learning_conn: LearningConnDep,
    settings: SettingsDep,
) -> dict[str, Any]:
    """Delete single-twin avatar WebP and reset avatar_style to default_partner."""
    try:
        delete_avatar(
            learning_conn,
            avatar_dir=settings.avatar_dir,
            profile_id=profile_id,
        )
    except AvatarError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
    return {
        "deleted": True,
        "profile_id": profile_id,
        "avatar_style": "default_partner",
    }


@router.delete("/biometrics")
def wipe_all_biometrics(
    _: ParentAuthDep,
    learning_conn: LearningConnDep,
    biometrics_conn: BiometricsConnDep,
    vision_port: VisionPortDep,
) -> dict[str, Any]:
    """Delete all face embeddings & expression prototypes, VACUUM, clear RAM & scrub telemetry."""
    return parent_service.wipe_all_biometrics(
        learning_conn, biometrics_conn, vision_port
    )


@router.get("/calibration-frame/{device_id}")
def get_calibration_frame(
    device_id: str,
    _: ParentAuthDep,
    learning_conn: LearningConnDep,
    vision_port: VisionPortDep,
) -> Response:
    """Return latest RAM-only annotated JPEG frame only while calibration_mode is active."""
    try:
        frame = parent_service.get_calibration_frame_bytes(
            learning_conn, vision_port, device_id=device_id
        )
    except ParentServiceError as exc:
        raise _raise_http(exc) from exc

    return Response(
        content=frame,
        media_type="image/jpeg",
        headers={"Cache-Control": "private, no-store"},
    )


@router.get("/export")
def export_report(
    _: ParentAuthDep,
    learning_conn: LearningConnDep,
    content_loader: ContentLoaderDep,
    format: Annotated[Literal["json", "csv"], Query()] = "json",
    lang: Annotated[str | None, Query()] = None,
) -> Response:
    """Download redacted learning report (JSON or CSV), excluding secrets and biometrics."""
    body_text, media_type, ext = parent_service.build_export_payload(
        learning_conn,
        content_loader,
        export_format=format,
        lang=lang,
    )
    return Response(
        content=body_text,
        media_type=media_type,
        headers={
            "Content-Disposition": f'attachment; filename="meow_quest_report.{ext}"',
            "Cache-Control": "private, no-store",
        },
    )
