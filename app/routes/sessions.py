"""Session lifecycle, authoritative heartbeat billing, and gear locker routes."""

from __future__ import annotations

import json
import time
from typing import Any

from fastapi import APIRouter, HTTPException, Request, Response

from app.routes.deps import (
    AuthServiceDep,
    ContentLoaderDep,
    DeviceDep,
    LearningConnDep,
    SessionDep,
    SettingsDep,
    VisionPortDep,
    is_secure_cookie,
)
from app.schemas import (
    STATEFUL_PUZZLE_INTERACTION_TYPES,
    AttentionState,
    DailyGiftClaimResponse,
    HeartbeatRequest,
    HeartbeatResponse,
    LockerStatusResponse,
    SessionEndResponse,
    SessionStartRequest,
    SessionStartResponse,
    UIStatus,
)
from app.services.auth_service import AuthError
from app.services.encounter_service import (
    build_stage_manifest,
    load_checkpoint_with_fallback,
    visible_avatar_parts,
)
from app.services.profile_service import resolve_effective_display_prefs
from app.services.quota_service import (
    QuotaError,
    build_quota_snapshot,
    enter_gear_locker,
    exit_gear_locker,
    prepare_ledger_for_session_start,
    process_heartbeat,
)
from app.services.reward_service import (
    claim_daily_gift,
    ensure_daily_missions,
    get_profile_outfits,
    get_reward_meta_summary,
    get_secret_base,
    sync_star_milestones,
)

router = APIRouter(prefix="/api/v1/sessions", tags=["sessions"])


def _verify_session_path(session: dict[str, Any], path_session_id: str) -> None:
    if str(session["session_id"]) != path_session_id:
        raise HTTPException(
            status_code=403,
            detail="Session token does not match session_id in path.",
        )


@router.post("/start", response_model=SessionStartResponse)
def start_session(
    body: SessionStartRequest,
    request: Request,
    response: Response,
    device: DeviceDep,
    learning_conn: LearningConnDep,
    content_loader: ContentLoaderDep,
    auth_service: AuthServiceDep,
    settings: SettingsDep,
) -> SessionStartResponse:
    """Start a child play session, enforcing cooldowns, active lease, and pack pinning."""
    now = int(time.time())
    if content_loader.active_pack is None:
        raise HTTPException(status_code=503, detail="No active content pack loaded.")

    profile_row = learning_conn.execute(
        """
        SELECT profile_id, is_active, show_zhuyin, zh_speech_mode,
               ui_language, voice_locale
        FROM profiles WHERE profile_id = ?;
        """,
        (body.profile_id,),
    ).fetchone()
    if profile_row is None:
        raise HTTPException(status_code=404, detail=f"Profile '{body.profile_id}' not found.")
    if int(profile_row["is_active"]) == 0:
        raise HTTPException(status_code=409, detail=f"Profile '{body.profile_id}' is archived.")

    try:
        ledger, cfg = prepare_ledger_for_session_start(learning_conn, body.profile_id, now_ts=now)
    except QuotaError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc

    checkpoint = load_checkpoint_with_fallback(
        learning_conn, content_loader, body.profile_id, now_ts=now
    )
    pinned_version = (
        str(checkpoint["content_pack_version"])
        if checkpoint is not None
        else content_loader.active_pack.pack_version
    )
    try:
        pinned_pack = content_loader.get_pack(pinned_version)
    except Exception:
        pinned_pack = content_loader.active_pack
        pinned_version = pinned_pack.pack_version

    try:
        session_id, raw_session_token = auth_service.create_session(
            learning_conn,
            profile_id=body.profile_id,
            device_id=str(device["device_id"]),
            content_pack_version=pinned_version,
            baseline_yaw=body.baseline_yaw,
            baseline_pitch=body.baseline_pitch,
            now_ts=now,
        )
    except AuthError as exc:
        raise HTTPException(
            status_code=exc.status_code, detail=exc.detail, headers=exc.headers
        ) from exc

    response.set_cookie(
        key="session_token",
        value=raw_session_token,
        httponly=True,
        samesite="lax",
        secure=is_secure_cookie(request, settings),
        path="/",
    )

    is_stateful_checkpoint = False
    if checkpoint is not None:
        cp_stage = pinned_pack.get_stage(str(checkpoint["stage_id"]))
        active_itype = str(checkpoint.get("active_variant", {}).get("interaction_type", ""))
        is_stateful_checkpoint = (
            active_itype in STATEFUL_PUZZLE_INTERACTION_TYPES
            or (
                cp_stage is not None
                and any(
                    s.interaction_type in STATEFUL_PUZZLE_INTERACTION_TYPES
                    for s in cp_stage.slots
                )
            )
        )

    ui_phase: UIStatus = (
        "STAGE_MAP"
        if checkpoint is None or is_stateful_checkpoint
        else "ENCOUNTER"
    )
    stage_manifest = build_stage_manifest(learning_conn, pinned_pack, body.profile_id)
    world_manifest = content_loader.world.to_manifest_dict()
    visible_parts = visible_avatar_parts(content_loader)
    raw_parts = world_manifest.get("avatar_parts")
    if isinstance(raw_parts, dict):
        world_manifest["avatar_parts"] = {
            k: v for k, v in raw_parts.items() if k in visible_parts
        }
    elif isinstance(raw_parts, list):
        world_manifest["avatar_parts"] = [
            item
            for item in raw_parts
            if isinstance(item, dict) and item.get("part_id") in visible_parts
        ]

    total_stars, retroactive_star_unlocks = sync_star_milestones(
        learning_conn, content_loader, body.profile_id
    )
    daily_missions = ensure_daily_missions(
        learning_conn, content_loader, body.profile_id, now_ts=now
    )
    reward_meta = get_reward_meta_summary(learning_conn, body.profile_id)

    sfx_enabled = True
    sfx_row = learning_conn.execute(
        "SELECT value_json FROM parent_settings WHERE key = 'sfx_enabled';"
    ).fetchone()
    if sfx_row is not None:
        try:
            sfx_enabled = bool(json.loads(sfx_row["value_json"]))
        except (ValueError, TypeError):
            sfx_enabled = True

    quota = build_quota_snapshot(ledger, cfg, now_ts=now)
    display_prefs = resolve_effective_display_prefs(learning_conn, profile_row)
    outfits = get_profile_outfits(learning_conn, content_loader, body.profile_id)
    secret_base = get_secret_base(learning_conn, content_loader, body.profile_id)

    return SessionStartResponse(
        session_id=session_id,
        ui_phase=ui_phase,
        checkpoint=checkpoint,
        stage_manifest=stage_manifest,
        world_manifest=world_manifest,
        quota=quota,
        display_prefs=display_prefs,
        daily_missions=daily_missions,
        unclaimed_gift_count=int(reward_meta["unclaimed_gift_count"]),
        total_stars=total_stars,
        retroactive_star_unlocks=retroactive_star_unlocks,
        reward_days_completed=int(reward_meta["reward_days_completed"]),
        sfx_enabled=sfx_enabled,
        outfits=outfits,
        secret_base=secret_base,
    )


@router.post("/{session_id}/end", response_model=SessionEndResponse)
def end_session(
    session_id: str,
    response: Response,
    session: SessionDep,
    learning_conn: LearningConnDep,
    auth_service: AuthServiceDep,
    vision_port: VisionPortDep,
) -> SessionEndResponse:
    """Explicitly end an active session and release its lease."""
    _verify_session_path(session, session_id)
    auth_service.end_session(learning_conn, session_id)
    engine = getattr(vision_port, "engine", None)
    if engine is not None and hasattr(engine, "clear_session"):
        engine.clear_session(session_id)
    response.delete_cookie(key="session_token", path="/")
    return SessionEndResponse(session_id=session_id, status="ended")


@router.post("/{session_id}/heartbeat", response_model=HeartbeatResponse)
def heartbeat(
    session_id: str,
    body: HeartbeatRequest,
    session: SessionDep,
    learning_conn: LearningConnDep,
    vision_port: VisionPortDep,
    settings: SettingsDep,
) -> HeartbeatResponse:
    """Process server-authoritative active billing and deliver nudge_ready exclusively here."""
    _verify_session_path(session, session_id)

    attention_state: AttentionState = "SIGNAL_LOST"
    engine = getattr(vision_port, "engine", None)
    if engine is not None and hasattr(engine, "get_session_summary"):
        summary = engine.get_session_summary(session_id)
        last_state = summary.get("last_state")
        if last_state in {"ENGAGED", "THINKING_DOWN", "OFF_AXIS", "AWAY", "SIGNAL_LOST"}:
            attention_state = last_state

    nudge_ready = vision_port.consume_nudge(session_id)

    return process_heartbeat(
        learning_conn,
        session,
        last_touch_age_sec=body.last_touch_age_sec,
        client_state=body.client_state,
        attention_state=attention_state,
        nudge_ready=nudge_ready,
        backup_dir=settings.backup_dir,
    )


@router.post("/{session_id}/locker/enter", response_model=LockerStatusResponse)
def locker_enter(
    session_id: str,
    session: SessionDep,
    learning_conn: LearningConnDep,
) -> LockerStatusResponse:
    """Enter the gear locker (max 1 visit per turn, 60s timer)."""
    _verify_session_path(session, session_id)
    try:
        return enter_gear_locker(learning_conn, str(session["profile_id"]))
    except QuotaError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.post("/{session_id}/locker/exit", response_model=LockerStatusResponse)
def locker_exit(
    session_id: str,
    session: SessionDep,
    learning_conn: LearningConnDep,
) -> LockerStatusResponse:
    """Exit the gear locker and clear active timer."""
    _verify_session_path(session, session_id)
    return exit_gear_locker(learning_conn, str(session["profile_id"]))


@router.post("/{session_id}/daily-gift/claim", response_model=DailyGiftClaimResponse)
def daily_gift_claim(
    session_id: str,
    session: SessionDep,
    learning_conn: LearningConnDep,
    content_loader: ContentLoaderDep,
) -> DailyGiftClaimResponse:
    """Claim the oldest unclaimed daily gift box for the active session's profile."""
    _verify_session_path(session, session_id)
    return claim_daily_gift(
        learning_conn,
        content_loader,
        str(session["profile_id"]),
    )
