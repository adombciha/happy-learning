"""Telemetry batch ingestion route."""

from __future__ import annotations

from fastapi import APIRouter

from app.routes.deps import LearningConnDep, SessionDep
from app.schemas import TelemetryBatchRequest, TelemetryBatchResponse
from app.services.telemetry_service import ingest_telemetry_batch

router = APIRouter(prefix="/api/v1/telemetry", tags=["telemetry"])


@router.post("/batch", response_model=TelemetryBatchResponse)
def post_telemetry_batch(
    body: TelemetryBatchRequest,
    session: SessionDep,
    learning_conn: LearningConnDep,
) -> TelemetryBatchResponse:
    """Persist a batch of child learning/health telemetry events."""
    accepted = ingest_telemetry_batch(
        learning_conn,
        device_id=str(session["device_id"]),
        session_id=str(session["session_id"]),
        content_version=str(session["content_pack_version"]),
        events=body.events,
        default_profile_id=str(session["profile_id"]),
    )
    return TelemetryBatchResponse(accepted=accepted)
