"""OpenAPI schema export and response validation contract tests."""

from __future__ import annotations

import json
from typing import Any

import jsonschema
from fastapi.testclient import TestClient

from app.schemas import ClockVariant, FractionVariant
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

    # Verify M1 schema extensions in OpenAPI components & response payloads
    schemas = spec["components"]["schemas"]
    assert "ChapterDiagnostics" in schemas
    assert "StageProgressSummary" in schemas

    closure_modes = set(schemas["ClosureSpec"]["properties"]["mode"]["enum"])
    expected_modes = {
        "merge_demo",
        "take_demo",
        "compare_demo",
        "group_demo",
        "share_demo",
        "clock_demo",
        "coin_demo",
        "ruler_demo",
        "fraction_demo",
    }
    assert expected_modes.issubset(closure_modes)

    for twin in overview_json["twins"]:
        assert [c["chapter_index"] for c in twin["chapter_progress"]] == list(range(1, 11))
        assert twin["chapter_progress"][0]["stages_total"] == 4
        for empty_ch in twin["chapter_progress"][1:]:
            assert empty_ch["stages_total"] == 0
            assert empty_ch["stars_max"] == 0
            assert empty_ch["mean_independent_rate"] == 0.0

    # Verify StageSpec exposes optional boss_id and chapter in stage_manifest
    for stg in sess["stage_manifest"]["stages"]:
        assert "boss_id" in stg
        assert "chapter" in stg

    # Verify ClockVariant schema validates both minute-int and elapsed H:MM payloads
    clock_int = ClockVariant.model_validate(
        {
            "variant_id": "v_clk_int",
            "pool_id": "pool_clk",
            "canonical_signature": ("clock_read", [3, 30, 0]),
            "story_panels": [],
            "payload": {
                "hour": 3,
                "minute": 30,
                "elapsed_minutes": 0,
                "target_hour": 3,
                "target_minute": 30,
                "lock1_options": [3, 6, 9, 12],
                "lock1_answer": 3,
                "lock2_options": [0, 15, 30, 45],
                "lock2_answer": 30,
                "visual_groups": [3, 30],
                "en_text": "The clock shows 3:30.",
                "zh_tw": "現在是3點30分。",
            },
        }
    )
    assert clock_int.payload.lock2_answer == 30

    clock_elapsed = ClockVariant.model_validate(
        {
            "variant_id": "v_clk_elapsed",
            "pool_id": "pool_clk",
            "canonical_signature": ("clock_read", [2, 15, 20]),
            "story_panels": [],
            "payload": {
                "hour": 2,
                "minute": 15,
                "elapsed_minutes": 20,
                "target_hour": 2,
                "target_minute": 35,
                "lock1_options": [2, 3, 4, 5],
                "lock1_answer": 2,
                "lock2_options": ["2:25", "2:30", "2:35", "2:45"],
                "lock2_answer": "2:35",
                "visual_groups": [2, 15, 20],
                "en_text": "From 2:15, add 20 minutes.",
                "zh_tw": "從2點15分經過20分鐘。",
            },
        }
    )
    assert clock_elapsed.payload.lock2_answer == "2:35"

    # Verify FractionVariant schema validates both identify and compare payloads
    frac_id = FractionVariant.model_validate(
        {
            "variant_id": "v_frac_id",
            "pool_id": "pool_frac",
            "canonical_signature": ("fraction_identify", [3, 4]),
            "layout_frame": "fraction_pie_v1",
            "story_panels": [],
            "payload": {
                "op": "fraction_identify",
                "mode": "identify",
                "numerator": 3,
                "denominator": 4,
                "compare_numerator": None,
                "compare_goal": None,
                "lock1_options": ["equal_2", "equal_3", "equal_4", "unequal"],
                "lock1_answer": "equal_4",
                "lock2_options": ["1/4", "2/4", "3/4", "4/4"],
                "lock2_answer": "3/4",
                "visual_groups": [3, 4],
                "en_text": "3/4 of the pizza is shaded.",
                "zh_tw": "披薩塗色了4分之3。",
            },
        }
    )
    assert frac_id.payload.lock2_answer == "3/4"

    frac_cmp = FractionVariant.model_validate(
        {
            "variant_id": "v_frac_cmp",
            "pool_id": "pool_frac_cmp",
            "canonical_signature": ("fraction_compare", [1, 2, 3]),
            "layout_frame": "fraction_bar_v1",
            "story_panels": [],
            "payload": {
                "op": "fraction_compare",
                "mode": "compare",
                "numerator": 1,
                "denominator": 3,
                "compare_numerator": 2,
                "compare_goal": "bigger",
                "lock1_options": ["equal_2", "equal_3", "equal_4", "unequal"],
                "lock1_answer": "equal_3",
                "lock2_options": ["1/3", "2/3", "3/3", "1/2"],
                "lock2_answer": "2/3",
                "visual_groups": [1, 2, 3],
                "en_text": "Compare 1/3 and 2/3, which is bigger?",
                "zh_tw": "比較3分之1和3分之2，哪個比較大？",
            },
        }
    )
    assert frac_cmp.payload.lock2_answer == "2/3"
