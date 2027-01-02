"""Unit tests for V1.9.0 52-d blendshapes expression calibration & parent analytics."""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from app.schemas import VisionFrameResponse
from app.services.vision_port import NullVisionPort
from app.vision.attention_engine import AttentionEngine
from app.vision.expression_engine import (
    BLENDSHAPE_NAMES,
    ExpressionSessionTracker,
    classify_expression,
    pack_blendshapes_208b,
    score_expression_heuristic,
    unpack_blendshapes_208b,
)
from tests.conftest import login_parent, make_jpeg_bytes, pair_device


class _StubExpressionVisionPort:
    """Lightweight VisionPort stub driving AttentionEngine expression tracking in unit tests."""

    def __init__(self, blendshapes: dict[str, float]) -> None:
        self._delegate = NullVisionPort()
        self._engine = AttentionEngine()
        self._blendshapes = blendshapes

    def __getattr__(self, name: str) -> object:
        return getattr(self._delegate, name)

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
        _ = (device_id, raw_bytes, calibration_active, last_touch_age_sec)
        if game_phase.upper() == "ENCOUNTER":
            self._engine.update_expression(
                session_id,
                self._blendshapes,
                prototypes_by_label=expression_prototypes,
                baseline_yaw=baseline_yaw,
                baseline_pitch=baseline_pitch,
                variant_id=variant_id,
                now=now,
            )
        return VisionFrameResponse(ml_available=True, attention_state="ENGAGED")

    def extract_expression_vector(self, raw_bytes: bytes) -> bytes:
        _ = raw_bytes
        return pack_blendshapes_208b(self._blendshapes)

    def get_session_summary(self, session_id: str) -> dict[str, object]:
        return self._engine.get_session_summary(session_id)

    def clear_session(self, session_id: str) -> None:
        self._engine.clear_session(session_id)

    def pop_expression_to_persist(
        self, session_id: str
    ) -> tuple[str, float, str | None] | None:
        return self._engine.pop_expression_to_persist(session_id)


def test_pack_unpack_blendshapes_208b_and_heuristics() -> None:
    assert len(BLENDSHAPE_NAMES) == 52
    sample = {"mouthSmileLeft": 0.72, "mouthSmileRight": 0.70, "cheekSquintLeft": 0.4}
    blob = pack_blendshapes_208b(sample)
    assert len(blob) == 208
    unpacked = unpack_blendshapes_208b(blob)
    assert len(unpacked) == 52
    with pytest.raises(ValueError, match="208-byte"):
        unpack_blendshapes_208b(b"\x00" * 16)

    # Zero-shot heuristic distinguishes all 4 target labels cleanly
    happy_scores = score_expression_heuristic(sample)
    assert max(happy_scores, key=lambda k: happy_scores[k]) == "HAPPY"

    puzzled_scores = score_expression_heuristic(
        {
            "browDownLeft": 0.7,
            "browDownRight": 0.65,
            "browInnerUp": 0.5,
            "browOuterUpLeft": 0.55,
            "browOuterUpRight": 0.05,
        }
    )
    assert max(puzzled_scores, key=lambda k: puzzled_scores[k]) == "PUZZLED"

    disc_scores = score_expression_heuristic(
        {
            "mouthFrownLeft": 0.75,
            "mouthFrownRight": 0.70,
            "browInnerUp": 0.60,
            "mouthLowerDownLeft": 0.40,
            "mouthLowerDownRight": 0.40,
        },
        delta_pitch=-12.0,
    )
    assert max(disc_scores, key=lambda k: disc_scores[k]) == "DISCOURAGED"

    focused_scores = score_expression_heuristic({"_neutral": 0.9}, delta_yaw=2.0)
    assert max(focused_scores, key=lambda k: focused_scores[k]) == "FOCUSED"


def test_personalized_prototype_overrides_heuristic_and_tracker_throttles() -> None:
    # Subtle personal "PUZZLED" expression that looks neutral to zero-shot heuristic
    subtle = {"cheekPuff": 0.65, "eyeSquintLeft": 0.25, "eyeSquintRight": 0.25}
    lbl_zs, _, _ = classify_expression(subtle)
    assert lbl_zs == "FOCUSED"

    proto_blob = pack_blendshapes_208b(subtle)
    lbl_cal, conf_cal, _ = classify_expression(
        subtle, prototypes_by_label={"PUZZLED": [proto_blob]}
    )
    assert lbl_cal == "PUZZLED"
    assert conf_cal >= 0.7

    tracker = ExpressionSessionTracker()
    assert tracker.record(
        "s1",
        label="FOCUSED",
        confidence=0.6,
        scores={"FOCUSED": 0.6, "HAPPY": 0.1, "PUZZLED": 0.1, "DISCOURAGED": 0.1},
        variant_id="v1",
        now=10.0,
    )
    ev1 = tracker.pop_pending_event("s1")
    assert ev1 is not None and ev1[0] == "FOCUSED"

    # Same label & variant within 6s is throttled
    assert not tracker.record(
        "s1",
        label="FOCUSED",
        confidence=0.6,
        scores={"FOCUSED": 0.6, "HAPPY": 0.1, "PUZZLED": 0.1, "DISCOURAGED": 0.1},
        variant_id="v1",
        now=12.0,
    )
    assert tracker.pop_pending_event("s1") is None

    # Variant change triggers immediate persistence
    assert tracker.record(
        "s1",
        label="FOCUSED",
        confidence=0.6,
        scores={"FOCUSED": 0.6, "HAPPY": 0.1, "PUZZLED": 0.1, "DISCOURAGED": 0.1},
        variant_id="v2",
        now=12.5,
    )


def test_expression_enroll_frame_telemetry_overview_and_wipe(client: TestClient) -> None:
    pair_device(client)
    login_parent(client)

    puzzled_bs = {
        "browDownLeft": 0.8,
        "browDownRight": 0.75,
        "browInnerUp": 0.6,
        "browOuterUpLeft": 0.6,
    }
    stub_vp = _StubExpressionVisionPort(puzzled_bs)
    client.app.state.vision_port = stub_vp  # type: ignore[attr-defined]

    # Enroll 1 pure 208-byte prototype sample for twin_a
    r_enr = client.post(
        "/api/v1/parent/expressions/twin_a?label=PUZZLED",
        content=make_jpeg_bytes(),
        headers={"Content-Type": "application/octet-stream"},
    )
    assert r_enr.status_code == 200
    assert r_enr.json()["label"] == "PUZZLED"
    assert r_enr.json()["label_count"] == 1

    # Start session & send an ENCOUNTER vision frame -> child response has NO expression label
    sess = client.post(
        "/api/v1/sessions/start",
        json={"profile_id": "twin_a", "login_method": "fallback_tap"},
    ).json()
    assert sess["session_id"]

    rf = client.post(
        "/api/v1/vision/frame?game_phase=ENCOUNTER&last_touch_age_sec=5"
        "&stage_id=stg_s1&slot_id=slot_1&variant_id=v_1&question_age_sec=3.2",
        content=make_jpeg_bytes(),
        headers={"Content-Type": "application/octet-stream"},
    )
    assert rf.status_code == 200
    assert set(rf.json().keys()) == {"ml_available", "attention_state", "retry_after_sec"}

    # Parent overview exposes distribution, calibrated_counts & challenging stage hotspot
    ov = client.get("/api/v1/parent/overview").json()
    ta = next(t for t in ov["twins"] if t["profile_id"] == "twin_a")
    ed = ta["expression_diagnostics"]
    assert ed["total_samples"] == 1
    assert ed["calibrated_counts"]["PUZZLED"] == 1
    assert ed["distribution"]["PUZZLED"] == 1.0
    assert ed["top_challenging_stages"][0]["stage_id"] == "stg_s1"
    assert ed["top_challenging_stages"][0]["puzzled_count"] == 1

    # DELETE /api/v1/parent/biometrics wipes expression_prototypes AND scrubs expression_reaction
    r_wipe = client.delete("/api/v1/parent/biometrics")
    assert r_wipe.status_code == 200
    assert r_wipe.json()["deleted"] is True

    bio_conn = client.app.state.biometrics_conn  # type: ignore[attr-defined]
    assert int(bio_conn.execute("SELECT COUNT(*) FROM expression_prototypes;").fetchone()[0]) == 0

    learning_conn = client.app.state.learning_conn  # type: ignore[attr-defined]
    row = learning_conn.execute(
        "SELECT profile_id, payload_json FROM telemetry_events "
        "WHERE event_type = 'expression_reaction' LIMIT 1;"
    ).fetchone()
    assert row is not None and row["profile_id"] is None
    assert json.loads(row["payload_json"]) == {"scrubbed": True}

    # DELETE /api/v1/parent/expressions/{profile_id} works cleanly
    r_del_expr = client.delete("/api/v1/parent/expressions/twin_a")
    assert r_del_expr.status_code == 200
    assert r_del_expr.json()["deleted"] is True
    assert r_del_expr.json()["remaining_counts"] == {}

    # Canonical PIN/lockout redaction across settings and export endpoints
    settings_payload = client.get("/api/v1/parent/settings").json()["settings"]
    for redacted_key in ("pin_hash_scrypt", "pin_failed_attempts", "pin_locked_until_ts"):
        assert redacted_key not in settings_payload

    export_resp = client.get("/api/v1/parent/export?format=json")
    assert export_resp.status_code == 200
    exported_settings = export_resp.json()["parent_settings"]
    for redacted_key in ("pin_hash_scrypt", "pin_failed_attempts", "pin_locked_until_ts"):
        assert redacted_key not in exported_settings

    # Ending session clears VisionPort session state cleanly without .engine bypass
    r_end = client.post(f"/api/v1/sessions/{sess['session_id']}/end")
    assert r_end.status_code == 200
    assert stub_vp.pop_expression_to_persist(sess["session_id"]) is None
