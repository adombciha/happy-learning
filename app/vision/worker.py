"""Spawned ML subprocess worker for YuNet, SFace, and MediaPipe FaceLandmarker.

Sets single-thread BLAS/OpenMP environment variables before importing any ML library,
locks OpenCV to 1 thread, and resolves all model paths dynamically from init config.
"""

from __future__ import annotations

import contextlib
import math
import os

# Lock thread pools before importing numpy / cv2 / mediapipe inside the spawned worker
os.environ["OMP_NUM_THREADS"] = "1"
os.environ["OPENBLAS_NUM_THREADS"] = "1"
os.environ["MKL_NUM_THREADS"] = "1"

from multiprocessing.connection import Connection
from typing import Any

from app.config import LUMA_MIN, MAX_IMAGE_PIXELS, MAX_IMAGE_UPLOAD_BYTES


def extract_yaw_pitch_from_matrix(matrix: Any) -> tuple[float, float]:
    """Extract (yaw_deg, pitch_deg) from a 4x4 Y-up right-handed transformation matrix.

    Standard MediaPipe canonical face coordinates use +X right, +Y up, +Z toward camera.
    Nodding downward (chin down) corresponds to negative pitch (< 0 deg).
    """
    # Support nested lists, tuples, or numpy arrays without requiring numpy at module import
    r02 = float(matrix[0][2])
    r10 = float(matrix[1][0])
    r11 = float(matrix[1][1])
    r12 = float(matrix[1][2])
    r22 = float(matrix[2][2])

    pitch_rad = math.atan2(-r12, math.hypot(r10, r11))
    yaw_rad = math.atan2(r02, r22)
    return (math.degrees(yaw_rad), math.degrees(pitch_rad))


def _decode_bgr_image(raw_bytes: bytes, cv2: Any, np: Any) -> Any:
    """Decode bounded raw image bytes into a BGR ndarray with 4 MP guard."""
    if not isinstance(raw_bytes, (bytes, bytearray)) or len(raw_bytes) == 0:
        raise ValueError("Empty image payload.")
    if len(raw_bytes) > MAX_IMAGE_UPLOAD_BYTES:
        raise ValueError("Image payload exceeds 100 KB limit.")

    arr = np.frombuffer(raw_bytes, dtype=np.uint8)
    bgr = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if bgr is None:
        raise ValueError("Failed to decode image bytes.")
    height, width = bgr.shape[:2]
    if width <= 0 or height <= 0 or (width * height) > MAX_IMAGE_PIXELS:
        raise ValueError("Decoded image exceeds 4 MP pixel limit.")
    return bgr


def _compute_luma(bgr: Any, cv2: Any, np: Any) -> float:
    """Compute mean grayscale luma [0.0, 255.0]."""
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    return float(np.mean(gray))


def _extract_sface_embedding(
    bgr: Any,
    face_row: Any,
    recognizer: Any,
    np: Any,
) -> bytes:
    """Align crop, extract 128-d SFace feature, L2-normalize, and pack as 512-byte float32."""
    aligned = recognizer.alignCrop(bgr, face_row)
    feat = recognizer.feature(aligned)
    vec = np.asarray(feat, dtype=np.float32).reshape(-1)
    if vec.shape[0] != 128:
        raise RuntimeError(f"Unexpected SFace embedding dimension: {vec.shape[0]}")
    norm = float(np.linalg.norm(vec))
    if norm > 0.0:
        vec = vec / norm
    return bytes(vec.astype(np.float32).tobytes())


def _render_calibration_overlay(
    bgr: Any,
    faces_count: int,
    luma: float,
    yaw: float | None,
    pitch: float | None,
    landmarks_list: Any,
    cv2: Any,
) -> bytes:
    """Render lightweight RAM-only diagnostic overlay for parent calibration view."""
    canvas = bgr.copy()
    height, width = canvas.shape[:2]

    if landmarks_list:
        for face_landmarks in landmarks_list[:1]:
            xs = [int(lm.x * width) for lm in face_landmarks]
            ys = [int(lm.y * height) for lm in face_landmarks]
            if xs and ys:
                x1, y1 = max(0, min(xs)), max(0, min(ys))
                x2, y2 = min(width - 1, max(xs)), min(height - 1, max(ys))
                cv2.rectangle(canvas, (x1, y1), (x2, y2), (59, 130, 246), 2)

    yaw_str = f"{yaw:.1f}" if yaw is not None else "n/a"
    pitch_str = f"{pitch:.1f}" if pitch is not None else "n/a"
    label = f"faces={faces_count} luma={luma:.0f} yaw={yaw_str} pitch={pitch_str}"
    cv2.putText(
        canvas,
        label,
        (8, 22),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.5,
        (255, 255, 255),
        2,
        cv2.LINE_AA,
    )
    cv2.putText(
        canvas,
        label,
        (8, 22),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.5,
        (30, 64, 175),
        1,
        cv2.LINE_AA,
    )
    ok, encoded = cv2.imencode(".jpg", canvas, [int(cv2.IMWRITE_JPEG_QUALITY), 75])
    if not ok:
        return b""
    return bytes(encoded.tobytes())


def run_worker_loop(conn: Connection, init_config: dict[str, Any]) -> None:
    """Main IPC loop running inside the isolated spawned vision worker process."""
    os.environ["OMP_NUM_THREADS"] = "1"
    os.environ["OPENBLAS_NUM_THREADS"] = "1"
    os.environ["MKL_NUM_THREADS"] = "1"

    import cv2  # noqa: PLC0415
    import mediapipe as mp  # noqa: PLC0415
    import numpy as np  # noqa: PLC0415

    cv2.setNumThreads(1)

    yunet_path = str(init_config.get("yunet_path", "")).strip()
    sface_path = str(init_config.get("sface_path", "")).strip()
    landmarker_path = str(init_config.get("landmarker_path", "")).strip()
    gesture_path = str(init_config.get("gesture_path", "")).strip()

    if not yunet_path or not sface_path or not landmarker_path:
        conn.send({"ready": False, "error": "Missing vision model paths in init_config."})
        return

    detector = cv2.FaceDetectorYN.create(
        yunet_path,
        "",
        (320, 320),
        score_threshold=0.6,
        nms_threshold=0.3,
        top_k=5,
    )
    recognizer = cv2.FaceRecognizerSF.create(sface_path, "")

    base_options = mp.tasks.BaseOptions(model_asset_path=landmarker_path)
    landmarker_options = mp.tasks.vision.FaceLandmarkerOptions(
        base_options=base_options,
        running_mode=mp.tasks.vision.RunningMode.IMAGE,
        num_faces=2,
        output_facial_transformation_matrixes=True,
        output_face_blendshapes=True,
    )
    landmarker = mp.tasks.vision.FaceLandmarker.create_from_options(landmarker_options)

    gesture_recognizer: Any = None
    if gesture_path and os.path.isfile(gesture_path):
        with contextlib.suppress(Exception):
            g_opts = mp.tasks.vision.GestureRecognizerOptions(
                base_options=mp.tasks.BaseOptions(model_asset_path=gesture_path),
                running_mode=mp.tasks.vision.RunningMode.IMAGE,
                num_hands=2,
            )
            gesture_recognizer = mp.tasks.vision.GestureRecognizer.create_from_options(g_opts)

    conn.send({"ready": True})

    try:
        while True:
            try:
                msg = conn.recv()
            except (EOFError, BrokenPipeError, OSError):
                break

            if not isinstance(msg, dict):
                continue

            req_id = msg.get("req_id")
            cmd = msg.get("cmd")
            payload = msg.get("payload") or {}

            if cmd == "shutdown":
                conn.send({"req_id": req_id, "ok": True, "bye": True})
                break

            if cmd == "ping":
                conn.send({"req_id": req_id, "ok": True})
                continue

            try:
                raw_bytes = payload.get("raw_bytes", b"")
                bgr = _decode_bgr_image(raw_bytes, cv2, np)
                height, width = bgr.shape[:2]
                luma = _compute_luma(bgr, cv2, np)

                if cmd == "scan_face":
                    detector.setInputSize((width, height))
                    _, faces = detector.detect(bgr)
                    faces_count = 0 if faces is None else int(faces.shape[0])

                    embedding_512b: bytes | None = None
                    baseline_yaw: float | None = None
                    baseline_pitch: float | None = None

                    if faces_count == 1 and luma >= LUMA_MIN:
                        embedding_512b = _extract_sface_embedding(bgr, faces[0], recognizer, np)
                        rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
                        mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
                        lm_result = landmarker.detect(mp_image)
                        if lm_result.facial_transformation_matrixes:
                            baseline_yaw, baseline_pitch = extract_yaw_pitch_from_matrix(
                                lm_result.facial_transformation_matrixes[0]
                            )

                    conn.send(
                        {
                            "req_id": req_id,
                            "ok": True,
                            "faces_count": faces_count,
                            "luma": luma,
                            "embedding_512b": embedding_512b,
                            "baseline_yaw": baseline_yaw,
                            "baseline_pitch": baseline_pitch,
                        }
                    )

                elif cmd == "extract_embedding":
                    detector.setInputSize((width, height))
                    _, faces = detector.detect(bgr)
                    faces_count = 0 if faces is None else int(faces.shape[0])
                    if faces_count != 1:
                        conn.send(
                            {
                                "req_id": req_id,
                                "ok": False,
                                "error": "multi_face" if faces_count > 1 else "no_face",
                                "faces_count": faces_count,
                                "luma": luma,
                            }
                        )
                    else:
                        embedding_512b = _extract_sface_embedding(bgr, faces[0], recognizer, np)
                        conn.send(
                            {
                                "req_id": req_id,
                                "ok": True,
                                "faces_count": 1,
                                "luma": luma,
                                "embedding_512b": embedding_512b,
                            }
                        )

                elif cmd == "attention_frame":
                    render_overlay = bool(payload.get("render_overlay", False))
                    rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
                    mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
                    lm_result = landmarker.detect(mp_image)

                    faces_count = (
                        len(lm_result.face_landmarks) if lm_result.face_landmarks else 0
                    )
                    yaw: float | None = None
                    pitch: float | None = None
                    if faces_count >= 1 and lm_result.facial_transformation_matrixes:
                        yaw, pitch = extract_yaw_pitch_from_matrix(
                            lm_result.facial_transformation_matrixes[0]
                        )

                    overlay_jpeg: bytes | None = None
                    if render_overlay:
                        overlay_jpeg = _render_calibration_overlay(
                            bgr,
                            faces_count,
                            luma,
                            yaw,
                            pitch,
                            lm_result.face_landmarks,
                            cv2,
                        )

                    all_blendshapes: dict[str, float] = {}
                    raw_bs = getattr(lm_result, "face_blendshapes", None)
                    if faces_count >= 1 and raw_bs:
                        for cat in raw_bs[0]:
                            name = str(getattr(cat, "category_name", ""))
                            if name:
                                all_blendshapes[name] = float(getattr(cat, "score", 0.0))

                    conn.send(
                        {
                            "req_id": req_id,
                            "ok": True,
                            "faces_count": faces_count,
                            "luma": luma,
                            "yaw": yaw,
                            "pitch": pitch,
                            "blendshapes": all_blendshapes,
                            "overlay_jpeg": overlay_jpeg,
                        }
                    )

                elif cmd == "extract_blendshapes":
                    rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
                    mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
                    lm_result = landmarker.detect(mp_image)
                    faces_count = (
                        len(lm_result.face_landmarks) if lm_result.face_landmarks else 0
                    )
                    if faces_count != 1:
                        conn.send(
                            {
                                "req_id": req_id,
                                "ok": False,
                                "error": "multi_face" if faces_count > 1 else "no_face",
                                "faces_count": faces_count,
                                "luma": luma,
                            }
                        )
                    else:
                        extracted_bs: dict[str, float] = {}
                        raw_bs = getattr(lm_result, "face_blendshapes", None)
                        if raw_bs:
                            for cat in raw_bs[0]:
                                name = str(getattr(cat, "category_name", ""))
                                if name:
                                    extracted_bs[name] = float(getattr(cat, "score", 0.0))
                        conn.send(
                            {
                                "req_id": req_id,
                                "ok": True,
                                "faces_count": 1,
                                "luma": luma,
                                "blendshapes": extracted_bs,
                            }
                        )

                elif cmd == "detect_action":
                    rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
                    mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
                    lm_result = landmarker.detect(mp_image)

                    faces_count = (
                        len(lm_result.face_landmarks) if lm_result.face_landmarks else 0
                    )
                    yaw = None
                    pitch = None
                    if faces_count >= 1 and lm_result.facial_transformation_matrixes:
                        yaw, pitch = extract_yaw_pitch_from_matrix(
                            lm_result.facial_transformation_matrixes[0]
                        )

                    blendshapes: dict[str, float] = {}
                    key_bs = {
                        "jawOpen",
                        "mouthSmileLeft",
                        "mouthSmileRight",
                        "eyeBlinkLeft",
                        "eyeBlinkRight",
                        "cheekPuff",
                    }
                    if faces_count >= 1 and lm_result.face_blendshapes:
                        for cat in lm_result.face_blendshapes[0]:
                            name = str(getattr(cat, "category_name", ""))
                            if name in key_bs:
                                blendshapes[name] = float(getattr(cat, "score", 0.0))

                    hand_gesture: str | None = None
                    hand_score = 0.0
                    if gesture_recognizer is not None:
                        g_res = gesture_recognizer.recognize(mp_image)
                        for hand_list in getattr(g_res, "gestures", None) or []:
                            for cand in hand_list:
                                cname = str(getattr(cand, "category_name", "") or "")
                                cscore = float(getattr(cand, "score", 0.0))
                                if cname and cname != "None" and cscore > hand_score:
                                    hand_gesture = cname
                                    hand_score = cscore

                    conn.send(
                        {
                            "req_id": req_id,
                            "ok": True,
                            "faces_count": faces_count,
                            "luma": luma,
                            "yaw": yaw,
                            "pitch": pitch,
                            "blendshapes": blendshapes,
                            "hand_gesture": hand_gesture,
                            "hand_score": hand_score,
                            "gesture_available": gesture_recognizer is not None,
                        }
                    )

                else:
                    conn.send(
                        {
                            "req_id": req_id,
                            "ok": False,
                            "error": f"Unknown worker command: {cmd}",
                        }
                    )
            except Exception as exc:
                conn.send({"req_id": req_id, "ok": False, "error": str(exc)})
    finally:
        with contextlib.suppress(Exception):
            landmarker.close()
        if gesture_recognizer is not None:
            with contextlib.suppress(Exception):
                gesture_recognizer.close()
        with contextlib.suppress(Exception):
            conn.close()
