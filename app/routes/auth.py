"""Device pairing and face-scan authentication routes."""

from __future__ import annotations

import json
import sqlite3

from fastapi import APIRouter, HTTPException, Request, Response

from app.config import SFACE_MARGIN, SFACE_TOP1
from app.routes.deps import (
    AuthServiceDep,
    BinaryBodyDep,
    BiometricsConnDep,
    DeviceDep,
    LearningConnDep,
    SettingsDep,
    VisionPortDep,
    is_secure_cookie,
)
from app.schemas import FaceScanResponse, PairDeviceRequest, PairDeviceResponse
from app.services.auth_service import AuthError
from app.services.avatar_service import AvatarError, decode_and_validate_image

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


def _load_sface_thresholds(conn: sqlite3.Connection) -> tuple[float, float]:
    top1 = SFACE_TOP1
    margin = SFACE_MARGIN
    for key, is_top1 in (("sface_top1_threshold", True), ("sface_margin_threshold", False)):
        row = conn.execute(
            "SELECT value_json FROM parent_settings WHERE key = ?;",
            (key,),
        ).fetchone()
        if row is not None:
            try:
                val = float(json.loads(row["value_json"]))
                if is_top1:
                    top1 = val
                else:
                    margin = val
            except (ValueError, TypeError):
                pass
    return top1, margin


def _load_enrolled_embeddings(
    biometrics_conn: sqlite3.Connection,
    active_profile_ids: set[str] | None = None,
) -> dict[str, list[bytes]]:
    rows = biometrics_conn.execute(
        "SELECT profile_id, vector_blob_512b FROM face_embeddings;"
    ).fetchall()
    grouped: dict[str, list[bytes]] = {}
    for row in rows:
        pid = str(row["profile_id"])
        if active_profile_ids is not None and pid not in active_profile_ids:
            continue
        blob = row["vector_blob_512b"]
        if isinstance(blob, (bytes, bytearray)) and len(blob) == 512:
            grouped.setdefault(pid, []).append(bytes(blob))
    return grouped


@router.post("/pair-device", response_model=PairDeviceResponse)
def pair_device(
    body: PairDeviceRequest,
    request: Request,
    response: Response,
    learning_conn: LearningConnDep,
    auth_service: AuthServiceDep,
    settings: SettingsDep,
) -> PairDeviceResponse:
    """Consume a one-time 6-digit pair code and set device_token HttpOnly cookie."""
    try:
        device_id, raw_token = auth_service.pair_device(
            learning_conn,
            body.pair_code,
            body.ua_family,
        )
    except AuthError as exc:
        raise HTTPException(
            status_code=exc.status_code, detail=exc.detail, headers=exc.headers
        ) from exc

    response.set_cookie(
        key="device_token",
        value=raw_token,
        httponly=True,
        samesite="lax",
        secure=is_secure_cookie(request, settings),
        path="/",
        max_age=365 * 86400,
    )
    return PairDeviceResponse(
        device_id=device_id,
        paired=True,
        ua_family=body.ua_family.strip()[:128] or "unknown",
    )


@router.post("/face-scan", response_model=FaceScanResponse)
def face_scan(
    device: DeviceDep,
    raw_bytes: BinaryBodyDep,
    learning_conn: LearningConnDep,
    biometrics_conn: BiometricsConnDep,
    vision_port: VisionPortDep,
) -> FaceScanResponse:
    """Evaluate raw binary face scan frame against enrolled embeddings via VisionPort."""
    try:
        decode_and_validate_image(raw_bytes)
    except AvatarError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc

    top1_thresh, margin_thresh = _load_sface_thresholds(learning_conn)
    active_rows = learning_conn.execute(
        "SELECT profile_id FROM profiles WHERE is_active = 1;"
    ).fetchall()
    active_ids = {str(r["profile_id"]) for r in active_rows}
    enrolled = _load_enrolled_embeddings(biometrics_conn, active_profile_ids=active_ids)

    return vision_port.scan_face(
        device_id=str(device["device_id"]),
        raw_bytes=raw_bytes,
        embeddings_by_profile=enrolled,
        sface_top1=top1_thresh,
        sface_margin=margin_thresh,
    )
