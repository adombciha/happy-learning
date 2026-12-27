"""Shared FastAPI dependencies: per-request SQLite connections, bounded body, and cookie auth."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from typing import Annotated, Any, cast

from fastapi import Depends, HTTPException, Request

from app.config import MAX_IMAGE_UPLOAD_BYTES, Settings
from app.db.connection import open_biometrics_db, open_learning_db
from app.services.auth_service import AuthError, AuthService
from app.services.content_loader import ContentLoader
from app.services.vision_port import VisionPort


def get_settings_dep(request: Request) -> Settings:
    return cast(Settings, request.app.state.settings)


def get_learning_conn(request: Request) -> Iterator[sqlite3.Connection]:
    """Open a dedicated per-request WAL learning.db connection and close on teardown."""
    settings = cast(Settings, request.app.state.settings)
    conn = open_learning_db(settings.learning_db_path)
    try:
        yield conn
    finally:
        conn.close()


def get_biometrics_conn(request: Request) -> Iterator[sqlite3.Connection]:
    """Open a dedicated per-request WAL biometrics.db connection and close on teardown."""
    settings = cast(Settings, request.app.state.settings)
    conn = open_biometrics_db(settings.biometrics_db_path)
    try:
        yield conn
    finally:
        conn.close()


def get_content_loader(request: Request) -> ContentLoader:
    return cast(ContentLoader, request.app.state.content_loader)


def get_auth_service(request: Request) -> AuthService:
    return cast(AuthService, request.app.state.auth_service)


def get_vision_port(request: Request) -> VisionPort:
    return cast(VisionPort, request.app.state.vision_port)


def is_secure_cookie(request: Request, settings: Settings) -> bool:
    """Set Secure=True only when TLS is active or request scheme is HTTPS."""
    return settings.is_tls_enabled() or request.url.scheme == "https"


async def read_bounded_binary_body(request: Request) -> bytes:
    """Stream-read application/octet-stream body, aborting immediately above 100 KB (413)."""
    content_type = request.headers.get("content-type", "")
    media_type = content_type.split(";", 1)[0].strip().lower()
    if media_type != "application/octet-stream":
        raise HTTPException(
            status_code=415,
            detail="Unsupported Media Type: expected application/octet-stream.",
        )

    content_length_hdr = request.headers.get("content-length")
    if content_length_hdr is not None:
        try:
            declared_len = int(content_length_hdr)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="Invalid Content-Length header.") from exc
        if declared_len > MAX_IMAGE_UPLOAD_BYTES:
            raise HTTPException(
                status_code=413,
                detail=f"Payload Too Large: max {MAX_IMAGE_UPLOAD_BYTES} bytes.",
            )

    chunks: list[bytes] = []
    total_bytes = 0
    async for chunk in request.stream():
        if not chunk:
            continue
        total_bytes += len(chunk)
        if total_bytes > MAX_IMAGE_UPLOAD_BYTES:
            raise HTTPException(
                status_code=413,
                detail=f"Payload Too Large: exceeded {MAX_IMAGE_UPLOAD_BYTES} bytes.",
            )
        chunks.append(chunk)

    body = b"".join(chunks)
    if not body:
        raise HTTPException(status_code=400, detail="Empty binary image payload.")
    return body


SettingsDep = Annotated[Settings, Depends(get_settings_dep)]
LearningConnDep = Annotated[sqlite3.Connection, Depends(get_learning_conn)]
BiometricsConnDep = Annotated[sqlite3.Connection, Depends(get_biometrics_conn)]
ContentLoaderDep = Annotated[ContentLoader, Depends(get_content_loader)]
AuthServiceDep = Annotated[AuthService, Depends(get_auth_service)]
VisionPortDep = Annotated[VisionPort, Depends(get_vision_port)]
BinaryBodyDep = Annotated[bytes, Depends(read_bounded_binary_body)]


def require_device(request: Request, conn: LearningConnDep) -> dict[str, Any]:
    """Authenticate device_token HttpOnly cookie using the per-request DB connection."""
    auth = cast(AuthService, request.app.state.auth_service)
    token = request.cookies.get("device_token")
    try:
        return auth.authenticate_device(conn, token)
    except AuthError as exc:
        raise HTTPException(
            status_code=exc.status_code, detail=exc.detail, headers=exc.headers
        ) from exc


def require_session(request: Request, conn: LearningConnDep) -> dict[str, Any]:
    """Authenticate session_token HttpOnly cookie and active lease TTL."""
    auth = cast(AuthService, request.app.state.auth_service)
    token = request.cookies.get("session_token")
    try:
        return auth.authenticate_session(conn, token)
    except AuthError as exc:
        raise HTTPException(
            status_code=exc.status_code, detail=exc.detail, headers=exc.headers
        ) from exc


def require_parent(request: Request) -> None:
    """Authenticate parent_session HttpOnly cookie."""
    auth = cast(AuthService, request.app.state.auth_service)
    token = request.cookies.get("parent_session")
    try:
        auth.authenticate_parent_session(token)
    except AuthError as exc:
        raise HTTPException(
            status_code=exc.status_code, detail=exc.detail, headers=exc.headers
        ) from exc


def require_device_or_parent(request: Request, conn: LearningConnDep) -> None:
    """Authenticate either device_token or parent_session cookie."""
    auth = cast(AuthService, request.app.state.auth_service)

    parent_tok = request.cookies.get("parent_session")
    if parent_tok:
        try:
            auth.authenticate_parent_session(parent_tok)
            return
        except AuthError:
            pass

    dev_tok = request.cookies.get("device_token")
    try:
        auth.authenticate_device(conn, dev_tok)
        return
    except AuthError as exc:
        raise HTTPException(
            status_code=401, detail="Authentication required (device or parent)."
        ) from exc


DeviceDep = Annotated[dict[str, Any], Depends(require_device)]
SessionDep = Annotated[dict[str, Any], Depends(require_session)]
ParentAuthDep = Annotated[None, Depends(require_parent)]
DeviceOrParentDep = Annotated[None, Depends(require_device_or_parent)]
