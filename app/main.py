"""FastAPI application factory, lifespan management, HTML shell routes, and API 404 guard."""

from __future__ import annotations

import logging
import resource
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse

from app.config import BACKUP_RETENTION_COUNT, Settings, get_settings
from app.db.connection import backup_learning_db, init_databases, purge_expired_records
from app.db.seed import seed_database
from app.routes import (
    assets,
    auth,
    encounters,
    health,
    parent,
    profiles,
    sessions,
    telemetry,
    vision,
)
from app.routes.deps import ParentAuthDep
from app.services.auth_service import AuthService
from app.services.content_loader import ContentLoader
from app.services.vision_port import NullVisionPort, VisionPort

logger = logging.getLogger(__name__)

WEB_DIR = Path(__file__).resolve().parent.parent / "web"


def _disable_core_dumps() -> None:
    """Enforce RLIMIT_CORE = 0 so biometric/frame memory never writes core dumps."""
    try:
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    except (ValueError, OSError):
        logger.debug("Unable to set RLIMIT_CORE=0 in current environment.")


def _render_html_shell(
    filename: str,
    *,
    bpmf_font_href: str,
    app_version: str,
    fallback_title: str,
) -> HTMLResponse:
    path = WEB_DIR / filename
    if path.is_file():
        html = path.read_text(encoding="utf-8")
    else:
        html = (
            f"<!DOCTYPE html><html><head><meta charset='utf-8'>"
            f"<title>{fallback_title}</title>"
            f"<link rel='preload' href='{bpmf_font_href}' as='font' type='font/woff2' crossorigin>"
            f"</head><body><div id='app' data-version='{app_version}'></div></body></html>"
        )
    rendered = html.replace("{{BPMF_FONT_HREF}}", bpmf_font_href).replace(
        "{{APP_VERSION}}", app_version
    )
    return HTMLResponse(
        content=rendered,
        headers={"Cache-Control": "no-cache"},
    )


def create_app(settings: Settings | None = None) -> FastAPI:
    """Construct the Meow Quest FastAPI application with isolated M1/M2 VisionPort."""
    _disable_core_dumps()
    resolved_settings = settings if settings is not None else get_settings()

    @asynccontextmanager
    async def lifespan(app_instance: FastAPI) -> AsyncIterator[None]:
        learning_conn, biometrics_conn = init_databases(resolved_settings)
        seed_database(learning_conn, resolved_settings)

        content_loader = ContentLoader(resolved_settings)
        content_loader.reload()

        auth_service = AuthService()

        vision_port: VisionPort
        if resolved_settings.vision_enabled:
            from app.vision.manager import VisionManager

            vision_port = VisionManager(resolved_settings)
        else:
            vision_port = NullVisionPort()

        app_instance.state.settings = resolved_settings
        app_instance.state.learning_conn = learning_conn
        app_instance.state.biometrics_conn = biometrics_conn
        app_instance.state.content_loader = content_loader
        app_instance.state.auth_service = auth_service
        app_instance.state.vision_port = vision_port

        # Startup TTL purge & daily online backup (creates snapshot if none exists today)
        purge_expired_records(learning_conn)
        backup_learning_db(
            learning_conn,
            resolved_settings.backup_dir,
            retention_count=BACKUP_RETENTION_COUNT,
            force=False,
        )

        try:
            yield
        finally:
            try:
                app_instance.state.vision_port.shutdown()
            except Exception:
                logger.exception("Error shutting down VisionPort.")
            try:
                purge_expired_records(learning_conn)
                backup_learning_db(
                    learning_conn,
                    resolved_settings.backup_dir,
                    retention_count=BACKUP_RETENTION_COUNT,
                    force=True,
                )
            except Exception:
                logger.exception("Error during shutdown backup/purge.")
            learning_conn.close()
            biometrics_conn.close()

    fastapi_app = FastAPI(
        title="Meow Quest: Cat Rescue Squad API",
        version=resolved_settings.app_version,
        lifespan=lifespan,
    )

    fastapi_app.include_router(health.router)
    fastapi_app.include_router(auth.router)
    fastapi_app.include_router(profiles.router)
    fastapi_app.include_router(sessions.router)
    fastapi_app.include_router(encounters.router)
    fastapi_app.include_router(vision.router)
    fastapi_app.include_router(telemetry.router)
    fastapi_app.include_router(parent.router)
    fastapi_app.include_router(assets.router)

    @fastapi_app.api_route(
        "/api/{path:path}",
        methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"],
        include_in_schema=False,
    )
    def api_not_found(path: str) -> JSONResponse:
        _ = path
        return JSONResponse(status_code=404, content={"detail": "Not Found"})

    def _font_href() -> str:
        loader: ContentLoader | None = getattr(fastapi_app.state, "content_loader", None)
        if loader is not None and loader.active_pack is not None:
            return loader.active_pack.font_href
        return ""

    @fastapi_app.get("/", response_class=HTMLResponse, include_in_schema=False)
    @fastapi_app.get("/stage/{path:path}", response_class=HTMLResponse, include_in_schema=False)
    def serve_child_shell(path: str = "") -> HTMLResponse:
        _ = path
        return _render_html_shell(
            "index.html",
            bpmf_font_href=_font_href(),
            app_version=resolved_settings.app_version,
            fallback_title="Meow Quest",
        )

    @fastapi_app.get("/parent", response_class=HTMLResponse, include_in_schema=False)
    @fastapi_app.get("/parent/{path:path}", response_class=HTMLResponse, include_in_schema=False)
    def serve_parent_shell(path: str = "") -> HTMLResponse:
        _ = path
        return _render_html_shell(
            "parent.html",
            bpmf_font_href=_font_href(),
            app_version=resolved_settings.app_version,
            fallback_title="Meow Quest Parent",
        )

    @fastapi_app.get("/dev/font-audit", response_class=HTMLResponse, include_in_schema=False)
    def serve_font_audit_shell(_: ParentAuthDep) -> HTMLResponse:
        if not (WEB_DIR / "font_audit.html").is_file() and not hasattr(
            fastapi_app.state, "content_loader"
        ):
            raise HTTPException(status_code=404, detail="Not Found")
        return _render_html_shell(
            "font_audit.html",
            bpmf_font_href=_font_href(),
            app_version=resolved_settings.app_version,
            fallback_title="Meow Quest Font Audit",
        )

    return fastapi_app


app = create_app()
