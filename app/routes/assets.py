"""Static pack asset routes (Range/206 + immutable), world-assets overlay, and web JS/CSS."""

from __future__ import annotations

import mimetypes
import re
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import FileResponse

from app.routes.deps import SettingsDep

router = APIRouter(tags=["assets"])

WEB_DIR = Path(__file__).resolve().parent.parent.parent / "web"
_RANGE_RE = re.compile(r"^bytes=(\d*)-(\d*)$")

# Ensure consistent MIME types for WOFF2, M4A, WebP, SVG, JS, CSS
mimetypes.add_type("font/woff2", ".woff2")
mimetypes.add_type("audio/mp4", ".m4a")
mimetypes.add_type("image/webp", ".webp")
mimetypes.add_type("image/svg+xml", ".svg")
mimetypes.add_type("application/javascript", ".js")
mimetypes.add_type("application/json", ".json")


def _safe_resolve(root: Path, rel_path: str) -> Path:
    resolved_root = root.resolve()
    candidate = (resolved_root / rel_path).resolve()
    if candidate != resolved_root and resolved_root not in candidate.parents:
        raise HTTPException(status_code=404, detail="Not Found")
    if not candidate.is_file():
        raise HTTPException(status_code=404, detail="Not Found")
    return candidate


def _guess_media_type(path: Path) -> str:
    ext = path.suffix.lower()
    if ext == ".js":
        return "application/javascript; charset=utf-8"
    if ext == ".json":
        return "application/json; charset=utf-8"
    if ext == ".css":
        return "text/css; charset=utf-8"
    if ext == ".woff2":
        return "font/woff2"
    if ext == ".m4a":
        return "audio/mp4"
    if ext == ".webp":
        return "image/webp"
    if ext == ".svg":
        return "image/svg+xml"
    guessed, _ = mimetypes.guess_type(str(path))
    return guessed or "application/octet-stream"


@router.get("/assets/{pack_version}/{file_path:path}")
def serve_pack_asset(
    pack_version: str,
    file_path: str,
    request: Request,
    settings: SettingsDep,
) -> Response:
    """Serve immutable hashed content pack assets with HTTP Range / 206 Partial Content."""
    packs_root = settings.active_pack_path.parent
    pack_dir = _safe_resolve(packs_root, f"{pack_version}/{file_path}")
    media_type = _guess_media_type(pack_dir)
    cache_header = "public, max-age=31536000, immutable"

    file_size = pack_dir.stat().st_size
    range_header = request.headers.get("range")
    if range_header and file_size > 0:
        match = _RANGE_RE.match(range_header.strip())
        if not match:
            raise HTTPException(
                status_code=416,
                detail="Invalid Range header.",
                headers={"Content-Range": f"bytes */{file_size}"},
            )
        start_str, end_str = match.groups()
        if start_str == "" and end_str == "":
            raise HTTPException(
                status_code=416,
                detail="Empty Range.",
                headers={"Content-Range": f"bytes */{file_size}"},
            )
        if start_str == "":
            suffix_len = int(end_str)
            start = max(0, file_size - suffix_len)
            end = file_size - 1
        else:
            start = int(start_str)
            end = int(end_str) if end_str else file_size - 1

        if start >= file_size or end < start:
            raise HTTPException(
                status_code=416,
                detail="Requested range not satisfiable.",
                headers={"Content-Range": f"bytes */{file_size}"},
            )
        end = min(end, file_size - 1)
        length = end - start + 1
        with pack_dir.open("rb") as fh:
            fh.seek(start)
            chunk = fh.read(length)

        return Response(
            content=chunk,
            status_code=206,
            media_type=media_type,
            headers={
                "Content-Range": f"bytes {start}-{end}/{file_size}",
                "Accept-Ranges": "bytes",
                "Content-Length": str(length),
                "Cache-Control": cache_header,
            },
        )

    return FileResponse(
        path=pack_dir,
        media_type=media_type,
        headers={
            "Accept-Ranges": "bytes",
            "Cache-Control": cache_header,
        },
    )


@router.get("/world-assets/{file_path:path}")
def serve_world_asset(
    file_path: str,
    settings: SettingsDep,
) -> FileResponse:
    """Serve world assets, checking local/assets/ before world_registry/assets/."""
    local_assets = settings.world_registry_local_dir / "assets"
    if local_assets.is_dir():
        try:
            local_file = _safe_resolve(local_assets, file_path)
            return FileResponse(
                path=local_file,
                media_type=_guess_media_type(local_file),
                headers={"Cache-Control": "public, max-age=3600"},
            )
        except HTTPException:
            pass

    base_assets = settings.world_registry_dir / "assets"
    base_file = _safe_resolve(base_assets, file_path)
    return FileResponse(
        path=base_file,
        media_type=_guess_media_type(base_file),
        headers={"Cache-Control": "public, max-age=3600"},
    )


@router.get("/js/{file_path:path}")
def serve_web_js(file_path: str) -> FileResponse:
    """Serve zero-build ES modules with Cache-Control: no-cache."""
    target = _safe_resolve(WEB_DIR / "js", file_path)
    return FileResponse(
        path=target,
        media_type=_guess_media_type(target),
        headers={"Cache-Control": "no-cache"},
    )


@router.get("/styles/{file_path:path}")
def serve_web_styles(file_path: str) -> FileResponse:
    """Serve CSS stylesheets with Cache-Control: no-cache."""
    target = _safe_resolve(WEB_DIR / "styles", file_path)
    return FileResponse(
        path=target,
        media_type=_guess_media_type(target),
        headers={"Cache-Control": "no-cache"},
    )


@router.get("/locales/{file_path:path}")
def serve_web_locales(file_path: str) -> FileResponse:
    """Serve capability registry and UI locale JSON files with Cache-Control: no-cache."""
    target = _safe_resolve(WEB_DIR / "locales", file_path)
    return FileResponse(
        path=target,
        media_type=_guess_media_type(target),
        headers={"Cache-Control": "no-cache"},
    )
