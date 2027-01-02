"""Twin profile listing, static avatar streaming, and equipment update routes."""

from __future__ import annotations

import json
import time

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from app.routes.deps import (
    AuthServiceDep,
    ContentLoaderDep,
    DeviceDep,
    DeviceOrParentDep,
    LearningConnDep,
    SessionDep,
    SettingsDep,
)
from app.schemas import (
    AvatarAnchor,
    EquipmentUpdateRequest,
    EquipmentUpdateResponse,
    OutfitSaveRequest,
    OutfitSlot,
    PartnerUpdateRequest,
    PartnerUpdateResponse,
    ProfilesResponse,
    ProfileStatus,
    ProfileSummary,
    SecretBaseState,
    SecretBaseUpdateRequest,
)
from app.services.avatar_service import (
    AvatarError,
    normalize_characters_map,
    update_profile_partner,
)
from app.services.encounter_service import (
    EncounterError,
    update_equipment,
    visible_avatar_parts,
)
from app.services.profile_service import resolve_effective_display_prefs
from app.services.quota_service import QuotaError, compute_rest_remaining_sec, ensure_today_ledger
from app.services.reward_service import (
    RewardError,
    save_profile_outfit,
    save_secret_base,
)

router = APIRouter(prefix="/api/v1/profiles", tags=["profiles"])


@router.get("", response_model=ProfilesResponse)
def list_profiles(
    device: DeviceDep,
    learning_conn: LearningConnDep,
    content_loader: ContentLoaderDep,
    auth_service: AuthServiceDep,
    settings: SettingsDep,
) -> ProfilesResponse:
    """Return active profiles with availability, cooldown, equipped parts, and display prefs."""
    now = int(time.time())
    auth_service.expire_stale_sessions(learning_conn, now_ts=now)

    rows = learning_conn.execute(
        """
        SELECT * FROM profiles
        WHERE is_active = 1
        ORDER BY sort_order ASC, created_at ASC, profile_id ASC;
        """
    ).fetchall()
    current_device_id = str(device["device_id"])
    visible_parts = visible_avatar_parts(content_loader)

    summaries: list[ProfileSummary] = []
    for row in rows:
        pid = str(row["profile_id"])
        ledger, _ = ensure_today_ledger(learning_conn, pid, now_ts=now)
        ledger_status = str(ledger["status"])
        rest_sec = compute_rest_remaining_sec(ledger, now)

        active_sess = learning_conn.execute(
            """
            SELECT device_id FROM sessions
            WHERE profile_id = ? AND status = 'active' AND lease_expires_at > ?
            LIMIT 1;
            """,
            (pid, now),
        ).fetchone()

        prof_status: ProfileStatus
        if ledger_status == "daily_locked":
            prof_status = "daily_locked"
        elif ledger_status in {"turn_cooldown", "single_rest"} and rest_sec > 0:
            prof_status = ledger_status  # type: ignore[assignment]
        elif active_sess is not None:
            if str(active_sess["device_id"]) == current_device_id:
                prof_status = "active_same_device"
            else:
                prof_status = "active_other_device"
            rest_sec = 0
        else:
            prof_status = "available"
            rest_sec = 0

        avatar_file = settings.avatar_dir / f"{pid}.webp"
        has_avatar = bool(row["avatar_photo_path"]) and avatar_file.is_file()

        avatar_anchor: AvatarAnchor | None = None
        if row["avatar_anchor_json"]:
            try:
                avatar_anchor = AvatarAnchor.model_validate_json(str(row["avatar_anchor_json"]))
            except Exception:
                avatar_anchor = None

        raw_unlocked = json.loads(row["unlocked_parts_json"])
        raw_equipped = json.loads(row["equipped_parts_json"])
        filtered_unlocked = [p for p in raw_unlocked if p in visible_parts]
        filtered_equipped = {
            layer: part_id
            for layer, part_id in raw_equipped.items()
            if part_id in visible_parts
        }

        display_prefs = resolve_effective_display_prefs(learning_conn, row)
        summaries.append(
            ProfileSummary(
                profile_id=pid,
                display_name=str(row["display_name"]),
                theme_color=str(row["theme_color"]),
                partner_id=str(row["partner_id"]),
                avatar_style=row["avatar_style"],
                avatar_url=f"/api/v1/profiles/{pid}/avatar" if has_avatar else None,
                avatar_anchor=avatar_anchor,
                status=prof_status,
                rest_remaining_sec=rest_sec,
                unlocked_parts=filtered_unlocked,
                equipped_parts=filtered_equipped,
                show_zhuyin=bool(display_prefs["show_zhuyin"]),
                zh_speech_mode=display_prefs["zh_speech_mode"],
                ui_language=display_prefs["ui_language"],
                voice_locale=display_prefs["voice_locale"],
            )
        )

    return ProfilesResponse(profiles=summaries)


@router.get("/{profile_id}/avatar")
def get_profile_avatar(
    profile_id: str,
    _: DeviceOrParentDep,
    learning_conn: LearningConnDep,
    settings: SettingsDep,
) -> FileResponse:
    """Stream static profile avatar WebP with private, no-store cache headers."""
    row = learning_conn.execute(
        "SELECT avatar_photo_path FROM profiles WHERE profile_id = ?;",
        (profile_id,),
    ).fetchone()
    if row is None or not row["avatar_photo_path"]:
        raise HTTPException(status_code=404, detail="Avatar not found.")

    avatar_path = settings.avatar_dir / f"{profile_id}.webp"
    if not avatar_path.is_file():
        raise HTTPException(status_code=404, detail="Avatar file missing on disk.")

    return FileResponse(
        path=avatar_path,
        media_type="image/webp",
        headers={"Cache-Control": "private, no-store"},
    )


@router.put("/{profile_id}/equipment", response_model=EquipmentUpdateResponse)
def put_profile_equipment(
    profile_id: str,
    body: EquipmentUpdateRequest,
    session: SessionDep,
    learning_conn: LearningConnDep,
    content_loader: ContentLoaderDep,
) -> EquipmentUpdateResponse:
    """Update equipped paper-doll parts with strict IDOR, unlock, layer, and locker checks."""
    try:
        return update_equipment(
            learning_conn,
            content_loader,
            session=session,
            target_profile_id=profile_id,
            req=body,
        )
    except (EncounterError, QuotaError) as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.put("/{profile_id}/partner", response_model=PartnerUpdateResponse)
def put_profile_partner(
    profile_id: str,
    body: PartnerUpdateRequest,
    session: SessionDep,
    learning_conn: LearningConnDep,
    content_loader: ContentLoaderDep,
) -> PartnerUpdateResponse:
    """Switch the active twin's paper-doll animal partner with strict IDOR enforcement."""
    if str(session["profile_id"]) != profile_id:
        raise HTTPException(status_code=403, detail="Cannot modify another twin's partner.")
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


@router.put("/{profile_id}/outfits/{slot_index}", response_model=OutfitSlot)
def put_profile_outfit(
    profile_id: str,
    slot_index: int,
    body: OutfitSaveRequest,
    session: SessionDep,
    learning_conn: LearningConnDep,
    content_loader: ContentLoaderDep,
) -> OutfitSlot:
    """Save a 1-tap favorite outfit preset (slots 1..3) with IDOR and locker checks."""
    try:
        return save_profile_outfit(
            learning_conn,
            content_loader,
            session=session,
            target_profile_id=profile_id,
            slot_index=slot_index,
            req=body,
        )
    except (RewardError, QuotaError) as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.put("/{profile_id}/secret-base", response_model=SecretBaseState)
def put_profile_secret_base(
    profile_id: str,
    body: SecretBaseUpdateRequest,
    session: SessionDep,
    learning_conn: LearningConnDep,
    content_loader: ContentLoaderDep,
) -> SecretBaseState:
    """Persist the 5-slot Secret Base scene with IDOR, locker, and layer allowlist checks."""
    try:
        return save_secret_base(
            learning_conn,
            content_loader,
            session=session,
            target_profile_id=profile_id,
            req=body,
        )
    except (RewardError, QuotaError) as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
