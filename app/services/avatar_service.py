"""Avatar upload, magic-byte & 4MP decompression guard, EXIF transpose/strip, and delete."""

from __future__ import annotations

import io
import os
import sqlite3
import stat
from pathlib import Path
from typing import Any

from PIL import Image, ImageOps, UnidentifiedImageError

from app.config import MAX_IMAGE_PIXELS
from app.db.connection import transaction
from app.schemas import AvatarAnchor, AvatarStyle, AvatarUploadResponse, PartnerUpdateResponse
from app.services.vision_port import NullVisionPort, VisionPort


class AvatarError(Exception):
    """Image validation or avatar processing error mapped to HTTP status codes."""

    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def has_valid_image_magic_bytes(raw_bytes: bytes) -> bool:
    """Verify JPEG, PNG, or WebP magic bytes before invoking Pillow."""
    if len(raw_bytes) < 12:
        return False
    if raw_bytes.startswith(b"\xff\xd8\xff") or raw_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
        return True
    return raw_bytes[:4] == b"RIFF" and raw_bytes[8:12] == b"WEBP"


def decode_and_validate_image(raw_bytes: bytes) -> Image.Image:
    """Validate magic bytes, enforce <= 4 MP bomb guard, and apply exif_transpose()."""
    if not has_valid_image_magic_bytes(raw_bytes):
        raise AvatarError(400, "Invalid image format; expected JPEG, PNG, or WebP.")

    try:
        with Image.open(io.BytesIO(raw_bytes)) as opened:
            width, height = opened.size
            if width <= 0 or height <= 0 or (width * height) > MAX_IMAGE_PIXELS:
                raise AvatarError(
                    413,
                    f"Image resolution {width}x{height} exceeds 4 MP limit.",
                )
            transposed = ImageOps.exif_transpose(opened)
            return transposed.convert("RGB")
    except AvatarError:
        raise
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, ValueError) as exc:
        raise AvatarError(400, f"Failed to decode image: {exc}") from exc


def _center_square_crop(img: Image.Image, target_size: int = 512) -> Image.Image:
    width, height = img.size
    side = min(width, height)
    left = (width - side) // 2
    top = (height - side) // 2
    cropped = img.crop((left, top, left + side, top + side))
    return cropped.resize((target_size, target_size), Image.Resampling.LANCZOS)


def _chmod_600(path: Path) -> None:
    if path.exists():
        current_mode = stat.S_IMODE(path.stat().st_mode)
        if current_mode != 0o600:
            os.chmod(path, 0o600)


def process_and_save_avatar(
    conn: sqlite3.Connection,
    *,
    avatar_dir: Path,
    vision_port: VisionPort,
    profile_id: str,
    raw_bytes: bytes,
    style: AvatarStyle,
    anchor: AvatarAnchor,
    auto_align: bool = False,
) -> AvatarUploadResponse:
    """Validate, transpose, square-crop, optionally cartoonize, strip EXIF, and save WebP."""
    row = conn.execute(
        "SELECT profile_id FROM profiles WHERE profile_id = ?;",
        (profile_id,),
    ).fetchone()
    if row is None:
        raise AvatarError(404, f"Profile '{profile_id}' not found.")

    if style == "default_partner":
        style = "original"

    # Always validate magic bytes, <= 4 MP, and exif_transpose first
    rgb_img = decode_and_validate_image(raw_bytes)
    cropped = _center_square_crop(rgb_img, target_size=512)

    if auto_align and not isinstance(vision_port, NullVisionPort):
        try:
            detected = vision_port.detect_avatar_anchor(raw_bytes)
            if detected is not None:
                anchor = detected
        except Exception:
            pass

    webp_bytes: bytes | None = None
    if style == "cartoon" and not isinstance(vision_port, NullVisionPort):
        try:
            candidate = vision_port.cartoonize_avatar(raw_bytes, anchor=anchor, style="cartoon")
            if candidate and has_valid_image_magic_bytes(candidate):
                webp_bytes = candidate
        except Exception:
            webp_bytes = None

    if not webp_bytes:
        # Save Pillow WebP without exif/icc metadata to guarantee EXIF strip
        out_buf = io.BytesIO()
        cropped.save(out_buf, format="WEBP", quality=88, method=4)
        webp_bytes = out_buf.getvalue()

    avatar_dir.mkdir(parents=True, exist_ok=True)
    target_path = avatar_dir / f"{profile_id}.webp"
    tmp_path = avatar_dir / f".{profile_id}.webp.{os.getpid()}.tmp"
    tmp_path.unlink(missing_ok=True)

    tmp_path.write_bytes(webp_bytes)
    _chmod_600(tmp_path)
    os.replace(tmp_path, target_path)
    _chmod_600(target_path)

    with transaction(conn):
        conn.execute(
            """
            UPDATE profiles
            SET avatar_photo_path = ?,
                avatar_style = ?,
                avatar_anchor_json = ?
            WHERE profile_id = ?;
            """,
            (str(target_path), style, anchor.model_dump_json(), profile_id),
        )

    return AvatarUploadResponse(
        profile_id=profile_id,
        avatar_style=style,
        avatar_url=f"/api/v1/profiles/{profile_id}/avatar",
        anchor=anchor,
    )


def normalize_characters_map(characters: Any) -> dict[str, Any]:
    """Normalize WorldRegistry.characters (dict or list) into a character_id dict."""
    if isinstance(characters, dict):
        return dict(characters)
    out: dict[str, Any] = {}
    if isinstance(characters, list):
        for entry in characters:
            if isinstance(entry, dict):
                cid = entry.get("character_id") or entry.get("partner_id") or entry.get("id")
                if isinstance(cid, str) and cid:
                    out[cid] = entry
    return out


def update_profile_partner(
    conn: sqlite3.Connection,
    *,
    profile_id: str,
    partner_id: str,
    valid_partner_ids: set[str],
) -> PartnerUpdateResponse:
    """Update a twin's animal rescue head-suit partner without altering theme_color."""
    row = conn.execute(
        "SELECT profile_id, theme_color FROM profiles WHERE profile_id = ?;",
        (profile_id,),
    ).fetchone()
    if row is None:
        raise AvatarError(404, f"Profile '{profile_id}' not found.")
    if partner_id not in valid_partner_ids:
        raise AvatarError(422, f"Unknown partner_id '{partner_id}'.")

    with transaction(conn):
        conn.execute(
            "UPDATE profiles SET partner_id = ? WHERE profile_id = ?;",
            (partner_id, profile_id),
        )

    return PartnerUpdateResponse(
        profile_id=profile_id,
        partner_id=partner_id,
        theme_color=str(row["theme_color"]),
    )


def delete_avatar(
    conn: sqlite3.Connection,
    *,
    avatar_dir: Path,
    profile_id: str,
) -> None:
    """Delete single-twin avatar WebP and reset profile avatar fields to default_partner."""
    row = conn.execute(
        "SELECT profile_id FROM profiles WHERE profile_id = ?;",
        (profile_id,),
    ).fetchone()
    if row is None:
        raise AvatarError(404, f"Profile '{profile_id}' not found.")

    target_path = avatar_dir / f"{profile_id}.webp"
    target_path.unlink(missing_ok=True)

    with transaction(conn):
        conn.execute(
            """
            UPDATE profiles
            SET avatar_photo_path = NULL,
                avatar_style = 'default_partner',
                avatar_anchor_json = NULL
            WHERE profile_id = ?;
            """,
            (profile_id,),
        )
