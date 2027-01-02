"""Resident Vision Supervisor implementing VisionPort with spawn worker, priority mailbox,
Watchdog kill/respawn, and 30s Half-Open Circuit Breaker.
"""

from __future__ import annotations

import contextlib
import importlib.util
import multiprocessing
import sqlite3
import threading
import time
from collections import deque
from collections.abc import Callable
from concurrent.futures import Future
from dataclasses import dataclass
from multiprocessing.connection import Connection
from typing import Any, Literal

from app.config import (
    SFACE_MARGIN,
    SFACE_TOP1,
    VISION_CIRCUIT_BREAKER_SEC,
    VISION_MAX_CONSECUTIVE_TIMEOUTS,
    VISION_WORKER_TIMEOUT_SEC,
    Settings,
    get_settings,
)
from app.schemas import (
    AvatarAnchor,
    BodyActionCode,
    FaceScanResponse,
    VisionActionResponse,
    VisionFrameResponse,
)
from app.vision import enroll_helper
from app.vision.attention_engine import AttentionEngine
from app.vision.worker import run_worker_loop

CircuitState = Literal["CLOSED", "OPEN", "HALF_OPEN"]


@dataclass
class _PendingJob:
    req_id: int
    device_id: str
    kind: Literal["face_scan", "attention_frame"]
    cmd: str
    payload: dict[str, Any]
    future: Future[dict[str, Any]]
    is_probe: bool = False


class _DeviceMailbox:
    """Per-device priority maxlen=1 drop-oldest mailbox (face_scan > attention_frame)."""

    def __init__(self) -> None:
        self.face_scan: deque[_PendingJob] = deque(maxlen=1)
        self.attention_frame: deque[_PendingJob] = deque(maxlen=1)

    def push(self, job: _PendingJob) -> None:
        target = self.face_scan if job.kind == "face_scan" else self.attention_frame
        if len(target) == target.maxlen:
            dropped = target.popleft()
            if not dropped.future.done():
                dropped.future.set_result({"ok": False, "dropped": True})
        target.append(job)

    def pop_highest_priority(self) -> _PendingJob | None:
        if self.face_scan:
            return self.face_scan.popleft()
        if self.attention_frame:
            return self.attention_frame.popleft()
        return None

    def drain(self) -> list[_PendingJob]:
        jobs: list[_PendingJob] = []
        while self.face_scan:
            jobs.append(self.face_scan.popleft())
        while self.attention_frame:
            jobs.append(self.attention_frame.popleft())
        return jobs


class VisionManager:
    """Supervisor owning a single spawned ML worker (max_workers=1) and AttentionEngine."""

    def __init__(
        self,
        settings: Settings | None = None,
        *,
        worker_target: Callable[[Connection, dict[str, Any]], None] | None = None,
        timeout_sec: float = VISION_WORKER_TIMEOUT_SEC,
        circuit_breaker_sec: float = VISION_CIRCUIT_BREAKER_SEC,
        max_consecutive_timeouts: int = VISION_MAX_CONSECUTIVE_TIMEOUTS,
        clock: Callable[[], float] | None = None,
        engine: AttentionEngine | None = None,
    ) -> None:
        self._settings = settings if settings is not None else get_settings()
        self._worker_target = worker_target if worker_target is not None else run_worker_loop
        self._custom_worker = worker_target is not None
        self._timeout_sec = float(timeout_sec)
        self._circuit_breaker_sec = float(circuit_breaker_sec)
        self._max_consecutive_timeouts = int(max_consecutive_timeouts)
        self._clock = clock if clock is not None else time.monotonic
        self._engine = engine if engine is not None else AttentionEngine()

        self._mp_ctx = multiprocessing.get_context("spawn")
        self._lock = threading.Lock()
        self._cond = threading.Condition(self._lock)
        self._mailboxes: dict[str, _DeviceMailbox] = {}
        self._rr_devices: deque[str] = deque()
        self._req_seq = 0
        self._stopped = False

        # Worker process state
        self._proc: Any = None
        self._parent_conn: Connection | None = None
        self._consecutive_timeouts = 0
        self._circuit_state: CircuitState = "CLOSED"
        self._circuit_opened_at: float | None = None
        self._half_open_in_flight = False

        self._dispatcher_thread = threading.Thread(
            target=self._dispatcher_loop,
            name="vision-supervisor-dispatcher",
            daemon=True,
        )
        self._dispatcher_thread.start()

    @property
    def engine(self) -> AttentionEngine:
        """Return the main-process AttentionEngine instance."""
        return self._engine

    def _resolve_init_config(self) -> dict[str, Any] | None:
        if self._custom_worker:
            return {"custom": True}
        yunet = self._settings.resolve_vision_model_path("yunet")
        sface = self._settings.resolve_vision_model_path("sface")
        landmarker = self._settings.resolve_vision_model_path("landmarker")
        if (
            yunet is None
            or sface is None
            or landmarker is None
            or not yunet.is_file()
            or not sface.is_file()
            or not landmarker.is_file()
        ):
            return None
        for pkg in ("cv2", "mediapipe", "numpy"):
            if importlib.util.find_spec(pkg) is None:
                return None
        cfg = {
            "yunet_path": str(yunet),
            "sface_path": str(sface),
            "landmarker_path": str(landmarker),
        }
        gesture = self._settings.resolve_vision_model_path("gesture")
        if gesture is not None and gesture.is_file():
            cfg["gesture_path"] = str(gesture)
        return cfg

    def _kill_worker_locked(self) -> None:
        """Terminate, join(2.0), and force-kill the worker process if unresponsive."""
        proc = self._proc
        conn = self._parent_conn
        self._proc = None
        self._parent_conn = None

        if conn is not None:
            with contextlib.suppress(Exception):
                conn.close()

        if proc is not None:
            with contextlib.suppress(Exception):
                if proc.is_alive():
                    proc.terminate()
                    proc.join(2.0)
                if proc.is_alive():
                    proc.kill()
                    proc.join(1.0)

    def _spawn_worker_locked(self) -> bool:
        """Spawn the single resident worker process (max_workers=1) and await readiness."""
        init_cfg = self._resolve_init_config()
        if init_cfg is None:
            return False

        self._kill_worker_locked()
        parent_conn, child_conn = self._mp_ctx.Pipe(duplex=True)
        proc = self._mp_ctx.Process(
            target=self._worker_target,
            args=(child_conn, init_cfg),
            daemon=True,
        )
        proc.start()
        with contextlib.suppress(Exception):
            child_conn.close()

        self._proc = proc
        self._parent_conn = parent_conn

        # Wait up to max(5.0, timeout_sec) for model warmup handshake
        handshake_timeout = max(5.0, self._timeout_sec)
        try:
            if not parent_conn.poll(handshake_timeout):
                self._kill_worker_locked()
                return False
            ready_msg = parent_conn.recv()
            if not isinstance(ready_msg, dict) or not ready_msg.get("ready", False):
                self._kill_worker_locked()
                return False
        except Exception:
            self._kill_worker_locked()
            return False

        return True

    def _trip_circuit_locked(self, now: float) -> None:
        """Kill worker and transition circuit breaker to OPEN."""
        self._kill_worker_locked()
        self._consecutive_timeouts = 0
        self._circuit_state = "OPEN"
        self._circuit_opened_at = now
        self._half_open_in_flight = False

    def _circuit_retry_after_locked(self, now: float) -> int | None:
        if self._circuit_state != "OPEN" or self._circuit_opened_at is None:
            return None
        elapsed = now - self._circuit_opened_at
        if elapsed >= self._circuit_breaker_sec:
            return None
        return max(1, int(round(self._circuit_breaker_sec - elapsed)))

    def _pop_next_job_locked(self) -> _PendingJob | None:
        """Select highest-priority pending job (all face_scan before any attention_frame)."""
        for kind in ("face_scan", "attention_frame"):
            for _ in range(len(self._rr_devices)):
                dev_id = self._rr_devices[0]
                self._rr_devices.rotate(-1)
                mailbox = self._mailboxes.get(dev_id)
                if mailbox is None:
                    continue
                queue = mailbox.face_scan if kind == "face_scan" else mailbox.attention_frame
                if queue:
                    return queue.popleft()
        return None

    def _has_pending_jobs_locked(self) -> bool:
        return any(mb.face_scan or mb.attention_frame for mb in self._mailboxes.values())

    def _dispatcher_loop(self) -> None:
        """Single-worker sequential dispatcher handling timeouts, Watchdog, and Half-Open probe."""
        while True:
            with self._cond:
                while not self._stopped and not self._has_pending_jobs_locked():
                    self._cond.wait(timeout=0.5)
                if self._stopped:
                    break
                job = self._pop_next_job_locked()
                if job is None:
                    continue

            if job.future.done():
                continue

            now = self._clock()
            with self._lock:
                if self._stopped:
                    if not job.future.done():
                        job.future.set_result({"ok": False, "error": "shutting_down"})
                    break

                # Ensure worker exists (for CLOSED or HALF_OPEN probe)
                if (
                    self._proc is None or not self._proc.is_alive() or self._parent_conn is None
                ) and not self._spawn_worker_locked():
                    self._trip_circuit_locked(now)
                    if not job.future.done():
                        job.future.set_result({"ok": False, "error": "worker_unavailable"})
                    continue

                conn = self._parent_conn
                req_id = job.req_id

            # Perform Pipe RPC outside self._lock so producers can still drop-oldest in mailbox
            result: dict[str, Any]
            timed_out = False
            broken = False
            try:
                assert conn is not None
                conn.send({"req_id": req_id, "cmd": job.cmd, "payload": job.payload})
                deadline = self._clock() + self._timeout_sec
                matched_resp: dict[str, Any] | None = None
                while True:
                    remaining = deadline - self._clock()
                    if remaining <= 0.0:
                        timed_out = True
                        break
                    if not conn.poll(remaining):
                        timed_out = True
                        break
                    resp = conn.recv()
                    if isinstance(resp, dict) and resp.get("req_id") == req_id:
                        matched_resp = resp
                        break
                    # Ignore stale responses from earlier timed-out requests
                if timed_out:
                    result = {"ok": False, "error": "timeout"}
                elif matched_resp is not None:
                    result = matched_resp
                else:
                    result = {"ok": False, "error": "invalid_response"}
            except (BrokenPipeError, EOFError, OSError):
                broken = True
                result = {"ok": False, "error": "broken_pipe"}
            except Exception as exc:
                broken = True
                result = {"ok": False, "error": str(exc)}

            # Update Watchdog & Circuit Breaker state
            with self._lock:
                post_now = self._clock()
                if broken:
                    self._trip_circuit_locked(post_now)
                elif timed_out:
                    self._consecutive_timeouts += 1
                    if job.is_probe or self._consecutive_timeouts >= self._max_consecutive_timeouts:
                        self._trip_circuit_locked(post_now)
                else:
                    self._consecutive_timeouts = 0
                    if self._circuit_state == "HALF_OPEN":
                        self._circuit_state = "CLOSED"
                        self._circuit_opened_at = None
                        self._half_open_in_flight = False

            if not job.future.done():
                job.future.set_result(result)

    def _enqueue_job(
        self,
        device_id: str,
        kind: Literal["face_scan", "attention_frame"],
        cmd: str,
        payload: dict[str, Any],
    ) -> tuple[dict[str, Any] | None, int | None]:
        """Enqueue job into device's priority maxlen=1 mailbox; respects circuit breaker."""
        now = self._clock()
        is_probe = False

        with self._cond:
            if self._stopped:
                return (None, None)

            if self._circuit_state == "OPEN":
                retry_after = self._circuit_retry_after_locked(now)
                if retry_after is not None:
                    return (None, retry_after)
                # Cooldown elapsed -> allow a single Half-Open probe
                self._circuit_state = "HALF_OPEN"
                self._half_open_in_flight = True
                is_probe = True
            elif self._circuit_state == "HALF_OPEN" and self._half_open_in_flight:
                return (None, 1)

            self._req_seq += 1
            req_id = self._req_seq
            future: Future[dict[str, Any]] = Future()
            job = _PendingJob(
                req_id=req_id,
                device_id=device_id,
                kind=kind,
                cmd=cmd,
                payload=payload,
                future=future,
                is_probe=is_probe,
            )

            mailbox = self._mailboxes.get(device_id)
            if mailbox is None:
                mailbox = _DeviceMailbox()
                self._mailboxes[device_id] = mailbox
                self._rr_devices.append(device_id)
            mailbox.push(job)
            self._cond.notify()

        # Wait slightly longer than worker timeout to receive dispatcher resolution
        wait_limit = max(6.0, self._timeout_sec + 5.0)
        try:
            res = future.result(timeout=wait_limit)
        except Exception:
            if is_probe:
                with self._lock:
                    self._trip_circuit_locked(self._clock())
            return ({"ok": False, "error": "future_timeout"}, None)

        retry_after_out: int | None = None
        with self._lock:
            if self._circuit_state == "OPEN":
                retry_after_out = self._circuit_retry_after_locked(self._clock())
        return (res, retry_after_out)

    def _load_enrolled_embeddings(self) -> dict[str, list[bytes]]:
        """Read enrolled 512-byte vectors per profile_id from biometrics.db."""
        db_path = self._settings.biometrics_db_path
        if not db_path.is_file():
            return {}
        conn = sqlite3.connect(str(db_path), timeout=5.0)
        try:
            rows = conn.execute(
                "SELECT profile_id, vector_blob_512b FROM face_embeddings;"
            ).fetchall()
        except sqlite3.Error:
            return {}
        finally:
            conn.close()

        grouped: dict[str, list[bytes]] = {}
        for profile_id, blob in rows:
            if isinstance(blob, (bytes, bytearray)) and len(blob) == 512:
                grouped.setdefault(str(profile_id), []).append(bytes(blob))
        return grouped

    # -----------------------------------------------------------------------
    # VisionPort Public Contract
    # -----------------------------------------------------------------------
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
        """Run isolated YuNet + SFace + FaceLandmarker scan and 2s 2/3-frame vote."""
        res, _ = self._enqueue_job(
            device_id,
            "face_scan",
            "scan_face",
            {"raw_bytes": raw_bytes},
        )
        if res is None or not res.get("ok", False):
            return FaceScanResponse(decision="unavailable")

        enrolled = (
            embeddings_by_profile
            if embeddings_by_profile is not None
            else self._load_enrolled_embeddings()
        )
        return self._engine.evaluate_face_scan(
            device_id,
            faces_count=int(res.get("faces_count", 0)),
            luma=float(res.get("luma", 0.0)),
            embedding_512b=res.get("embedding_512b"),
            baseline_yaw=res.get("baseline_yaw"),
            baseline_pitch=res.get("baseline_pitch"),
            enrolled_by_profile=enrolled,  # type: ignore[arg-type]
            sface_top1=sface_top1,
            sface_margin=sface_margin,
            now=now,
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
        """Evaluate an attention frame via the priority mailbox and AttentionEngine."""
        res, retry_after = self._enqueue_job(
            device_id,
            "attention_frame",
            "attention_frame",
            {"raw_bytes": raw_bytes, "render_overlay": bool(calibration_active)},
        )
        if res is None:
            return VisionFrameResponse(
                ml_available=False,
                attention_state="SIGNAL_LOST",
                retry_after_sec=retry_after,
            )
        if res.get("dropped"):
            summary = self._engine.get_session_summary(session_id)
            return VisionFrameResponse(
                ml_available=True,
                attention_state=summary["last_state"],
                retry_after_sec=None,
            )
        if not res.get("ok", False):
            return VisionFrameResponse(
                ml_available=False,
                attention_state="SIGNAL_LOST",
                retry_after_sec=retry_after,
            )

        if calibration_active:
            overlay_jpeg = res.get("overlay_jpeg")
            if isinstance(overlay_jpeg, (bytes, bytearray)) and len(overlay_jpeg) > 0:
                self._engine.store_calibration_frame(
                    device_id, bytes(overlay_jpeg), now=now
                )

        attention_state, _ = self._engine.update_attention(
            session_id,
            faces_count=int(res.get("faces_count", 0)),
            luma=float(res.get("luma", 0.0)),
            yaw=res.get("yaw"),
            pitch=res.get("pitch"),
            last_touch_age_sec=last_touch_age_sec,
            game_phase=game_phase,
            baseline_yaw=baseline_yaw,
            baseline_pitch=baseline_pitch,
            now=now,
        )
        blendshapes = res.get("blendshapes")
        if (
            game_phase.upper() == "ENCOUNTER"
            and int(res.get("faces_count", 0)) >= 1
            and float(res.get("luma", 0.0)) >= 40.0
            and isinstance(blendshapes, dict)
            and blendshapes
        ):
            self._engine.update_expression(
                session_id,
                blendshapes,
                prototypes_by_label=expression_prototypes,
                yaw=res.get("yaw"),
                pitch=res.get("pitch"),
                baseline_yaw=baseline_yaw,
                baseline_pitch=baseline_pitch,
                variant_id=variant_id,
                now=now,
            )
        return VisionFrameResponse(
            ml_available=True,
            attention_state=attention_state,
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
        """Evaluate face/head/hand comprehension action via worker and AttentionEngine."""
        res, _ = self._enqueue_job(
            device_id,
            "attention_frame",
            "detect_action",
            {"raw_bytes": raw_bytes},
        )
        if res is None or res.get("dropped") or not res.get("ok", False):
            return VisionActionResponse(
                ml_available=False,
                gesture_available=False,
                matched=False,
                progress=0.0,
                feedback_zh="偵測忙碌中，也可以點下方按鈕喔！",
                feedback_code="detection_busy",
            )
        return self._engine.evaluate_body_action(
            session_id,
            expected_action,
            faces_count=int(res.get("faces_count", 0)),
            luma=float(res.get("luma", 0.0)),
            yaw=res.get("yaw"),
            pitch=res.get("pitch"),
            blendshapes=res.get("blendshapes"),
            hand_gesture=res.get("hand_gesture"),
            hand_score=float(res.get("hand_score", 0.0)),
            gesture_available=bool(res.get("gesture_available", False)),
            baseline_yaw=baseline_yaw,
            baseline_pitch=baseline_pitch,
            now=now,
        )

    def consume_nudge(self, session_id: str) -> bool:
        """Return True once when 12s EMA + 22s away + 105s cooldown nudge triggers."""
        return self._engine.consume_nudge(session_id)

    def get_session_summary(self, session_id: str) -> dict[str, Any]:
        """Return current EMA score, state breakdown, and last state for session_id."""
        return self._engine.get_session_summary(session_id)

    def clear_session(self, session_id: str) -> None:
        """Remove attention, action, and expression state for an ended session."""
        self._engine.clear_session(session_id)

    def pop_expression_to_persist(
        self, session_id: str
    ) -> tuple[str, float, str | None] | None:
        """Return and clear the next queued expression reaction event for telemetry."""
        return self._engine.pop_expression_to_persist(session_id)

    def enroll_face(
        self,
        profile_id: str,
        raw_bytes: bytes,
        lighting_tag: str = "daylight",
        reset: bool = False,
    ) -> bytes:
        """Extract 512-byte SFace embedding via isolated enroll_helper (non-blocking)."""
        _ = (profile_id, lighting_tag, reset)
        return enroll_helper.extract_embedding(raw_bytes, self._settings)

    def extract_expression_vector(self, raw_bytes: bytes) -> bytes:
        """Extract 208-byte 52-d blendshapes vector via isolated enroll_helper."""
        return enroll_helper.extract_expression_vector(raw_bytes, self._settings)

    def cartoonize_avatar(
        self,
        raw_bytes: bytes,
        anchor: AvatarAnchor | dict[str, Any] | None = None,
        style: str = "cartoon",
    ) -> bytes:
        """Crop, optionally bilateral-filter cartoonize, and strip EXIF via enroll_helper."""
        return enroll_helper.cartoonize_avatar(
            raw_bytes,
            anchor=anchor,
            style=style,
            vision_enabled=True,
        )

    def detect_avatar_anchor(self, raw_bytes: bytes) -> AvatarAnchor | None:
        """Detect primary face anchor locally via YuNet inside enroll_helper."""
        return enroll_helper.detect_avatar_anchor(raw_bytes, self._settings)

    def store_calibration_frame(
        self, device_id: str, jpeg_bytes: bytes, now: float | None = None
    ) -> None:
        """Store a RAM-only calibration JPEG frame with <= 60s TTL."""
        self._engine.store_calibration_frame(device_id, jpeg_bytes, now=now)

    def get_calibration_frame(
        self, device_id: str, now: float | None = None
    ) -> bytes | None:
        """Fetch an unexpired RAM-only calibration JPEG frame for a device."""
        return self._engine.get_calibration_frame(device_id, now=now)

    def clear_calibration(self, device_id: str | None = None) -> None:
        """Purge RAM calibration frames for one or all devices."""
        self._engine.clear_calibration(device_id)

    def health_status(self) -> dict[str, Any]:
        """Return supervisor health and circuit breaker state."""
        now = self._clock()
        with self._lock:
            init_ok = self._resolve_init_config() is not None
            worker_alive = bool(self._proc is not None and self._proc.is_alive())
            retry_after = self._circuit_retry_after_locked(now)
            vision_ready = init_ok and self._circuit_state != "OPEN"
            return {
                "vision_ready": vision_ready,
                "circuit_state": self._circuit_state,
                "worker_alive": worker_alive,
                "consecutive_timeouts": self._consecutive_timeouts,
                "retry_after_sec": retry_after,
            }

    def shutdown(self) -> None:
        """Gracefully stop the dispatcher and terminate the spawned worker process."""
        with self._cond:
            self._stopped = True
            for mailbox in self._mailboxes.values():
                for dropped in mailbox.drain():
                    if not dropped.future.done():
                        dropped.future.set_result({"ok": False, "error": "shutting_down"})
            self._cond.notify_all()

        if self._dispatcher_thread.is_alive():
            self._dispatcher_thread.join(timeout=3.0)

        with self._lock:
            if self._parent_conn is not None and self._proc is not None and self._proc.is_alive():
                try:
                    self._parent_conn.send({"req_id": 0, "cmd": "shutdown", "payload": {}})
                    if self._parent_conn.poll(1.0):
                        self._parent_conn.recv()
                except Exception:
                    pass
            self._kill_worker_locked()
            self._engine.clear_calibration()
