"""Telemetry ingestion, 60-day TTL purge, diagnostics, biometric scrub, and redacted export."""

from __future__ import annotations

import contextlib
import csv
import io
import json
import secrets
import sqlite3
import statistics
import time
from typing import Any

from app.config import LOCK2_LATENCY_CAP_SEC, TELEMETRY_TTL_DAYS
from app.db.connection import purge_expired_records, transaction
from app.schemas import (
    AvatarAnchor,
    AvatarStyle,
    ChapterDiagnostics,
    ExpressionDiagnostics,
    ParentDailyMissionSummary,
    ReasoningDiagnostics,
    StageExpressionHotspot,
    StageProgressSummary,
    TelemetryEventIn,
    TwinDiagnostics,
    ZhSpeechOverride,
    ZhuyinOverride,
)
from app.services.content_loader import (
    DEFAULT_CHAPTER_TITLES,
    DEFAULT_CHAPTER_TITLES_EN,
    LoadedPack,
)
from app.services.settings_service import export_redacted_settings

CHAPTER_TITLES: dict[int, str] = DEFAULT_CHAPTER_TITLES
CHAPTER_TITLES_EN: dict[int, str] = DEFAULT_CHAPTER_TITLES_EN

_FACE_AUDIT_ALLOWED_KEYS = (
    "decision",
    "top1_cosine",
    "margin",
    "faces_count",
    "luma",
    "matched_profile_id",
)


def _sanitize_payload(event_type: str, payload: dict[str, Any]) -> dict[str, Any]:
    if event_type == "face_scan_audit":
        return {
            "decision": payload.get("decision", "unavailable"),
            "top1_cosine": payload.get("top1_cosine"),
            "margin": payload.get("margin"),
            "faces_count": int(payload.get("faces_count", 0) or 0),
            "luma": float(payload.get("luma", 0.0) or 0.0),
            "matched_profile_id": payload.get("matched_profile_id"),
        }
    return payload


def ingest_telemetry_batch(
    conn: sqlite3.Connection,
    *,
    device_id: str,
    session_id: str | None,
    content_version: str,
    events: list[TelemetryEventIn],
    default_profile_id: str | None = None,
) -> int:
    """Persist validated telemetry events idempotently into telemetry_events."""
    if not events:
        return 0

    accepted = 0
    with transaction(conn):
        for ev in events:
            clean_payload = _sanitize_payload(ev.event_type, ev.payload)
            profile_id = ev.profile_id if ev.profile_id is not None else default_profile_id
            cur = conn.execute(
                """
                INSERT OR IGNORE INTO telemetry_events (
                    event_uuid, ts_ms, profile_id, device_id, session_id,
                    content_version, stage_id, slot_id, variant_id,
                    event_type, payload_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    ev.event_uuid,
                    int(ev.ts_ms),
                    profile_id,
                    device_id,
                    session_id,
                    content_version,
                    ev.stage_id,
                    ev.slot_id,
                    ev.variant_id,
                    ev.event_type,
                    json.dumps(clean_payload),
                ),
            )
            accepted += cur.rowcount
    return accepted


def record_expression_reaction(
    conn: sqlite3.Connection,
    *,
    profile_id: str,
    device_id: str,
    session_id: str,
    content_version: str,
    stage_id: str | None,
    slot_id: str | None,
    variant_id: str | None,
    label: str,
    confidence: float,
    question_age_sec: float | None = None,
    ts_ms: int | None = None,
) -> None:
    """Persist a single parent-only expression_reaction telemetry event."""
    payload = {
        "label": label,
        "confidence": round(float(confidence), 4),
        "question_age_sec": (
            round(float(question_age_sec), 2) if question_age_sec is not None else None
        ),
    }
    resolved_ts_ms = int(ts_ms if ts_ms is not None else time.time() * 1000)
    with transaction(conn):
        conn.execute(
            """
            INSERT OR IGNORE INTO telemetry_events (
                event_uuid, ts_ms, profile_id, device_id, session_id,
                content_version, stage_id, slot_id, variant_id,
                event_type, payload_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'expression_reaction', ?);
            """,
            (
                f"expr_{secrets.token_hex(12)}",
                resolved_ts_ms,
                profile_id,
                device_id,
                session_id,
                content_version,
                stage_id,
                slot_id,
                variant_id,
                json.dumps(payload),
            ),
        )


def purge_old_telemetry(
    conn: sqlite3.Connection,
    ttl_days: int = TELEMETRY_TTL_DAYS,
    now_ts: int | None = None,
) -> int:
    """Purge telemetry_events older than ttl_days."""
    del_tel, _ = purge_expired_records(conn, telemetry_ttl_days=ttl_days, now_ts=now_ts)
    return del_tel


def scrub_face_scan_audit_telemetry(conn: sqlite3.Connection) -> int:
    """Scrub face_scan_audit and expression_reaction rows when biometrics are wiped."""
    rows = conn.execute(
        "SELECT event_uuid, event_type, payload_json FROM telemetry_events "
        "WHERE event_type IN ('face_scan_audit', 'expression_reaction');"
    ).fetchall()
    if not rows:
        return 0

    updated = 0
    with transaction(conn):
        for row in rows:
            try:
                payload = json.loads(row["payload_json"])
            except (ValueError, TypeError):
                payload = {}
            if not isinstance(payload, dict):
                payload = {}
            if str(row["event_type"]) == "expression_reaction":
                scrubbed: dict[str, Any] = {"scrubbed": True}
            else:
                scrubbed = {
                    "decision": payload.get("decision", "unavailable"),
                    "top1_cosine": None,
                    "margin": None,
                    "faces_count": payload.get("faces_count", 0),
                    "luma": payload.get("luma", 0.0),
                    "matched_profile_id": None,
                    "scrubbed": True,
                }
            conn.execute(
                """
                UPDATE telemetry_events
                SET profile_id = NULL, payload_json = ?
                WHERE event_uuid = ?;
                """,
                (json.dumps(scrubbed), row["event_uuid"]),
            )
            updated += 1
    return updated


def compute_chapter_progress(
    conn: sqlite3.Connection,
    pack: LoadedPack | None,
    profile_id: str,
) -> list[ChapterDiagnostics]:
    """Compute chapter stage progress summaries dynamically from pack.curriculum.chapters."""
    if pack is not None and pack.curriculum.chapters:
        chapter_defs = sorted(pack.curriculum.chapters, key=lambda c: c.chapter_index)
        chapter_indices = [c.chapter_index for c in chapter_defs]
        chapter_titles = {c.chapter_index: c.title_zh for c in chapter_defs}
        chapter_titles_en = {
            c.chapter_index: c.title_en or CHAPTER_TITLES_EN.get(c.chapter_index)
            for c in chapter_defs
        }
        chapter_i18n = {c.chapter_index: c.i18n for c in chapter_defs}
    else:
        chapter_indices = list(range(1, 11))
        chapter_titles = dict(CHAPTER_TITLES)
        chapter_titles_en = dict(CHAPTER_TITLES_EN)
        chapter_i18n = {}

    stages_by_chapter: dict[int, list[StageProgressSummary]] = {
        ch: [] for ch in chapter_indices
    }

    if pack is not None:
        rows = conn.execute(
            "SELECT * FROM stage_progress WHERE profile_id = ?;",
            (profile_id,),
        ).fetchall()
        progress_map: dict[str, dict[str, Any]] = {str(r["stage_id"]): dict(r) for r in rows}

        min_ch = chapter_indices[0]
        max_ch = chapter_indices[-1]
        for stage in sorted(pack.curriculum.stages, key=lambda s: s.order):
            row = progress_map.get(stage.stage_id)
            if row is not None:
                status = str(row["status"])
                stars = int(row["stars"])
                independent_rate = float(row["independent_rate"])
            else:
                if stage.unlock_after_stage_id is None:
                    status = "available"
                else:
                    prereq = progress_map.get(stage.unlock_after_stage_id)
                    status = (
                        "available" if (prereq and prereq["status"] == "cleared") else "locked"
                    )
                stars = 0
                independent_rate = 0.0

            if stage.chapter is not None and stage.chapter in stages_by_chapter:
                ch_idx = stage.chapter
            else:
                ch_idx = min(max_ch, max(min_ch, (stage.order - 1) // 5 + 1))
                if ch_idx not in stages_by_chapter:
                    ch_idx = max_ch

            stages_by_chapter[ch_idx].append(
                StageProgressSummary(
                    stage_id=stage.stage_id,
                    order=stage.order,
                    title_zh=stage.title_zh,
                    title_en=stage.title_en,
                    status=status,  # type: ignore[arg-type]
                    stars=max(0, min(3, stars)),
                    independent_rate=max(0.0, min(1.0, round(independent_rate, 4))),
                    stage_track=stage.stage_track,
                    i18n=stage.i18n,
                )
            )

    chapters: list[ChapterDiagnostics] = []
    for ch_idx in chapter_indices:
        ch_stages = stages_by_chapter[ch_idx]
        total = len(ch_stages)
        cleared = sum(1 for s in ch_stages if s.status == "cleared")
        stars_earned = sum(s.stars for s in ch_stages)
        stars_max = total * 3
        mean_rate = (
            round(sum(s.independent_rate for s in ch_stages) / total, 4) if total > 0 else 0.0
        )
        chapters.append(
            ChapterDiagnostics(
                chapter_index=ch_idx,
                title_zh=chapter_titles[ch_idx],
                title_en=chapter_titles_en.get(ch_idx),
                stages_total=total,
                stages_cleared=cleared,
                stars_earned=stars_earned,
                stars_max=stars_max,
                mean_independent_rate=mean_rate,
                stages=ch_stages,
                i18n=chapter_i18n.get(ch_idx),
            )
        )
    return chapters


def compute_twin_diagnostics(
    conn: sqlite3.Connection,
    *,
    profile_id: str,
    display_name: str,
    quota_dict: dict[str, Any],
    live_attention: dict[str, Any] | None = None,
    chapter_progress: list[ChapterDiagnostics] | None = None,
    partner_id: str = "patrol_blue",
    avatar_style: AvatarStyle = "default_partner",
    avatar_url: str | None = None,
    avatar_anchor: AvatarAnchor | None = None,
    theme_color: str = "#3B82F6",
    is_active: bool = True,
    sort_order: int = 0,
    show_zhuyin_override: ZhuyinOverride = "inherit",
    zh_speech_mode_override: ZhSpeechOverride = "inherit",
    ui_language_override: str = "inherit",
    voice_locale_override: str = "inherit",
    expression_calibrated_counts: dict[str, int] | None = None,
    stage_titles_by_id: dict[str, str] | None = None,
    stage_titles_en_by_id: dict[str, str] | None = None,
    stage_i18n_by_id: dict[str, dict[str, Any]] | None = None,
    daily_missions_summary: ParentDailyMissionSummary | None = None,
) -> TwinDiagnostics:
    """Compute per-twin diagnostic metrics cleanly isolated from sibling data."""
    rows = conn.execute(
        """
        SELECT ts_ms, event_type, stage_id, payload_json
        FROM telemetry_events
        WHERE profile_id = ?
        ORDER BY ts_ms ASC;
        """,
        (profile_id,),
    ).fetchall()

    lock1_first_total = 0
    lock1_first_correct = 0
    lock2_latencies: list[float] = []
    rapid_tap_count = 0
    position_bias_count = 0
    puzzle_violation_total = 0
    violation_by_rule: dict[str, int] = {}
    rule_check_total = 0
    rule_check_correct = 0
    loop_rescue_count = 0
    dead_end_count = 0
    expr_counts: dict[str, int] = {
        "FOCUSED": 0,
        "HAPPY": 0,
        "PUZZLED": 0,
        "DISCOURAGED": 0,
        "NEUTRAL": 0,
    }
    expr_by_stage: dict[str, dict[str, int]] = {}

    attention_scores: list[float] = []
    state_totals: dict[str, float] = {
        "ENGAGED": 0.0,
        "THINKING_DOWN": 0.0,
        "OFF_AXIS": 0.0,
        "AWAY": 0.0,
        "SIGNAL_LOST": 0.0,
    }

    for row in rows:
        etype = str(row["event_type"])
        try:
            payload = json.loads(row["payload_json"])
        except (ValueError, TypeError):
            payload = {}
        if not isinstance(payload, dict):
            payload = {}

        if etype == "attempt_lock1":
            is_first = payload.get("is_first_attempt", True)
            if bool(is_first):
                lock1_first_total += 1
                if bool(payload.get("is_correct", False)):
                    lock1_first_correct += 1
        elif etype == "attempt_lock2":
            raw_ms = payload.get("latency_ms")
            if raw_ms is not None:
                try:
                    sec = max(0.0, min(LOCK2_LATENCY_CAP_SEC, float(raw_ms) / 1000.0))
                    lock2_latencies.append(sec)
                except (ValueError, TypeError):
                    pass
        elif etype == "rapid_tap_burst":
            rapid_tap_count += 1
        elif etype == "position_bias":
            position_bias_count += 1
        elif etype == "puzzle_step_violation":
            puzzle_violation_total += 1
            rule_id = str(payload.get("rule_id") or "UNKNOWN")
            violation_by_rule[rule_id] = violation_by_rule.get(rule_id, 0) + 1
        elif etype == "puzzle_rule_check":
            rule_check_total += 1
            if bool(payload.get("is_correct", False)):
                rule_check_correct += 1
        elif etype == "puzzle_loop_rescue":
            if str(payload.get("kind", "loop_rescue")) == "dead_end":
                dead_end_count += 1
            else:
                loop_rescue_count += 1
        elif etype == "expression_reaction":
            lbl = str(payload.get("label", "NEUTRAL")).upper()
            if lbl not in expr_counts:
                lbl = "NEUTRAL"
            expr_counts[lbl] += 1
            sid = str(row["stage_id"] or "")
            if sid:
                st_bucket = expr_by_stage.setdefault(
                    sid, {"puzzled": 0, "discouraged": 0, "total": 0}
                )
                st_bucket["total"] += 1
                if lbl == "PUZZLED":
                    st_bucket["puzzled"] += 1
                elif lbl == "DISCOURAGED":
                    st_bucket["discouraged"] += 1
        elif etype == "attention_summary":
            if "score" in payload and payload["score"] is not None:
                with contextlib.suppress(ValueError, TypeError):
                    attention_scores.append(float(payload["score"]))
            counts = payload.get("state_counts")
            if isinstance(counts, dict):
                for state_name in state_totals:
                    val = counts.get(state_name)
                    if isinstance(val, (int, float)):
                        state_totals[state_name] += float(val)

    # Also gather face_scan_audit events linked by profile_id or matched_profile_id
    face_rows = conn.execute(
        """
        SELECT ts_ms, profile_id, payload_json
        FROM telemetry_events
        WHERE event_type = 'face_scan_audit'
        ORDER BY ts_ms ASC;
        """
    ).fetchall()
    decisions: dict[str, int] = {}
    top1_samples: list[float] = []
    margin_samples: list[float] = []
    total_scans = 0
    last_scan_ts_ms: int | None = None

    for frow in face_rows:
        try:
            fpayload = json.loads(frow["payload_json"])
        except (ValueError, TypeError):
            continue
        if not isinstance(fpayload, dict):
            continue
        matched_id = fpayload.get("matched_profile_id")
        if frow["profile_id"] != profile_id and matched_id != profile_id:
            continue
        total_scans += 1
        dec = str(fpayload.get("decision", "unavailable"))
        decisions[dec] = decisions.get(dec, 0) + 1
        t1 = fpayload.get("top1_cosine")
        mg = fpayload.get("margin")
        if isinstance(t1, (int, float)):
            top1_samples.append(round(float(t1), 4))
        if isinstance(mg, (int, float)):
            margin_samples.append(round(float(mg), 4))
        last_scan_ts_ms = int(frow["ts_ms"])

    if live_attention:
        if "attention_score" in live_attention and live_attention["attention_score"] is not None:
            attention_scores.append(float(live_attention["attention_score"]))
        live_counts = live_attention.get("state_counts")
        if isinstance(live_counts, dict):
            for state_name in state_totals:
                val = live_counts.get(state_name)
                if isinstance(val, (int, float)):
                    state_totals[state_name] += float(val)

    total_state_samples = sum(state_totals.values())
    if total_state_samples > 0:
        breakdown = {k: round(v / total_state_samples, 4) for k, v in state_totals.items()}
    else:
        breakdown = {k: 0.0 for k in state_totals}

    lock1_rate = round(lock1_first_correct / lock1_first_total, 4) if lock1_first_total > 0 else 0.0
    lock2_mean = round(statistics.mean(lock2_latencies), 2) if lock2_latencies else 0.0
    lock2_median = round(statistics.median(lock2_latencies), 2) if lock2_latencies else 0.0
    att_score = round(attention_scores[-1], 1) if attention_scores else 100.0

    face_audit = {
        "total_scans": total_scans,
        "decisions": decisions,
        "top1_cosine_samples": top1_samples[-50:],
        "margin_samples": margin_samples[-50:],
        "mean_top1_cosine": round(statistics.mean(top1_samples), 4) if top1_samples else 0.0,
        "mean_margin": round(statistics.mean(margin_samples), 4) if margin_samples else 0.0,
        "last_scan_ts_ms": last_scan_ts_ms,
    }

    reasoning_diag = ReasoningDiagnostics(
        total_violations=puzzle_violation_total,
        violation_by_rule=violation_by_rule,
        rule_check_total=rule_check_total,
        rule_check_first_try_correct=rule_check_correct,
        rule_check_accuracy=(
            round(rule_check_correct / rule_check_total, 4) if rule_check_total > 0 else 0.0
        ),
        loop_rescue_count=loop_rescue_count,
        dead_end_count=dead_end_count,
    )

    expr_total = sum(expr_counts.values())
    expr_dist = (
        {k: round(v / expr_total, 4) for k, v in expr_counts.items()}
        if expr_total > 0
        else {k: 0.0 for k in expr_counts}
    )
    titles_map = stage_titles_by_id or {}
    titles_en_map = stage_titles_en_by_id or {}
    i18n_map = stage_i18n_by_id or {}
    hotspots = [
        StageExpressionHotspot(
            stage_id=sid,
            title_zh=titles_map.get(sid, sid),
            title_en=titles_en_map.get(sid),
            puzzled_count=stats["puzzled"],
            discouraged_count=stats["discouraged"],
            total_samples=stats["total"],
            i18n=i18n_map.get(sid),
        )
        for sid, stats in expr_by_stage.items()
        if (stats["puzzled"] + stats["discouraged"]) > 0
    ]
    hotspots.sort(
        key=lambda h: (h.puzzled_count + h.discouraged_count, h.total_samples),
        reverse=True,
    )
    expression_diag = ExpressionDiagnostics(
        total_samples=expr_total,
        calibrated_counts=dict(expression_calibrated_counts or {}),
        distribution=expr_dist,
        top_challenging_stages=hotspots[:5],
    )

    return TwinDiagnostics(
        profile_id=profile_id,
        display_name=display_name,
        theme_color=theme_color,
        is_active=is_active,
        sort_order=sort_order,
        show_zhuyin_override=show_zhuyin_override,
        zh_speech_mode_override=zh_speech_mode_override,
        ui_language_override=ui_language_override,
        voice_locale_override=voice_locale_override,
        lock1_first_attempt_rate=lock1_rate,
        lock2_mean_sec=lock2_mean,
        lock2_median_sec=lock2_median,
        attention_score=att_score,
        attention_breakdown=breakdown,
        rapid_tap_burst_count=rapid_tap_count,
        position_bias_count=position_bias_count,
        face_scan_audit=face_audit,
        quota=quota_dict,
        chapter_progress=chapter_progress if chapter_progress is not None else [],
        reasoning_diagnostics=reasoning_diag,
        expression_diagnostics=expression_diag,
        partner_id=partner_id,
        avatar_style=avatar_style,
        avatar_url=avatar_url,
        avatar_anchor=avatar_anchor,
        daily_missions_summary=daily_missions_summary,
    )


def _pick_report_stage_title(
    stage_id: str,
    *,
    stage_titles_by_id: dict[str, str] | None,
    stage_titles_en_by_id: dict[str, str] | None,
    locale: str | None,
    prefer_en: bool = False,
) -> tuple[str | None, str | None, str]:
    t_zh = (stage_titles_by_id or {}).get(stage_id)
    t_en = (stage_titles_en_by_id or {}).get(stage_id)
    if prefer_en:
        resolved = t_en or t_zh or stage_id
    elif locale and t_zh and t_en:
        resolved = f"{t_zh} ({t_en})"
    else:
        resolved = t_zh or t_en or stage_id
    return t_zh, t_en, resolved


def export_redacted_report(
    conn: sqlite3.Connection,
    *,
    export_format: str = "json",
    now_ts: int | None = None,
    stage_titles_by_id: dict[str, str] | None = None,
    stage_titles_en_by_id: dict[str, str] | None = None,
    locale: str | None = None,
    prefer_en: bool = False,
) -> tuple[str, str]:
    """Export redacted learning report (JSON or CSV), excluding secrets and biometric vectors."""
    now = int(now_ts if now_ts is not None else time.time())

    profiles = [
        {
            "profile_id": r["profile_id"],
            "display_name": r["display_name"],
            "theme_color": r["theme_color"],
            "partner_id": r["partner_id"],
            "avatar_style": r["avatar_style"],
            "unlocked_parts": json.loads(r["unlocked_parts_json"]),
            "equipped_parts": json.loads(r["equipped_parts_json"]),
        }
        for r in conn.execute("SELECT * FROM profiles ORDER BY profile_id ASC;").fetchall()
    ]

    stage_progress: list[dict[str, Any]] = []
    for r in conn.execute(
        "SELECT profile_id, stage_id, status, stars, independent_rate, cleared_at, updated_at "
        "FROM stage_progress ORDER BY profile_id ASC, stage_id ASC;"
    ).fetchall():
        entry = dict(r)
        sid = str(entry["stage_id"])
        t_zh, t_en, resolved = _pick_report_stage_title(
            sid,
            stage_titles_by_id=stage_titles_by_id,
            stage_titles_en_by_id=stage_titles_en_by_id,
            locale=locale,
            prefer_en=prefer_en,
        )
        if t_zh is not None:
            entry["title_zh"] = t_zh
        if t_en is not None:
            entry["title_en"] = t_en
        if t_zh is not None or t_en is not None:
            entry["stage_title"] = resolved
        stage_progress.append(entry)

    daily_ledger = [
        dict(r)
        for r in conn.execute(
            "SELECT profile_id, local_date, turn_index, active_seconds_used, wall_seconds_used, "
            "turn_active_seconds, locker_visits_this_turn, status "
            "FROM daily_usage_ledger ORDER BY local_date DESC, profile_id ASC;"
        ).fetchall()
    ]

    telemetry_rows = [
        {
            "event_uuid": r["event_uuid"],
            "ts_ms": r["ts_ms"],
            "profile_id": r["profile_id"],
            "content_version": r["content_version"],
            "stage_id": r["stage_id"],
            "slot_id": r["slot_id"],
            "variant_id": r["variant_id"],
            "event_type": r["event_type"],
            "payload": json.loads(r["payload_json"]),
        }
        for r in conn.execute(
            "SELECT event_uuid, ts_ms, profile_id, content_version, stage_id, slot_id, "
            "variant_id, event_type, payload_json "
            "FROM telemetry_events ORDER BY ts_ms DESC LIMIT 5000;"
        ).fetchall()
    ]

    settings_rows = export_redacted_settings(conn)

    report: dict[str, Any] = {
        "exported_at": now,
        "redacted": True,
        "profiles": profiles,
        "stage_progress": stage_progress,
        "daily_usage_ledger": daily_ledger,
        "parent_settings": settings_rows,
        "telemetry_events": telemetry_rows,
    }
    if locale:
        report["locale"] = locale

    if export_format == "csv":
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(
            [
                "record_type",
                "profile_id",
                "date_or_stage",
                "status",
                "metric_1",
                "metric_2",
                "details",
            ]
        )
        for sp in stage_progress:
            detail_title = ""
            if "stage_title" in sp:
                detail_title = str(sp["stage_title"])
            writer.writerow(
                [
                    "stage_progress",
                    sp["profile_id"],
                    sp["stage_id"],
                    sp["status"],
                    sp["stars"],
                    sp["independent_rate"],
                    detail_title,
                ]
            )
        for dl in daily_ledger:
            writer.writerow(
                [
                    "daily_usage",
                    dl["profile_id"],
                    dl["local_date"],
                    dl["status"],
                    dl["active_seconds_used"],
                    dl["wall_seconds_used"],
                    f"turn={dl['turn_index']}",
                ]
            )
        for ev in telemetry_rows:
            writer.writerow(
                [
                    f"telemetry:{ev['event_type']}",
                    ev["profile_id"] or "",
                    ev["stage_id"] or "",
                    ev["content_version"],
                    ev["ts_ms"],
                    ev["variant_id"] or "",
                    json.dumps(ev["payload"], ensure_ascii=False),
                ]
            )
        return buf.getvalue(), "text/csv; charset=utf-8"

    return json.dumps(report, ensure_ascii=False, indent=2), "application/json; charset=utf-8"
