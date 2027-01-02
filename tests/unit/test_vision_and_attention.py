"""Unit tests for M2 isolated VisionManager, AttentionEngine, worker, enroll_helper & wipe."""

from __future__ import annotations

import contextlib
import io
import json
import math
import multiprocessing
import sqlite3
import struct
import threading
import time
from multiprocessing.connection import Connection
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from PIL import Image
from pydantic import ValidationError

from app.config import (
    LUMA_MIN,
    MAX_IMAGE_UPLOAD_BYTES,
    NUDGE_AWAY_SEC,
    NUDGE_COOLDOWN_SEC,
    SFACE_MARGIN,
    SFACE_TOP1,
    TOUCH_OVERRIDE_SEC,
    VISION_CIRCUIT_BREAKER_SEC,
    Settings,
)
from app.db.connection import init_databases
from app.db.seed import seed_database
from app.vision.attention_engine import (
    AttentionEngine,
    cosine_similarity,
    match_embeddings_top3,
    unpack_embedding_512b,
)
from app.vision.enroll_helper import (
    cartoonize_avatar,
    detect_avatar_anchor,
    detect_image_format,
    extract_embedding,
    validate_and_decode_image,
)
from app.vision.manager import VisionManager
from app.vision.worker import (
    _compute_luma,
    _decode_bgr_image,
    _extract_sface_embedding,
    _render_calibration_overlay,
    extract_yaw_pitch_from_matrix,
    run_worker_loop,
)

pytestmark = pytest.mark.vision


def _make_unit_vector(dim_index: int, value: float = 1.0) -> list[float]:
    vec = [0.0] * 128
    vec[dim_index] = value
    norm = math.sqrt(sum(x * x for x in vec))
    return [x / norm for x in vec] if norm > 0 else vec


def _pack_vector(vec: list[float]) -> bytes:
    assert len(vec) == 128
    return struct.pack("<128f", *vec)


def _blend_vector(v_a: list[float], v_b: list[float], weight_a: float) -> list[float]:
    weight_b = math.sqrt(max(0.0, 1.0 - weight_a * weight_a))
    raw = [weight_a * a + weight_b * b for a, b in zip(v_a, v_b, strict=True)]
    norm = math.sqrt(sum(x * x for x in raw))
    return [x / norm for x in raw]


def _make_jpeg_bytes(
    width: int = 128, height: int = 128, color: tuple[int, int, int] = (180, 180, 180)
) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (width, height), color=color).save(buf, format="JPEG", quality=90)
    return buf.getvalue()


# ---------------------------------------------------------------------------
# Top-level spawnable fake workers for VisionManager Watchdog / Mailbox tests
# ---------------------------------------------------------------------------
def _fake_worker_normal(conn: Connection, init_config: dict[str, Any]) -> None:
    _ = init_config
    conn.send({"ready": True})
    while True:
        try:
            msg = conn.recv()
        except (EOFError, BrokenPipeError):
            break
        cmd = msg.get("cmd")
        req_id = msg.get("req_id")
        if cmd == "shutdown":
            conn.send({"req_id": req_id, "ok": True, "bye": True})
            break
        if cmd == "scan_face":
            vec = _make_unit_vector(0)
            conn.send(
                {
                    "req_id": req_id,
                    "ok": True,
                    "faces_count": 1,
                    "luma": 120.0,
                    "embedding_512b": _pack_vector(vec),
                    "baseline_yaw": 0.0,
                    "baseline_pitch": 0.0,
                }
            )
        elif cmd == "attention_frame":
            render_overlay = bool((msg.get("payload") or {}).get("render_overlay", False))
            conn.send(
                {
                    "req_id": req_id,
                    "ok": True,
                    "faces_count": 1,
                    "luma": 120.0,
                    "yaw": 0.0,
                    "pitch": 0.0,
                    "overlay_jpeg": b"\xff\xd8\xff\xe0FAKE_OVERLAY" if render_overlay else None,
                }
            )


def _fake_worker_slow_then_crash(conn: Connection, init_config: dict[str, Any]) -> None:
    """Sleeps longer than test timeout on every request to trigger Watchdog kill."""
    _ = init_config
    conn.send({"ready": True})
    while True:
        try:
            msg = conn.recv()
        except (EOFError, BrokenPipeError):
            break
        if msg.get("cmd") == "shutdown":
            break
        time.sleep(1.5)
        try:
            conn.send({"req_id": msg.get("req_id"), "ok": True, "faces_count": 1, "luma": 100.0})
        except (BrokenPipeError, OSError):
            break


def _fake_worker_broken_pipe(conn: Connection, init_config: dict[str, Any]) -> None:
    """Accepts ready handshake, then closes pipe immediately on first request."""
    _ = init_config
    conn.send({"ready": True})
    with contextlib.suppress(EOFError, BrokenPipeError):
        conn.recv()
    conn.close()


def _fake_worker_priority_probe(conn: Connection, init_config: dict[str, Any]) -> None:
    """Sleeps briefly on first message so subsequent queued jobs accumulate by priority."""
    _ = init_config
    conn.send({"ready": True})
    first = True
    while True:
        try:
            msg = conn.recv()
        except (EOFError, BrokenPipeError):
            break
        cmd = msg.get("cmd")
        req_id = msg.get("req_id")
        if cmd == "shutdown":
            conn.send({"req_id": req_id, "ok": True, "bye": True})
            break
        if first:
            first = False
            time.sleep(0.15)
        if cmd == "scan_face":
            conn.send(
                {
                    "req_id": req_id,
                    "ok": True,
                    "faces_count": 1,
                    "luma": 120.0,
                    "embedding_512b": _pack_vector(_make_unit_vector(0)),
                    "baseline_yaw": 1.0,
                    "baseline_pitch": 2.0,
                }
            )
        else:
            conn.send(
                {
                    "req_id": req_id,
                    "ok": True,
                    "faces_count": 1,
                    "luma": 120.0,
                    "yaw": 0.0,
                    "pitch": 0.0,
                    "overlay_jpeg": None,
                }
            )


# ---------------------------------------------------------------------------
# 1. SFace Top-3 Cosine Matching, Margin, 2/3 Vote & Faces!=1 / Luma Guards
# ---------------------------------------------------------------------------
def test_sface_top3_thresholds_and_margin() -> None:
    basis_a = _make_unit_vector(0)
    basis_b = _make_unit_vector(1)
    basis_noise = _make_unit_vector(2)

    # Twin A has 4 enrolled vectors: Top-3 are high (~0.80, 0.70, 0.60 => mean 0.70), 4th is 0.0
    enrolled = {
        "twin_a": [
            _pack_vector(_blend_vector(basis_a, basis_noise, 0.80)),
            _pack_vector(_blend_vector(basis_a, basis_noise, 0.70)),
            _pack_vector(_blend_vector(basis_a, basis_noise, 0.60)),
            _pack_vector(basis_noise),
        ],
        "twin_b": [
            _pack_vector(_blend_vector(basis_b, basis_noise, 0.50)),
        ],
    }

    matched, top1, margin = match_embeddings_top3(
        basis_a, enrolled, sface_top1=SFACE_TOP1, sface_margin=SFACE_MARGIN
    )
    assert matched == "twin_a"
    assert top1 == pytest.approx(0.70, abs=1e-4)
    assert margin == pytest.approx(0.70, abs=1e-4)

    # Below SFACE_TOP1 (0.43) must fail
    low_candidate = _blend_vector(basis_a, basis_noise, 0.35)
    matched_low, top1_low, _ = match_embeddings_top3(
        low_candidate, {"twin_a": [_pack_vector(basis_a)]}
    )
    assert matched_low is None
    assert top1_low < SFACE_TOP1

    # Above SFACE_TOP1 (0.43) but margin < SFACE_MARGIN (0.10) must fail as ambiguous
    enrolled_close = {
        "twin_a": [_pack_vector(_blend_vector(basis_a, basis_b, 0.75))],
        "twin_b": [_pack_vector(_blend_vector(basis_a, basis_b, 0.72))],
    }
    matched_close, top1_close, margin_close = match_embeddings_top3(basis_a, enrolled_close)
    assert matched_close is None
    assert top1_close >= SFACE_TOP1
    assert margin_close < SFACE_MARGIN

    # Edge helpers: empty enrolled, zero-norm cosine, invalid blob length
    assert match_embeddings_top3(basis_a, {}) == (None, 0.0, 0.0)
    assert cosine_similarity([0.0, 0.0], [1.0, 0.0]) == 0.0
    with pytest.raises(ValueError, match="512-byte"):
        unpack_embedding_512b(b"\x00" * 10)
    with pytest.raises(ValueError, match="equal non-zero"):
        cosine_similarity([1.0], [1.0, 2.0])


def test_face_scan_2of3_vote_and_rejections() -> None:
    engine = AttentionEngine()
    vec_a = _make_unit_vector(0)
    enrolled = {"twin_a": [_pack_vector(vec_a)], "twin_b": [_pack_vector(_make_unit_vector(1))]}

    # Dark frame rejected immediately
    dark_res = engine.evaluate_face_scan(
        "dev_1",
        faces_count=1,
        luma=float(LUMA_MIN - 1),
        embedding_512b=_pack_vector(vec_a),
        baseline_yaw=0.0,
        baseline_pitch=0.0,
        enrolled_by_profile=enrolled,
        now=10.0,
    )
    assert dark_res.decision == "dark"

    # faces != 1 rejected (0 and 2)
    no_face = engine.evaluate_face_scan(
        "dev_1",
        faces_count=0,
        luma=120.0,
        embedding_512b=None,
        baseline_yaw=None,
        baseline_pitch=None,
        enrolled_by_profile=enrolled,
        now=10.2,
    )
    assert no_face.decision == "no_face"

    multi_face = engine.evaluate_face_scan(
        "dev_1",
        faces_count=2,
        luma=120.0,
        embedding_512b=None,
        baseline_yaw=None,
        baseline_pitch=None,
        enrolled_by_profile=enrolled,
        now=10.4,
    )
    assert multi_face.decision == "multi_face"

    none_emb = engine.evaluate_face_scan(
        "dev_1",
        faces_count=1,
        luma=120.0,
        embedding_512b=None,
        baseline_yaw=None,
        baseline_pitch=None,
        enrolled_by_profile=enrolled,
        now=10.6,
    )
    assert none_emb.decision == "ambiguous"

    # 1st matching frame -> ambiguous (need 2/3 within 2.0s)
    r1 = engine.evaluate_face_scan(
        "dev_1",
        faces_count=1,
        luma=120.0,
        embedding_512b=_pack_vector(vec_a),
        baseline_yaw=2.5,
        baseline_pitch=-1.5,
        enrolled_by_profile=enrolled,
        now=20.0,
    )
    assert r1.decision == "ambiguous"

    # If 2.5s elapses, 1st vote expires outside 2.0s window -> still ambiguous
    r2 = engine.evaluate_face_scan(
        "dev_1",
        faces_count=1,
        luma=120.0,
        embedding_512b=_pack_vector(vec_a),
        baseline_yaw=2.5,
        baseline_pitch=-1.5,
        enrolled_by_profile=enrolled,
        now=22.5,
    )
    assert r2.decision == "ambiguous"

    # 2nd vote within 2.0s (with 1 miss in between) -> match (2-of-3)
    r_miss = engine.evaluate_face_scan(
        "dev_1",
        faces_count=1,
        luma=120.0,
        embedding_512b=_pack_vector(_make_unit_vector(5)),
        baseline_yaw=0.0,
        baseline_pitch=0.0,
        enrolled_by_profile=enrolled,
        now=23.0,
    )
    assert r_miss.decision == "ambiguous"

    r3 = engine.evaluate_face_scan(
        "dev_1",
        faces_count=1,
        luma=120.0,
        embedding_512b=_pack_vector(vec_a),
        baseline_yaw=3.0,
        baseline_pitch=-2.0,
        enrolled_by_profile=enrolled,
        now=23.5,
    )
    assert r3.decision == "match"
    assert r3.matched_profile_id == "twin_a"
    assert r3.baseline_yaw == pytest.approx(3.0)
    assert r3.baseline_pitch == pytest.approx(-2.0)

    engine.clear_scan_votes("dev_1")
    engine.clear_scan_votes()


# ---------------------------------------------------------------------------
# 2. Attention States, Pose Matrix, Touch Override, LUMA_MIN, EMA & Heartbeat Nudge
# ---------------------------------------------------------------------------
def test_yaw_pitch_matrix_extraction_y_up_right_handed() -> None:
    # -18 deg rotation around +X (chin nodding downward in Y-up right-handed space)
    rad = math.radians(-18.0)
    rx = [
        [1.0, 0.0, 0.0, 0.0],
        [0.0, math.cos(rad), -math.sin(rad), 0.0],
        [0.0, math.sin(rad), math.cos(rad), 0.0],
        [0.0, 0.0, 0.0, 1.0],
    ]
    yaw, pitch = extract_yaw_pitch_from_matrix(rx)
    assert yaw == pytest.approx(0.0, abs=1e-4)
    assert pitch == pytest.approx(-18.0, abs=1e-4)


def test_attention_touch_override_thinking_down_signal_lost_and_ema() -> None:
    engine = AttentionEngine()
    assert engine.get_session_summary("missing")["score"] == 100

    # 1. TOUCH_OVERRIDE_SEC = 20 overrides AWAY/OFF_AXIS to ENGAGED
    state, score = engine.update_attention(
        "s1",
        faces_count=0,
        luma=10.0,
        last_touch_age_sec=float(TOUCH_OVERRIDE_SEC),
        baseline_yaw=0.0,
        baseline_pitch=0.0,
        now=0.0,
    )
    assert state == "ENGAGED"
    assert score == 100

    # 2. THINKING_DOWN (delta_pitch < -12.0) gives zero penalty (score remains 100)
    state, score = engine.update_attention(
        "s1",
        faces_count=1,
        luma=120.0,
        yaw=5.0,
        pitch=-15.0,
        last_touch_age_sec=30.0,
        now=2.0,
    )
    assert state == "THINKING_DOWN"
    assert score == 100

    # 3. LUMA_MIN = 35 -> SIGNAL_LOST; excluded from EMA score and breakdown denominator
    state, score = engine.update_attention(
        "s1",
        faces_count=1,
        luma=float(LUMA_MIN - 1),
        yaw=90.0,
        pitch=0.0,
        last_touch_age_sec=30.0,
        now=4.0,
    )
    assert state == "SIGNAL_LOST"
    assert score == 100
    summary = engine.get_session_summary("s1")
    assert summary["breakdown"]["ENGAGED"] + summary["breakdown"]["THINKING_DOWN"] == pytest.approx(
        1.0
    )

    # 4. Exact EMA formula: round(0.25 * state_score + 0.75 * prev)
    # OFF_AXIS (|yaw| > 42.0 => 30): round(0.25*30 + 0.75*100) = 82
    state, score = engine.update_attention(
        "s1",
        faces_count=1,
        luma=120.0,
        yaw=50.0,
        pitch=0.0,
        last_touch_age_sec=30.0,
        now=6.0,
    )
    assert state == "OFF_AXIS"
    assert score == 82

    # AWAY (0): round(0.25*0 + 0.75*82) = 62
    state, score = engine.update_attention(
        "s1",
        faces_count=0,
        luma=120.0,
        last_touch_age_sec=30.0,
        now=8.0,
    )
    assert state == "AWAY"
    assert score == 62

    engine.clear_session("s1")
    assert engine.get_session_summary("s1")["score"] == 100


def test_single_nudge_ready_authority_cooldown_and_ema_confirm() -> None:
    engine = AttentionEngine()
    engine.update_attention(
        "s_nudge",
        faces_count=1,
        luma=120.0,
        yaw=0.0,
        pitch=0.0,
        last_touch_age_sec=30.0,
        baseline_yaw=0.0,
        baseline_pitch=0.0,
        now=0.0,
    )

    # Simulate 0.5 FPS AWAY frames from t=2 to t=20 (< 22s NUDGE_AWAY_SEC) -> no nudge yet
    for t in range(2, 22, 2):
        engine.update_attention(
            "s_nudge",
            faces_count=0,
            luma=120.0,
            last_touch_age_sec=30.0,
            now=float(t),
        )
        assert engine.consume_nudge("s_nudge") is False

    # At t=24 (away_elapsed=22s >= NUDGE_AWAY_SEC, EMA low since t=8 => 16s >= 12s EMA_CONFIRM_SEC)
    engine.update_attention(
        "s_nudge",
        faces_count=0,
        luma=120.0,
        last_touch_age_sec=30.0,
        now=float(2 + NUDGE_AWAY_SEC),
    )
    assert engine.consume_nudge("s_nudge") is True
    # Single-consumption authority: second read returns False
    assert engine.consume_nudge("s_nudge") is False

    # Even if child stays AWAY during cooldown (< 105s), nudge must NOT fire
    for t in range(26, 24 + NUDGE_COOLDOWN_SEC, 2):
        engine.update_attention(
            "s_nudge",
            faces_count=0,
            luma=120.0,
            last_touch_age_sec=30.0,
            now=float(t),
        )
        assert engine.consume_nudge("s_nudge") is False

    # After cooldown expires (>= 105s) + NUDGE_AWAY_SEC (22s), nudge fires again
    t_resume = float(24 + NUDGE_COOLDOWN_SEC)
    for step in range(0, NUDGE_AWAY_SEC + 2, 2):
        engine.update_attention(
            "s_nudge",
            faces_count=0,
            luma=120.0,
            last_touch_age_sec=30.0,
            now=t_resume + step,
        )
    assert engine.consume_nudge("s_nudge") is True


# ---------------------------------------------------------------------------
# 3. VisionManager Watchdog, Priority Mailbox, Half-Open Circuit Breaker & DB Load
# ---------------------------------------------------------------------------
def test_watchdog_3_timeouts_circuit_breaker_and_half_open_recovery() -> None:
    fake_now = [100.0]
    manager = VisionManager(
        worker_target=_fake_worker_slow_then_crash,
        timeout_sec=0.12,
        circuit_breaker_sec=VISION_CIRCUIT_BREAKER_SEC,
        max_consecutive_timeouts=3,
        clock=lambda: fake_now[0],
    )
    try:
        # 3 consecutive timeouts trip Watchdog kill & open circuit breaker
        for _ in range(3):
            res = manager.evaluate_attention("sess_1", "dev_1", b"img")
            assert res.ml_available is False
            assert res.attention_state == "SIGNAL_LOST"

        health = manager.health_status()
        assert health["circuit_state"] == "OPEN"
        assert health["worker_alive"] is False
        assert health["retry_after_sec"] == VISION_CIRCUIT_BREAKER_SEC

        # While circuit is OPEN (< 30s), fails fast with retry_after_sec
        fake_now[0] += 10.0
        fast_fail = manager.evaluate_attention("sess_1", "dev_1", b"img")
        assert fast_fail.ml_available is False
        assert fast_fail.retry_after_sec == 20
        scan_fail = manager.scan_face("dev_1", b"img")
        assert scan_fail.decision == "unavailable"

        # Swap worker target to healthy worker, advance past 30s -> Half-Open probe recovers
        manager._worker_target = _fake_worker_normal
        fake_now[0] += 25.0
        recovered = manager.evaluate_attention(
            "sess_1", "dev_1", b"img", calibration_active=True, now=fake_now[0]
        )
        assert recovered.ml_available is True
        assert recovered.attention_state == "ENGAGED"
        assert manager.health_status()["circuit_state"] == "CLOSED"
        # Calibration overlay frame stored in RAM with TTL <= 60s
        assert manager.get_calibration_frame("dev_1", now=fake_now[0]) is not None
        assert manager.get_calibration_frame("dev_1", now=fake_now[0] + 61.0) is None
        manager.store_calibration_frame("dev_1", b"\xff\xd8\xffCAL", now=fake_now[0])
        manager.clear_calibration("dev_1")
        assert manager.get_calibration_frame("dev_1", now=fake_now[0]) is None
    finally:
        manager.shutdown()


def test_watchdog_broken_pipe_trips_circuit_immediately() -> None:
    fake_now = [10.0]
    manager = VisionManager(
        worker_target=_fake_worker_broken_pipe,
        timeout_sec=0.5,
        circuit_breaker_sec=30,
        clock=lambda: fake_now[0],
    )
    try:
        res = manager.evaluate_attention("sess_bp", "dev_bp", b"img")
        assert res.ml_available is False
        assert res.attention_state == "SIGNAL_LOST"
        assert res.retry_after_sec == 30
        assert manager.health_status()["circuit_state"] == "OPEN"
    finally:
        manager.shutdown()


def test_priority_mailbox_face_scan_over_attention_and_drop_oldest() -> None:
    import concurrent.futures

    manager = VisionManager(
        worker_target=_fake_worker_priority_probe,
        timeout_sec=1.0,
    )
    try:
        completion_order: list[str] = []
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            # First attention frame occupies the worker for 0.15s
            f_busy = pool.submit(manager.evaluate_attention, "s1", "dev_1", b"frame0")
            time.sleep(0.03)
            # Queue two attention frames (older dropped by maxlen=1) + higher-priority face_scan
            f_att_old = pool.submit(manager.evaluate_attention, "s1", "dev_1", b"frame1")
            f_att_new = pool.submit(manager.evaluate_attention, "s1", "dev_1", b"frame2")
            f_scan = pool.submit(
                manager.scan_face,
                "dev_1",
                b"scan1",
                {"twin_a": [_pack_vector(_make_unit_vector(0))]},
            )

            f_busy.result(timeout=3.0)
            old_res = f_att_old.result(timeout=3.0)
            assert old_res.ml_available is True

            for fut, label in [(f_scan, "face_scan"), (f_att_new, "attention")]:
                fut.result(timeout=3.0)
                completion_order.append(label)

        assert completion_order[0] == "face_scan"
    finally:
        manager.shutdown()


def test_vision_manager_db_loading_cartoonize_and_missing_models(tmp_path: Path) -> None:
    settings = Settings(
        learning_db_path=tmp_path / "learning.db",
        biometrics_db_path=tmp_path / "biometrics.db",
        models_dir=tmp_path / "models",
        assets_manifest_path=tmp_path / "missing_manifest.json",
    )
    _, b_conn = init_databases(settings)
    try:
        b_conn.execute(
            """
            INSERT INTO face_embeddings (
                embedding_id, profile_id, vector_blob_512b, lighting_tag, created_at
            ) VALUES ('e1', 'twin_a', ?, 'daylight', 1000);
            """,
            (_pack_vector(_make_unit_vector(0)),),
        )
    finally:
        b_conn.close()

    # Custom worker can scan against biometrics.db directly without explicit embeddings_by_profile
    mgr = VisionManager(settings, worker_target=_fake_worker_normal, timeout_sec=1.0)
    try:
        loaded = mgr._load_enrolled_embeddings()
        assert "twin_a" in loaded and len(loaded["twin_a"]) == 1
        assert mgr.consume_nudge("nonexistent") is False

        # Cartoonize delegates cleanly through VisionPort method
        webp = mgr.cartoonize_avatar(_make_jpeg_bytes(100, 80), style="cartoon")
        assert webp[:4] == b"RIFF" and webp[8:12] == b"WEBP"
    finally:
        mgr.shutdown()

    # Default worker without model files degrades gracefully to OPEN/unavailable
    no_model_mgr = VisionManager(settings, timeout_sec=0.5)
    try:
        assert no_model_mgr.health_status()["vision_ready"] is False
        res = no_model_mgr.evaluate_attention("s1", "d1", b"img")
        assert res.ml_available is False
        assert res.attention_state == "SIGNAL_LOST"
    finally:
        no_model_mgr.shutdown()


# ---------------------------------------------------------------------------
# 4. worker.py: Helpers & run_worker_loop with Mocked Models over Pipe
# ---------------------------------------------------------------------------
def test_worker_helpers_and_ipc_loop(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import cv2
    import mediapipe as mp

    jpeg_bytes = _make_jpeg_bytes(160, 120, (120, 140, 160))
    bgr = _decode_bgr_image(jpeg_bytes, cv2, np)
    assert bgr.shape == (120, 160, 3)
    assert _compute_luma(bgr, cv2, np) > 100.0

    with pytest.raises(ValueError, match="Empty"):
        _decode_bgr_image(b"", cv2, np)
    with pytest.raises(ValueError, match="100 KB"):
        _decode_bgr_image(b"\x00" * (MAX_IMAGE_UPLOAD_BYTES + 1), cv2, np)
    with pytest.raises(ValueError, match="Failed to decode"):
        _decode_bgr_image(b"not-a-valid-image", cv2, np)

    # Render calibration overlay with synthetic landmarks
    class _FakeLandmark:
        def __init__(self, x: float, y: float) -> None:
            self.x = x
            self.y = y

    overlay = _render_calibration_overlay(
        bgr,
        faces_count=1,
        luma=120.0,
        yaw=1.5,
        pitch=-2.0,
        landmarks_list=[[_FakeLandmark(0.2, 0.2), _FakeLandmark(0.8, 0.8)]],
        cv2=cv2,
    )
    assert overlay[:3] == b"\xff\xd8\xff"

    # _extract_sface_embedding normalizes 128-d float32 vector and validates dim
    class _FakeRecognizer:
        def __init__(self, dim: int = 128) -> None:
            self._dim = dim

        def alignCrop(self, img: Any, face_row: Any) -> Any:
            _ = face_row
            return img

        def feature(self, aligned: Any) -> Any:
            _ = aligned
            arr = np.zeros((1, self._dim), dtype=np.float32)
            arr[0, 0] = 3.0
            arr[0, 1] = 4.0
            return arr

    blob = _extract_sface_embedding(bgr, [0, 0, 50, 50], _FakeRecognizer(128), np)
    assert len(blob) == 512
    vec = unpack_embedding_512b(blob)
    assert vec[0] == pytest.approx(0.6, abs=1e-5)
    assert vec[1] == pytest.approx(0.8, abs=1e-5)

    with pytest.raises(RuntimeError, match="dimension"):
        _extract_sface_embedding(bgr, [0, 0, 50, 50], _FakeRecognizer(64), np)

    # Missing init_config paths fail fast cleanly
    p_err, c_err = multiprocessing.Pipe(duplex=True)
    run_worker_loop(c_err, {"yunet_path": "", "sface_path": "", "landmarker_path": ""})
    assert p_err.recv()["ready"] is False
    p_err.close()

    # Full run_worker_loop test over Pipe with mocked OpenCV/MediaPipe model factories
    face_mode = ["single"]  # "single" | "zero" | "multi"

    class _FakeDetector:
        def setInputSize(self, size: tuple[int, int]) -> None:
            _ = size

        def detect(self, img: Any) -> tuple[int, Any]:
            _ = img
            if face_mode[0] == "zero":
                return (1, None)
            if face_mode[0] == "multi":
                return (1, np.zeros((2, 15), dtype=np.float32))
            return (1, np.zeros((1, 15), dtype=np.float32))

    class _FakeLandmarkerResult:
        def __init__(self, n_faces: int) -> None:
            self.face_landmarks = (
                [[_FakeLandmark(0.2, 0.2), _FakeLandmark(0.8, 0.8)] for _ in range(n_faces)]
                if n_faces > 0
                else []
            )
            self.facial_transformation_matrixes = (
                [
                    [
                        [1.0, 0.0, 0.0, 0.0],
                        [0.0, 1.0, 0.0, 0.0],
                        [0.0, 0.0, 1.0, 0.0],
                        [0.0, 0.0, 0.0, 1.0],
                    ]
                ]
                if n_faces > 0
                else []
            )

    class _FakeLandmarker:
        def detect(self, mp_image: Any) -> _FakeLandmarkerResult:
            _ = mp_image
            if face_mode[0] == "zero":
                return _FakeLandmarkerResult(0)
            if face_mode[0] == "multi":
                return _FakeLandmarkerResult(2)
            return _FakeLandmarkerResult(1)

        def close(self) -> None:
            return None

    class _FakeMPImage:
        def __init__(self, image_format: Any, data: Any) -> None:
            _ = (image_format, data)

    monkeypatch.setattr(cv2.FaceDetectorYN, "create", lambda *a, **kw: _FakeDetector())
    monkeypatch.setattr(cv2.FaceRecognizerSF, "create", lambda *a, **kw: _FakeRecognizer(128))
    monkeypatch.setattr(
        mp.tasks.vision.FaceLandmarker,
        "create_from_options",
        lambda *a, **kw: _FakeLandmarker(),
    )
    monkeypatch.setattr(mp, "Image", _FakeMPImage)

    parent_conn, child_conn = multiprocessing.Pipe(duplex=True)
    worker_thread = threading.Thread(
        target=run_worker_loop,
        args=(
            child_conn,
            {
                "yunet_path": str(tmp_path / "y"),
                "sface_path": str(tmp_path / "s"),
                "landmarker_path": str(tmp_path / "l"),
            },
        ),
        daemon=True,
    )
    worker_thread.start()
    try:
        assert parent_conn.recv() == {"ready": True}

        parent_conn.send({"req_id": 1, "cmd": "ping", "payload": {}})
        assert parent_conn.recv() == {"req_id": 1, "ok": True}

        # scan_face single face
        parent_conn.send({"req_id": 2, "cmd": "scan_face", "payload": {"raw_bytes": jpeg_bytes}})
        scan_res = parent_conn.recv()
        assert scan_res["ok"] is True
        assert scan_res["faces_count"] == 1
        assert len(scan_res["embedding_512b"]) == 512

        # extract_embedding single face, zero faces, multi faces
        parent_conn.send(
            {"req_id": 3, "cmd": "extract_embedding", "payload": {"raw_bytes": jpeg_bytes}}
        )
        emb_res = parent_conn.recv()
        assert emb_res["ok"] is True and len(emb_res["embedding_512b"]) == 512

        face_mode[0] = "zero"
        parent_conn.send(
            {"req_id": 4, "cmd": "extract_embedding", "payload": {"raw_bytes": jpeg_bytes}}
        )
        assert parent_conn.recv()["error"] == "no_face"

        face_mode[0] = "multi"
        parent_conn.send(
            {"req_id": 5, "cmd": "extract_embedding", "payload": {"raw_bytes": jpeg_bytes}}
        )
        assert parent_conn.recv()["error"] == "multi_face"

        # attention_frame with and without overlay
        face_mode[0] = "single"
        parent_conn.send(
            {
                "req_id": 6,
                "cmd": "attention_frame",
                "payload": {"raw_bytes": jpeg_bytes, "render_overlay": False},
            }
        )
        att_plain = parent_conn.recv()
        assert att_plain["ok"] is True and att_plain["overlay_jpeg"] is None

        parent_conn.send(
            {
                "req_id": 7,
                "cmd": "attention_frame",
                "payload": {"raw_bytes": jpeg_bytes, "render_overlay": True},
            }
        )
        att_overlay = parent_conn.recv()
        assert att_overlay["ok"] is True and att_overlay["overlay_jpeg"][:3] == b"\xff\xd8\xff"

        # unknown command and malformed image
        parent_conn.send({"req_id": 8, "cmd": "unknown_cmd", "payload": {"raw_bytes": jpeg_bytes}})
        assert parent_conn.recv()["ok"] is False

        parent_conn.send({"req_id": 9, "cmd": "scan_face", "payload": {"raw_bytes": b"bad"}})
        assert parent_conn.recv()["ok"] is False

        parent_conn.send({"req_id": 10, "cmd": "shutdown", "payload": {}})
        assert parent_conn.recv() == {"req_id": 10, "ok": True, "bye": True}
    finally:
        parent_conn.close()
        worker_thread.join(timeout=3.0)


# ---------------------------------------------------------------------------
# 5. enroll_helper: EXIF Transpose+Strip, Cartoonize, Extract Embedding & Guards
# ---------------------------------------------------------------------------
def test_enroll_helper_exif_transpose_strip_and_4mp_guard() -> None:
    # Build a non-square image (120x60) with EXIF Orientation=6 (90 deg CW -> 60x120)
    img = Image.new("RGB", (120, 60), color=(255, 0, 0))
    for y in range(30, 60):
        for x in range(120):
            img.putpixel((x, y), (0, 0, 255))

    exif = Image.Exif()
    exif[274] = 6  # Orientation: 90 CW transpose
    exif[271] = "TestCameraMaker"
    buf = io.BytesIO()
    img.save(buf, format="JPEG", exif=exif.tobytes(), quality=90)
    raw_jpeg = buf.getvalue()

    assert detect_image_format(raw_jpeg) == "jpeg"
    decoded = validate_and_decode_image(raw_jpeg)
    assert decoded.size == (60, 120)

    # Verify PNG & WebP & RGBA->RGB & >512px resize paths
    rgba_buf = io.BytesIO()
    Image.new("RGBA", (640, 600), color=(10, 20, 30, 128)).save(rgba_buf, format="PNG")
    rgba_png = rgba_buf.getvalue()
    assert detect_image_format(rgba_png) == "png"
    assert validate_and_decode_image(rgba_png).mode == "RGB"

    # cartoonize_avatar strips EXIF and resizes > 512 square down to 512x512
    webp_cartoon = cartoonize_avatar(rgba_png, style="cartoon", vision_enabled=True)
    assert detect_image_format(webp_cartoon) == "webp"
    with Image.open(io.BytesIO(webp_cartoon)) as out_cartoon:
        assert out_cartoon.size == (512, 512)
        assert len(out_cartoon.getexif()) == 0

    webp_bytes = cartoonize_avatar(raw_jpeg, style="original", vision_enabled=False)
    assert webp_bytes[:4] == b"RIFF" and webp_bytes[8:12] == b"WEBP"
    with Image.open(io.BytesIO(webp_bytes)) as out_img:
        assert out_img.size == (60, 60)
        assert len(out_img.getexif()) == 0
        assert "exif" not in out_img.info

    # Invalid anchor rejected
    with pytest.raises(ValidationError):
        cartoonize_avatar(raw_jpeg, anchor={"cx": 2.5}, style="original", vision_enabled=False)

    # > 4 MP decompression bomb must be rejected before pixel decoding
    bomb_img = Image.new("RGB", (2500, 2000), color=(255, 255, 255))  # 5 MP > 4 MP
    bomb_buf = io.BytesIO()
    bomb_img.save(bomb_buf, format="PNG")
    bomb_bytes = bomb_buf.getvalue()
    assert len(bomb_bytes) <= MAX_IMAGE_UPLOAD_BYTES
    with pytest.raises(ValueError, match="4 MP"):
        validate_and_decode_image(bomb_bytes)

    # Empty, invalid magic bytes, and > 100 KB rejected
    with pytest.raises(ValueError, match="empty"):
        validate_and_decode_image(b"")
    with pytest.raises(ValueError, match="magic bytes"):
        validate_and_decode_image(b"NOT_AN_IMAGE_PAYLOAD")
    with pytest.raises(ValueError, match=r"100 KB|102400 byte"):
        validate_and_decode_image(b"\xff\xd8\xff" + b"\x00" * (MAX_IMAGE_UPLOAD_BYTES + 10))


def test_enroll_helper_extract_embedding(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import cv2

    models_dir = tmp_path / "models"
    models_dir.mkdir()
    settings = Settings(
        models_dir=models_dir,
        yunet_model_file="y.bin",
        sface_model_file="s.bin",
        assets_manifest_path=tmp_path / "none.json",
    )
    jpeg_bytes = _make_jpeg_bytes(120, 120)

    # Missing YuNet / SFace model files fail cleanly
    with pytest.raises(RuntimeError, match="YuNet"):
        extract_embedding(jpeg_bytes, settings)
    (models_dir / "y.bin").write_bytes(b"stub")
    with pytest.raises(RuntimeError, match="SFace"):
        extract_embedding(jpeg_bytes, settings)
    (models_dir / "s.bin").write_bytes(b"stub")

    mode = ["single"]

    class _FakeDetector:
        def detect(self, bgr: Any) -> tuple[int, Any]:
            _ = bgr
            if mode[0] == "zero":
                return (1, None)
            if mode[0] == "multi":
                return (1, np.zeros((2, 15), dtype=np.float32))
            return (1, np.zeros((1, 15), dtype=np.float32))

    class _FakeRecognizer:
        def alignCrop(self, bgr: Any, row: Any) -> Any:
            _ = row
            return bgr

        def feature(self, aligned: Any) -> Any:
            _ = aligned
            vec = np.zeros((1, 128), dtype=np.float32)
            vec[0, 3] = 2.0
            return vec

    monkeypatch.setattr(cv2.FaceDetectorYN, "create", lambda *a, **kw: _FakeDetector())
    monkeypatch.setattr(cv2.FaceRecognizerSF, "create", lambda *a, **kw: _FakeRecognizer())

    blob = extract_embedding(jpeg_bytes, settings)
    assert len(blob) == 512
    assert unpack_embedding_512b(blob)[3] == pytest.approx(1.0, abs=1e-5)

    mode[0] = "zero"
    with pytest.raises(ValueError, match="No face"):
        extract_embedding(jpeg_bytes, settings)

    mode[0] = "multi"
    with pytest.raises(ValueError, match="Multiple faces"):
        extract_embedding(jpeg_bytes, settings)


# ---------------------------------------------------------------------------
# 6. DELETE /api/v1/parent/biometrics Full Wipe, VACUUM, RAM & Telemetry Scrub
# ---------------------------------------------------------------------------
def test_delete_parent_biometrics_wipes_db_ram_and_scrubs_telemetry(
    tmp_path: Path,
) -> None:
    from fastapi.testclient import TestClient

    from app.main import create_app
    from app.services.vision_port import NullVisionPort

    class _CalibrationStubVisionPort(NullVisionPort):
        def __init__(self) -> None:
            super().__init__()
            self._cal_engine = AttentionEngine()

        def store_calibration_frame(
            self, device_id: str, jpeg_bytes: bytes, now: float | None = None
        ) -> None:
            self._cal_engine.store_calibration_frame(device_id, jpeg_bytes, now=now)

        def get_calibration_frame(self, device_id: str, now: float | None = None) -> bytes | None:
            return self._cal_engine.get_calibration_frame(device_id, now=now)

        def clear_calibration(self, device_id: str | None = None) -> None:
            self._cal_engine.clear_calibration(device_id)

        def get_session_summary(self, session_id: str) -> dict[str, Any]:
            return self._cal_engine.get_session_summary(session_id)

        def clear_session(self, session_id: str) -> None:
            self._cal_engine.clear_session(session_id)

        def pop_expression_to_persist(
            self, session_id: str
        ) -> tuple[str, float, str | None] | None:
            return self._cal_engine.pop_expression_to_persist(session_id)

    learning_db = tmp_path / "data" / "learning.db"
    biometrics_db = tmp_path / "data" / "biometrics.db"
    backup_dir = tmp_path / "backups"
    avatar_dir = tmp_path / "data" / "avatars"
    models_dir = tmp_path / "models"

    settings = Settings(
        learning_db_path=learning_db,
        biometrics_db_path=biometrics_db,
        backup_dir=backup_dir,
        avatar_dir=avatar_dir,
        models_dir=models_dir,
        active_pack_path=tmp_path / "content_packs" / "active_pack.json",
        parent_pin_initial="2468",
        vision_enabled=False,
    )
    l_conn, b_conn = init_databases(settings)
    try:
        seed_database(l_conn, settings)
        now = int(time.time())
        b_conn.execute(
            """
            INSERT INTO face_embeddings (
                embedding_id, profile_id, vector_blob_512b, lighting_tag, created_at
            ) VALUES ('e1', 'twin_a', ?, 'daylight', ?);
            """,
            (_pack_vector(_make_unit_vector(0)), now),
        )
        l_conn.execute(
            """
            INSERT INTO telemetry_events (
                event_uuid, ts_ms, profile_id, device_id, session_id,
                content_version, event_type, payload_json
            ) VALUES (
                'ev_face_1', ?, 'twin_a', 'dev_1', NULL, 'v1.0.0', 'face_scan_audit', ?
            );
            """,
            (
                now * 1000,
                json.dumps(
                    {
                        "decision": "match",
                        "top1_cosine": 0.72,
                        "margin": 0.25,
                        "faces_count": 1,
                        "luma": 120.0,
                        "matched_profile_id": "twin_a",
                    }
                ),
            ),
        )
    finally:
        l_conn.close()
        b_conn.close()

    avatar_dir.mkdir(parents=True, exist_ok=True)
    avatar_file = avatar_dir / "twin_a.webp"
    avatar_file.write_bytes(b"RIFF\x00\x00\x00\x00WEBP")

    test_app = create_app(settings)
    with TestClient(test_app) as client:
        # Install AttentionEngine-backed VisionPort stub so RAM calibration wipe is genuinely tested
        stub_vp = _CalibrationStubVisionPort()
        test_app.state.vision_port = stub_vp
        stub_vp.store_calibration_frame("dev_1", b"\xff\xd8\xffCAL_FRAME")
        assert stub_vp.get_calibration_frame("dev_1") is not None

        login_resp = client.post("/api/v1/parent/login", json={"pin": "2468"})
        assert login_resp.status_code == 200

        wipe_resp = client.delete("/api/v1/parent/biometrics")
        assert wipe_resp.status_code == 200

        # Calibration RAM cleared
        assert stub_vp.get_calibration_frame("dev_1") is None

    # biometrics.db wiped and WAL checkpointed/truncated
    check_b = sqlite3.connect(str(biometrics_db))
    try:
        count = check_b.execute("SELECT COUNT(*) FROM face_embeddings;").fetchone()[0]
        assert count == 0
    finally:
        check_b.close()

    # face_scan_audit telemetry scrubbed
    check_l = sqlite3.connect(str(learning_db))
    try:
        row = check_l.execute(
            "SELECT payload_json FROM telemetry_events WHERE event_uuid = 'ev_face_1';"
        ).fetchone()
        assert row is not None
        payload = json.loads(row[0])
        assert payload.get("top1_cosine") is None
        assert payload.get("margin") is None
        assert payload.get("matched_profile_id") is None
    finally:
        check_l.close()

    # Static paper-doll avatar preserved independently of biometric wipe
    assert avatar_file.is_file()


def test_detect_avatar_anchor_yunet_alignment_and_fallbacks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import cv2

    models_dir = tmp_path / "models"
    models_dir.mkdir()
    yunet_file = models_dir / "yunet_test.onnx"
    yunet_file.write_bytes(b"FAKE_YUNET")

    settings = Settings(
        data_dir=tmp_path / "data",
        models_dir=models_dir,
        yunet_model_file="yunet_test.onnx",
    )
    raw_jpeg = _make_jpeg_bytes(256, 256, color=(200, 180, 160))

    # Missing model -> graceful None
    missing_settings = Settings(
        data_dir=tmp_path / "data2",
        models_dir=tmp_path / "empty_models",
        yunet_model_file="missing.onnx",
    )
    assert detect_avatar_anchor(raw_jpeg, settings=missing_settings) is None

    # Synthetic tilted face inside 512x512 crop: eyes slightly tilted down-right (+10 deg)
    class _StubDetector:
        def __init__(self, faces: np.ndarray | None) -> None:
            self._faces = faces

        def detect(self, bgr: np.ndarray) -> tuple[int, np.ndarray | None]:
            _ = bgr
            return (1, self._faces)

    # Zero faces -> None
    monkeypatch.setattr(
        cv2.FaceDetectorYN,
        "create",
        lambda *args, **kwargs: _StubDetector(None),
    )
    assert detect_avatar_anchor(raw_jpeg, settings=settings) is None

    # One face slightly off-center (bw=240, bh=260, tilted eyes, nose around (280, 260))
    row = np.array(
        [
            [140.0, 120.0, 240.0, 260.0, 220.0, 210.0, 320.0, 227.6, 275.0, 262.0, 0, 0, 0, 0, 0.96]
        ],
        dtype=np.float32,
    )
    monkeypatch.setattr(
        cv2.FaceDetectorYN,
        "create",
        lambda *args, **kwargs: _StubDetector(row),
    )
    anchor = detect_avatar_anchor(raw_jpeg, settings=settings)
    assert anchor is not None
    # Tilted down-right eyes yield negative rot_deg to level horizontally
    assert -20.0 <= anchor.rot_deg < -5.0
    assert 0.25 <= anchor.cx <= 0.75
    assert 0.25 <= anchor.cy <= 0.75
    assert 0.70 <= anchor.scale <= 1.45

    # Extreme tilt & tiny face get clamped safely
    extreme_row = np.array(
        [[10.0, 10.0, 30.0, 30.0, 10.0, 10.0, 20.0, 40.0, 15.0, 25.0, 0, 0, 0, 0, 0.9]],
        dtype=np.float32,
    )
    monkeypatch.setattr(
        cv2.FaceDetectorYN,
        "create",
        lambda *args, **kwargs: _StubDetector(extreme_row),
    )
    clamped = detect_avatar_anchor(raw_jpeg, settings=settings)
    assert clamped is not None
    assert clamped.rot_deg == -20.0
    assert clamped.cx == 0.25
    assert clamped.cy == 0.25
    assert clamped.scale == 1.45


def test_evaluate_body_action_face_head_and_hand_gestures() -> None:
    """Validate pure-Python face/head/hand action detection in AttentionEngine."""
    engine = AttentionEngine()

    # 1. Multi-frame nod_yes: dip down then recover
    r1 = engine.evaluate_body_action(
        "s1",
        "nod_yes",
        faces_count=1,
        luma=120.0,
        yaw=0.0,
        pitch=-14.0,
        blendshapes={},
        hand_gesture=None,
        hand_score=0.0,
        gesture_available=False,
        baseline_yaw=0.0,
        baseline_pitch=0.0,
        now=1.0,
    )
    assert r1.matched is False and r1.progress == 0.5
    r2 = engine.evaluate_body_action(
        "s1",
        "nod_yes",
        faces_count=1,
        luma=120.0,
        yaw=0.0,
        pitch=-1.0,
        blendshapes={},
        hand_gesture=None,
        hand_score=0.0,
        gesture_available=False,
        baseline_yaw=0.0,
        baseline_pitch=0.0,
        now=1.5,
    )
    assert r2.matched is True and r2.detected_action == "nod_yes" and r2.progress == 1.0

    # 2. Multi-frame shake_no: swing left then right
    engine.evaluate_body_action(
        "s2",
        "shake_no",
        faces_count=1,
        luma=120.0,
        yaw=-20.0,
        pitch=0.0,
        blendshapes={},
        hand_gesture=None,
        hand_score=0.0,
        gesture_available=False,
        baseline_yaw=0.0,
        baseline_pitch=0.0,
        now=2.0,
    )
    rs2 = engine.evaluate_body_action(
        "s2",
        "shake_no",
        faces_count=1,
        luma=120.0,
        yaw=22.0,
        pitch=0.0,
        blendshapes={},
        hand_gesture=None,
        hand_score=0.0,
        gesture_available=False,
        baseline_yaw=0.0,
        baseline_pitch=0.0,
        now=2.6,
    )
    assert rs2.matched is True and rs2.detected_action == "shake_no"

    # 3. Blendshape smile_big requires 2 confirming frames
    bs_smile = {"mouthSmileLeft": 0.65, "mouthSmileRight": 0.62}
    sm1 = engine.evaluate_body_action(
        "s3",
        "smile_big",
        faces_count=1,
        luma=120.0,
        yaw=0.0,
        pitch=0.0,
        blendshapes=bs_smile,
        hand_gesture=None,
        hand_score=0.0,
        gesture_available=False,
        baseline_yaw=0.0,
        baseline_pitch=0.0,
        now=3.0,
    )
    assert sm1.matched is False and sm1.progress == 0.5
    sm2 = engine.evaluate_body_action(
        "s3",
        "smile_big",
        faces_count=1,
        luma=120.0,
        yaw=0.0,
        pitch=0.0,
        blendshapes=bs_smile,
        hand_gesture=None,
        hand_score=0.0,
        gesture_available=False,
        baseline_yaw=0.0,
        baseline_pitch=0.0,
        now=3.5,
    )
    assert sm2.matched is True and sm2.detected_action == "smile_big"

    # 4. Hand gesture without model reports gesture_available=False gracefully
    gh_off = engine.evaluate_body_action(
        "s4",
        "thumb_up",
        faces_count=1,
        luma=120.0,
        yaw=0.0,
        pitch=0.0,
        blendshapes={},
        hand_gesture=None,
        hand_score=0.0,
        gesture_available=False,
        baseline_yaw=0.0,
        baseline_pitch=0.0,
        now=4.0,
    )
    assert gh_off.matched is False and gh_off.gesture_available is False

    # 5. Hand gesture with model requires 2 confirming frames
    engine.evaluate_body_action(
        "s4",
        "thumb_up",
        faces_count=1,
        luma=120.0,
        yaw=0.0,
        pitch=0.0,
        blendshapes={},
        hand_gesture="Thumb_Up",
        hand_score=0.88,
        gesture_available=True,
        baseline_yaw=0.0,
        baseline_pitch=0.0,
        now=4.5,
    )
    gh_ok = engine.evaluate_body_action(
        "s4",
        "thumb_up",
        faces_count=1,
        luma=120.0,
        yaw=0.0,
        pitch=0.0,
        blendshapes={},
        hand_gesture="Thumb_Up",
        hand_score=0.91,
        gesture_available=True,
        baseline_yaw=0.0,
        baseline_pitch=0.0,
        now=5.0,
    )
    assert gh_ok.matched is True and gh_ok.detected_action == "thumb_up"

    # 6. Low luma fails softly
    dark = engine.evaluate_body_action(
        "s5",
        "open_mouth",
        faces_count=1,
        luma=10.0,
        yaw=0.0,
        pitch=0.0,
        blendshapes={"jawOpen": 0.8},
        hand_gesture=None,
        hand_score=0.0,
        gesture_available=False,
        baseline_yaw=0.0,
        baseline_pitch=0.0,
        now=6.0,
    )
    assert dark.matched is False and "暗" in dark.feedback_zh
