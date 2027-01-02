"""Isolated one-time enrollment and portrait helper (never blocks 0.5 FPS worker).

Performs strict upload guards:
  - <= 100 KB raw payload
  - JPEG / PNG / WebP magic bytes verification
  - <= 4 MP decompression bomb guard
  - PIL.ImageOps.exif_transpose() BEFORE cropping or stripping EXIF
  - 128-d SFace vector extraction (512 bytes float32)
  - Optional OpenCV bilateralFilter(d=7, sigmaColor=50, sigmaSpace=50) cartoonization
"""

from __future__ import annotations

import io
import math
import os
from typing import Any

from PIL import Image, ImageOps

from app.config import MAX_IMAGE_PIXELS, MAX_IMAGE_UPLOAD_BYTES, Settings, get_settings
from app.schemas import AvatarAnchor


def detect_image_format(raw_bytes: bytes) -> str | None:
    """Validate image magic bytes and return 'jpeg', 'png', 'webp', or None."""
    if len(raw_bytes) >= 3 and raw_bytes[:3] == b"\xff\xd8\xff":
        return "jpeg"
    if len(raw_bytes) >= 8 and raw_bytes[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if len(raw_bytes) >= 12 and raw_bytes[:4] == b"RIFF" and raw_bytes[8:12] == b"WEBP":
        return "webp"
    return None


def validate_and_decode_image(raw_bytes: bytes) -> Image.Image:
    """Validate size, magic bytes, <= 4 MP pixel limit, and apply exif_transpose()."""
    if not isinstance(raw_bytes, (bytes, bytearray)) or len(raw_bytes) == 0:
        raise ValueError("Image payload is empty.")
    if len(raw_bytes) > MAX_IMAGE_UPLOAD_BYTES:
        raise ValueError(
            f"Image payload ({len(raw_bytes)} bytes) exceeds {MAX_IMAGE_UPLOAD_BYTES} byte limit."
        )
    if detect_image_format(raw_bytes) is None:
        raise ValueError("Unsupported image format: magic bytes must be JPEG, PNG, or WebP.")

    previous_max = Image.MAX_IMAGE_PIXELS
    Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS
    try:
        with Image.open(io.BytesIO(raw_bytes)) as img:
            width, height = img.size
            if width <= 0 or height <= 0 or (width * height) > MAX_IMAGE_PIXELS:
                raise ValueError(
                    f"Image dimensions {width}x{height} exceed "
                    f"{MAX_IMAGE_PIXELS} pixel (4 MP) guard."
                )
            img.load()
            transposed = ImageOps.exif_transpose(img)
            if transposed.mode != "RGB":
                transposed = transposed.convert("RGB")
            return transposed.copy()
    except Image.DecompressionBombError as exc:
        raise ValueError(f"Image exceeds {MAX_IMAGE_PIXELS} pixel (4 MP) limit.") from exc
    finally:
        Image.MAX_IMAGE_PIXELS = previous_max


def _center_square_crop(img: Image.Image, target_size: int = 512) -> Image.Image:
    """Crop a centered square from the transposed RGB image and bound to target_size."""
    width, height = img.size
    side = min(width, height)
    left = (width - side) // 2
    top = (height - side) // 2
    cropped = img.crop((left, top, left + side, top + side))
    if side > target_size:
        cropped = cropped.resize((target_size, target_size), Image.Resampling.LANCZOS)
    return cropped


def _encode_stripped_webp(img: Image.Image) -> bytes:
    """Encode RGB Pillow image as WebP with all EXIF / metadata stripped."""
    clean = Image.new("RGB", img.size)
    clean.paste(img)
    buf = io.BytesIO()
    clean.save(buf, format="WEBP", quality=88, method=4)
    return buf.getvalue()


def cartoonize_avatar(
    raw_bytes: bytes,
    anchor: AvatarAnchor | dict[str, Any] | None = None,
    style: str = "cartoon",
    vision_enabled: bool = True,
    target_size: int = 512,
) -> bytes:
    """Transpose EXIF, center-crop square portrait, optionally cartoonize, and strip EXIF."""
    # Validate anchor payload shape if provided
    if anchor is not None and not isinstance(anchor, AvatarAnchor):
        AvatarAnchor.model_validate(anchor)

    rgb_img = validate_and_decode_image(raw_bytes)
    cropped = _center_square_crop(rgb_img, target_size=target_size)

    if style == "cartoon" and vision_enabled:
        os.environ["OMP_NUM_THREADS"] = "1"
        os.environ["OPENBLAS_NUM_THREADS"] = "1"
        os.environ["MKL_NUM_THREADS"] = "1"
        try:
            import cv2  # noqa: PLC0415
            import numpy as np  # noqa: PLC0415

            cv2.setNumThreads(1)
            rgb_arr = np.asarray(cropped, dtype=np.uint8)
            bgr_arr = cv2.cvtColor(rgb_arr, cv2.COLOR_RGB2BGR)
            # Gentle two-pass bilateral smoothing keeps eyes/smile crisp for feathered fusion
            filtered_bgr = cv2.bilateralFilter(bgr_arr, d=7, sigmaColor=42, sigmaSpace=42)
            filtered_bgr = cv2.bilateralFilter(filtered_bgr, d=7, sigmaColor=42, sigmaSpace=42)
            # Mild warm storybook tone harmonization without harsh cartoon outlines
            hsv_arr = cv2.cvtColor(filtered_bgr, cv2.COLOR_BGR2HSV).astype(np.float32)
            hsv_arr[:, :, 1] = np.clip(hsv_arr[:, :, 1] * 1.08, 0.0, 255.0)
            hsv_arr[:, :, 2] = np.clip(hsv_arr[:, :, 2] * 1.03 + 4.0, 0.0, 255.0)
            harmonized_bgr = cv2.cvtColor(hsv_arr.astype(np.uint8), cv2.COLOR_HSV2BGR)
            filtered_rgb = cv2.cvtColor(harmonized_bgr, cv2.COLOR_BGR2RGB)
            cropped = Image.fromarray(filtered_rgb, mode="RGB")
        except ImportError:
            # Graceful M1 fallback if [vision] packages are unavailable
            pass

    return _encode_stripped_webp(cropped)


def detect_avatar_anchor(
    raw_bytes: bytes,
    settings: Settings | None = None,
    target_size: int = 512,
) -> AvatarAnchor | None:
    """Detect primary face landmarks via local YuNet and compute paper-doll anchor coords."""
    rgb_img = validate_and_decode_image(raw_bytes)
    cropped = _center_square_crop(rgb_img, target_size=target_size)

    resolved = settings if settings is not None else get_settings()
    yunet_path = resolved.resolve_vision_model_path("yunet")
    if yunet_path is None or not yunet_path.is_file():
        return None

    os.environ["OMP_NUM_THREADS"] = "1"
    os.environ["OPENBLAS_NUM_THREADS"] = "1"
    os.environ["MKL_NUM_THREADS"] = "1"
    try:
        import cv2  # noqa: PLC0415
        import numpy as np  # noqa: PLC0415
    except ImportError:
        return None

    cv2.setNumThreads(1)
    rgb_arr = np.asarray(cropped, dtype=np.uint8)
    bgr_arr = cv2.cvtColor(rgb_arr, cv2.COLOR_RGB2BGR)
    height, width = bgr_arr.shape[:2]
    if width <= 0 or height <= 0:
        return None

    detector = cv2.FaceDetectorYN.create(
        str(yunet_path),
        "",
        (width, height),
        score_threshold=0.5,
        nms_threshold=0.3,
        top_k=5,
    )
    _, faces = detector.detect(bgr_arr)
    if faces is None or int(faces.shape[0]) == 0:
        return None

    # Pick largest face area; tie-break by detection confidence score (col 14)
    best = max(
        (faces[i] for i in range(int(faces.shape[0]))),
        key=lambda f: (float(f[2]) * float(f[3]), float(f[14]) if len(f) > 14 else 0.0),
    )
    bw, bh = float(best[2]), float(best[3])
    rx, ry = float(best[4]), float(best[5])
    lx, ly = float(best[6]), float(best[7])
    nx, ny = float(best[8]), float(best[9])

    eye_mid_x = (rx + lx) / 2.0
    eye_mid_y = (ry + ly) / 2.0
    fcx = (0.5 * eye_mid_x + 0.5 * nx) / float(width)
    fcy = (0.45 * eye_mid_y + 0.55 * ny) / float(height)

    dx = lx - rx
    dy = ly - ry
    rot_deg = -math.degrees(math.atan2(dy, dx)) if abs(dx) > 1e-3 else 0.0

    face_span = max(max(bw, bh) / float(width), 0.25)
    raw_scale = 0.68 / face_span

    cx = round(max(0.25, min(0.75, fcx)), 2)
    cy = round(max(0.25, min(0.75, fcy)), 2)
    scale = round(max(0.70, min(1.45, raw_scale)), 2)
    clamped_rot = round(max(-20.0, min(20.0, rot_deg)), 1)
    return AvatarAnchor(cx=cx, cy=cy, scale=scale, rot_deg=clamped_rot)


def extract_embedding(
    raw_bytes: bytes,
    settings: Settings | None = None,
) -> bytes:
    """Extract a 128-d float32 SFace embedding (512 bytes) without touching the 0.5 FPS worker."""
    resolved = settings if settings is not None else get_settings()
    yunet_path = resolved.resolve_vision_model_path("yunet")
    sface_path = resolved.resolve_vision_model_path("sface")
    if yunet_path is None or not yunet_path.is_file():
        raise RuntimeError("YuNet model file is missing or not configured.")
    if sface_path is None or not sface_path.is_file():
        raise RuntimeError("SFace model file is missing or not configured.")

    rgb_img = validate_and_decode_image(raw_bytes)

    os.environ["OMP_NUM_THREADS"] = "1"
    os.environ["OPENBLAS_NUM_THREADS"] = "1"
    os.environ["MKL_NUM_THREADS"] = "1"
    import cv2  # noqa: PLC0415
    import numpy as np  # noqa: PLC0415

    cv2.setNumThreads(1)

    rgb_arr = np.asarray(rgb_img, dtype=np.uint8)
    bgr_arr = cv2.cvtColor(rgb_arr, cv2.COLOR_RGB2BGR)
    height, width = bgr_arr.shape[:2]

    detector = cv2.FaceDetectorYN.create(
        str(yunet_path),
        "",
        (width, height),
        score_threshold=0.6,
        nms_threshold=0.3,
        top_k=5,
    )
    _, faces = detector.detect(bgr_arr)
    faces_count = 0 if faces is None else int(faces.shape[0])
    if faces_count == 0:
        raise ValueError("No face detected in enrollment image.")
    if faces_count > 1:
        raise ValueError("Multiple faces detected in enrollment image; only one face allowed.")

    recognizer = cv2.FaceRecognizerSF.create(str(sface_path), "")
    aligned = recognizer.alignCrop(bgr_arr, faces[0])
    feat = recognizer.feature(aligned)
    vec = np.asarray(feat, dtype=np.float32).reshape(-1)
    if vec.shape[0] != 128:
        raise RuntimeError(f"Unexpected SFace embedding dimension: {vec.shape[0]}")
    norm = float(np.linalg.norm(vec))
    if norm > 0.0:
        vec = vec / norm
    blob = vec.astype(np.float32).tobytes()
    if len(blob) != 512:
        raise RuntimeError(f"Unexpected embedding byte length: {len(blob)}")
    return blob


def extract_expression_vector(
    raw_bytes: bytes,
    settings: Settings | None = None,
) -> bytes:
    """Extract a 52-d float32 MediaPipe blendshapes vector (208 bytes) for calibration."""
    from app.vision.expression_engine import pack_blendshapes_208b  # noqa: PLC0415

    resolved = settings if settings is not None else get_settings()
    landmarker_path = resolved.resolve_vision_model_path("landmarker")
    if landmarker_path is None or not landmarker_path.is_file():
        raise RuntimeError("FaceLandmarker model file is missing or not configured.")

    rgb_img = validate_and_decode_image(raw_bytes)

    os.environ["OMP_NUM_THREADS"] = "1"
    os.environ["OPENBLAS_NUM_THREADS"] = "1"
    os.environ["MKL_NUM_THREADS"] = "1"
    import mediapipe as mp  # noqa: PLC0415
    import numpy as np  # noqa: PLC0415

    rgb_arr = np.asarray(rgb_img, dtype=np.uint8)
    mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb_arr)
    base_options = mp.tasks.BaseOptions(model_asset_path=str(landmarker_path))
    options = mp.tasks.vision.FaceLandmarkerOptions(
        base_options=base_options,
        running_mode=mp.tasks.vision.RunningMode.IMAGE,
        num_faces=2,
        output_face_blendshapes=True,
    )
    landmarker = mp.tasks.vision.FaceLandmarker.create_from_options(options)
    try:
        lm_result = landmarker.detect(mp_image)
    finally:
        landmarker.close()

    faces_count = len(lm_result.face_landmarks) if lm_result.face_landmarks else 0
    if faces_count == 0:
        raise ValueError("No face detected in expression calibration image.")
    if faces_count > 1:
        raise ValueError("Multiple faces detected; only one face allowed for calibration.")

    blendshapes: dict[str, float] = {}
    if lm_result.face_blendshapes:
        for cat in lm_result.face_blendshapes[0]:
            name = str(getattr(cat, "category_name", ""))
            if name:
                blendshapes[name] = float(getattr(cat, "score", 0.0))
    return pack_blendshapes_208b(blendshapes)
