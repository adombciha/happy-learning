"""OpenAPI schema export and response validation contract tests."""

from __future__ import annotations

import json
from typing import Any

import jsonschema
from fastapi.testclient import TestClient

from tests.conftest import login_parent, make_jpeg_bytes, pair_device


def _resolve_schema(openapi: dict[str, Any], schema_name: str) -> dict[str, Any]:
    """Build a standalone JSON Schema draft document referencing OpenAPI components."""
    return {
        "$ref": f"#/components/schemas/{schema_name}",
        "components": openapi["components"],
    }


def test_openapi_contract_exports_and_validates_m1_responses(client: TestClient) -> None:
    openapi_resp = client.get("/openapi.json")
    assert openapi_resp.status_code == 200
    spec = openapi_resp.json()

    expected_paths = {
        "/healthz",
        "/api/v1/auth/pair-device",
        "/api/v1/auth/face-scan",
        "/api/v1/profiles",
        "/api/v1/profiles/{profile_id}/avatar",
        "/api/v1/profiles/{profile_id}/equipment",
        "/api/v1/sessions/start",
        "/api/v1/sessions/{session_id}/end",
        "/api/v1/sessions/{session_id}/heartbeat",
        "/api/v1/sessions/{session_id}/locker/enter",
        "/api/v1/sessions/{session_id}/locker/exit",
        "/api/v1/encounters/start",
        "/api/v1/encounters/attempt",
        "/api/v1/vision/frame",
        "/api/v1/telemetry/batch",
        "/api/v1/parent/login",
        "/api/v1/parent/logout",
        "/api/v1/parent/devices/pair-code",
        "/api/v1/parent/settings",
        "/api/v1/parent/overview",
        "/api/v1/parent/enroll/{profile_id}",
        "/api/v1/parent/avatar/{profile_id}",
        "/api/v1/parent/biometrics",
        "/api/v1/parent/calibration-frame/{device_id}",
        "/api/v1/parent/export",
    }
    assert expected_paths.issubset(set(spec["paths"].keys()))

    # Validate /healthz against HealthResponse schema
    hz = client.get("/healthz").json()
    jsonschema.validate(instance=hz, schema=_resolve_schema(spec, "HealthResponse"))

    # Pair device & validate /profiles + /auth/face-scan
    pair_device(client)
    profs = client.get("/api/v1/profiles").json()
    jsonschema.validate(instance=profs, schema=_resolve_schema(spec, "ProfilesResponse"))

    fs = client.post(
        "/api/v1/auth/face-scan",
        content=make_jpeg_bytes(),
        headers={"Content-Type": "application/octet-stream"},
    ).json()
    jsonschema.validate(instance=fs, schema=_resolve_schema(spec, "FaceScanResponse"))

    # Start session & validate SessionStartResponse, Encounter, Heartbeat & Vision responses
    sess = client.post(
        "/api/v1/sessions/start",
        json={"profile_id": "twin_a", "login_method": "fallback_tap"},
    ).json()
    jsonschema.validate(instance=sess, schema=_resolve_schema(spec, "SessionStartResponse"))
    sid = sess["session_id"]

    enc = client.post("/api/v1/encounters/start", json={"stage_id": "stg_s1"}).json()
    jsonschema.validate(instance=enc, schema=_resolve_schema(spec, "EncounterStartResponse"))

    v = enc["variant"]
    att = client.post(
        "/api/v1/encounters/attempt",
        json={
            "attempt_id": "contract_att_1",
            "turn_seq": 1,
            "stage_id": "stg_s1",
            "slot_id": v["slot_id"],
            "variant_id": v["variant_id"],
            "lock_step": 1,
            "answer_payload": v["payload"]["lock1_answer"],
            "latency_ms": 500,
        },
    ).json()
    jsonschema.validate(instance=att, schema=_resolve_schema(spec, "EncounterAttemptResponse"))

    hb = client.post(
        f"/api/v1/sessions/{sid}/heartbeat",
        json={"last_touch_age_sec": 1.0, "client_state": "ENCOUNTER"},
    ).json()
    jsonschema.validate(instance=hb, schema=_resolve_schema(spec, "HeartbeatResponse"))

    vf = client.post(
        "/api/v1/vision/frame?game_phase=ENCOUNTER&last_touch_age_sec=1.0",
        content=make_jpeg_bytes(),
        headers={"Content-Type": "application/octet-stream"},
    ).json()
    jsonschema.validate(instance=vf, schema=_resolve_schema(spec, "VisionFrameResponse"))

    # Validate ParentOverviewResponse & ParentSettingsResponse
    login_parent(client)
    settings_json = client.get("/api/v1/parent/settings").json()
    jsonschema.validate(
        instance=settings_json, schema=_resolve_schema(spec, "ParentSettingsResponse")
    )
    assert "pin_hash_scrypt" not in json.dumps(settings_json)

    overview_json = client.get("/api/v1/parent/overview").json()
    jsonschema.validate(
        instance=overview_json, schema=_resolve_schema(spec, "ParentOverviewResponse")
    )
