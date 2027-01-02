"""Parent dashboard business operations: settings, overview, biometrics, calibration, export."""

from __future__ import annotations

import json
import secrets
import sqlite3
import time
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from app.config import CALIBRATION_TTL_MAX_SEC, Settings
from app.db.connection import transaction
from app.schemas import (
    AvatarAnchor,
    AvatarAutoAnchorResponse,
    CalibratableExpressionLabel,
    EnrollResponse,
    ExpressionEnrollResponse,
    ParentOverviewResponse,
    ParentSettingsUpdate,
)
from app.services.avatar_service import (
    AvatarError,
    decode_and_validate_image,
    normalize_characters_map,
)
from app.services.content_loader import ContentLoader, validate_ivs_text_against_manifest
from app.services.locale_service import (
    LocaleValidationError,
    decode_locale_override_columns,
    get_language_registry,
    load_locales_manifest,
    mirror_global_locale_updates,
)
from app.services.pack_walker import iter_pack_ivs_texts
from app.services.preflight import check_vision_availability, evaluate_preflight
from app.services.profile_service import list_archived_profiles
from app.services.quota_service import (
    QuotaError,
    apply_unlock_today,
    build_quota_snapshot,
    ensure_today_ledger,
)
from app.services.reward_service import build_parent_mission_summary, load_rewards_copy
from app.services.settings_service import (
    is_calibration_active,
    read_all_safe_settings,
    upsert_settings,
)
from app.services.telemetry_service import (
    compute_chapter_progress,
    compute_twin_diagnostics,
    export_redacted_report,
    scrub_face_scan_audit_telemetry,
)
from app.services.vision_port import NullVisionPort, VisionPort


class ParentServiceError(Exception):
    """Domain error for parent dashboard operations mapped to HTTP status codes."""

    def __init__(
        self,
        status_code: int,
        detail: str,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail
        self.headers = headers or {}


def update_parent_settings_and_vision(
    conn: sqlite3.Connection,
    body: ParentSettingsUpdate,
    *,
    settings: Settings,
    current_vision_port: VisionPort,
    now_ts: int | None = None,
) -> tuple[dict[str, Any], VisionPort]:
    """Validate and apply parent settings, VisionManager lifecycle, locale mirroring, and quotas."""
    now = int(now_ts if now_ts is not None else time.time())

    if body.timezone is not None:
        try:
            ZoneInfo(body.timezone)
        except Exception as exc:
            raise ParentServiceError(
                400, f"Invalid timezone: {body.timezone}"
            ) from exc

    next_vision_port: VisionPort = current_vision_port

    if body.vision_enabled is True:
        avail = check_vision_availability(settings)
        if not avail["vision_ready"]:
            raise ParentServiceError(
                400,
                (
                    "Cannot enable vision_enabled=true: missing [vision] packages "
                    f"({avail['missing_packages']}) or models ({avail['missing_models']})."
                ),
            )
        if isinstance(current_vision_port, NullVisionPort):
            try:
                from app.vision.manager import VisionManager

                mgr = VisionManager(settings)
                status = mgr.health_status()
                if not status.get("vision_ready", False):
                    mgr.shutdown()
                    raise ParentServiceError(
                        503, "Vision supervisor failed readiness check."
                    )
                next_vision_port = mgr
            except ParentServiceError:
                raise
            except Exception as exc:
                raise ParentServiceError(
                    503, f"Failed to start VisionManager: {exc}"
                ) from exc
        settings.vision_enabled = True
    elif body.vision_enabled is False:
        if not isinstance(current_vision_port, NullVisionPort):
            current_vision_port.shutdown()
            next_vision_port = NullVisionPort()
        settings.vision_enabled = False

    if body.unlock_today is not None:
        try:
            apply_unlock_today(conn, body.unlock_today, now_ts=now)
        except QuotaError as exc:
            raise ParentServiceError(exc.status_code, exc.detail) from exc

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
    try:
        updates.update(
            mirror_global_locale_updates(
                body.model_fields_set,
                ui_language=body.ui_language,
                show_zhuyin=body.show_zhuyin,
                voice_locale=body.voice_locale,
                zh_speech_mode=body.zh_speech_mode,
                manifest=manifest,
            )
        )
    except LocaleValidationError as exc:
        raise ParentServiceError(exc.status_code, exc.detail) from exc

    if body.calibration_mode is True:
        updates["calibration_mode_until_ts"] = now + CALIBRATION_TTL_MAX_SEC
    elif body.calibration_mode is False:
        updates["calibration_mode_until_ts"] = 0
        next_vision_port.clear_calibration()

    if updates:
        upsert_settings(conn, updates, commit=True)

    return read_all_safe_settings(conn, now_ts=now), next_vision_port


def build_parent_overview(
    learning_conn: sqlite3.Connection,
    biometrics_conn: sqlite3.Connection,
    content_loader: ContentLoader,
    vision_port: VisionPort,
    settings: Settings,
    *,
    now_ts: int | None = None,
) -> ParentOverviewResponse:
    """Build per-child isolated diagnostic metrics, archived profiles, and system health."""
    now = int(now_ts if now_ts is not None else time.time())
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
        if active_sess is not None:
            summary = vision_port.get_session_summary(str(active_sess["session_id"]))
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
    safe_settings = read_all_safe_settings(learning_conn, now_ts=now)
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


def get_font_audit_data(content_loader: ContentLoader) -> dict[str, Any]:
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

    if pack is not None:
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
        for ref in iter_pack_ivs_texts(pack, by_stage_slots=True):
            if ref.ivs:
                _add_string(ref.source, ref.label, ref.plain, ref.ivs)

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


def _require_vision_ready(vision_port: VisionPort, settings: Settings, msg: str) -> None:
    if isinstance(vision_port, NullVisionPort):
        avail = check_vision_availability(settings)
        if not avail["vision_ready"]:
            raise ParentServiceError(400, msg)
        raise ParentServiceError(
            503, "Vision subsystem is disabled; enable vision_enabled first."
        )


def enroll_face_embedding(
    learning_conn: sqlite3.Connection,
    biometrics_conn: sqlite3.Connection,
    vision_port: VisionPort,
    settings: Settings,
    *,
    profile_id: str,
    raw_bytes: bytes,
    lighting_tag: str = "normal",
    reset: bool = False,
    now_ts: int | None = None,
) -> EnrollResponse:
    """Extract and store a 512-byte SFace embedding in biometrics.db."""
    prof = learning_conn.execute(
        "SELECT profile_id FROM profiles WHERE profile_id = ?;",
        (profile_id,),
    ).fetchone()
    if prof is None:
        raise ParentServiceError(404, f"Profile '{profile_id}' not found.")

    try:
        decode_and_validate_image(raw_bytes)
    except AvatarError as exc:
        raise ParentServiceError(exc.status_code, exc.detail) from exc

    _require_vision_ready(
        vision_port,
        settings,
        "Vision enrollment requires [vision] packages and models.",
    )

    try:
        embedding_blob = vision_port.enroll_face(
            profile_id, raw_bytes, lighting_tag=lighting_tag, reset=reset
        )
    except ValueError as exc:
        raise ParentServiceError(400, str(exc)) from exc
    except Exception as exc:
        raise ParentServiceError(503, f"Enrollment failed: {exc}") from exc

    if len(embedding_blob) != 512:
        raise ParentServiceError(500, "Invalid embedding size returned.")

    now = int(now_ts if now_ts is not None else time.time())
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


def enroll_expression_sample(
    learning_conn: sqlite3.Connection,
    biometrics_conn: sqlite3.Connection,
    vision_port: VisionPort,
    settings: Settings,
    *,
    profile_id: str,
    raw_bytes: bytes,
    label: CalibratableExpressionLabel,
    reset: bool = False,
    now_ts: int | None = None,
) -> ExpressionEnrollResponse:
    """Extract and store a pure 208-byte 52-d blendshapes vector in biometrics.db."""
    prof = learning_conn.execute(
        "SELECT profile_id FROM profiles WHERE profile_id = ?;",
        (profile_id,),
    ).fetchone()
    if prof is None:
        raise ParentServiceError(404, f"Profile '{profile_id}' not found.")

    try:
        decode_and_validate_image(raw_bytes)
    except AvatarError as exc:
        raise ParentServiceError(exc.status_code, exc.detail) from exc

    _require_vision_ready(
        vision_port,
        settings,
        "Expression calibration requires [vision] packages and models.",
    )

    try:
        vector_blob = vision_port.extract_expression_vector(raw_bytes)
    except ValueError as exc:
        raise ParentServiceError(400, str(exc)) from exc
    except Exception as exc:
        raise ParentServiceError(
            503, f"Expression calibration failed: {exc}"
        ) from exc

    if len(vector_blob) != 208:
        raise ParentServiceError(500, "Invalid blendshape vector size returned.")

    now = int(now_ts if now_ts is not None else time.time())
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


def delete_expression_samples(
    biometrics_conn: sqlite3.Connection,
    *,
    profile_id: str,
    label: CalibratableExpressionLabel | None = None,
) -> dict[str, Any]:
    """Delete personalized expression prototype vectors for a profile."""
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


def auto_anchor_avatar(
    vision_port: VisionPort,
    raw_bytes: bytes,
) -> AvatarAutoAnchorResponse:
    """Detect face landmarks locally via VisionPort and return suggested paper-doll anchor."""
    try:
        decode_and_validate_image(raw_bytes)
    except AvatarError as exc:
        raise ParentServiceError(exc.status_code, exc.detail) from exc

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


def wipe_all_biometrics(
    learning_conn: sqlite3.Connection,
    biometrics_conn: sqlite3.Connection,
    vision_port: VisionPort,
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


def get_calibration_frame_bytes(
    learning_conn: sqlite3.Connection,
    vision_port: VisionPort,
    *,
    device_id: str,
    now_ts: int | None = None,
) -> bytes:
    """Return latest RAM-only annotated JPEG frame only while calibration_mode is active."""
    if not is_calibration_active(learning_conn, now_ts=now_ts):
        raise ParentServiceError(403, "Calibration mode is not active.")

    frame = vision_port.get_calibration_frame(device_id)
    if not frame:
        raise ParentServiceError(404, "No calibration frame available.")
    return frame


def build_export_payload(
    learning_conn: sqlite3.Connection,
    content_loader: ContentLoader,
    *,
    export_format: str = "json",
    lang: str | None = None,
) -> tuple[str, str, str]:
    """Build redacted learning report payload, media type, and file extension."""
    stage_titles_map: dict[str, str] = {}
    stage_titles_en_map: dict[str, str] = {}
    if content_loader.active_pack is not None:
        for stg in content_loader.active_pack.curriculum.stages:
            stage_titles_map[stg.stage_id] = stg.title_zh
            if stg.title_en:
                stage_titles_en_map[stg.stage_id] = stg.title_en

    active_lang = lang or str(read_all_safe_settings(learning_conn).get("ui_language", ""))
    lang_meta = get_language_registry(load_locales_manifest()).get(active_lang)
    prefer_en = bool(lang_meta and lang_meta.get("hide_zh_hints"))

    body_text, media_type = export_redacted_report(
        learning_conn,
        export_format=export_format,
        stage_titles_by_id=stage_titles_map or None,
        stage_titles_en_by_id=stage_titles_en_map or None,
        locale=active_lang or None,
        prefer_en=prefer_en,
    )
    ext = "csv" if export_format == "csv" else "json"
    return body_text, media_type, ext
