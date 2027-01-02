"""Main-process stateful tracking for face-scan voting, attention EMA, nudges, and calibration.

This module intentionally imports ONLY stdlib + app.config + app.schemas (zero [vision] ML libs)
so all attention scoring, SFace Top-3 matching, and TTL calibration rules remain fast and pure.
"""

from __future__ import annotations

import math
import struct
import threading
import time
from collections import deque
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from app.config import (
    ATTENTION_SCORE_INIT,
    ATTENTION_STATE_SCORES,
    CALIBRATION_TTL_MAX_SEC,
    EMA_ALPHA,
    EMA_CONFIRM_SEC,
    FACE_SCAN_VOTE_FRAMES,
    FACE_SCAN_VOTE_REQUIRED,
    FACE_SCAN_VOTE_WINDOW_SEC,
    LUMA_MIN,
    NUDGE_AWAY_SEC,
    NUDGE_COOLDOWN_SEC,
    PITCH_THINKING_DOWN_DEG,
    SFACE_MARGIN,
    SFACE_TOP1,
    TOUCH_OVERRIDE_SEC,
    YAW_OFF_AXIS_DEG,
)
from app.schemas import AttentionState, BodyActionCode, FaceScanResponse, VisionActionResponse
from app.vision.expression_engine import ExpressionSessionTracker, classify_expression

_GESTURE_LABEL_MAP: dict[str, BodyActionCode] = {
    "Thumb_Up": "thumb_up",
    "Open_Palm": "open_palm",
    "Victory": "victory",
    "Pointing_Up": "point_up",
    "Closed_Fist": "closed_fist",
}
_HAND_ACTION_CODES = frozenset(_GESTURE_LABEL_MAP.values())
_ACTION_WINDOW_SEC = 2.5


def unpack_embedding_512b(blob: bytes) -> tuple[float, ...]:
    """Unpack a 512-byte little-endian float32 SFace embedding into 128 floats."""
    if len(blob) != 512:
        raise ValueError(f"Expected 512-byte embedding blob, got {len(blob)} bytes.")
    return struct.unpack("<128f", blob)


def cosine_similarity(vec_a: Sequence[float], vec_b: Sequence[float]) -> float:
    """Compute cosine similarity between two equal-length vectors."""
    if len(vec_a) != len(vec_b) or not vec_a:
        raise ValueError("Vectors must have equal non-zero length.")
    dot = 0.0
    norm_a = 0.0
    norm_b = 0.0
    for a, b in zip(vec_a, vec_b, strict=True):
        dot += a * b
        norm_a += a * a
        norm_b += b * b
    denom = math.sqrt(norm_a) * math.sqrt(norm_b)
    if denom <= 0.0:
        return 0.0
    return dot / denom


def _angle_diff_deg(current: float, baseline: float) -> float:
    """Compute signed shortest angular difference (current - baseline) in [-180, 180]."""
    diff = (current - baseline + 180.0) % 360.0 - 180.0
    return diff


def match_embeddings_top3(
    candidate_vec: Sequence[float],
    enrolled_by_profile: dict[str, list[bytes | Sequence[float]]],
    *,
    sface_top1: float = SFACE_TOP1,
    sface_margin: float = SFACE_MARGIN,
) -> tuple[str | None, float, float]:
    """Rank profiles by Top-3 cosine mean and apply SFACE_TOP1 + SFACE_MARGIN gates."""
    profile_scores: list[tuple[str, float]] = []
    for profile_id, entries in enrolled_by_profile.items():
        if not entries:
            continue
        sims: list[float] = []
        for entry in entries:
            vec = unpack_embedding_512b(entry) if isinstance(entry, (bytes, bytearray)) else entry
            sims.append(cosine_similarity(candidate_vec, vec))
        sims.sort(reverse=True)
        top_k = sims[:3]
        top3_mean = sum(top_k) / len(top_k)
        profile_scores.append((profile_id, top3_mean))

    if not profile_scores:
        return (None, 0.0, 0.0)

    profile_scores.sort(key=lambda item: item[1], reverse=True)
    best_profile, top1_score = profile_scores[0]
    second_score = profile_scores[1][1] if len(profile_scores) > 1 else 0.0
    margin = top1_score - second_score

    if top1_score >= sface_top1 and margin >= sface_margin:
        return (best_profile, top1_score, margin)
    return (None, top1_score, margin)


@dataclass
class _VoteSample:
    ts: float
    candidate_profile_id: str | None
    baseline_yaw: float | None
    baseline_pitch: float | None


@dataclass
class SessionAttentionState:
    score: int = ATTENTION_SCORE_INIT
    last_state: AttentionState = "ENGAGED"
    baseline_yaw: float | None = None
    baseline_pitch: float | None = None
    inattentive_since: float | None = None
    ema_low_since: float | None = None
    last_nudge_ts: float | None = None
    nudge_pending: bool = False
    state_counts: dict[str, int] = field(
        default_factory=lambda: {
            "ENGAGED": 0,
            "THINKING_DOWN": 0,
            "OFF_AXIS": 0,
            "AWAY": 0,
        }
    )


@dataclass
class _ActionSample:
    ts: float
    rel_yaw: float | None
    rel_pitch: float | None
    instant_action: BodyActionCode | None


@dataclass
class _CalibrationEntry:
    jpeg_bytes: bytes
    expires_at: float


class AttentionEngine:
    """Thread-safe main-process state store for face-scan voting, attention EMA, and calibration."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._scan_votes: dict[str, deque[_VoteSample]] = {}
        self._sessions: dict[str, SessionAttentionState] = {}
        self._action_samples: dict[str, deque[_ActionSample]] = {}
        self._calibration_frames: dict[str, _CalibrationEntry] = {}
        self._expression_tracker = ExpressionSessionTracker()

    def evaluate_face_scan(
        self,
        device_id: str,
        *,
        faces_count: int,
        luma: float,
        embedding_512b: bytes | None,
        baseline_yaw: float | None,
        baseline_pitch: float | None,
        enrolled_by_profile: dict[str, list[bytes | Sequence[float]]],
        sface_top1: float = SFACE_TOP1,
        sface_margin: float = SFACE_MARGIN,
        now: float | None = None,
    ) -> FaceScanResponse:
        """Apply luma, faces==1, Top-3 SFace thresholds, and 2s 2-of-3-frame vote."""
        ts = float(now if now is not None else time.monotonic())

        if luma < LUMA_MIN:
            return FaceScanResponse(
                decision="dark",
                matched_profile_id=None,
                top1_cosine=0.0,
                margin=0.0,
                faces_count=faces_count,
                luma=luma,
            )

        if faces_count == 0:
            return FaceScanResponse(
                decision="no_face",
                matched_profile_id=None,
                top1_cosine=0.0,
                margin=0.0,
                faces_count=0,
                luma=luma,
            )

        if faces_count != 1:
            return FaceScanResponse(
                decision="multi_face",
                matched_profile_id=None,
                top1_cosine=0.0,
                margin=0.0,
                faces_count=faces_count,
                luma=luma,
            )

        if embedding_512b is None:
            return FaceScanResponse(
                decision="ambiguous",
                matched_profile_id=None,
                top1_cosine=0.0,
                margin=0.0,
                faces_count=1,
                luma=luma,
            )

        candidate_vec = unpack_embedding_512b(embedding_512b)
        candidate_profile, top1_score, margin = match_embeddings_top3(
            candidate_vec,
            enrolled_by_profile,
            sface_top1=sface_top1,
            sface_margin=sface_margin,
        )

        with self._lock:
            window = self._scan_votes.setdefault(
                device_id, deque(maxlen=FACE_SCAN_VOTE_FRAMES)
            )
            # Prune samples outside the 2.0s voting window
            while window and (ts - window[0].ts) > FACE_SCAN_VOTE_WINDOW_SEC:
                window.popleft()

            window.append(
                _VoteSample(
                    ts=ts,
                    candidate_profile_id=candidate_profile,
                    baseline_yaw=baseline_yaw,
                    baseline_pitch=baseline_pitch,
                )
            )

            # Check 2-of-3 majority within the 2.0s window
            counts: dict[str, int] = {}
            for sample in window:
                if sample.candidate_profile_id is not None:
                    counts[sample.candidate_profile_id] = (
                        counts.get(sample.candidate_profile_id, 0) + 1
                    )

            for profile_id, vote_count in counts.items():
                if vote_count >= FACE_SCAN_VOTE_REQUIRED:
                    window.clear()
                    return FaceScanResponse(
                        decision="match",
                        matched_profile_id=profile_id,
                        top1_cosine=round(top1_score, 4),
                        margin=round(margin, 4),
                        faces_count=1,
                        baseline_yaw=baseline_yaw,
                        baseline_pitch=baseline_pitch,
                        luma=luma,
                    )

        return FaceScanResponse(
            decision="ambiguous",
            matched_profile_id=None,
            top1_cosine=round(top1_score, 4),
            margin=round(margin, 4),
            faces_count=1,
            baseline_yaw=None,
            baseline_pitch=None,
            luma=luma,
        )

    def clear_scan_votes(self, device_id: str | None = None) -> None:
        """Reset cached face-scan votes for a device or all devices."""
        with self._lock:
            if device_id is None:
                self._scan_votes.clear()
            else:
                self._scan_votes.pop(device_id, None)

    def update_attention(
        self,
        session_id: str,
        *,
        faces_count: int,
        luma: float,
        yaw: float | None = None,
        pitch: float | None = None,
        last_touch_age_sec: float = 999.0,
        game_phase: str = "ENCOUNTER",
        baseline_yaw: float | None = None,
        baseline_pitch: float | None = None,
        now: float | None = None,
    ) -> tuple[AttentionState, int]:
        """Classify attention state, update EMA score, and update internal nudge flag.

        Returns (attention_state, current_ema_score). Note: nudge_ready is NEVER returned here;
        only consume_nudge() exposes it for the authoritative heartbeat endpoint.
        """
        ts = float(now if now is not None else time.monotonic())

        with self._lock:
            state_obj = self._sessions.setdefault(session_id, SessionAttentionState())
            if state_obj.baseline_yaw is None and baseline_yaw is not None:
                state_obj.baseline_yaw = baseline_yaw
            if state_obj.baseline_pitch is None and baseline_pitch is not None:
                state_obj.baseline_pitch = baseline_pitch

            # 1. Determine AttentionState
            attention_state: AttentionState
            if last_touch_age_sec <= TOUCH_OVERRIDE_SEC:
                attention_state = "ENGAGED"
            elif luma < LUMA_MIN:
                attention_state = "SIGNAL_LOST"
            elif faces_count <= 0:
                attention_state = "AWAY"
            elif yaw is None or pitch is None:
                attention_state = "SIGNAL_LOST"
            else:
                if state_obj.baseline_yaw is None:
                    state_obj.baseline_yaw = yaw
                if state_obj.baseline_pitch is None:
                    state_obj.baseline_pitch = pitch

                delta_yaw = abs(_angle_diff_deg(yaw, state_obj.baseline_yaw))
                delta_pitch = _angle_diff_deg(pitch, state_obj.baseline_pitch)

                if delta_yaw > YAW_OFF_AXIS_DEG:
                    attention_state = "OFF_AXIS"
                elif delta_pitch < PITCH_THINKING_DOWN_DEG:
                    attention_state = "THINKING_DOWN"
                else:
                    attention_state = "ENGAGED"

            state_obj.last_state = attention_state

            # 2. Update EMA score (SIGNAL_LOST excluded from EMA and denominator)
            state_score = ATTENTION_STATE_SCORES[attention_state]
            if state_score is not None:
                state_obj.score = round(
                    EMA_ALPHA * state_score + (1.0 - EMA_ALPHA) * state_obj.score
                )
                state_obj.state_counts[attention_state] = (
                    state_obj.state_counts.get(attention_state, 0) + 1
                )

            # 3. Evaluate 12s EMA confirm + NUDGE_AWAY_SEC (22s) + NUDGE_COOLDOWN_SEC (105s)
            nudge_allowed_phase = game_phase not in {"LOGIN", "LOCKED"}
            if nudge_allowed_phase and attention_state in {"AWAY", "OFF_AXIS"}:
                if state_obj.inattentive_since is None:
                    state_obj.inattentive_since = ts

                if state_obj.score <= 55:
                    if state_obj.ema_low_since is None:
                        state_obj.ema_low_since = ts
                else:
                    state_obj.ema_low_since = None

                away_elapsed = ts - state_obj.inattentive_since
                ema_elapsed = (
                    (ts - state_obj.ema_low_since)
                    if state_obj.ema_low_since is not None
                    else 0.0
                )
                cooldown_ok = (
                    state_obj.last_nudge_ts is None
                    or (ts - state_obj.last_nudge_ts) >= NUDGE_COOLDOWN_SEC
                )

                if (
                    away_elapsed >= NUDGE_AWAY_SEC
                    and ema_elapsed >= EMA_CONFIRM_SEC
                    and cooldown_ok
                ):
                    state_obj.nudge_pending = True
                    state_obj.last_nudge_ts = ts
                    state_obj.inattentive_since = None
                    state_obj.ema_low_since = None
            elif attention_state in {"ENGAGED", "THINKING_DOWN"}:
                state_obj.inattentive_since = None
                state_obj.ema_low_since = None

            return (attention_state, state_obj.score)

    def consume_nudge(self, session_id: str) -> bool:
        """Consume and clear the pending nudge flag for a session (heartbeat authority only)."""
        with self._lock:
            state_obj = self._sessions.get(session_id)
            if state_obj is None or not state_obj.nudge_pending:
                return False
            state_obj.nudge_pending = False
            return True

    def get_session_summary(self, session_id: str) -> dict[str, Any]:
        """Return current EMA score, state breakdown percentages, and last state."""
        with self._lock:
            state_obj = self._sessions.get(session_id)
            if state_obj is None:
                return {
                    "score": ATTENTION_SCORE_INIT,
                    "last_state": "ENGAGED",
                    "breakdown": {
                        "ENGAGED": 0.0,
                        "THINKING_DOWN": 0.0,
                        "OFF_AXIS": 0.0,
                        "AWAY": 0.0,
                    },
                }
            total = sum(state_obj.state_counts.values())
            breakdown = {
                k: (round(v / total, 4) if total > 0 else 0.0)
                for k, v in state_obj.state_counts.items()
            }
            return {
                "score": state_obj.score,
                "last_state": state_obj.last_state,
                "breakdown": breakdown,
            }

    def clear_session(self, session_id: str) -> None:
        """Remove attention, action, and expression state for an ended session."""
        with self._lock:
            self._sessions.pop(session_id, None)
            self._action_samples.pop(session_id, None)
        self._expression_tracker.clear_session(session_id)

    def update_expression(
        self,
        session_id: str,
        blendshapes: dict[str, float],
        *,
        prototypes_by_label: dict[str, list[bytes]] | None = None,
        yaw: float | None = None,
        pitch: float | None = None,
        baseline_yaw: float | None = None,
        baseline_pitch: float | None = None,
        variant_id: str | None = None,
        now: float | None = None,
    ) -> tuple[str, float, bool]:
        """Classify 52-d blendshapes and queue a throttled parent-only reaction event."""
        with self._lock:
            st = self._sessions.get(session_id)
            by = baseline_yaw if baseline_yaw is not None else (st.baseline_yaw if st else None)
            bp = (
                baseline_pitch
                if baseline_pitch is not None
                else (st.baseline_pitch if st else None)
            )
        delta_yaw = _angle_diff_deg(yaw, by) if (yaw is not None and by is not None) else None
        delta_pitch = (
            _angle_diff_deg(pitch, bp) if (pitch is not None and bp is not None) else None
        )
        label, conf, scores = classify_expression(
            blendshapes,
            prototypes_by_label=prototypes_by_label,
            delta_yaw=delta_yaw,
            delta_pitch=delta_pitch,
        )
        queued = self._expression_tracker.record(
            session_id,
            label=label,
            confidence=conf,
            scores=scores,
            variant_id=variant_id,
            now=now,
        )
        return label, conf, queued

    def pop_expression_to_persist(self, session_id: str) -> tuple[str, float, str | None] | None:
        """Return and clear the next queued expression reaction event for telemetry persistence."""
        return self._expression_tracker.pop_pending_event(session_id)

    def evaluate_body_action(
        self,
        session_id: str,
        expected_action: BodyActionCode,
        *,
        faces_count: int,
        luma: float,
        yaw: float | None,
        pitch: float | None,
        blendshapes: dict[str, float] | None = None,
        hand_gesture: str | None = None,
        hand_score: float = 0.0,
        gesture_available: bool,
        baseline_yaw: float | None,
        baseline_pitch: float | None,
        now: float | None = None,
    ) -> VisionActionResponse:
        """Evaluate one frame of face/head/hand action against expected_action."""
        ts = float(now if now is not None else time.monotonic())
        if expected_action in _HAND_ACTION_CODES and not gesture_available:
            return VisionActionResponse(
                ml_available=True,
                gesture_available=False,
                matched=False,
                progress=0.0,
                feedback_zh="尚未下載手勢模型，請直接點下方動作按鈕！",
                feedback_code="gesture_model_missing",
            )

        if luma < LUMA_MIN:
            return VisionActionResponse(
                ml_available=True,
                gesture_available=gesture_available,
                matched=False,
                progress=0.0,
                feedback_zh="光線有點暗，也可以點下方按鈕喔！",
                feedback_code="low_light",
            )

        if expected_action not in _HAND_ACTION_CODES and faces_count == 0:
            return VisionActionResponse(
                ml_available=True,
                gesture_available=gesture_available,
                matched=False,
                progress=0.0,
                feedback_zh="請把臉或手放進鏡頭前，或點下方按鈕",
                feedback_code="face_or_hand_missing",
            )

        rel_yaw: float | None = None
        if yaw is not None:
            rel_yaw = _angle_diff_deg(yaw, baseline_yaw) if baseline_yaw is not None else yaw
        rel_pitch: float | None = None
        if pitch is not None:
            rel_pitch = (
                _angle_diff_deg(pitch, baseline_pitch) if baseline_pitch is not None else pitch
            )

        bs = blendshapes or {}
        detected: BodyActionCode | None = None
        if hand_gesture and hand_score >= 0.55 and hand_gesture in _GESTURE_LABEL_MAP:
            detected = _GESTURE_LABEL_MAP[hand_gesture]
        elif expected_action == "open_mouth" and float(bs.get("jawOpen", 0.0)) >= 0.42:
            detected = "open_mouth"
        elif expected_action == "smile_big":
            smile_avg = 0.5 * (
                float(bs.get("mouthSmileLeft", 0.0)) + float(bs.get("mouthSmileRight", 0.0))
            )
            if smile_avg >= 0.45:
                detected = "smile_big"
        elif faces_count >= 1:
            if float(bs.get("jawOpen", 0.0)) >= 0.42:
                detected = "open_mouth"
            elif (
                0.5
                * (
                    float(bs.get("mouthSmileLeft", 0.0))
                    + float(bs.get("mouthSmileRight", 0.0))
                )
                >= 0.45
            ):
                detected = "smile_big"
            elif rel_yaw is not None and rel_yaw <= -16.0:
                detected = "look_left"
            elif rel_yaw is not None and rel_yaw >= 16.0:
                detected = "look_right"
            elif rel_pitch is not None and rel_pitch >= 12.0:
                detected = "look_up"

        with self._lock:
            buf = self._action_samples.setdefault(session_id, deque(maxlen=12))
            buf.append(
                _ActionSample(
                    ts=ts,
                    rel_yaw=rel_yaw,
                    rel_pitch=rel_pitch,
                    instant_action=detected,
                )
            )
            while buf and (ts - buf[0].ts) > _ACTION_WINDOW_SEC:
                buf.popleft()
            samples = list(buf)

            if expected_action == "nod_yes":
                pitches = [s.rel_pitch for s in samples if s.rel_pitch is not None]
                dipped_idx = next((i for i, p in enumerate(pitches) if p <= -10.0), None)
                recovered = dipped_idx is not None and any(
                    p >= -4.0 for p in pitches[dipped_idx + 1 :]
                )
                deep_count = sum(1 for p in pitches if p <= -12.0)
                if recovered or deep_count >= 2:
                    buf.clear()
                    return VisionActionResponse(
                        ml_available=True,
                        gesture_available=gesture_available,
                        detected_action="nod_yes",
                        matched=True,
                        progress=1.0,
                        feedback_zh="太棒了！動作完成！",
                        feedback_code="action_matched",
                    )
                if dipped_idx is not None:
                    return VisionActionResponse(
                        ml_available=True,
                        gesture_available=gesture_available,
                        detected_action=detected,
                        matched=False,
                        progress=0.5,
                        feedback_zh="快到了！再點一下頭！",
                        feedback_code="nod_progress",
                    )
                return VisionActionResponse(
                    ml_available=True,
                    gesture_available=gesture_available,
                    detected_action=detected,
                    matched=False,
                    progress=0.0,
                    feedback_zh="試著點點頭回答喔！",
                    feedback_code="nod_prompt",
                )

            if expected_action == "shake_no":
                yaws = [s.rel_yaw for s in samples if s.rel_yaw is not None]
                has_left = any(y <= -14.0 for y in yaws)
                has_right = any(y >= 14.0 for y in yaws)
                if has_left and has_right:
                    buf.clear()
                    return VisionActionResponse(
                        ml_available=True,
                        gesture_available=gesture_available,
                        detected_action="shake_no",
                        matched=True,
                        progress=1.0,
                        feedback_zh="太棒了！動作完成！",
                        feedback_code="action_matched",
                    )
                if has_left or has_right:
                    return VisionActionResponse(
                        ml_available=True,
                        gesture_available=gesture_available,
                        detected_action=detected,
                        matched=False,
                        progress=0.5,
                        feedback_zh="快到了！換另一邊搖一搖！",
                        feedback_code="shake_progress",
                    )
                return VisionActionResponse(
                    ml_available=True,
                    gesture_available=gesture_available,
                    detected_action=detected,
                    matched=False,
                    progress=0.0,
                    feedback_zh="試著左右搖搖頭回答喔！",
                    feedback_code="shake_prompt",
                )

            hits = sum(1 for s in samples if s.instant_action == expected_action)
            if hits >= 2:
                buf.clear()
                return VisionActionResponse(
                    ml_available=True,
                    gesture_available=gesture_available,
                    detected_action=expected_action,
                    matched=True,
                    progress=1.0,
                    feedback_zh="太棒了！動作完成！",
                    feedback_code="action_matched",
                )
            if hits == 1:
                return VisionActionResponse(
                    ml_available=True,
                    gesture_available=gesture_available,
                    detected_action=detected,
                    matched=False,
                    progress=0.5,
                    feedback_zh="快到了！再保持一下下！",
                    feedback_code="hold_progress",
                )
            return VisionActionResponse(
                ml_available=True,
                gesture_available=gesture_available,
                detected_action=detected,
                matched=False,
                progress=0.0,
                feedback_zh="照著句子做做看，或點下方按鈕喔！",
                feedback_code="action_prompt",
            )

    def store_calibration_frame(
        self,
        device_id: str,
        jpeg_bytes: bytes,
        *,
        ttl_sec: int = CALIBRATION_TTL_MAX_SEC,
        now: float | None = None,
    ) -> None:
        """Store RAM-only calibration frame with bounded <= 60s TTL."""
        if not jpeg_bytes:
            return
        ts = float(now if now is not None else time.monotonic())
        clamped_ttl = max(1, min(int(ttl_sec), CALIBRATION_TTL_MAX_SEC))
        with self._lock:
            self._calibration_frames[device_id] = _CalibrationEntry(
                jpeg_bytes=jpeg_bytes,
                expires_at=ts + clamped_ttl,
            )

    def get_calibration_frame(
        self, device_id: str, *, now: float | None = None
    ) -> bytes | None:
        """Return RAM-only calibration frame if present and unexpired; purge if expired."""
        ts = float(now if now is not None else time.monotonic())
        with self._lock:
            entry = self._calibration_frames.get(device_id)
            if entry is None:
                return None
            if ts >= entry.expires_at:
                self._calibration_frames.pop(device_id, None)
                return None
            return entry.jpeg_bytes

    def clear_calibration(self, device_id: str | None = None) -> None:
        """Immediately purge calibration frames from RAM for one or all devices."""
        with self._lock:
            if device_id is None:
                self._calibration_frames.clear()
            else:
                self._calibration_frames.pop(device_id, None)
