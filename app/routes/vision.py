"""Vision attention frame route (M1 NullVisionPort fallback / M2 VisionManager)."""

from __future__ import annotations

import json
import secrets
import sqlite3
import time
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query

from app.db.connection import transaction
from app.routes.deps import (
    BinaryBodyDep,
    BiometricsConnDep,
    LearningConnDep,
    SessionDep,
    VisionPortDep,
)
from app.schemas import BodyActionCode, VisionActionResponse, VisionFrameResponse
from app.services.avatar_service import AvatarError, decode_and_validate_image

router = APIRouter(prefix="/api/v1/vision", tags=["vision"])


def _is_calibration_active(conn: sqlite3.Connection, now: int) -> bool:
    row = conn.execute(
        "SELECT value_json FROM parent_settings WHERE key = 'calibration_mode_until_ts';"
    ).fetchone()
    if row is None:
        return False
    try:
        until = int(json.loads(row["value_json"]) or 0)
        return until > now
    except (ValueError, TypeError):
        return False


def _load_expression_prototypes(
    biometrics_conn: sqlite3.Connection,
    profile_id: str,
) -> dict[str, list[bytes]]:
    grouped: dict[str, list[bytes]] = {}
    try:
        rows = biometrics_conn.execute(
            "SELECT label, vector_blob_208b FROM expression_prototypes WHERE profile_id = ?;",
            (profile_id,),
        ).fetchall()
    except sqlite3.Error:
        return grouped
    for row in rows:
        blob = row["vector_blob_208b"]
        if isinstance(blob, (bytes, bytearray)) and len(blob) == 208:
            grouped.setdefault(str(row["label"]), []).append(bytes(blob))
    return grouped


@router.post("/frame", response_model=VisionFrameResponse)
def post_vision_frame(
    session: SessionDep,
    raw_bytes: BinaryBodyDep,
    learning_conn: LearningConnDep,
    biometrics_conn: BiometricsConnDep,
    vision_port: VisionPortDep,
    game_phase: Annotated[str, Query()] = "ENCOUNTER",
    last_touch_age_sec: Annotated[float, Query(ge=0.0)] = 999.0,
    stage_id: Annotated[str | None, Query()] = None,
    slot_id: Annotated[str | None, Query()] = None,
    variant_id: Annotated[str | None, Query()] = None,
    question_age_sec: Annotated[float | None, Query(ge=0.0)] = None,
) -> VisionFrameResponse:
    """Ingest a <= 100 KB binary attention frame and delegate to VisionPort."""
    try:
        decode_and_validate_image(raw_bytes)
    except AvatarError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc

    now = int(time.time())
    cal_active = _is_calibration_active(learning_conn, now)
    profile_id = str(session["profile_id"])
    session_id = str(session["session_id"])
    prototypes = (
        _load_expression_prototypes(biometrics_conn, profile_id)
        if game_phase.upper() == "ENCOUNTER"
        else None
    )

    resp = vision_port.evaluate_attention(
        session_id=session_id,
        device_id=str(session["device_id"]),
        raw_bytes=raw_bytes,
        game_phase=game_phase,
        last_touch_age_sec=last_touch_age_sec,
        baseline_yaw=session.get("baseline_yaw"),
        baseline_pitch=session.get("baseline_pitch"),
        calibration_active=cal_active,
        expression_prototypes=prototypes,
        variant_id=variant_id,
    )

    engine = getattr(vision_port, "engine", None)
    if (
        game_phase.upper() == "ENCOUNTER"
        and engine is not None
        and hasattr(engine, "pop_expression_to_persist")
    ):
        expr_event = engine.pop_expression_to_persist(session_id)
        if expr_event is not None:
            label, confidence, ev_variant_id = expr_event
            payload = {
                "label": label,
                "confidence": round(float(confidence), 4),
                "question_age_sec": (
                    round(float(question_age_sec), 2) if question_age_sec is not None else None
                ),
            }
            with transaction(learning_conn):
                learning_conn.execute(
                    """
                    INSERT OR IGNORE INTO telemetry_events (
                        event_uuid, ts_ms, profile_id, device_id, session_id,
                        content_version, stage_id, slot_id, variant_id,
                        event_type, payload_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'expression_reaction', ?);
                    """,
                    (
                        f"expr_{secrets.token_hex(12)}",
                        int(time.time() * 1000),
                        profile_id,
                        str(session["device_id"]),
                        session_id,
                        str(session.get("content_pack_version") or ""),
                        stage_id,
                        slot_id,
                        ev_variant_id or variant_id,
                        json.dumps(payload),
                    ),
                )
    return resp


@router.post("/action", response_model=VisionActionResponse)
def post_vision_action(
    session: SessionDep,
    raw_bytes: BinaryBodyDep,
    vision_port: VisionPortDep,
    expected_action: Annotated[BodyActionCode, Query()],
) -> VisionActionResponse:
    """Evaluate a <= 100 KB frame for face/head/hand comprehension actions."""
    try:
        decode_and_validate_image(raw_bytes)
    except AvatarError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc

    return vision_port.detect_body_action(
        session_id=str(session["session_id"]),
        device_id=str(session["device_id"]),
        raw_bytes=raw_bytes,
        expected_action=expected_action,
        baseline_yaw=session.get("baseline_yaw"),
        baseline_pitch=session.get("baseline_pitch"),
    )
