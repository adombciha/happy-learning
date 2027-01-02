"""Vision attention frame route (M1 NullVisionPort fallback / M2 VisionManager)."""

from __future__ import annotations

import sqlite3
import time
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query

from app.routes.deps import (
    BinaryBodyDep,
    BiometricsConnDep,
    LearningConnDep,
    SessionDep,
    VisionPortDep,
)
from app.schemas import BodyActionCode, VisionActionResponse, VisionFrameResponse
from app.services.avatar_service import AvatarError, decode_and_validate_image
from app.services.settings_service import is_calibration_active
from app.services.telemetry_service import record_expression_reaction

router = APIRouter(prefix="/api/v1/vision", tags=["vision"])


def _is_calibration_active(conn: sqlite3.Connection, now: int) -> bool:
    return is_calibration_active(conn, now)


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

    if game_phase.upper() == "ENCOUNTER":
        expr_event = vision_port.pop_expression_to_persist(session_id)
        if expr_event is not None:
            label, confidence, ev_variant_id = expr_event
            record_expression_reaction(
                learning_conn,
                profile_id=profile_id,
                device_id=str(session["device_id"]),
                session_id=session_id,
                content_version=str(session.get("content_pack_version") or ""),
                stage_id=stage_id,
                slot_id=slot_id,
                variant_id=ev_variant_id or variant_id,
                label=label,
                confidence=confidence,
                question_age_sec=question_age_sec,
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
