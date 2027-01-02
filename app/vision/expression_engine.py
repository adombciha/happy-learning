"""Pure-Python 52-d MediaPipe blendshapes expression classifier & session tracker.

IMPORTANT: Zero [vision] imports (cv2, mediapipe, numpy) are permitted here.
"""

from __future__ import annotations

import math
import struct
import threading
import time
from collections.abc import Sequence
from dataclasses import dataclass, field

# Canonical 52 ARKit / MediaPipe FaceLandmarker blendshape names.
BLENDSHAPE_NAMES: tuple[str, ...] = (
    "_neutral",
    "browDownLeft",
    "browDownRight",
    "browInnerUp",
    "browOuterUpLeft",
    "browOuterUpRight",
    "cheekPuff",
    "cheekSquintLeft",
    "cheekSquintRight",
    "eyeBlinkLeft",
    "eyeBlinkRight",
    "eyeLookDownLeft",
    "eyeLookDownRight",
    "eyeLookInLeft",
    "eyeLookInRight",
    "eyeLookOutLeft",
    "eyeLookOutRight",
    "eyeLookUpLeft",
    "eyeLookUpRight",
    "eyeSquintLeft",
    "eyeSquintRight",
    "eyeWideLeft",
    "eyeWideRight",
    "jawForward",
    "jawLeft",
    "jawOpen",
    "jawRight",
    "mouthClose",
    "mouthDimpleLeft",
    "mouthDimpleRight",
    "mouthFrownLeft",
    "mouthFrownRight",
    "mouthFunnel",
    "mouthLeft",
    "mouthLowerDownLeft",
    "mouthLowerDownRight",
    "mouthPressLeft",
    "mouthPressRight",
    "mouthPucker",
    "mouthRight",
    "mouthRollLower",
    "mouthRollUpper",
    "mouthShrugLower",
    "mouthShrugUpper",
    "mouthSmileLeft",
    "mouthSmileRight",
    "mouthStretchLeft",
    "mouthStretchRight",
    "mouthUpperUpLeft",
    "mouthUpperUpRight",
    "noseSneerLeft",
    "noseSneerRight",
)

EXPRESSION_LABELS: tuple[str, ...] = ("FOCUSED", "HAPPY", "PUZZLED", "DISCOURAGED")
_MIN_CLASSIFY_SCORE = 0.25
_PERSIST_MIN_INTERVAL_SEC = 6.0
_PERSIST_CHANGE_MIN_CONF = 0.35
_EMA_ALPHA = 0.45


def _clamp01(value: float) -> float:
    return max(0.0, min(1.0, float(value)))


def pack_blendshapes_208b(blendshapes: dict[str, float]) -> bytes:
    """Pack canonical 52 blendshape scores into a 208-byte little-endian float32 blob."""
    vals = [_clamp01(blendshapes.get(name, 0.0)) for name in BLENDSHAPE_NAMES]
    return struct.pack("<52f", *vals)


def unpack_blendshapes_208b(blob: bytes) -> tuple[float, ...]:
    """Unpack a 208-byte little-endian float32 blob into 52 blendshape scores."""
    if len(blob) != 208:
        raise ValueError(f"Expected 208-byte blendshape blob, got {len(blob)} bytes.")
    return struct.unpack("<52f", blob)


def _cosine_similarity(vec_a: Sequence[float], vec_b: Sequence[float]) -> float:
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


def _blendshapes_to_vector(blendshapes: dict[str, float]) -> tuple[float, ...]:
    return tuple(_clamp01(blendshapes.get(name, 0.0)) for name in BLENDSHAPE_NAMES)


def score_expression_heuristic(
    blendshapes: dict[str, float],
    *,
    delta_yaw: float | None = None,
    delta_pitch: float | None = None,
) -> dict[str, float]:
    """Compute zero-shot heuristic scores in [0, 1] for FOCUSED/HAPPY/PUZZLED/DISCOURAGED."""
    smile = 0.5 * (
        _clamp01(blendshapes.get("mouthSmileLeft", 0.0))
        + _clamp01(blendshapes.get("mouthSmileRight", 0.0))
    )
    cheek_squint = 0.5 * (
        _clamp01(blendshapes.get("cheekSquintLeft", 0.0))
        + _clamp01(blendshapes.get("cheekSquintRight", 0.0))
    )
    brow_down = 0.5 * (
        _clamp01(blendshapes.get("browDownLeft", 0.0))
        + _clamp01(blendshapes.get("browDownRight", 0.0))
    )
    brow_inner_up = _clamp01(blendshapes.get("browInnerUp", 0.0))
    brow_asym = abs(
        _clamp01(blendshapes.get("browOuterUpLeft", 0.0))
        - _clamp01(blendshapes.get("browOuterUpRight", 0.0))
    )
    eye_squint = 0.5 * (
        _clamp01(blendshapes.get("eyeSquintLeft", 0.0))
        + _clamp01(blendshapes.get("eyeSquintRight", 0.0))
    )
    frown = 0.5 * (
        _clamp01(blendshapes.get("mouthFrownLeft", 0.0))
        + _clamp01(blendshapes.get("mouthFrownRight", 0.0))
    )
    mouth_lower = 0.5 * (
        _clamp01(blendshapes.get("mouthLowerDownLeft", 0.0))
        + _clamp01(blendshapes.get("mouthLowerDownRight", 0.0))
    )
    head_down_boost = 0.12 if (delta_pitch is not None and delta_pitch < -8.0) else 0.0
    steady_gaze = 1.0 if (delta_yaw is None or abs(delta_yaw) <= 18.0) else 0.35

    happy = _clamp01(0.75 * smile + 0.35 * cheek_squint)
    puzzled = _clamp01(
        0.55 * brow_down + 0.30 * brow_inner_up + 0.35 * brow_asym + 0.25 * eye_squint
    )
    discouraged = _clamp01(
        0.60 * frown + 0.30 * brow_inner_up + 0.20 * mouth_lower + head_down_boost
    )
    # High neutral stillness without strong smile/frown/furrow maps cleanly to FOCUSED.
    distraction = max(happy, puzzled, discouraged)
    focused = _clamp01(steady_gaze * (0.72 - 0.85 * distraction))

    return {
        "FOCUSED": round(focused, 4),
        "HAPPY": round(happy, 4),
        "PUZZLED": round(puzzled, 4),
        "DISCOURAGED": round(discouraged, 4),
    }


def classify_expression(
    blendshapes: dict[str, float],
    *,
    prototypes_by_label: dict[str, list[bytes]] | None = None,
    delta_yaw: float | None = None,
    delta_pitch: float | None = None,
) -> tuple[str, float, dict[str, float]]:
    """Classify expression blending zero-shot heuristics and per-child 52-d prototypes."""
    heur = score_expression_heuristic(blendshapes, delta_yaw=delta_yaw, delta_pitch=delta_pitch)
    scores: dict[str, float] = dict(heur)

    if prototypes_by_label:
        cand_vec = _blendshapes_to_vector(blendshapes)
        for label in EXPRESSION_LABELS:
            blobs = prototypes_by_label.get(label)
            if not blobs:
                continue
            unpacked = [unpack_blendshapes_208b(b) for b in blobs if len(b) == 208]
            if not unpacked:
                continue
            centroid = tuple(
                sum(v[i] for v in unpacked) / len(unpacked) for i in range(len(BLENDSHAPE_NAMES))
            )
            proto_sim = _clamp01(_cosine_similarity(cand_vec, centroid))
            scores[label] = round(_clamp01(0.70 * proto_sim + 0.30 * heur[label]), 4)

    best_label = max(EXPRESSION_LABELS, key=lambda lbl: scores[lbl])
    best_score = float(scores[best_label])
    if best_score < _MIN_CLASSIFY_SCORE:
        return ("NEUTRAL", round(best_score, 4), scores)
    return (best_label, round(best_score, 4), scores)


@dataclass
class _SessionExprState:
    ema_scores: dict[str, float] = field(default_factory=dict)
    last_label: str | None = None
    last_variant_id: str | None = None
    last_persisted_ts: float = 0.0
    pending_event: tuple[str, float, str | None] | None = None


class ExpressionSessionTracker:
    """Thread-safe EMA smoother and telemetry throttler for expression observations."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._sessions: dict[str, _SessionExprState] = {}

    def record(
        self,
        session_id: str,
        *,
        label: str,
        confidence: float,
        scores: dict[str, float],
        variant_id: str | None = None,
        now: float | None = None,
    ) -> bool:
        """Smooth scores with EMA and queue a throttled event when noteworthy."""
        ts = float(now if now is not None else time.monotonic())
        with self._lock:
            st = self._sessions.setdefault(session_id, _SessionExprState())
            if not st.ema_scores:
                st.ema_scores = {k: float(v) for k, v in scores.items()}
            else:
                for k, v in scores.items():
                    prev = st.ema_scores.get(k, float(v))
                    st.ema_scores[k] = round(_EMA_ALPHA * float(v) + (1.0 - _EMA_ALPHA) * prev, 4)

            if st.ema_scores:
                smooth_label = max(EXPRESSION_LABELS, key=lambda lbl: st.ema_scores.get(lbl, 0.0))
                smooth_conf = float(st.ema_scores.get(smooth_label, confidence))
                if smooth_conf < _MIN_CLASSIFY_SCORE:
                    smooth_label = "NEUTRAL"
            else:
                smooth_label = label
                smooth_conf = confidence

            variant_changed = variant_id is not None and variant_id != st.last_variant_id
            label_changed = (
                smooth_label != st.last_label and smooth_conf >= _PERSIST_CHANGE_MIN_CONF
            )
            interval_elapsed = (ts - st.last_persisted_ts) >= _PERSIST_MIN_INTERVAL_SEC

            if variant_changed or label_changed or interval_elapsed or st.last_label is None:
                st.last_label = smooth_label
                st.last_variant_id = variant_id
                st.last_persisted_ts = ts
                st.pending_event = (smooth_label, round(smooth_conf, 4), variant_id)
                return True
            return False

    def pop_pending_event(self, session_id: str) -> tuple[str, float, str | None] | None:
        """Pop the latest queued throttled expression event for persistence."""
        with self._lock:
            st = self._sessions.get(session_id)
            if st is None or st.pending_event is None:
                return None
            ev = st.pending_event
            st.pending_event = None
            return ev

    def clear_session(self, session_id: str) -> None:
        """Remove expression tracking state when a session ends."""
        with self._lock:
            self._sessions.pop(session_id, None)
