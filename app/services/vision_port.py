"""VisionPort protocol and NullVisionPort M1 fallback.

IMPORTANT: Zero [vision] imports (cv2, mediapipe, numpy) are permitted here.
"""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable

from app.config import ATTENTION_SCORE_INIT, SFACE_MARGIN, SFACE_TOP1
from app.schemas import (
    AvatarAnchor,
    BodyActionCode,
    FaceScanResponse,
    VisionActionResponse,
    VisionFrameResponse,
)


@runtime_checkable
class VisionPort(Protocol):
    """Port interface decoupling M1 core routes/services from M2 VisionManager."""

    def scan_face(
        self,
        device_id: str,
        raw_bytes: bytes,
        embeddings_by_profile: dict[str, list[bytes]] | None = None,
        *,
        sface_top1: float = SFACE_TOP1,
        sface_margin: float = SFACE_MARGIN,
        now: float | None = None,
    ) -> FaceScanResponse:
        """Run face recognition scan against enrolled twin embeddings."""
        ...

    def evaluate_attention(
        self,
        session_id: str,
        device_id: str,
        raw_bytes: bytes,
        *,
        game_phase: str = "ENCOUNTER",
        last_touch_age_sec: float = 999.0,
        baseline_yaw: float | None = None,
        baseline_pitch: float | None = None,
        calibration_active: bool = False,
        expression_prototypes: dict[str, list[bytes]] | None = None,
        variant_id: str | None = None,
        now: float | None = None,
    ) -> VisionFrameResponse:
        """Evaluate attention state for a single JPEG frame."""
        ...

    def detect_body_action(
        self,
        session_id: str,
        device_id: str,
        raw_bytes: bytes,
        *,
        expected_action: BodyActionCode,
        baseline_yaw: float | None = None,
        baseline_pitch: float | None = None,
        now: float | None = None,
    ) -> VisionActionResponse:
        """Evaluate face/head/hand comprehension action for a single JPEG frame."""
        ...

    def consume_nudge(self, session_id: str) -> bool:
        """Consume pending nudge_ready flag for authoritative heartbeat delivery."""
        ...

    def get_session_summary(self, session_id: str) -> dict[str, Any]:
        """Return attention EMA score, state breakdown, and last state for session_id."""
        ...

    def clear_session(self, session_id: str) -> None:
        """Remove attention, action, and expression state for an ended session."""
        ...

    def pop_expression_to_persist(
        self, session_id: str
    ) -> tuple[str, float, str | None] | None:
        """Pop the next queued expression reaction event for telemetry persistence."""
        ...

    def enroll_face(
        self,
        profile_id: str,
        raw_bytes: bytes,
        lighting_tag: str = "daylight",
        reset: bool = False,
    ) -> bytes:
        """Extract a 128-d SFace float32 embedding (512 bytes) from an enrollment image."""
        ...

    def extract_expression_vector(self, raw_bytes: bytes) -> bytes:
        """Extract a 52-d float32 blendshapes vector (208 bytes) for calibration."""
        ...

    def cartoonize_avatar(
        self,
        raw_bytes: bytes,
        anchor: AvatarAnchor | dict[str, Any] | None = None,
        style: str = "cartoon",
    ) -> bytes:
        """Crop, optionally cartoonize, and return EXIF-stripped .webp bytes."""
        ...

    def detect_avatar_anchor(self, raw_bytes: bytes) -> AvatarAnchor | None:
        """Detect primary face anchor locally for automatic paper-doll alignment."""
        ...

    def store_calibration_frame(
        self, device_id: str, jpeg_bytes: bytes, now: float | None = None
    ) -> None:
        """Store a RAM-only calibration JPEG frame with bounded <= 60s TTL."""
        ...

    def get_calibration_frame(self, device_id: str, now: float | None = None) -> bytes | None:
        """Return latest annotated RAM-only JPEG calibration frame for device_id, if any."""
        ...

    def clear_calibration(self, device_id: str | None = None) -> None:
        """Clear RAM-cached calibration frames for one or all devices."""
        ...

    def health_status(self) -> dict[str, Any]:
        """Return vision subsystem health metadata."""
        ...

    def shutdown(self) -> None:
        """Gracefully shut down any vision worker subprocesses."""
        ...


class _NullAttentionEngine:
    """Minimal read-only attention summary stub for M1 mode."""

    def get_session_summary(self, session_id: str) -> dict[str, Any]:
        _ = session_id
        return {
            "score": ATTENTION_SCORE_INIT,
            "last_state": "SIGNAL_LOST",
            "breakdown": {
                "ENGAGED": 0.0,
                "THINKING_DOWN": 0.0,
                "OFF_AXIS": 0.0,
                "AWAY": 0.0,
            },
        }

    def clear_session(self, session_id: str) -> None:
        _ = session_id

    def pop_expression_to_persist(self, session_id: str) -> tuple[str, float, str | None] | None:
        _ = session_id
        return None


class NullVisionPort:
    """M1 fallback implementation used when VISION_ENABLED=false."""

    def __init__(self) -> None:
        self._engine = _NullAttentionEngine()

    def scan_face(
        self,
        device_id: str,
        raw_bytes: bytes,
        embeddings_by_profile: dict[str, list[bytes]] | None = None,
        *,
        sface_top1: float = SFACE_TOP1,
        sface_margin: float = SFACE_MARGIN,
        now: float | None = None,
    ) -> FaceScanResponse:
        _ = (device_id, raw_bytes, embeddings_by_profile, sface_top1, sface_margin, now)
        return FaceScanResponse(
            decision="unavailable",
            matched_profile_id=None,
            top1_cosine=0.0,
            margin=0.0,
            faces_count=0,
            baseline_yaw=None,
            baseline_pitch=None,
            luma=0.0,
        )

    def evaluate_attention(
        self,
        session_id: str,
        device_id: str,
        raw_bytes: bytes,
        *,
        game_phase: str = "ENCOUNTER",
        last_touch_age_sec: float = 999.0,
        baseline_yaw: float | None = None,
        baseline_pitch: float | None = None,
        calibration_active: bool = False,
        expression_prototypes: dict[str, list[bytes]] | None = None,
        variant_id: str | None = None,
        now: float | None = None,
    ) -> VisionFrameResponse:
        _ = (
            session_id,
            device_id,
            raw_bytes,
            game_phase,
            last_touch_age_sec,
            baseline_yaw,
            baseline_pitch,
            calibration_active,
            expression_prototypes,
            variant_id,
            now,
        )
        return VisionFrameResponse(
            ml_available=False,
            attention_state="SIGNAL_LOST",
            retry_after_sec=None,
        )

    def detect_body_action(
        self,
        session_id: str,
        device_id: str,
        raw_bytes: bytes,
        *,
        expected_action: BodyActionCode,
        baseline_yaw: float | None = None,
        baseline_pitch: float | None = None,
        now: float | None = None,
    ) -> VisionActionResponse:
        _ = (session_id, device_id, raw_bytes, expected_action, baseline_yaw, baseline_pitch, now)
        return VisionActionResponse(
            ml_available=False,
            gesture_available=False,
            matched=False,
            progress=0.0,
            feedback_zh="目前為純觸控模式，請點下方動作按鈕！",
            feedback_code="touch_only_mode",
        )

    def consume_nudge(self, session_id: str) -> bool:
        _ = session_id
        return False

    def get_session_summary(self, session_id: str) -> dict[str, Any]:
        return self._engine.get_session_summary(session_id)

    def clear_session(self, session_id: str) -> None:
        self._engine.clear_session(session_id)

    def pop_expression_to_persist(
        self, session_id: str
    ) -> tuple[str, float, str | None] | None:
        return self._engine.pop_expression_to_persist(session_id)

    def enroll_face(
        self,
        profile_id: str,
        raw_bytes: bytes,
        lighting_tag: str = "daylight",
        reset: bool = False,
    ) -> bytes:
        _ = (profile_id, raw_bytes, lighting_tag, reset)
        raise RuntimeError("Vision subsystem is disabled.")

    def extract_expression_vector(self, raw_bytes: bytes) -> bytes:
        _ = raw_bytes
        raise RuntimeError("Vision subsystem is disabled.")

    def cartoonize_avatar(
        self,
        raw_bytes: bytes,
        anchor: AvatarAnchor | dict[str, Any] | None = None,
        style: str = "cartoon",
    ) -> bytes:
        _ = (raw_bytes, anchor, style)
        return b""

    def detect_avatar_anchor(self, raw_bytes: bytes) -> AvatarAnchor | None:
        _ = raw_bytes
        return None

    def store_calibration_frame(
        self, device_id: str, jpeg_bytes: bytes, now: float | None = None
    ) -> None:
        _ = (device_id, jpeg_bytes, now)

    def get_calibration_frame(self, device_id: str, now: float | None = None) -> bytes | None:
        _ = (device_id, now)
        return None

    def clear_calibration(self, device_id: str | None = None) -> None:
        _ = device_id

    def health_status(self) -> dict[str, Any]:
        return {
            "vision_ready": False,
            "circuit_state": "CLOSED",
            "worker_alive": False,
            "consecutive_timeouts": 0,
            "retry_after_sec": None,
        }

    def shutdown(self) -> None:
        return None
