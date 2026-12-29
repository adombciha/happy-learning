"""Encounter start and attempt routes."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from app.routes.deps import (
    ContentLoaderDep,
    LearningConnDep,
    SessionDep,
    SettingsDep,
)
from app.schemas import (
    EncounterAttemptRequest,
    EncounterAttemptResponse,
    EncounterStartRequest,
    EncounterStartResponse,
)
from app.services.encounter_service import EncounterError, start_stage, submit_attempt

router = APIRouter(prefix="/api/v1/encounters", tags=["encounters"])


@router.post("/start", response_model=EncounterStartResponse)
def encounter_start(
    body: EncounterStartRequest,
    session: SessionDep,
    learning_conn: LearningConnDep,
    content_loader: ContentLoaderDep,
) -> EncounterStartResponse:
    """Start a stage encounter, enforcing TWILIGHT/locked blocks and Shuffle-Bag selection."""
    try:
        return start_stage(
            learning_conn,
            content_loader,
            profile_id=str(session["profile_id"]),
            stage_id=body.stage_id,
            pack_version=str(session["content_pack_version"]),
            resume=body.resume,
        )
    except EncounterError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.post("/attempt", response_model=EncounterAttemptResponse)
def encounter_attempt(
    body: EncounterAttemptRequest,
    session: SessionDep,
    learning_conn: LearningConnDep,
    content_loader: ContentLoaderDep,
    settings: SettingsDep,
) -> EncounterAttemptResponse:
    """Submit a Two-Lock math or micro-comic attempt with idempotent receipt replay."""
    try:
        return submit_attempt(
            learning_conn,
            content_loader,
            session=session,
            req=body,
            backup_dir=settings.backup_dir,
        )
    except EncounterError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
