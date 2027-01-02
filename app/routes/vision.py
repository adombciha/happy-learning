"""Vision attention frame route (M1 NullVisionPort fallback / M2 VisionManager)."""

from __future__ import annotations

import json
import sqlite3
import time
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query

from app.routes.deps import BinaryBodyDep, LearningConnDep, SessionDep, VisionPortDep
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


@router.post("/frame", response_model=VisionFrameResponse)
def post_vision_frame(
    session: SessionDep,
    raw_bytes: BinaryBodyDep,
    learning_conn: LearningConnDep,
    vision_port: VisionPortDep,
    game_phase: Annotated[str, Query()] = "ENCOUNTER",
    last_touch_age_sec: Annotated[float, Query(ge=0.0)] = 999.0,
) -> VisionFrameResponse:
    """Ingest a <= 100 KB binary attention frame and delegate to VisionPort."""
    try:
        decode_and_validate_image(raw_bytes)
    except AvatarError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc

    now = int(time.time())
    cal_active = _is_calibration_active(learning_conn, now)

    return vision_port.evaluate_attention(
        session_id=str(session["session_id"]),
        device_id=str(session["device_id"]),
        raw_bytes=raw_bytes,
        game_phase=game_phase,
        last_touch_age_sec=last_touch_age_sec,
        baseline_yaw=session.get("baseline_yaw"),
        baseline_pitch=session.get("baseline_pitch"),
        calibration_active=cal_active,
    )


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
