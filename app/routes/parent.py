"""Parent authentication, settings, overview diagnostics, enroll, avatar, and export."""

from __future__ import annotations

import json
import secrets
import sqlite3
import time
from pathlib import Path
from typing import Annotated, Any, Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException, Query, Request, Response
from pydantic import ValidationError

from app.config import CALIBRATION_TTL_MAX_SEC
from app.db.connection import transaction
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
from app.services.auth_service import AuthError
from app.services.avatar_service import (
    AvatarError,
    decode_and_validate_image,
    delete_avatar,
    normalize_characters_map,
    process_and_save_avatar,
    update_profile_partner,
)
from app.services.content_loader import validate_ivs_text_against_manifest
from app.services.preflight import check_vision_availability, evaluate_preflight
from app.services.profile_service import (
    ProfileError,
    archive_profile,
    create_profile,
    decode_locale_override_columns,
    get_language_registry,
    get_voice_registry,
    language_from_legacy_zhuyin,
    legacy_speech_from_voice,
    legacy_zhuyin_from_language,
    list_archived_profiles,
    load_locales_manifest,
    update_profile,
    validate_ui_language,
    validate_voice_locale,
    voice_from_legacy_speech,
)
from app.services.quota_service import (
    QuotaError,
    apply_unlock_today,
    build_quota_snapshot,
    ensure_today_ledger,
)
from app.services.reward_service import build_parent_mission_summary, load_rewards_copy
from app.services.telemetry_service import (
    compute_chapter_progress,
    compute_twin_diagnostics,
    export_redacted_report,
    scrub_face_scan_audit_telemetry,
)
from app.services.vision_port import NullVisionPort, VisionPort

router = APIRouter(prefix="/api/v1/parent", tags=["parent"])


def _read_all_safe_settings(conn: sqlite3.Connection) -> dict[str, Any]:
    rows = conn.execute("SELECT key, value_json FROM parent_settings;").fetchall()
    out: dict[str, Any] = {}
    pin_configured = False
    for row in rows:
        key = str(row["key"])
        try:
            val = json.loads(row["value_json"])
        except (ValueError, TypeError):
            val = row["value_json"]
        if key == "pin_hash_scrypt":
            pin_configured = bool(isinstance(val, dict) and val.get("hash"))
            continue
        out[key] = val

    now = int(time.time())
    cal_until = int(out.get("calibration_mode_until_ts", 0) or 0)
    out["calibration_mode_active"] = cal_until > now
    out["pin_configured"] = pin_configured
    out["sfx_enabled"] = bool(out.get("sfx_enabled", True))
    manifest = load_locales_manifest()
    if "ui_language" not in out or out["ui_language"] not in get_language_registry(manifest):
        out["ui_language"] = language_from_legacy_zhuyin(
            bool(out.get("show_zhuyin", True)), manifest
        )
    if "voice_locale" not in out or out["voice_locale"] not in get_voice_registry(manifest):
        out["voice_locale"] = voice_from_legacy_speech(
            str(out.get("zh_speech_mode", "off")), manifest
        )
    return out


def _upsert_setting(conn: sqlite3.Connection, key: str, value: Any) -> None:
    conn.execute(
        """
        INSERT INTO parent_settings (key, value_json) VALUES (?, ?)
        ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json;
        """,
        (key, json.dumps(value)),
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
    """Return adjustable parent_settings excluding pin_hash_scrypt."""
    return ParentSettingsResponse(settings=_read_all_safe_settings(learning_conn))


@router.post("/settings", response_model=ParentSettingsResponse)
def update_parent_settings(
    body: ParentSettingsUpdate,
    request: Request,
    _: ParentAuthDep,
    learning_conn: LearningConnDep,
    settings: SettingsDep,
) -> ParentSettingsResponse:
    """Partially update parent_settings, vision toggle, calibration mode, or unlock_today."""
    now = int(time.time())

    if body.timezone is not None:
        try:
            ZoneInfo(body.timezone)
        except Exception as exc:
            raise HTTPException(
                status_code=400, detail=f"Invalid timezone: {body.timezone}"
            ) from exc

    # Handle vision_enabled toggle with strict M1/M2 guard
    if body.vision_enabled is True:
        avail = check_vision_availability(settings)
        if not avail["vision_ready"]:
            raise HTTPException(
                status_code=400,
                detail=(
                    "Cannot enable vision_enabled=true: missing [vision] packages "
                    f"({avail['missing_packages']}) or models ({avail['missing_models']})."
                ),
            )
        current_vp: VisionPort = request.app.state.vision_port
        if isinstance(current_vp, NullVisionPort):
            try:
                from app.vision.manager import VisionManager

                mgr = VisionManager(settings)
                status = mgr.health_status()
                if not status.get("vision_ready", False):
                    mgr.shutdown()
                    raise HTTPException(
                        status_code=503,
                        detail="Vision supervisor failed readiness check.",
                    )
                request.app.state.vision_port = mgr
            except HTTPException:
                raise
            except Exception as exc:
                raise HTTPException(
                    status_code=503,
                    detail=f"Failed to start VisionManager: {exc}",
                ) from exc
        settings.vision_enabled = True
    elif body.vision_enabled is False:
        current_vp = request.app.state.vision_port
        if not isinstance(current_vp, NullVisionPort):
            current_vp.shutdown()
            request.app.state.vision_port = NullVisionPort()
        settings.vision_enabled = False

    if body.unlock_today is not None:
        try:
            apply_unlock_today(learning_conn, body.unlock_today, now_ts=now)
        except QuotaError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc

    updates: dict[str, Any] = {}
    for field_name in (
        "vision_enabled",
        "turn_soft_cap_seconds",
        "turn_cooldown_seconds",
        "single_child_rest_seconds",
        "daily_active_quota_seconds",
        "daily_wall_cap_seconds",
        "timezone",
        "sface_top1_threshold",
        "sface_margin_threshold",
        "telemetry_ttl_days",
        "sfx_enabled",
    ):
        val = getattr(body, field_name)
        if val is not None:
            updates[field_name] = val

    manifest = load_locales_manifest()
    fields_set = body.model_fields_set
    has_ui_lang = "ui_language" in fields_set and body.ui_language is not None
    has_zhuyin = "show_zhuyin" in fields_set and body.show_zhuyin is not None
    has_voice = "voice_locale" in fields_set and body.voice_locale is not None
    has_speech = "zh_speech_mode" in fields_set and body.zh_speech_mode is not None

    if has_ui_lang:
        try:
            valid_lang = validate_ui_language(str(body.ui_language))
        except ProfileError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
        updates["ui_language"] = valid_lang
        if not has_zhuyin:
            updates["show_zhuyin"] = legacy_zhuyin_from_language(valid_lang, manifest)
    if has_zhuyin:
        updates["show_zhuyin"] = bool(body.show_zhuyin)
        if not has_ui_lang:
            updates["ui_language"] = language_from_legacy_zhuyin(
                bool(body.show_zhuyin), manifest
            )

    if has_voice:
        try:
            valid_voice = validate_voice_locale(str(body.voice_locale))
        except ProfileError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
        updates["voice_locale"] = valid_voice
        if not has_speech:
            updates["zh_speech_mode"] = legacy_speech_from_voice(valid_voice, manifest)
    if has_speech:
        updates["zh_speech_mode"] = body.zh_speech_mode
        if not has_voice:
            updates["voice_locale"] = voice_from_legacy_speech(
                str(body.zh_speech_mode), manifest
            )

    if body.calibration_mode is True:
        updates["calibration_mode_until_ts"] = now + CALIBRATION_TTL_MAX_SEC
    elif body.calibration_mode is False:
        updates["calibration_mode_until_ts"] = 0
        request.app.state.vision_port.clear_calibration()

    if updates:
        with transaction(learning_conn):
            for k, v in updates.items():
                _upsert_setting(learning_conn, k, v)

    return ParentSettingsResponse(settings=_read_all_safe_settings(learning_conn))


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
    now = int(time.time())
    expr_counts_by_profile: dict[str, dict[str, int]] = {}
    try:
        for erow in biometrics_conn.execute(
            "SELECT profile_id, label, COUNT(*) AS cnt FROM expression_prototypes "
            "GROUP BY profile_id, label;"
        ).fetchall():
            bucket = expr_counts_by_profile.setdefault(str(erow["profile_id"]), {})
            bucket[str(erow["label"])] = int(erow["cnt"])
    except sqlite3.Error:
        expr_counts_by_profile = {}

    stage_titles_map: dict[str, str] = {}
    stage_titles_en_map: dict[str, str] = {}
    stage_i18n_map: dict[str, dict[str, Any]] = {}
    if content_loader.active_pack is not None:
        for stg in content_loader.active_pack.curriculum.stages:
            stage_titles_map[stg.stage_id] = stg.title_zh
            if stg.title_en:
                stage_titles_en_map[stg.stage_id] = stg.title_en
            if stg.i18n:
                stage_i18n_map[stg.stage_id] = stg.i18n
    profiles = learning_conn.execute(
        """
        SELECT profile_id, display_name, theme_color, partner_id,
               avatar_photo_path, avatar_style, avatar_anchor_json,
               is_active, sort_order, show_zhuyin, zh_speech_mode,
               ui_language, voice_locale
        FROM profiles
        WHERE is_active = 1
        ORDER BY sort_order ASC, created_at ASC, profile_id ASC;
        """
    ).fetchall()

    engine = getattr(vision_port, "engine", None)
    twins = []
    for prof in profiles:
        pid = str(prof["profile_id"])
        ledger, cfg = ensure_today_ledger(learning_conn, pid, now_ts=now)
        quota_snap = build_quota_snapshot(ledger, cfg, now_ts=now)
        quota_dict = {
            "local_date": ledger["local_date"],
            "turn_index": int(ledger["turn_index"]),
            "active_seconds_used": int(ledger["active_seconds_used"]),
            "wall_seconds_used": int(ledger["wall_seconds_used"]),
            "turn_active_seconds": int(ledger["turn_active_seconds"]),
            "active_remaining_sec": quota_snap.active_remaining_sec,
            "turn_remaining_sec": quota_snap.turn_remaining_sec,
            "wall_remaining_sec": quota_snap.wall_remaining_sec,
            "status": ledger["status"],
            "rest_remaining_sec": quota_snap.rest_remaining_sec,
            "locker_visits_this_turn": quota_snap.locker_visits_this_turn,
        }

        live_att: dict[str, Any] | None = None
        active_sess = learning_conn.execute(
            """
            SELECT session_id FROM sessions
            WHERE profile_id = ? AND status = 'active' AND lease_expires_at > ?
            LIMIT 1;
            """,
            (pid, now),
        ).fetchone()
        if (
            active_sess is not None
            and engine is not None
            and hasattr(engine, "get_session_summary")
        ):
            summary = engine.get_session_summary(str(active_sess["session_id"]))
            live_att = {
                "attention_score": summary.get("score", 100.0),
                "state_counts": summary.get("breakdown", {}),
            }

        avatar_file = settings.avatar_dir / f"{pid}.webp"
        has_avatar = bool(prof["avatar_photo_path"]) and avatar_file.is_file()
        avatar_anchor: AvatarAnchor | None = None
        if prof["avatar_anchor_json"]:
            try:
                avatar_anchor = AvatarAnchor.model_validate_json(str(prof["avatar_anchor_json"]))
            except Exception:
                avatar_anchor = None

        ui_lang_ovr, voice_ovr, zhuyin_ovr, speech_ovr = decode_locale_override_columns(prof)
        daily_missions_summary = build_parent_mission_summary(
            learning_conn, content_loader, pid, now_ts=now
        )
        twins.append(
            compute_twin_diagnostics(
                learning_conn,
                profile_id=pid,
                display_name=str(prof["display_name"]),
                quota_dict=quota_dict,
                live_attention=live_att,
                chapter_progress=compute_chapter_progress(
                    learning_conn, content_loader.active_pack, pid
                ),
                partner_id=str(prof["partner_id"] or "patrol_blue"),
                avatar_style=prof["avatar_style"] or "default_partner",
                avatar_url=f"/api/v1/profiles/{pid}/avatar" if has_avatar else None,
                avatar_anchor=avatar_anchor,
                theme_color=str(prof["theme_color"] or "#3B82F6"),
                is_active=bool(int(prof["is_active"])),
                sort_order=int(prof["sort_order"]),
                show_zhuyin_override=zhuyin_ovr,
                zh_speech_mode_override=speech_ovr,
                ui_language_override=ui_lang_ovr,
                voice_locale_override=voice_ovr,
                expression_calibrated_counts=expr_counts_by_profile.get(pid, {}),
                stage_titles_by_id=stage_titles_map,
                stage_titles_en_by_id=stage_titles_en_map,
                stage_i18n_by_id=stage_i18n_map,
                daily_missions_summary=daily_missions_summary,
            )
        )

    preflight = evaluate_preflight(settings)
    vp_health = vision_port.health_status()
    safe_settings = _read_all_safe_settings(learning_conn)
    cal_until = int(safe_settings.get("calibration_mode_until_ts", 0) or 0)

    backups: list[Path] = []
    if settings.backup_dir.is_dir():
        backups = sorted(settings.backup_dir.glob("learning_*.db"))

    pack = content_loader.active_pack
    audio_files = pack.audio_manifest.get("files", {}) if pack else {}
    zh_audio_files = pack.audio_manifest.get("zh_files", {}) if pack else {}

    system_health = {
        "core_ready": bool(preflight["core_ready"]),
        "vision_ready": bool(preflight["vision_ready"] and vp_health.get("vision_ready", False)),
        "vision_enabled": bool(settings.vision_enabled),
        "active_pack_version": pack.pack_version if pack else None,
        "font_source": pack.manifest.font_source if pack else None,
        "ivs_verified": pack.manifest.ivs_verified if pack else False,
        "tls_cert_days_remaining": preflight["tls_cert_days_remaining"],
        "backup_count": len(backups),
        "last_backup_file": backups[-1].name if backups else None,
        "calibration_mode_active": cal_until > now,
        "calibration_remaining_sec": max(0, cal_until - now),
        "audio_assets_count": len(audio_files) if isinstance(audio_files, dict) else 0,
        "zh_audio_assets_count": len(zh_audio_files) if isinstance(zh_audio_files, dict) else 0,
    }

    return ParentOverviewResponse(
        twins=twins,
        system_health=system_health,
        available_partners=normalize_characters_map(content_loader.world.characters),
        archived_profiles=list_archived_profiles(learning_conn),
        rewards_copy=load_rewards_copy(content_loader),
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
    pack = content_loader.active_pack
    strings: list[dict[str, Any]] = []
    stages_summary: list[dict[str, Any]] = []

    base_cp = set(pack.manifest.base_codepoints) if pack is not None else set()
    ivs_pairs = set(pack.manifest.ivs_pairs) if pack is not None else set()

    def _add_string(source: str, label: str, plain: str, ivs: str) -> None:
        ivs_ok = (
            len(validate_ivs_text_against_manifest(ivs, base_cp, ivs_pairs)) == 0
            if pack is not None
            else False
        )
        strings.append(
            {
                "source": source,
                "label": label,
                "plain": plain,
                "ivs": ivs,
                "ivs_ok": ivs_ok,
            }
        )

    def _append_cue_zh(source: str, label: str, cue: Any) -> None:
        if not isinstance(cue, dict):
            return
        zh = cue.get("transcript", {}).get("zh_tw", {})
        if isinstance(zh, dict) and zh.get("ivs"):
            _add_string(
                source,
                label,
                str(zh.get("plain", "")),
                str(zh.get("ivs", "")),
            )

    if pack is not None:
        for ch in sorted(pack.curriculum.chapters, key=lambda c: c.chapter_index):
            _add_string(
                f"chapter:{ch.chapter_index}",
                f"Ch{ch.chapter_index} Title",
                ch.title_zh,
                ch.title_ivs,
            )

        for stage in sorted(pack.curriculum.stages, key=lambda s: s.order):
            stages_summary.append(
                {
                    "stage_id": stage.stage_id,
                    "order": stage.order,
                    "title_zh": stage.title_zh,
                    "title_ivs": stage.title_ivs,
                    "stage_track": stage.stage_track,
                }
            )
            _add_string(
                f"stage:{stage.stage_id}",
                f"S{stage.order} Title",
                stage.title_zh,
                stage.title_ivs,
            )
            for slot in stage.slots:
                pool = pack.pools_by_id.get(slot.pool_ref)
                if pool is None:
                    continue
                for v in pool.variants:
                    vid = str(v.get("variant_id", ""))
                    for idx, panel in enumerate(v.get("story_panels", [])):
                        if isinstance(panel, dict):
                            _append_cue_zh(
                                f"{vid}:panel_{idx}",
                                f"{slot.slot_id} panel",
                                panel.get("cue"),
                            )
                    payload = v.get("payload")
                    if isinstance(payload, dict):
                        _append_cue_zh(
                            f"{vid}:prompt_cue",
                            f"{slot.slot_id} prompt",
                            payload.get("prompt_cue"),
                        )
                        _append_cue_zh(
                            f"{vid}:question_cue",
                            f"{slot.slot_id} question",
                            payload.get("question_cue"),
                        )
                        _append_cue_zh(
                            f"{vid}:closure_cue",
                            f"{slot.slot_id} closure",
                            payload.get("closure_cue"),
                        )
                        for sl_idx, sl_ivs in enumerate(payload.get("story_lines_ivs", [])):
                            sl_zh_list = payload.get("story_lines_zh", [])
                            if sl_ivs:
                                _add_string(
                                    f"{vid}:story_{sl_idx}",
                                    f"{slot.slot_id} story",
                                    str(sl_zh_list[sl_idx]) if sl_idx < len(sl_zh_list) else "",
                                    str(sl_ivs),
                                )
                        if payload.get("question_ivs"):
                            _add_string(
                                f"{vid}:question_ivs",
                                f"{slot.slot_id} question",
                                str(payload.get("question_zh", "")),
                                str(payload.get("question_ivs", "")),
                            )
                        if payload.get("evidence_ivs"):
                            _add_string(
                                f"{vid}:evidence_ivs",
                                f"{slot.slot_id} evidence",
                                str(payload.get("evidence_zh", "")),
                                str(payload.get("evidence_ivs", "")),
                            )
                        for b_idx, blk in enumerate(payload.get("blocks", [])):
                            if isinstance(blk, dict) and blk.get("label_ivs"):
                                _add_string(
                                    f"{vid}:blk_{b_idx}",
                                    f"{slot.slot_id} block",
                                    str(blk.get("label_zh", "")),
                                    str(blk.get("label_ivs", "")),
                                )
                        for ab_idx, ablk in enumerate(payload.get("anchor_blocks", [])):
                            if isinstance(ablk, dict) and ablk.get("label_ivs"):
                                _add_string(
                                    f"{vid}:ablk_{ab_idx}",
                                    f"{slot.slot_id} anchor",
                                    str(ablk.get("label_zh", "")),
                                    str(ablk.get("label_ivs", "")),
                                )
                        for a_idx, aopt in enumerate(payload.get("action_options", [])):
                            if isinstance(aopt, dict) and aopt.get("label_ivs"):
                                _add_string(
                                    f"{vid}:act_{a_idx}",
                                    f"{slot.slot_id} action",
                                    str(aopt.get("label_zh", "")),
                                    str(aopt.get("label_ivs", "")),
                                )
                        for o_idx, opt in enumerate(payload.get("options", [])):
                            if isinstance(opt, dict) and opt.get("label_ivs"):
                                _add_string(
                                    f"{vid}:opt_{o_idx}",
                                    f"{slot.slot_id} option",
                                    str(opt.get("label_zh", "")),
                                    str(opt.get("label_ivs", "")),
                                )
                        for ob_idx, ob_cue in enumerate(payload.get("onboarding_cues", [])):
                            _append_cue_zh(
                                f"{vid}:onboarding_{ob_idx}",
                                f"{slot.slot_id} onboarding",
                                ob_cue,
                            )
                        for rc_idx, rc in enumerate(payload.get("rule_check_templates", [])):
                            if not isinstance(rc, dict):
                                continue
                            _append_cue_zh(
                                f"{vid}:rule_check_{rc_idx}",
                                f"{slot.slot_id} rule_check",
                                rc.get("prompt_cue"),
                            )
                            for opt_idx, opt in enumerate(rc.get("options", [])):
                                if isinstance(opt, dict) and (
                                    opt.get("label_ivs") or opt.get("zh_ivs")
                                ):
                                    _add_string(
                                        f"{vid}:rule_check_{rc_idx}_opt_{opt_idx}",
                                        f"{slot.slot_id} rule_check_opt",
                                        str(
                                            opt.get("label_zh")
                                            or opt.get("zh_tw")
                                            or opt.get("label", "")
                                        ),
                                        str(opt.get("label_ivs") or opt.get("zh_ivs", "")),
                                    )
                        for opt_idx, opt in enumerate(payload.get("options", [])):
                            if isinstance(opt, dict) and (
                                opt.get("label_ivs") or opt.get("zh_ivs")
                            ):
                                _add_string(
                                    f"{vid}:opt_{opt_idx}",
                                    f"{slot.slot_id} option",
                                    str(
                                        opt.get("label_zh")
                                        or opt.get("zh_tw")
                                        or opt.get("label", "")
                                    ),
                                    str(opt.get("label_ivs") or opt.get("zh_ivs", "")),
                                )

        for rule_id, entry in sorted(pack.rule_feedback_catalog.items()):
            if isinstance(entry, dict):
                _append_cue_zh(
                    f"rule_catalog:{rule_id}",
                    f"Rule {rule_id}",
                    entry.get("cue"),
                )

    world = content_loader.world
    watchlist_path = Path("content_src/dict/polyphone_watchlist.json")
    watchlist: Any = []
    if watchlist_path.is_file():
        try:
            raw_wl = json.loads(watchlist_path.read_text(encoding="utf-8"))
            watchlist = raw_wl.get("watchlist", raw_wl) if isinstance(raw_wl, dict) else raw_wl
        except Exception:
            watchlist = []

    return {
        "pack_version": pack.pack_version if pack else None,
        "font_file": pack.manifest.font_file if pack else None,
        "font_href": pack.font_href if pack else "",
        "font_source": pack.manifest.font_source if pack else None,
        "ivs_verified": pack.manifest.ivs_verified if pack else False,
        "stages": stages_summary,
        "strings": strings,
        "watchlist": watchlist,
        "names_overrides": {
            **world.names_overrides.model_dump(),
            "fallback_warnings": world.fallback_warnings,
        },
    }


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
    prof = learning_conn.execute(
        "SELECT profile_id FROM profiles WHERE profile_id = ?;",
        (profile_id,),
    ).fetchone()
    if prof is None:
        raise HTTPException(status_code=404, detail=f"Profile '{profile_id}' not found.")

    try:
        decode_and_validate_image(raw_bytes)
    except AvatarError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc

    if isinstance(vision_port, NullVisionPort):
        avail = check_vision_availability(settings)
        if not avail["vision_ready"]:
            raise HTTPException(
                status_code=400,
                detail="Vision enrollment requires [vision] packages and models.",
            )
        raise HTTPException(
            status_code=503,
            detail="Vision subsystem is disabled; enable vision_enabled first.",
        )

    try:
        embedding_blob = vision_port.enroll_face(
            profile_id, raw_bytes, lighting_tag=lighting_tag, reset=reset
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"Enrollment failed: {exc}") from exc

    if len(embedding_blob) != 512:
        raise HTTPException(status_code=500, detail="Invalid embedding size returned.")

    now = int(time.time())
    emb_id = f"emb_{secrets.token_hex(8)}"

    with transaction(biometrics_conn):
        if reset:
            biometrics_conn.execute(
                "DELETE FROM face_embeddings WHERE profile_id = ?;",
                (profile_id,),
            )
        biometrics_conn.execute(
            """
            INSERT INTO face_embeddings (
                embedding_id, profile_id, vector_blob_512b, lighting_tag, created_at
            ) VALUES (?, ?, ?, ?, ?);
            """,
            (emb_id, profile_id, embedding_blob, lighting_tag, now),
        )
        total = int(
            biometrics_conn.execute(
                "SELECT COUNT(*) FROM face_embeddings WHERE profile_id = ?;",
                (profile_id,),
            ).fetchone()[0]
        )

    return EnrollResponse(
        profile_id=profile_id,
        embedding_id=emb_id,
        total_embeddings=total,
        lighting_tag=lighting_tag,
    )


def _expression_counts_for_profile(
    biometrics_conn: sqlite3.Connection, profile_id: str
) -> dict[str, int]:
    rows = biometrics_conn.execute(
        "SELECT label, COUNT(*) AS cnt FROM expression_prototypes "
        "WHERE profile_id = ? GROUP BY label;",
        (profile_id,),
    ).fetchall()
    return {str(r["label"]): int(r["cnt"]) for r in rows}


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
    prof = learning_conn.execute(
        "SELECT profile_id FROM profiles WHERE profile_id = ?;",
        (profile_id,),
    ).fetchone()
    if prof is None:
        raise HTTPException(status_code=404, detail=f"Profile '{profile_id}' not found.")

    try:
        decode_and_validate_image(raw_bytes)
    except AvatarError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc

    if isinstance(vision_port, NullVisionPort):
        avail = check_vision_availability(settings)
        if not avail["vision_ready"]:
            raise HTTPException(
                status_code=400,
                detail="Expression calibration requires [vision] packages and models.",
            )
        raise HTTPException(
            status_code=503,
            detail="Vision subsystem is disabled; enable vision_enabled first.",
        )

    try:
        vector_blob = vision_port.extract_expression_vector(raw_bytes)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=503, detail=f"Expression calibration failed: {exc}"
        ) from exc

    if len(vector_blob) != 208:
        raise HTTPException(status_code=500, detail="Invalid blendshape vector size returned.")

    now = int(time.time())
    sample_id = f"exp_{secrets.token_hex(8)}"
    with transaction(biometrics_conn):
        if reset:
            biometrics_conn.execute(
                "DELETE FROM expression_prototypes WHERE profile_id = ? AND label = ?;",
                (profile_id, label),
            )
        biometrics_conn.execute(
            """
            INSERT INTO expression_prototypes (
                sample_id, profile_id, label, vector_blob_208b, created_at
            ) VALUES (?, ?, ?, ?, ?);
            """,
            (sample_id, profile_id, label, vector_blob, now),
        )
    counts = _expression_counts_for_profile(biometrics_conn, profile_id)
    return ExpressionEnrollResponse(
        profile_id=profile_id,
        sample_id=sample_id,
        label=label,
        label_count=int(counts.get(label, 0)),
        counts_by_label=counts,
    )


@router.delete("/expressions/{profile_id}")
def delete_expression_samples(
    profile_id: str,
    _: ParentAuthDep,
    biometrics_conn: BiometricsConnDep,
    label: Annotated[CalibratableExpressionLabel | None, Query()] = None,
) -> dict[str, Any]:
    """Delete personalized expression prototype vectors for a profile (optionally one label)."""
    with transaction(biometrics_conn):
        if label is not None:
            biometrics_conn.execute(
                "DELETE FROM expression_prototypes WHERE profile_id = ? AND label = ?;",
                (profile_id, label),
            )
        else:
            biometrics_conn.execute(
                "DELETE FROM expression_prototypes WHERE profile_id = ?;",
                (profile_id,),
            )
    biometrics_conn.execute("PRAGMA wal_checkpoint(TRUNCATE);")
    biometrics_conn.execute("VACUUM;")
    return {
        "deleted": True,
        "profile_id": profile_id,
        "remaining_counts": _expression_counts_for_profile(biometrics_conn, profile_id),
    }


@router.post("/avatar/auto-anchor", response_model=AvatarAutoAnchorResponse)
def auto_anchor_avatar(
    _: ParentAuthDep,
    raw_bytes: BinaryBodyDep,
    vision_port: VisionPortDep,
) -> AvatarAutoAnchorResponse:
    """Detect face landmarks locally via YuNet and return suggested paper-doll anchor."""
    try:
        decode_and_validate_image(raw_bytes)
    except AvatarError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc

    detected: AvatarAnchor | None = None
    try:
        detected = vision_port.detect_avatar_anchor(raw_bytes)
    except Exception:
        detected = None

    return AvatarAutoAnchorResponse(
        detected=detected is not None,
        anchor=(
            detected
            if detected is not None
            else AvatarAnchor(cx=0.50, cy=0.48, scale=1.0, rot_deg=0.0)
        ),
    )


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
    with transaction(biometrics_conn):
        biometrics_conn.execute("DELETE FROM face_embeddings;")
        biometrics_conn.execute("DELETE FROM expression_prototypes;")

    biometrics_conn.execute("PRAGMA wal_checkpoint(TRUNCATE);")
    biometrics_conn.execute("VACUUM;")

    vision_port.clear_calibration()
    scrubbed = scrub_face_scan_audit_telemetry(learning_conn)

    return {"deleted": True, "scrubbed_telemetry_rows": scrubbed}


@router.get("/calibration-frame/{device_id}")
def get_calibration_frame(
    device_id: str,
    _: ParentAuthDep,
    learning_conn: LearningConnDep,
    vision_port: VisionPortDep,
) -> Response:
    """Return latest RAM-only annotated JPEG frame only while calibration_mode is active."""
    now = int(time.time())
    safe_settings = _read_all_safe_settings(learning_conn)
    if int(safe_settings.get("calibration_mode_until_ts", 0) or 0) <= now:
        raise HTTPException(status_code=403, detail="Calibration mode is not active.")

    frame = vision_port.get_calibration_frame(device_id)
    if not frame:
        raise HTTPException(status_code=404, detail="No calibration frame available.")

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
    stage_titles_map: dict[str, str] = {}
    stage_titles_en_map: dict[str, str] = {}
    if content_loader.active_pack is not None:
        for stg in content_loader.active_pack.curriculum.stages:
            stage_titles_map[stg.stage_id] = stg.title_zh
            if stg.title_en:
                stage_titles_en_map[stg.stage_id] = stg.title_en

    active_lang = lang or str(_read_all_safe_settings(learning_conn).get("ui_language", ""))
    lang_meta = get_language_registry(load_locales_manifest()).get(active_lang)
    prefer_en = bool(lang_meta and lang_meta.get("hide_zh_hints"))

    body_text, media_type = export_redacted_report(
        learning_conn,
        export_format=format,
        stage_titles_by_id=stage_titles_map or None,
        stage_titles_en_by_id=stage_titles_en_map or None,
        locale=active_lang or None,
        prefer_en=prefer_en,
    )
    ext = "csv" if format == "csv" else "json"
    return Response(
        content=body_text,
        media_type=media_type,
        headers={
            "Content-Disposition": f'attachment; filename="meow_quest_report.{ext}"',
            "Cache-Control": "private, no-store",
        },
    )
