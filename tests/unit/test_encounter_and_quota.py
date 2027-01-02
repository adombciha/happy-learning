"""Unit & integration tests for M3 core services, routes, quota, security, and encounters."""

from __future__ import annotations

import io
import json
import sqlite3
import stat
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, cast
from zoneinfo import ZoneInfo

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
from fastapi.testclient import TestClient
from PIL import Image

from app.config import Settings
from app.main import create_app
from app.schemas import ClockVariant, FractionVariant, TelemetryEventIn, UnlockTodayRequest
from app.services import preflight
from app.services.content_loader import ContentLoader
from app.services.encounter_service import (
    build_stage_manifest,
    load_checkpoint_with_fallback,
    start_stage,
)
from app.services.quota_service import (
    apply_unlock_today,
    ensure_today_ledger,
    process_heartbeat,
    settle_grace_or_cap,
)
from app.services.telemetry_service import (
    compute_chapter_progress,
    compute_twin_diagnostics,
    ingest_telemetry_batch,
    purge_old_telemetry,
)
from tests.conftest import (
    _make_cue,
    _sha256_bytes,
    build_test_pack_and_world,
    login_parent,
    make_jpeg_bytes,
    make_png_bytes,
    pair_device,
)


def _start_twin_session(client: TestClient, profile_id: str = "twin_a") -> dict[str, Any]:
    resp = client.post(
        "/api/v1/sessions/start",
        json={"profile_id": profile_id, "login_method": "fallback_tap"},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


def test_health_shell_404_and_assets_range_206(client: TestClient, test_workspace: Path) -> None:
    hz = client.get("/healthz")
    assert hz.status_code == 200
    body = hz.json()
    assert body["core_ready"] is True
    assert body["vision_ready"] is False
    assert body["active_pack_version"] == "v1.0.0"
    assert body["tls_cert_days_remaining"] is None

    # Unmatched /api/* must ALWAYS return 404 JSON, never HTML
    not_found = client.get("/api/v1/does-not-exist")
    assert not_found.status_code == 404
    assert not_found.headers["content-type"].startswith("application/json")
    assert not_found.json()["detail"] == "Not Found"

    # /dev/font-audit requires parent_session
    assert client.get("/dev/font-audit").status_code == 401
    login_parent(client)
    audit_html = client.get("/dev/font-audit")
    assert audit_html.status_code == 200
    assert "bpmf_subset.12345678.woff2" in audit_html.text

    audit_data = client.get("/api/v1/parent/font-audit")
    assert audit_data.status_code == 200
    assert audit_data.json()["pack_version"] == "v1.0.0"

    # /assets/ Range 206 + immutable
    r206 = client.get(
        "/assets/v1.0.0/audio/aud_test.12345678.m4a",
        headers={"Range": "bytes=0-63"},
    )
    assert r206.status_code == 206
    assert r206.headers["content-range"].startswith("bytes 0-63/")
    assert "immutable" in r206.headers["cache-control"]
    assert len(r206.content) == 64

    # /world-assets/ local override precedence
    local_assets = test_workspace / "world_registry" / "local" / "assets"
    local_assets.mkdir(parents=True, exist_ok=True)
    (local_assets / "cat_patrol.svg").write_text("<svg data-local='1'/>", encoding="utf-8")
    wa = client.get("/world-assets/cat_patrol.svg")
    assert wa.status_code == 200
    assert "data-local='1'" in wa.text


def test_pin_lockout_session_supersede_and_other_device_409(
    client: TestClient, fastapi_app: Any
) -> None:
    # 5 failed PIN attempts -> 6th returns 429
    for _ in range(5):
        bad = client.post("/api/v1/parent/login", json={"pin": "0000"})
        assert bad.status_code in (401, 429)
    locked = client.post("/api/v1/parent/login", json={"pin": "2468"})
    assert locked.status_code == 429
    assert "retry-after" in {k.lower() for k in locked.headers}

    # Clear lockout directly in DB to proceed with device tests
    conn: sqlite3.Connection = fastapi_app.state.learning_conn
    conn.execute("UPDATE parent_settings SET value_json = '0' WHERE key = 'pin_failed_attempts';")
    conn.execute("UPDATE parent_settings SET value_json = '0' WHERE key = 'pin_locked_until_ts';")

    # Pair Device 1
    pair_device(client, "chromium")
    # M1 face-scan returns unavailable
    fs = client.post(
        "/api/v1/auth/face-scan",
        content=make_jpeg_bytes(),
        headers={"Content-Type": "application/octet-stream"},
    )
    assert fs.status_code == 200
    assert fs.json()["decision"] == "unavailable"

    # Start session for twin_a on Device 1 & start S1
    _start_twin_session(client, "twin_a")
    enc = client.post("/api/v1/encounters/start", json={"stage_id": "stg_s1"}).json()
    v1 = enc["variant"]
    # Pass Lock 1
    l1 = client.post(
        "/api/v1/encounters/attempt",
        json={
            "attempt_id": "att_l1_supersede",
            "turn_seq": 1,
            "stage_id": "stg_s1",
            "slot_id": v1["slot_id"],
            "variant_id": v1["variant_id"],
            "lock_step": 1,
            "answer_payload": v1["payload"]["lock1_answer"],
            "latency_ms": 500,
        },
    )
    assert l1.status_code == 200
    assert l1.json()["is_correct"] is True

    # Same device supersedes own session and preserves active_encounter_checkpoint + lock1_passed!
    resumed = _start_twin_session(client, "twin_a")
    assert resumed["ui_phase"] == "ENCOUNTER"
    assert resumed["checkpoint"]["boss_frame"]["lock1_passed"] is True
    assert resumed["checkpoint"]["boss_frame"]["current_lock_step"] == 2

    # Different device trying to start twin_a while lease active gets 409 Conflict
    with TestClient(fastapi_app) as client2:
        pair_device(client2, "webkit")
        profs = client2.get("/api/v1/profiles").json()["profiles"]
        twin_a_prof = next(p for p in profs if p["profile_id"] == "twin_a")
        assert twin_a_prof["status"] == "active_other_device"

        conflict = client2.post(
            "/api/v1/sessions/start",
            json={"profile_id": "twin_a", "login_method": "fallback_tap"},
        )
        assert conflict.status_code == 409


def test_two_lock_idempotency_l2_guided_s4_eco_and_equipment_idor(
    client: TestClient, fastapi_app: Any
) -> None:
    pair_device(client)
    _start_twin_session(client, "twin_a")

    # Locked S2 cannot start before S1 cleared
    locked_s2 = client.post("/api/v1/encounters/start", json={"stage_id": "stg_s2"})
    assert locked_s2.status_code == 409

    # Start S1
    s1 = client.post("/api/v1/encounters/start", json={"stage_id": "stg_s1"}).json()
    v = s1["variant"]

    # Lock 2 before Lock 1 -> 409
    premature_l2 = client.post(
        "/api/v1/encounters/attempt",
        json={
            "attempt_id": "att_premature",
            "turn_seq": 1,
            "stage_id": "stg_s1",
            "slot_id": v["slot_id"],
            "variant_id": v["variant_id"],
            "lock_step": 2,
            "answer_payload": v["payload"]["lock2_answer"],
            "latency_ms": 400,
        },
    )
    assert premature_l2.status_code == 409

    # Miss twice on Lock 1 -> closure_spec returned, variant swapped, L2 activated on 2nd miss
    for idx in range(2):
        wrong = client.post(
            "/api/v1/encounters/attempt",
            json={
                "attempt_id": f"att_miss_{idx}",
                "turn_seq": idx + 1,
                "stage_id": "stg_s1",
                "slot_id": v["slot_id"],
                "variant_id": v["variant_id"],
                "lock_step": 1,
                "answer_payload": "cmp_diff",
                "latency_ms": 800,
            },
        )
        assert wrong.status_code == 200
        wdata = wrong.json()
        assert wdata["is_correct"] is False
        assert wdata["closure_spec"]["duration_ms"] == 2000
        assert wdata["next_variant"]["variant_id"] != v["variant_id"]
        v = wdata["next_variant"]
        if idx == 1:
            assert wdata["scaffold_level"] == "L2"

    # Pass Lock 1 & replay identical attempt_id for idempotency
    l1_req = {
        "attempt_id": "att_idem_l1",
        "turn_seq": 3,
        "stage_id": "stg_s1",
        "slot_id": v["slot_id"],
        "variant_id": v["variant_id"],
        "lock_step": 1,
        "answer_payload": v["payload"]["lock1_answer"],
        "latency_ms": 900,
    }
    ok1 = client.post("/api/v1/encounters/attempt", json=l1_req)
    ok1_replay = client.post("/api/v1/encounters/attempt", json=l1_req)
    assert ok1.status_code == 200
    assert ok1.json() == ok1_replay.json()

    # Solve Lock 2 for slot 1 (assisted because L2) -> moves to slot 2
    ok2 = client.post(
        "/api/v1/encounters/attempt",
        json={
            "attempt_id": "att_s1_slot1_l2",
            "turn_seq": 4,
            "stage_id": "stg_s1",
            "slot_id": v["slot_id"],
            "variant_id": v["variant_id"],
            "lock_step": 2,
            "answer_payload": v["payload"]["lock2_answer"],
            "latency_ms": 1100,
        },
    ).json()
    assert ok2["is_correct"] is True
    assert ok2["stage_cleared"] is False
    v2 = ok2["next_variant"]

    # Solve slot 2 independently (L0) -> stage clears, 1 star, unlocks badge_rookie & stg_s2
    client.post(
        "/api/v1/encounters/attempt",
        json={
            "attempt_id": "att_s1_slot2_l1",
            "turn_seq": 5,
            "stage_id": "stg_s1",
            "slot_id": v2["slot_id"],
            "variant_id": v2["variant_id"],
            "lock_step": 1,
            "answer_payload": v2["payload"]["lock1_answer"],
            "latency_ms": 600,
        },
    )
    cleared = client.post(
        "/api/v1/encounters/attempt",
        json={
            "attempt_id": "att_s1_slot2_l2",
            "turn_seq": 6,
            "stage_id": "stg_s1",
            "slot_id": v2["slot_id"],
            "variant_id": v2["variant_id"],
            "lock_step": 2,
            "answer_payload": v2["payload"]["lock2_answer"],
            "latency_ms": 700,
        },
    ).json()
    assert cleared["stage_cleared"] is True
    assert cleared["ui_phase"] == "REWARD_EQUIP"
    assert cleared["stars"] == 1
    assert "badge_rookie" in cleared["newly_unlocked_parts"]

    # Equipment IDOR check: twin_a cannot modify twin_b
    idor = client.put(
        "/api/v1/profiles/twin_b/equipment",
        json={"equipped_parts": {"chest_badge": "badge_rookie"}, "source": "reward_equip"},
    )
    assert idor.status_code == 403

    # Locked part rejected
    locked_eq = client.put(
        "/api/v1/profiles/twin_a/equipment",
        json={"equipped_parts": {"headgear": "hat_patrol_blue"}, "source": "reward_equip"},
    )
    assert locked_eq.status_code == 403

    # Wrong layer rejected
    wrong_layer = client.put(
        "/api/v1/profiles/twin_a/equipment",
        json={"equipped_parts": {"headgear": "badge_rookie"}, "source": "reward_equip"},
    )
    assert wrong_layer.status_code == 400

    # Valid reward_equip succeeds
    eq_ok = client.put(
        "/api/v1/profiles/twin_a/equipment",
        json={"equipped_parts": {"chest_badge": "badge_rookie"}, "source": "reward_equip"},
    )
    assert eq_ok.status_code == 200

    # Gear locker requires entering, allows only 1 visit per turn, and expires after 60s
    no_locker = client.put(
        "/api/v1/profiles/twin_a/equipment",
        json={"equipped_parts": {"chest_badge": "badge_rookie"}, "source": "gear_locker"},
    )
    assert no_locker.status_code == 403

    sess_id = client.get("/api/v1/profiles").json()
    _ = sess_id
    # Get current session_id from DB for enter/exit
    conn: sqlite3.Connection = fastapi_app.state.learning_conn
    active_sid = conn.execute(
        "SELECT session_id FROM sessions WHERE profile_id='twin_a' AND status='active';"
    ).fetchone()["session_id"]

    assert client.post(f"/api/v1/sessions/{active_sid}/locker/enter").status_code == 200
    assert (
        client.put(
            "/api/v1/profiles/twin_a/equipment",
            json={"equipped_parts": {"chest_badge": "badge_rookie"}, "source": "gear_locker"},
        ).status_code
        == 200
    )
    assert client.post(f"/api/v1/sessions/{active_sid}/locker/exit").status_code == 200
    # Second visit in same turn -> 409
    assert client.post(f"/api/v1/sessions/{active_sid}/locker/enter").status_code == 409

    # S4 Eco micro_comic_v1 requires lock_step=null and completes only after both slots
    s4 = client.post("/api/v1/encounters/start", json={"stage_id": "stg_s4"}).json()
    v4 = s4["variant"]
    client.post(
        "/api/v1/encounters/attempt",
        json={
            "attempt_id": "att_s4_m1",
            "turn_seq": 10,
            "stage_id": "stg_s4",
            "slot_id": v4["slot_id"],
            "variant_id": v4["variant_id"],
            "lock_step": 1,
            "answer_payload": v4["payload"]["lock1_answer"],
            "latency_ms": 500,
        },
    )
    eco_step = client.post(
        "/api/v1/encounters/attempt",
        json={
            "attempt_id": "att_s4_m2",
            "turn_seq": 11,
            "stage_id": "stg_s4",
            "slot_id": v4["slot_id"],
            "variant_id": v4["variant_id"],
            "lock_step": 2,
            "answer_payload": v4["payload"]["lock2_answer"],
            "latency_ms": 500,
        },
    ).json()
    assert eco_step["stage_cleared"] is False
    eco_v = eco_step["next_variant"]
    assert eco_v["interaction_type"] == "micro_comic_v1"
    assert eco_v["current_lock_step"] is None

    s4_clear = client.post(
        "/api/v1/encounters/attempt",
        json={
            "attempt_id": "att_s4_eco",
            "turn_seq": 12,
            "stage_id": "stg_s4",
            "slot_id": eco_v["slot_id"],
            "variant_id": eco_v["variant_id"],
            "lock_step": None,
            "answer_payload": "opt_recycle",
            "latency_ms": 1200,
        },
    ).json()
    assert s4_clear["stage_cleared"] is True
    assert s4_clear["stars"] == 3
    assert "vest_eco_green" in s4_clear["newly_unlocked_parts"]


def test_boss_recharge_subround_and_twin_cycle0_swap_and_missing_id_fallback(
    client: TestClient, fastapi_app: Any
) -> None:
    pair_device(client)
    conn: sqlite3.Connection = fastapi_app.state.learning_conn
    loader: ContentLoader = fastapi_app.state.content_loader

    # Twin A starts stg_s5 -> gets first variant from pool_s2_add
    _start_twin_session(client, "twin_a")
    s5_a = client.post("/api/v1/encounters/start", json={"stage_id": "stg_s5"}).json()
    va = s5_a["variant"]
    assert s5_a["checkpoint"]["boss_hp_max"] == 4

    # Twin B starts stg_s2 (same pool_s2_add) -> cycle 0 collision swap avoids collision
    # First unlock stg_s2 for twin_b directly for test
    conn.execute(
        "INSERT INTO stage_progress "
        "(profile_id, stage_id, status, stars, independent_rate, updated_at) "
        "VALUES ('twin_b', 'stg_s2', 'available', 0, 0.0, 1000);"
    )
    # Test same stage/slot collision explicitly via start_stage
    res_b = start_stage(
        conn,
        loader,
        profile_id="twin_b",
        stage_id="stg_s5",
        pack_version="v1.0.0",
    )
    assert res_b.variant["variant_id"] != va["variant_id"]

    # Back to twin_a on S5: miss twice on boss_frame -> enters RECHARGE_SUBROUND
    _start_twin_session(client, "twin_a")
    curr = va
    for i in range(2):
        r = client.post(
            "/api/v1/encounters/attempt",
            json={
                "attempt_id": f"s5_miss_{i}",
                "turn_seq": i + 1,
                "stage_id": "stg_s5",
                "slot_id": curr["slot_id"],
                "variant_id": curr["variant_id"],
                "lock_step": 1,
                "answer_payload": "cmp_diff",
                "latency_ms": 500,
            },
        ).json()
        curr = r["next_variant"]
    assert curr["slot_kind"] == "diagnostic_recharge"

    # Complete recharge subround (L1 + L2) -> +1 recharge_charges, returns with L2
    client.post(
        "/api/v1/encounters/attempt",
        json={
            "attempt_id": "s5_rec_l1",
            "turn_seq": 3,
            "stage_id": "stg_s5",
            "slot_id": curr["slot_id"],
            "variant_id": curr["variant_id"],
            "lock_step": 1,
            "answer_payload": curr["payload"]["lock1_answer"],
            "latency_ms": 400,
        },
    )
    back = client.post(
        "/api/v1/encounters/attempt",
        json={
            "attempt_id": "s5_rec_l2",
            "turn_seq": 4,
            "stage_id": "stg_s5",
            "slot_id": curr["slot_id"],
            "variant_id": curr["variant_id"],
            "lock_step": 2,
            "answer_payload": curr["payload"]["lock2_answer"],
            "latency_ms": 400,
        },
    ).json()
    assert back["recharge_charges"] == 1
    assert back["boss_hp_current"] == 4
    boss_v = back["next_variant"]
    assert boss_v["scaffold_level"] == "L2"

    # Solve L2 boss question -> 2 charges -> partner combo -1 HP, resets charges=0!
    client.post(
        "/api/v1/encounters/attempt",
        json={
            "attempt_id": "s5_l2_l1",
            "turn_seq": 5,
            "stage_id": "stg_s5",
            "slot_id": boss_v["slot_id"],
            "variant_id": boss_v["variant_id"],
            "lock_step": 1,
            "answer_payload": boss_v["payload"]["lock1_answer"],
            "latency_ms": 500,
        },
    )
    combo = client.post(
        "/api/v1/encounters/attempt",
        json={
            "attempt_id": "s5_l2_l2",
            "turn_seq": 6,
            "stage_id": "stg_s5",
            "slot_id": boss_v["slot_id"],
            "variant_id": boss_v["variant_id"],
            "lock_step": 2,
            "answer_payload": boss_v["payload"]["lock2_answer"],
            "latency_ms": 500,
        },
    ).json()
    assert combo["boss_hp_current"] == 3
    assert combo["recharge_charges"] == 0

    # Missing-ID Fallback: corrupt active_variant_id, verify HP preserved & redraw
    cp_row = conn.execute(
        "SELECT boss_frame_json FROM active_encounter_checkpoint WHERE profile_id='twin_a';"
    ).fetchone()
    bf = json.loads(cp_row["boss_frame_json"])
    bf["active_variant_id"] = "nonexistent_variant_after_rollback"
    bf["lock1_passed"] = True
    bf["current_lock_step"] = 2
    conn.execute(
        "UPDATE active_encounter_checkpoint SET boss_frame_json = ? WHERE profile_id='twin_a';",
        (json.dumps(bf),),
    )
    recovered = load_checkpoint_with_fallback(conn, loader, "twin_a")
    assert recovered is not None
    assert recovered["boss_hp_current"] == 3
    assert recovered["boss_frame"]["active_variant_id"] != "nonexistent_variant_after_rollback"
    assert recovered["boss_frame"]["current_lock_step"] == 1
    assert recovered["boss_frame"]["lock1_passed"] is False


def test_quota_delta_clamp_twilight_grace_cooldown_single_rest_midnight_and_unlock(
    fastapi_app: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    base_ts = int(datetime(2026, 12, 27, 12, 0, tzinfo=ZoneInfo("Asia/Taipei")).timestamp())
    monkeypatch.setattr("time.time", lambda: float(base_ts))

    with TestClient(fastapi_app) as client:
        conn: sqlite3.Connection = fastapi_app.state.learning_conn
        pair_device(client)
        _start_twin_session(client, "twin_a")
        sess = dict(
            conn.execute(
                "SELECT * FROM sessions WHERE profile_id='twin_a' AND status='active';"
            ).fetchone()
        )
        assert int(sess["last_heartbeat_ts"]) == base_ts

        # 1. Server-clock delta clamp [0, 30] even if 500s elapsed
        hb1 = process_heartbeat(
            conn,
            sess,
            last_touch_age_sec=5.0,
            client_state="STAGE_MAP",
            now_ts=base_ts + 500,
        )
        assert hb1.active_remaining_sec == 1800 - 30
        assert hb1.turn_remaining_sec == 600 - 30
        assert hb1.wall_remaining_sec == 2700 - 30

        # 2. Inactive > 20s & SIGNAL_LOST accrues wall_seconds_used ONLY
        sess = dict(
            conn.execute(
                "SELECT * FROM sessions WHERE session_id = ?;", (sess["session_id"],)
            ).fetchone()
        )
        hb2 = process_heartbeat(
            conn,
            sess,
            last_touch_age_sec=65.0,
            client_state="STAGE_MAP",
            attention_state="SIGNAL_LOST",
            now_ts=base_ts + 520,
        )
        assert hb2.active_remaining_sec == 1800 - 30
        assert hb2.wall_remaining_sec == 2700 - 50

        # 3. TWILIGHT when turn_remaining <= 120
        ledger, _ = ensure_today_ledger(conn, "twin_a", now_ts=base_ts + 520)
        conn.execute(
            "UPDATE daily_usage_ledger SET turn_active_seconds = 500 "
            "WHERE profile_id='twin_a' AND local_date=?;",
            (ledger["local_date"],),
        )
        sess = dict(
            conn.execute(
                "SELECT * FROM sessions WHERE session_id = ?;", (sess["session_id"],)
            ).fetchone()
        )
        hb3 = process_heartbeat(
            conn,
            sess,
            last_touch_age_sec=2.0,
            client_state="STAGE_MAP",
            now_ts=base_ts + 530,
        )
        assert hb3.ledger_status == "twilight"
        assert hb3.ui_phase == "STAGE_MAP"
        # TWILIGHT forbids opening new stage
        assert (
            client.post("/api/v1/encounters/start", json={"stage_id": "stg_s1"}).status_code == 409
        )

        # 4. Hit turn_soft_cap -> enters GRACE, after 90s settles to TURN_COOLDOWN
        conn.execute(
            "UPDATE daily_usage_ledger SET turn_active_seconds = 595 "
            "WHERE profile_id='twin_a' AND local_date=?;",
            (ledger["local_date"],),
        )
        sess = dict(
            conn.execute(
                "SELECT * FROM sessions WHERE session_id = ?;", (sess["session_id"],)
            ).fetchone()
        )
        hb_grace = process_heartbeat(
            conn,
            sess,
            last_touch_age_sec=1.0,
            client_state="ENCOUNTER",
            now_ts=base_ts + 540,
        )
        assert hb_grace.ledger_status == "grace"

        sess = dict(
            conn.execute(
                "SELECT * FROM sessions WHERE session_id = ?;", (sess["session_id"],)
            ).fetchone()
        )
        hb_settled = process_heartbeat(
            conn,
            sess,
            last_touch_age_sec=1.0,
            client_state="ENCOUNTER",
            now_ts=base_ts + 540 + 95,
        )
        assert hb_settled.ledger_status == "turn_cooldown"
        assert hb_settled.ui_phase == "LOCKED"

        # 5. If sibling twin_b is daily_locked, twin_a hitting turn cap gets SINGLE_REST (180s)
        ensure_today_ledger(conn, "twin_b", now_ts=base_ts + 635)
        conn.execute(
            "UPDATE daily_usage_ledger SET status = 'daily_locked', active_seconds_used = 1800 "
            "WHERE profile_id='twin_b' AND local_date=?;",
            (ledger["local_date"],),
        )
        conn.execute(
            "UPDATE daily_usage_ledger SET status = 'grace', turn_active_seconds = 600, "
            "active_seconds_used = 600, grace_started_at_ts = ? "
            "WHERE profile_id='twin_a' AND local_date=?;",
            (base_ts + 600, ledger["local_date"]),
        )
        settled_solo, _ = settle_grace_or_cap(conn, "twin_a", now_ts=base_ts + 700)
        assert settled_solo["status"] == "single_rest"
        assert settled_solo["turn_cooldown_until_ts"] == (base_ts + 700 + 180)

        # 6. Cross-midnight opens fresh ledger and prior day's cooldown does NOT block
        next_day_ts = base_ts + 86400 + 3600
        fresh, _ = ensure_today_ledger(conn, "twin_a", now_ts=next_day_ts)
        assert fresh["local_date"] != ledger["local_date"]
        assert fresh["status"] == "active"
        assert fresh["active_seconds_used"] == 0

        # 7. unlock_today unlocks daily_locked
        conn.execute(
            "UPDATE daily_usage_ledger SET status = 'daily_locked', active_seconds_used = 1800 "
            "WHERE profile_id='twin_a' AND local_date=?;",
            (fresh["local_date"],),
        )
        snap = apply_unlock_today(
            conn,
            UnlockTodayRequest(profile_id="twin_a", extra_active_seconds=600, reset_cooldown=True),
            now_ts=next_day_ts + 10,
        )
        assert snap.ledger_status == "active"
        assert snap.active_remaining_sec == 600


def test_upload_guards_exif_strip_biometrics_wipe_names_fallback_and_export(
    test_workspace: Path,
) -> None:
    # Add local/names.json with one valid char and one missing glyph ("龍") to test fallback
    local_dir = test_workspace / "world_registry" / "local"
    local_dir.mkdir(parents=True, exist_ok=True)
    (local_dir / "names.json").write_text(
        json.dumps(
            {
                "characters": {
                    "patrol_blue": {"display_name": "波波龍"},
                    "fire_red": {"display_name": "赤丸"},
                },
                "hq_name": "喵喵樹屋",
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    settings = Settings(
        app_host="127.0.0.1",
        app_port=8000,
        vision_enabled=False,
        learning_db_path=test_workspace / "data" / "learning.db",
        biometrics_db_path=test_workspace / "data" / "biometrics.db",
        backup_dir=test_workspace / "backups",
        avatar_dir=test_workspace / "data" / "avatars",
        models_dir=test_workspace / "models",
        active_pack_path=test_workspace / "content_packs" / "active_pack.json",
        world_registry_dir=test_workspace / "world_registry",
        world_registry_local_dir=local_dir,
        assets_manifest_path=test_workspace / "assets_manifest.json",
        parent_pin_initial="2468",
    )
    app = create_app(settings)

    with TestClient(app) as client:
        # Check names.json missing glyph fell back cleanly
        loader: ContentLoader = app.state.content_loader
        assert loader.world.hq_name == "喵喵樹屋"
        assert loader.world.characters["patrol_blue"]["display_name"] == "波波"
        assert len(loader.world.fallback_warnings) == 1

        login_parent(client)

        # Wrong Content-Type -> 415
        bad_ct = client.post(
            "/api/v1/parent/avatar/twin_a",
            content=make_png_bytes(),
            headers={"Content-Type": "image/png"},
        )
        assert bad_ct.status_code == 415

        # > 100 KB raw stream (without Content-Length via chunked generator) -> 413
        def _big_stream() -> Any:
            yield b"\xff\xd8\xff" + b"A" * 60_000
            yield b"B" * 45_000

        too_big = client.post(
            "/api/v1/parent/avatar/twin_a",
            content=_big_stream(),
            headers={"Content-Type": "application/octet-stream"},
        )
        assert too_big.status_code == 413

        # 4 MP decompression bomb guard (> 4,000,000 pixels, tiny compressed PNG < 100 KB) -> 413
        bomb_buf = io.BytesIO()
        Image.new("1", (2500, 2000), 0).save(bomb_buf, format="PNG")
        bomb_bytes = bomb_buf.getvalue()
        assert len(bomb_bytes) < 102_400
        bomb_resp = client.post(
            "/api/v1/parent/avatar/twin_a",
            content=bomb_bytes,
            headers={"Content-Type": "application/octet-stream"},
        )
        assert bomb_resp.status_code == 413

        # Valid JPEG with EXIF orientation tag -> transposed, saved WebP chmod 600, EXIF stripped
        exif = Image.Exif()
        exif[0x0112] = 6  # Rotate 90 CW
        exif[0x010F] = "SecretCameraMake"
        src_buf = io.BytesIO()
        Image.new("RGB", (80, 40), (10, 120, 200)).save(src_buf, format="JPEG", exif=exif)
        av_ok = client.post(
            "/api/v1/parent/avatar/twin_a?style=cartoon&cx=0.5&cy=0.48&scale=1.0&rot_deg=0.0",
            content=src_buf.getvalue(),
            headers={"Content-Type": "application/octet-stream"},
        )
        assert av_ok.status_code == 200, av_ok.text
        avatar_file = settings.avatar_dir / "twin_a.webp"
        assert avatar_file.is_file()
        assert stat.S_IMODE(avatar_file.stat().st_mode) == 0o600
        with Image.open(avatar_file) as saved:
            assert b"SecretCameraMake" not in saved.info.get("exif", b"")

        # Toggling vision_enabled=true without [vision] deps/models -> 400
        vis_toggle = client.post("/api/v1/parent/settings", json={"vision_enabled": True})
        assert vis_toggle.status_code == 400

        # Biometrics wipe scrubs telemetry & clears biometrics.db without deleting avatar
        bio_conn: sqlite3.Connection = app.state.biometrics_conn
        learn_conn: sqlite3.Connection = app.state.learning_conn
        bio_conn.execute(
            "INSERT INTO face_embeddings "
            "(embedding_id, profile_id, vector_blob_512b, lighting_tag, created_at) "
            "VALUES ('e1', 'twin_a', ?, 'normal', 1000);",
            (b"\x01" * 512,),
        )
        learn_conn.execute(
            "INSERT INTO devices "
            "(device_id, device_token_hash, ua_family, last_seen_at, created_at) "
            "VALUES ('d1', 'h1', 'chromium', 1000, 1000);"
        )
        learn_conn.execute(
            "INSERT INTO telemetry_events "
            "(event_uuid, ts_ms, profile_id, device_id, content_version, "
            "event_type, payload_json) "
            "VALUES ('f1', 1000, 'twin_a', 'd1', 'v1.0.0', 'face_scan_audit', ?);",
            (
                json.dumps(
                    {
                        "decision": "match",
                        "top1_cosine": 0.61,
                        "margin": 0.22,
                        "faces_count": 1,
                        "luma": 90.0,
                        "matched_profile_id": "twin_a",
                    }
                ),
            ),
        )
        wipe = client.delete("/api/v1/parent/biometrics")
        assert wipe.status_code == 200
        assert bio_conn.execute("SELECT COUNT(*) FROM face_embeddings;").fetchone()[0] == 0
        scrubbed_row = json.loads(
            learn_conn.execute(
                "SELECT payload_json FROM telemetry_events WHERE event_uuid='f1';"
            ).fetchone()["payload_json"]
        )
        assert scrubbed_row["top1_cosine"] is None
        assert scrubbed_row["margin"] is None
        assert scrubbed_row["matched_profile_id"] is None
        assert avatar_file.is_file()  # avatar preserved!

        # Single-twin avatar delete
        del_av = client.delete("/api/v1/parent/avatar/twin_a")
        assert del_av.status_code == 200
        assert not avatar_file.exists()

        # Diagnostics clamp lock2 latency at 30s
        learn_conn.execute(
            "INSERT INTO telemetry_events "
            "(event_uuid, ts_ms, profile_id, device_id, content_version, "
            "event_type, payload_json) "
            "VALUES ('l2_1', 2000, 'twin_a', 'd1', 'v1.0.0', 'attempt_lock2', ?);",
            (json.dumps({"latency_ms": 95000}),),
        )
        diag = compute_twin_diagnostics(
            learn_conn, profile_id="twin_a", display_name="哥哥", quota_dict={}
        )
        assert diag.lock2_mean_sec == 30.0
        assert diag.lock2_median_sec == 30.0

        # Redacted export JSON & CSV excludes PIN hash and device_token_hash
        exp_json = client.get("/api/v1/parent/export?format=json")
        assert exp_json.status_code == 200
        assert "pin_hash_scrypt" not in exp_json.text
        assert "device_token_hash" not in exp_json.text

        exp_csv = client.get("/api/v1/parent/export?format=csv")
        assert exp_csv.status_code == 200
        assert "text/csv" in exp_csv.headers["content-type"]


def _write_test_tls_cert(
    cert_path: Path,
    key_path: Path,
    *,
    days_valid: int,
    san_ips: list[str] | None = None,
) -> None:
    import ipaddress

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = issuer = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "localhost")])
    now = datetime.now(UTC)
    valid_before = now - timedelta(days=30 if days_valid < 0 else 1)
    builder = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(valid_before)
        .not_valid_after(now + timedelta(days=days_valid))
    )
    if san_ips is not None:
        san_entries: list[x509.GeneralName] = [x509.DNSName("localhost")]
        for ip_s in san_ips:
            san_entries.append(x509.IPAddress(ipaddress.ip_address(ip_s)))
        builder = builder.add_extension(
            x509.SubjectAlternativeName(san_entries), critical=False
        )
    cert = builder.sign(key, hashes.SHA256())
    cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    key_path.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.TraditionalOpenSSL,
            serialization.NoEncryption(),
        )
    )


def test_preflight_tls_and_vision_checks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    assert preflight.is_loopback_host("localhost") is True
    assert preflight.is_loopback_host("127.0.0.1") is True
    assert preflight.is_loopback_host("192.168.1.50") is False

    # Non-loopback without TLS -> core_ready=False
    lan_no_tls = Settings(app_host="192.168.1.50", active_pack_path=tmp_path / "missing.json")
    rep_no_tls = preflight.evaluate_preflight(lan_no_tls)
    assert rep_no_tls["core_ready"] is False
    assert rep_no_tls["tls_cert_days_remaining"] is None

    # Valid cert expiring in 10 days (< 30d warning) + missing SAN IP warning
    cert_p = tmp_path / "leaf.pem"
    key_p = tmp_path / "leaf.key"
    _write_test_tls_cert(cert_p, key_p, days_valid=10, san_ips=["192.168.1.50"])
    lan_warn = Settings(
        app_host="192.168.1.50",
        tls_cert_file=cert_p,
        tls_key_file=key_p,
        tls_san_ips="192.168.1.50,10.0.0.5",
        active_pack_path=tmp_path / "missing.json",
    )
    rep_warn = preflight.evaluate_preflight(lan_warn)
    assert rep_warn["core_ready"] is True
    assert 8 <= int(rep_warn["tls_cert_days_remaining"]) <= 10
    assert any("< 30 days" in w for w in rep_warn["warnings"])
    assert any("10.0.0.5" in w for w in rep_warn["warnings"])

    # Expired cert -> core_ready=False
    _write_test_tls_cert(cert_p, key_p, days_valid=-2, san_ips=None)
    rep_exp = preflight.evaluate_preflight(lan_warn)
    assert rep_exp["core_ready"] is False
    assert any("expired" in e.lower() for e in rep_exp["errors"])

    # Missing cert file on disk -> error
    missing_cert = Settings(
        app_host="192.168.1.50",
        tls_cert_file=tmp_path / "nope.pem",
        tls_key_file=key_p,
    )
    assert preflight.evaluate_preflight(missing_cert)["core_ready"] is False

    # Vision enabled without packages/models -> exit 1
    vision_fail = Settings(
        app_host="127.0.0.1",
        vision_enabled=True,
        models_dir=tmp_path / "models",
        active_pack_path=tmp_path / "missing.json",
    )
    monkeypatch.setattr(preflight, "get_settings", lambda: vision_fail)
    assert preflight.main() == 1
    out = json.loads(capsys.readouterr().out)
    assert out["vision_ready"] is False

    # Loopback with valid pack -> exit 0
    (tmp_path / "active.json").write_text("{}", encoding="utf-8")
    loopback_ok = Settings(
        app_host="127.0.0.1",
        vision_enabled=False,
        active_pack_path=tmp_path / "active.json",
    )
    monkeypatch.setattr(preflight, "get_settings", lambda: loopback_ok)
    assert preflight.main() == 0
    capsys.readouterr()


def test_telemetry_diagnostics_purge_and_csv_export(
    client: TestClient, fastapi_app: Any
) -> None:
    pair_device(client)
    sess = _start_twin_session(client, "twin_a")
    sid = sess["session_id"]

    # Send telemetry batch via route (including face_scan_audit extra fields stripped)
    events = [
        {
            "event_uuid": "t_l1_ok",
            "ts_ms": 1_750_000_001_000,
            "profile_id": "twin_a",
            "stage_id": "stg_s1",
            "slot_id": "slot_s1_1",
            "variant_id": "v_s1_add_1",
            "event_type": "attempt_lock1",
            "payload": {"is_first_attempt": True, "is_correct": True},
        },
        {
            "event_uuid": "t_l1_bad",
            "ts_ms": 1_750_000_002_000,
            "profile_id": "twin_a",
            "stage_id": "stg_s1",
            "slot_id": "slot_s1_2",
            "variant_id": "v_s1_sub_1",
            "event_type": "attempt_lock1",
            "payload": {"is_first_attempt": True, "is_correct": False},
        },
        {
            "event_uuid": "t_l2_1",
            "ts_ms": 1_750_000_003_000,
            "profile_id": "twin_a",
            "event_type": "attempt_lock2",
            "payload": {"latency_ms": 4000},
        },
        {
            "event_uuid": "t_burst",
            "ts_ms": 1_750_000_004_000,
            "profile_id": "twin_a",
            "event_type": "rapid_tap_burst",
            "payload": {"taps": 5},
        },
        {
            "event_uuid": "t_bias",
            "ts_ms": 1_750_000_005_000,
            "profile_id": "twin_a",
            "event_type": "position_bias",
            "payload": {"index": 0},
        },
        {
            "event_uuid": "t_att",
            "ts_ms": 1_750_000_006_000,
            "profile_id": "twin_a",
            "event_type": "attention_summary",
            "payload": {
                "score": 88.5,
                "state_counts": {"ENGAGED": 3, "THINKING_DOWN": 1, "OFF_AXIS": 0, "AWAY": 0},
            },
        },
        {
            "event_uuid": "t_face",
            "ts_ms": 1_750_000_007_000,
            "profile_id": "twin_a",
            "event_type": "face_scan_audit",
            "payload": {
                "decision": "match",
                "top1_cosine": 0.55,
                "margin": 0.18,
                "faces_count": 1,
                "luma": 100.0,
                "matched_profile_id": "twin_a",
                "secret_raw_frame": "MUST_BE_STRIPPED",
            },
        },
    ]
    batch_resp = client.post("/api/v1/telemetry/batch", json={"events": events})
    assert batch_resp.status_code == 200
    assert batch_resp.json()["accepted"] == 7

    # Duplicate event_uuid is idempotently ignored
    dup_resp = client.post("/api/v1/telemetry/batch", json={"events": events})
    assert dup_resp.status_code == 200
    assert dup_resp.json()["accepted"] == 0

    conn: sqlite3.Connection = fastapi_app.state.learning_conn
    face_payload = json.loads(
        conn.execute(
            "SELECT payload_json FROM telemetry_events WHERE event_uuid='t_face';"
        ).fetchone()["payload_json"]
    )
    assert "secret_raw_frame" not in face_payload

    diag = compute_twin_diagnostics(
        conn, profile_id="twin_a", display_name="哥哥", quota_dict={}
    )
    assert diag.lock1_first_attempt_rate == 0.5
    assert diag.lock2_mean_sec == 4.0
    assert diag.rapid_tap_burst_count == 1
    assert diag.position_bias_count == 1
    assert diag.attention_score == 88.5
    assert diag.attention_breakdown["ENGAGED"] == 0.75
    assert diag.attention_breakdown["THINKING_DOWN"] == 0.25
    assert diag.face_scan_audit["total_scans"] == 1

    # Old telemetry purge + empty batch
    assert ingest_telemetry_batch(
        conn, device_id="d1", session_id=sid, content_version="v1.0.0", events=[]
    ) == 0
    old_ev = TelemetryEventIn(
        event_uuid="t_ancient",
        ts_ms=1000,
        profile_id="twin_a",
        event_type="client_health",
        payload={"ok": True},
    )
    assert (
        ingest_telemetry_batch(
            conn,
            device_id=conn.execute("SELECT device_id FROM devices LIMIT 1;").fetchone()[0],
            session_id=sid,
            content_version="v1.0.0",
            events=[old_ev],
        )
        == 1
    )
    assert purge_old_telemetry(conn, ttl_days=60, now_ts=1_750_000_010) >= 1

    login_parent(client)
    overview = client.get("/api/v1/parent/overview")
    assert overview.status_code == 200
    assert len(overview.json()["twins"]) == 2

    csv_resp = client.get("/api/v1/parent/export?format=csv")
    assert csv_resp.status_code == 200
    assert "telemetry:attempt_lock1" in csv_resp.text


def test_parent_settings_avatar_anchor_watchlist_and_asset_edge_cases(
    client: TestClient, test_workspace: Path
) -> None:
    login_parent(client)

    # Invalid timezone -> 400
    assert (
        client.post("/api/v1/parent/settings", json={"timezone": "Invalid/Zone"}).status_code
        == 400
    )

    # Calibration mode toggle + frame checks
    assert client.get("/api/v1/parent/calibration-frame/dev_x").status_code == 403
    cal_on = client.post(
        "/api/v1/parent/settings",
        json={"calibration_mode": True, "turn_soft_cap_seconds": 900, "timezone": "Asia/Taipei"},
    )
    assert cal_on.status_code == 200
    assert cal_on.json()["settings"]["calibration_mode_active"] is True
    assert cal_on.json()["settings"]["turn_soft_cap_seconds"] == 900
    assert client.get("/api/v1/parent/calibration-frame/dev_x").status_code == 404
    cal_off = client.post("/api/v1/parent/settings", json={"calibration_mode": False})
    assert cal_off.status_code == 200
    assert cal_off.json()["settings"]["calibration_mode_active"] is False

    # Enroll without vision -> 400, unknown profile -> 404
    assert (
        client.post(
            "/api/v1/parent/enroll/twin_a",
            content=make_jpeg_bytes(),
            headers={"Content-Type": "application/octet-stream"},
        ).status_code
        == 400
    )
    assert (
        client.post(
            "/api/v1/parent/enroll/unknown_id",
            content=make_jpeg_bytes(),
            headers={"Content-Type": "application/octet-stream"},
        ).status_code
        == 404
    )

    # Avatar upload returns anchor & /api/v1/profiles exposes avatar_anchor
    up = client.post(
        "/api/v1/parent/avatar/twin_a?style=original&cx=0.45&cy=0.52&scale=1.1&rot_deg=5",
        content=make_png_bytes(),
        headers={"Content-Type": "application/octet-stream"},
    )
    assert up.status_code == 200
    pair_device(client)
    profs = client.get("/api/v1/profiles").json()["profiles"]
    twin_a = next(p for p in profs if p["profile_id"] == "twin_a")
    assert twin_a["avatar_anchor"] == {"cx": 0.45, "cy": 0.52, "scale": 1.1, "rot_deg": 5.0}
    assert client.get("/api/v1/profiles/twin_a/avatar").status_code == 200
    assert client.get("/api/v1/profiles/twin_b/avatar").status_code == 404

    # Font-audit watchlist unwrapping if content_src/dict/polyphone_watchlist.json is wrapped
    login_parent(client)
    fa = client.get("/api/v1/parent/font-audit")
    assert fa.status_code == 200
    wl = fa.json()["watchlist"]
    assert not (isinstance(wl, dict) and "watchlist" in wl and "schema_version" in wl)

    # Parent unlock_today via API + vision_enabled=false toggle
    un_resp = client.post(
        "/api/v1/parent/settings",
        json={
            "vision_enabled": False,
            "unlock_today": {
                "profile_id": "twin_a",
                "extra_active_seconds": 600,
                "reset_cooldown": True,
            },
        },
    )
    assert un_resp.status_code == 200

    # Calibration mode active + mock calibration frame returns JPEG
    client.post("/api/v1/parent/settings", json={"calibration_mode": True})
    app_vp = client.app.state.vision_port  # type: ignore[attr-defined]
    app_vp.store_calibration_frame("dev_cal", make_jpeg_bytes())
    assert app_vp.get_calibration_frame("dev_cal") is None  # NullVisionPort returns None

    # ContentLoader error branches: bad SHA-256 & IVS validation
    from app.services.content_loader import (
        load_pack_version,
        validate_ivs_text_against_manifest,
    )

    with pytest.raises(ValueError):

        bad_missing = validate_ivs_text_against_manifest(
            "龍\U000E01E0", {ord("波")}, {(ord("數"), 0xE01E1)}
        )
        assert len(bad_missing) >= 2
        # Corrupt a tracked file to trigger SHA mismatch
        pool_file = test_workspace / "content_packs" / "v1.0.0" / "pools" / "pool_s1_add.json"
        orig_text = pool_file.read_text(encoding="utf-8")
        pool_file.write_text(orig_text + " ", encoding="utf-8")
        try:
            load_pack_version(test_workspace / "content_packs" / "v1.0.0")
        finally:
            pool_file.write_text(orig_text, encoding="utf-8")

    # Asset Range edge cases & HTML shells
    r_open = client.get(
        "/assets/v1.0.0/audio/aud_test.12345678.m4a", headers={"Range": "bytes=10-"}
    )
    assert r_open.status_code == 206
    r_suffix = client.get(
        "/assets/v1.0.0/audio/aud_test.12345678.m4a", headers={"Range": "bytes=-16"}
    )
    assert r_suffix.status_code == 206
    assert len(r_suffix.content) == 16
    assert (
        client.get(
            "/assets/v1.0.0/audio/aud_test.12345678.m4a", headers={"Range": "bytes=bad"}
        ).status_code
        == 416
    )
    assert (
        client.get(
            "/assets/v1.0.0/audio/aud_test.12345678.m4a", headers={"Range": "bytes=999999-"}
        ).status_code
        == 416
    )
    assert client.get("/assets/v1.0.0/../../etc/passwd").status_code == 404
    assert client.get("/").status_code == 200
    assert client.get("/parent/status").status_code == 200
    if (Path("web/js/api_client.js")).is_file():
        js_r = client.get("/js/api_client.js")
        assert js_r.status_code == 200
        assert js_r.headers["cache-control"] == "no-cache"
    if (Path("web/styles/base.css")).is_file():
        css_r = client.get("/styles/base.css")
        assert css_r.status_code == 200
        assert css_r.headers["cache-control"] == "no-cache"

    # Logout revokes parent_session
    assert client.post("/api/v1/parent/logout").status_code == 200
    assert client.get("/api/v1/parent/settings").status_code == 401


def test_grace_settles_on_lock2_and_replay_preserves_locked_fields(
    client: TestClient, fastapi_app: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    base_ts = int(datetime(2026, 12, 27, 12, 0, tzinfo=ZoneInfo("Asia/Taipei")).timestamp())
    monkeypatch.setattr("time.time", lambda: float(base_ts))

    pair_device(client)
    client.post(
        "/api/v1/sessions/start",
        json={"profile_id": "twin_a", "login_method": "fallback_tap"},
    )
    v = client.post("/api/v1/encounters/start", json={"stage_id": "stg_s1"}).json()["variant"]

    conn: sqlite3.Connection = fastapi_app.state.learning_conn
    ledger, _ = ensure_today_ledger(conn, "twin_a", now_ts=base_ts)
    conn.execute(
        "UPDATE daily_usage_ledger SET status = 'grace', turn_active_seconds = 600, "
        "active_seconds_used = 600, grace_started_at_ts = ? "
        "WHERE profile_id = 'twin_a' AND local_date = ?;",
        (base_ts, ledger["local_date"]),
    )

    # Lock 1 pass during GRACE preserves ENCOUNTER
    r1 = client.post(
        "/api/v1/encounters/attempt",
        json={
            "attempt_id": "grace_q_l1",
            "turn_seq": 1,
            "stage_id": "stg_s1",
            "slot_id": v["slot_id"],
            "variant_id": v["variant_id"],
            "lock_step": 1,
            "answer_payload": v["payload"]["lock1_answer"],
            "latency_ms": 400,
        },
    )
    assert r1.status_code == 200
    assert r1.json()["ui_phase"] == "ENCOUNTER"

    # Lock 2 pass settles GRACE -> LOCKED + ledger_status + rest_remaining_sec, and replay matches
    req_l2 = {
        "attempt_id": "grace_q_l2",
        "turn_seq": 2,
        "stage_id": "stg_s1",
        "slot_id": v["slot_id"],
        "variant_id": v["variant_id"],
        "lock_step": 2,
        "answer_payload": v["payload"]["lock2_answer"],
        "latency_ms": 500,
    }
    r2 = client.post("/api/v1/encounters/attempt", json=req_l2)
    r2_replay = client.post("/api/v1/encounters/attempt", json=req_l2)
    assert r2.status_code == 200
    data2 = r2.json()
    assert data2 == r2_replay.json()
    assert data2["ui_phase"] == "LOCKED"
    assert data2["ledger_status"] == "turn_cooldown"
    assert data2["rest_remaining_sec"] > 0


def _make_clock_variant(
    variant_id: str,
    pool_id: str,
    hour: int,
    minute: int,
    elapsed_minutes: int = 0,
) -> dict[str, Any]:
    total_min = hour * 60 + minute + elapsed_minutes
    target_hour = ((total_min // 60) % 12) or 12
    target_minute = total_min % 60

    lock1_opts = [hour]
    cand_h = (hour % 12) + 1
    while len(lock1_opts) < 4:
        if cand_h not in lock1_opts:
            lock1_opts.append(cand_h)
        cand_h = (cand_h % 12) + 1

    if elapsed_minutes == 0:
        lock2_ans: int | str = minute
        lock2_opts: list[int | str] = [minute]
        for step in (0, 15, 30, 45, 5, 10, 20, 25):
            if step not in lock2_opts:
                lock2_opts.append(step)
            if len(lock2_opts) == 4:
                break
        visual_groups = [hour, minute]
        en_text = f"The clock shows {hour}:{minute:02d}."
        zh_tw = f"現在是{hour}點{minute:02d}分，請問是幾點幾分？"
    else:
        lock2_ans = f"{target_hour}:{target_minute:02d}"
        lock2_opts = [lock2_ans]
        for offset in (5, 10, 15, 30):
            m_tot = target_hour * 60 + target_minute + offset
            oh = ((m_tot // 60) % 12) or 12
            om = m_tot % 60
            s = f"{oh}:{om:02d}"
            if s not in lock2_opts:
                lock2_opts.append(s)
            if len(lock2_opts) == 4:
                break
        visual_groups = [hour, minute, elapsed_minutes]
        en_text = f"From {hour}:{minute:02d}, add {elapsed_minutes} minutes."
        zh_tw = f"從{hour}點{minute:02d}分經過{elapsed_minutes}分鐘後是幾點幾分？"

    variant = {
        "variant_id": variant_id,
        "pool_id": pool_id,
        "active": True,
        "canonical_signature": ["clock_read", [hour, minute, elapsed_minutes]],
        "layout_frame": "clock_face_v1",
        "story_panels": [
            {
                "partner_id": "patrol_blue",
                "item_id": "clock",
                "count": 1,
                "cue": _make_cue(en_text, f"時鐘任務{hour}點", f"時鐘任務{hour}點"),
            }
        ],
        "payload": {
            "op": "clock_read",
            "hour": hour,
            "minute": minute,
            "elapsed_minutes": elapsed_minutes,
            "target_hour": target_hour,
            "target_minute": target_minute,
            "lock1_options": lock1_opts,
            "lock1_answer": hour,
            "lock2_options": lock2_opts,
            "lock2_answer": lock2_ans,
            "visual_groups": visual_groups,
            "en_text": en_text,
            "zh_tw": zh_tw,
        },
    }
    ClockVariant.model_validate(variant)
    return variant


def _make_mul_div_variant(
    variant_id: str,
    pool_id: str,
    op: str,
    a: int,
    b: int,
) -> dict[str, Any]:
    if op == "mul":
        ans = a * b
        frame = "group_array_v1"
        l1_opts = ["mul", "add"]
    else:
        ans = a // b
        frame = "group_basket_div_v1"
        l1_opts = ["div", "mul", "add"]

    opts = [ans]
    cand = max(1, ans - 1)
    while len(opts) < 4:
        if cand not in opts:
            opts.append(cand)
        cand += 1

    return {
        "variant_id": variant_id,
        "pool_id": pool_id,
        "active": True,
        "canonical_signature": [op, [a, b]],
        "layout_frame": frame,
        "story_panels": [
            {
                "partner_id": "patrol_blue",
                "item_id": "treat",
                "count": a,
                "cue": _make_cue(f"{a} and {b} treats.", f"有{a}與{b}", f"有{a}與{b}"),
            }
        ],
        "payload": {
            "op": op,
            "operands": [a, b],
            "answer": ans,
            "lock1_options": l1_opts,
            "lock1_answer": op,
            "lock2_options": opts,
            "lock2_answer": ans,
            "visual_groups": [a, b],
            "en_text": f"{a} and {b} treats.",
            "zh_tw": "請問答案是多少？",
        },
    }


def _build_multichapter_pack(root: Path, version: str = "v1.1.0") -> Path:
    pack_dir = build_test_pack_and_world(root, version=version)
    manifest_path = pack_dir / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    files_sha: dict[str, str] = dict(manifest["files_sha256"])

    curriculum = json.loads((pack_dir / "curriculum_graph.json").read_text(encoding="utf-8"))
    # Extend curriculum with S5 (boss_id), S6, S11 (mul),
    # S16 (clock int), S17 (clock elapsed), S18 (div), S20 (final boss)
    curriculum["stages"].append(
        {
            "stage_id": "stg_math_boss_005",
            "order": 5,
            "title_zh": "第五關魔王",
            "title_ivs": "第五關魔王",
            "biome_id": "biome_hq",
            "dispatch_beat_id": "beat_s1",
            "unlock_after_stage_id": "stg_s4",
            "boss_id": "boss_litter_mech",
            "chapter": 1,
            "reward_part_ids": ["hat_gold_captain"],
            "slots": [
                {
                    "slot_id": "slot_s5_compat_1",
                    "stage_id": "stg_math_boss_005",
                    "slot_kind": "drill",
                    "subject_id": "math",
                    "concept_id": "add20",
                    "interaction_type": "two_lock_math_v1",
                    "pool_ref": "pool_s2_add",
                    "recharge_pool_ref": None,
                    "boss_damage_weight": 1,
                }
            ],
        }
    )
    extra_stages = [
        {
            "stage_id": "stg_math_add2d_nocarry_006",
            "order": 6,
            "title_zh": "第6關：整十與不進位加法",
            "title_ivs": "第6關：整十與不進位加法",
            "biome_id": "biome_hq",
            "dispatch_beat_id": "beat_s1",
            "unlock_after_stage_id": "stg_math_boss_005",
            "chapter": 2,
            "reward_part_ids": ["badge_rookie"],
            "slots": [
                {
                    "slot_id": "slot_s6_1",
                    "stage_id": "stg_math_add2d_nocarry_006",
                    "slot_kind": "drill",
                    "subject_id": "math",
                    "concept_id": "add20",
                    "interaction_type": "two_lock_math_v1",
                    "pool_ref": "pool_s2_add",
                    "recharge_pool_ref": None,
                    "boss_damage_weight": 1,
                }
            ],
        },
        {
            "stage_id": "stg_math_mul_2_5_011",
            "order": 11,
            "title_zh": "第11關：乘法入門",
            "title_ivs": "第11關：乘法入門",
            "biome_id": "biome_hq",
            "dispatch_beat_id": "beat_s1",
            "unlock_after_stage_id": "stg_math_add2d_nocarry_006",
            "chapter": 3,
            "reward_part_ids": ["badge_rookie"],
            "slots": [
                {
                    "slot_id": "slot_s11_1",
                    "stage_id": "stg_math_mul_2_5_011",
                    "slot_kind": "drill",
                    "subject_id": "math",
                    "concept_id": "mul25",
                    "interaction_type": "two_lock_math_v1",
                    "pool_ref": "pool_s11_mul",
                    "recharge_pool_ref": None,
                    "boss_damage_weight": 1,
                }
            ],
        },
        {
            "stage_id": "stg_clock_hour_half_016",
            "order": 16,
            "title_zh": "第16關：整點與半點時鐘",
            "title_ivs": "第16關：整點與半點時鐘",
            "biome_id": "biome_hq",
            "dispatch_beat_id": "beat_s1",
            "unlock_after_stage_id": None,
            "chapter": 4,
            "reward_part_ids": ["badge_rookie"],
            "slots": [
                {
                    "slot_id": "slot_s16_1",
                    "stage_id": "stg_clock_hour_half_016",
                    "slot_kind": "drill",
                    "subject_id": "math",
                    "concept_id": "clock_basic",
                    "interaction_type": "clock_face_v1",
                    "pool_ref": "pool_s16_clock",
                    "recharge_pool_ref": None,
                    "boss_damage_weight": 1,
                }
            ],
        },
        {
            "stage_id": "stg_clock_5min_elapsed_017",
            "order": 17,
            "title_zh": "第17關：經過時間時鐘",
            "title_ivs": "第17關：經過時間時鐘",
            "biome_id": "biome_hq",
            "dispatch_beat_id": "beat_s1",
            "unlock_after_stage_id": None,
            "chapter": 4,
            "reward_part_ids": ["badge_rookie"],
            "slots": [
                {
                    "slot_id": "slot_s17_1",
                    "stage_id": "stg_clock_5min_elapsed_017",
                    "slot_kind": "drill",
                    "subject_id": "math",
                    "concept_id": "clock_elapsed",
                    "interaction_type": "clock_face_v1",
                    "pool_ref": "pool_s17_elapsed",
                    "recharge_pool_ref": None,
                    "boss_damage_weight": 1,
                }
            ],
        },
        {
            "stage_id": "stg_math_div_share_018",
            "order": 18,
            "title_zh": "第18關：平分分籃小幫手",
            "title_ivs": "第18關：平分分籃小幫手",
            "biome_id": "biome_hq",
            "dispatch_beat_id": "beat_s1",
            "unlock_after_stage_id": None,
            "chapter": 4,
            "reward_part_ids": ["badge_rookie"],
            "slots": [
                {
                    "slot_id": "slot_s18_1",
                    "stage_id": "stg_math_div_share_018",
                    "slot_kind": "drill",
                    "subject_id": "math",
                    "concept_id": "div_basic",
                    "interaction_type": "two_lock_math_v1",
                    "pool_ref": "pool_s18_div",
                    "recharge_pool_ref": None,
                    "boss_damage_weight": 1,
                }
            ],
        },
        {
            "stage_id": "stg_math_boss_final_020",
            "order": 20,
            "title_zh": "第20關：終極總決戰魔王",
            "title_ivs": "第20關：終極總決戰魔王",
            "biome_id": "biome_hq",
            "dispatch_beat_id": "beat_s1",
            "unlock_after_stage_id": None,
            "boss_id": "boss_time_dragon_mech",
            "chapter": 4,
            "reward_part_ids": ["hat_gold_captain"],
            "slots": [
                {
                    "slot_id": "slot_s20_1",
                    "stage_id": "stg_math_boss_final_020",
                    "slot_kind": "boss_armor",
                    "subject_id": "math",
                    "concept_id": "add20",
                    "interaction_type": "two_lock_math_v1",
                    "pool_ref": "pool_s2_add",
                    "recharge_pool_ref": "pool_recharge",
                    "boss_damage_weight": 1,
                },
                {
                    "slot_id": "slot_s20_2",
                    "stage_id": "stg_math_boss_final_020",
                    "slot_kind": "boss_armor",
                    "subject_id": "math",
                    "concept_id": "mul25",
                    "interaction_type": "two_lock_math_v1",
                    "pool_ref": "pool_s11_mul",
                    "recharge_pool_ref": "pool_recharge",
                    "boss_damage_weight": 1,
                },
                {
                    "slot_id": "slot_s20_3",
                    "stage_id": "stg_math_boss_final_020",
                    "slot_kind": "boss_armor",
                    "subject_id": "math",
                    "concept_id": "div_basic",
                    "interaction_type": "two_lock_math_v1",
                    "pool_ref": "pool_s18_div",
                    "recharge_pool_ref": "pool_recharge",
                    "boss_damage_weight": 1,
                },
                {
                    "slot_id": "slot_s20_4",
                    "stage_id": "stg_math_boss_final_020",
                    "slot_kind": "boss_armor",
                    "subject_id": "math",
                    "concept_id": "clock_basic",
                    "interaction_type": "clock_face_v1",
                    "pool_ref": "pool_s16_clock",
                    "recharge_pool_ref": "pool_recharge",
                    "boss_damage_weight": 1,
                },
            ],
        },
    ]
    curriculum["stages"].extend(extra_stages)

    extra_pools = {
        "pool_s11_mul": {
            "pool_id": "pool_s11_mul",
            "interaction_type": "two_lock_math_v1",
            "concept_id": "mul25",
            "variants": [
                _make_mul_div_variant(f"v_s11_mul_{i}", "pool_s11_mul", "mul", 2 + i, 5)
                for i in range(1, 5)
            ],
        },
        "pool_s18_div": {
            "pool_id": "pool_s18_div",
            "interaction_type": "two_lock_math_v1",
            "concept_id": "div_basic",
            "variants": [
                _make_mul_div_variant(f"v_s18_div_{i}", "pool_s18_div", "div", 6 * i, 3)
                for i in range(1, 5)
            ],
        },
        "pool_s16_clock": {
            "pool_id": "pool_s16_clock",
            "interaction_type": "clock_face_v1",
            "concept_id": "clock_basic",
            "variants": [
                _make_clock_variant("v_s16_clk_1", "pool_s16_clock", 3, 0, 0),
                _make_clock_variant("v_s16_clk_2", "pool_s16_clock", 6, 30, 0),
                _make_clock_variant("v_s16_clk_3", "pool_s16_clock", 9, 0, 0),
                _make_clock_variant("v_s16_clk_4", "pool_s16_clock", 12, 30, 0),
            ],
        },
        "pool_s17_elapsed": {
            "pool_id": "pool_s17_elapsed",
            "interaction_type": "clock_face_v1",
            "concept_id": "clock_elapsed",
            "variants": [
                _make_clock_variant("v_s17_clk_1", "pool_s17_elapsed", 2, 15, 20),
                _make_clock_variant("v_s17_clk_2", "pool_s17_elapsed", 4, 30, 15),
                _make_clock_variant("v_s17_clk_3", "pool_s17_elapsed", 7, 45, 30),
                _make_clock_variant("v_s17_clk_4", "pool_s17_elapsed", 11, 50, 20),
            ],
        },
    }

    def _write_tracked(rel: str, obj: Any) -> None:
        raw = json.dumps(obj, ensure_ascii=False, indent=2).encode("utf-8")
        (pack_dir / rel).write_bytes(raw)
        files_sha[rel] = _sha256_bytes(raw)

    _write_tracked("curriculum_graph.json", curriculum)
    for pid, pool_obj in extra_pools.items():
        _write_tracked(f"pools/{pid}.json", pool_obj)
    for stg in curriculum["stages"]:
        for slot in stg["slots"]:
            _write_tracked(f"slots/{slot['slot_id']}.json", slot)

    manifest["files_sha256"] = files_sha
    manifest_bytes = json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8")
    manifest_path.write_bytes(manifest_bytes)
    (root / "content_packs" / "active_pack.json").write_text(
        json.dumps(
            {
                "active_version": version,
                "manifest_sha256": _sha256_bytes(manifest_bytes),
                "updated_at": "2026-12-27T00:00:00Z",
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    return pack_dir


def test_clock_mul_div_boss_id_s5_s6_compat_and_chapter_progress(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _build_multichapter_pack(tmp_path, version="v1.1.0")
    settings = Settings(
        app_host="127.0.0.1",
        app_port=8000,
        vision_enabled=False,
        learning_db_path=tmp_path / "data" / "learning.db",
        biometrics_db_path=tmp_path / "data" / "biometrics.db",
        backup_dir=tmp_path / "backups",
        avatar_dir=tmp_path / "data" / "avatars",
        models_dir=tmp_path / "models",
        active_pack_path=tmp_path / "content_packs" / "active_pack.json",
        world_registry_dir=tmp_path / "world_registry",
        world_registry_local_dir=tmp_path / "world_registry" / "local",
        assets_manifest_path=tmp_path / "assets_manifest.json",
        parent_pin_initial="2468",
    )
    base_ts = int(datetime(2026, 12, 27, 12, 0, tzinfo=ZoneInfo("Asia/Taipei")).timestamp())
    monkeypatch.setattr("time.time", lambda: float(base_ts))

    app = create_app(settings)
    with TestClient(app) as client:
        conn: sqlite3.Connection = app.state.learning_conn
        loader: ContentLoader = app.state.content_loader
        pack = loader.active_pack
        assert pack is not None

        # Simulate legacy S1-S5 cleared rows in learning.db (no S6-S20 rows)
        for sid in ("stg_s1", "stg_s2", "stg_s4", "stg_math_boss_005"):
            conn.execute(
                "INSERT INTO stage_progress "
                "(profile_id, stage_id, status, stars, independent_rate, cleared_at, updated_at) "
                "VALUES ('twin_a', ?, 'cleared', 3, 1.0, ?, ?);",
                (sid, base_ts, base_ts),
            )
        conn.commit()

        # S5-cleared -> S6-available & S7/S11 locked automatically, plus boss_id exposed in manifest
        manifest = build_stage_manifest(conn, pack, "twin_a")
        stages_by_id = {s["stage_id"]: s for s in manifest["stages"]}
        assert stages_by_id["stg_math_boss_005"]["boss_id"] == "boss_litter_mech"
        assert stages_by_id["stg_math_boss_final_020"]["boss_id"] == "boss_time_dragon_mech"
        assert stages_by_id["stg_math_add2d_nocarry_006"]["progress"]["status"] == "available"
        assert stages_by_id["stg_math_mul_2_5_011"]["progress"]["status"] == "locked"

        pair_device(client)
        sess = _start_twin_session(client, "twin_a")
        manifest_stages = {s["stage_id"]: s for s in sess["stage_manifest"]["stages"]}
        assert manifest_stages["stg_math_boss_final_020"]["boss_id"] == "boss_time_dragon_mech"
        assert manifest_stages["stg_math_add2d_nocarry_006"]["progress"]["status"] == "available"

        # S6 can start immediately after S5 cleared
        s6_start = client.post(
            "/api/v1/encounters/start",
            json={"stage_id": "stg_math_add2d_nocarry_006"},
        )
        assert s6_start.status_code == 200

        # Clear S6 to unlock S11 (mul)
        s6_v = s6_start.json()["variant"]
        client.post(
            "/api/v1/encounters/attempt",
            json={
                "attempt_id": "s6_l1",
                "turn_seq": 1,
                "stage_id": "stg_math_add2d_nocarry_006",
                "slot_id": s6_v["slot_id"],
                "variant_id": s6_v["variant_id"],
                "lock_step": 1,
                "answer_payload": s6_v["payload"]["lock1_answer"],
                "latency_ms": 400,
            },
        )
        s6_done = client.post(
            "/api/v1/encounters/attempt",
            json={
                "attempt_id": "s6_l2",
                "turn_seq": 2,
                "stage_id": "stg_math_add2d_nocarry_006",
                "slot_id": s6_v["slot_id"],
                "variant_id": s6_v["variant_id"],
                "lock_step": 2,
                "answer_payload": s6_v["payload"]["lock2_answer"],
                "latency_ms": 400,
            },
        ).json()
        assert s6_done["stage_cleared"] is True

        # S11 mul: wrong answer returns closure_spec.mode == "group_demo", then pass L1+L2
        s11 = client.post(
            "/api/v1/encounters/start", json={"stage_id": "stg_math_mul_2_5_011"}
        ).json()
        v11 = s11["variant"]
        wrong_mul = client.post(
            "/api/v1/encounters/attempt",
            json={
                "attempt_id": "s11_wrong",
                "turn_seq": 3,
                "stage_id": "stg_math_mul_2_5_011",
                "slot_id": v11["slot_id"],
                "variant_id": v11["variant_id"],
                "lock_step": 1,
                "answer_payload": "add",
                "latency_ms": 400,
            },
        ).json()
        assert wrong_mul["is_correct"] is False
        assert wrong_mul["closure_spec"]["mode"] == "group_demo"
        v11 = wrong_mul["next_variant"]
        assert client.post(
            "/api/v1/encounters/attempt",
            json={
                "attempt_id": "s11_l1",
                "turn_seq": 4,
                "stage_id": "stg_math_mul_2_5_011",
                "slot_id": v11["slot_id"],
                "variant_id": v11["variant_id"],
                "lock_step": 1,
                "answer_payload": {"op": "mul"},
                "latency_ms": 400,
            },
        ).json()["is_correct"] is True
        assert client.post(
            "/api/v1/encounters/attempt",
            json={
                "attempt_id": "s11_l2",
                "turn_seq": 5,
                "stage_id": "stg_math_mul_2_5_011",
                "slot_id": v11["slot_id"],
                "variant_id": v11["variant_id"],
                "lock_step": 2,
                "answer_payload": v11["payload"]["lock2_answer"],
                "latency_ms": 400,
            },
        ).json()["stage_cleared"] is True

        # S18 div: wrong answer returns closure_spec.mode == "share_demo", then pass L1+L2
        s18 = client.post(
            "/api/v1/encounters/start", json={"stage_id": "stg_math_div_share_018"}
        ).json()
        v18 = s18["variant"]
        wrong_div = client.post(
            "/api/v1/encounters/attempt",
            json={
                "attempt_id": "s18_wrong",
                "turn_seq": 6,
                "stage_id": "stg_math_div_share_018",
                "slot_id": v18["slot_id"],
                "variant_id": v18["variant_id"],
                "lock_step": 1,
                "answer_payload": "mul",
                "latency_ms": 400,
            },
        ).json()
        assert wrong_div["is_correct"] is False
        assert wrong_div["closure_spec"]["mode"] == "share_demo"
        v18 = wrong_div["next_variant"]
        assert client.post(
            "/api/v1/encounters/attempt",
            json={
                "attempt_id": "s18_l1",
                "turn_seq": 7,
                "stage_id": "stg_math_div_share_018",
                "slot_id": v18["slot_id"],
                "variant_id": v18["variant_id"],
                "lock_step": 1,
                "answer_payload": {"op": "div"},
                "latency_ms": 400,
            },
        ).json()["is_correct"] is True
        assert client.post(
            "/api/v1/encounters/attempt",
            json={
                "attempt_id": "s18_l2",
                "turn_seq": 8,
                "stage_id": "stg_math_div_share_018",
                "slot_id": v18["slot_id"],
                "variant_id": v18["variant_id"],
                "lock_step": 2,
                "answer_payload": v18["payload"]["lock2_answer"],
                "latency_ms": 400,
            },
        ).json()["stage_cleared"] is True

        # S16 clock_face_v1 (minute int including 0) + wrong answer clock_demo + dict extraction
        s16 = client.post(
            "/api/v1/encounters/start", json={"stage_id": "stg_clock_hour_half_016"}
        ).json()
        v16 = s16["variant"]
        assert v16["current_lock_step"] == 1
        assert v16["interaction_type"] == "clock_face_v1"

        wrong_clk = client.post(
            "/api/v1/encounters/attempt",
            json={
                "attempt_id": "s16_wrong",
                "turn_seq": 9,
                "stage_id": "stg_clock_hour_half_016",
                "slot_id": v16["slot_id"],
                "variant_id": v16["variant_id"],
                "lock_step": 1,
                "answer_payload": {"hour": (v16["payload"]["lock1_answer"] % 12) + 1},
                "latency_ms": 400,
            },
        ).json()
        assert wrong_clk["is_correct"] is False
        assert wrong_clk["closure_spec"]["mode"] == "clock_demo"
        v16 = wrong_clk["next_variant"]

        l1_clk = client.post(
            "/api/v1/encounters/attempt",
            json={
                "attempt_id": "s16_l1",
                "turn_seq": 10,
                "stage_id": "stg_clock_hour_half_016",
                "slot_id": v16["slot_id"],
                "variant_id": v16["variant_id"],
                "lock_step": 1,
                "answer_payload": {"hour": v16["payload"]["lock1_answer"]},
                "latency_ms": 400,
            },
        ).json()
        assert l1_clk["is_correct"] is True
        assert l1_clk["next_variant"]["current_lock_step"] == 2
        assert l1_clk["next_variant"]["lock1_passed"] is True

        l2_clk = client.post(
            "/api/v1/encounters/attempt",
            json={
                "attempt_id": "s16_l2",
                "turn_seq": 11,
                "stage_id": "stg_clock_hour_half_016",
                "slot_id": v16["slot_id"],
                "variant_id": v16["variant_id"],
                "lock_step": 2,
                "answer_payload": {"minute": v16["payload"]["lock2_answer"]},
                "latency_ms": 500,
            },
        ).json()
        assert l2_clk["is_correct"] is True
        assert l2_clk["stage_cleared"] is True

        # S17 clock_face_v1 elapsed time ("H:MM") + GRACE Lock 1 -> Lock 2 without premature settle
        s17 = client.post(
            "/api/v1/encounters/start", json={"stage_id": "stg_clock_5min_elapsed_017"}
        ).json()
        v17 = s17["variant"]
        assert isinstance(v17["payload"]["lock2_answer"], str)
        assert ":" in v17["payload"]["lock2_answer"]

        ledger, _ = ensure_today_ledger(conn, "twin_a", now_ts=base_ts)
        conn.execute(
            "UPDATE daily_usage_ledger SET status = 'grace', turn_active_seconds = 600, "
            "active_seconds_used = 600, grace_started_at_ts = ? "
            "WHERE profile_id = 'twin_a' AND local_date = ?;",
            (base_ts, ledger["local_date"]),
        )
        conn.commit()

        s17_l1 = client.post(
            "/api/v1/encounters/attempt",
            json={
                "attempt_id": "s17_l1_grace",
                "turn_seq": 12,
                "stage_id": "stg_clock_5min_elapsed_017",
                "slot_id": v17["slot_id"],
                "variant_id": v17["variant_id"],
                "lock_step": 1,
                "answer_payload": v17["payload"]["lock1_answer"],
                "latency_ms": 400,
            },
        ).json()
        assert s17_l1["is_correct"] is True
        assert s17_l1["ui_phase"] == "ENCOUNTER"
        assert s17_l1["ledger_status"] == "grace"

        s17_l2 = client.post(
            "/api/v1/encounters/attempt",
            json={
                "attempt_id": "s17_l2_grace",
                "turn_seq": 13,
                "stage_id": "stg_clock_5min_elapsed_017",
                "slot_id": v17["slot_id"],
                "variant_id": v17["variant_id"],
                "lock_step": 2,
                "answer_payload": {"time": v17["payload"]["lock2_answer"]},
                "latency_ms": 500,
            },
        ).json()
        assert s17_l2["is_correct"] is True
        assert s17_l2["stage_cleared"] is True
        assert s17_l2["ui_phase"] == "LOCKED"
        assert s17_l2["ledger_status"] == "turn_cooldown"

        # /api/v1/parent/overview returns Ch1-Ch4 chapter_progress matching compute_chapter_progress
        login_parent(client)
        overview = client.get("/api/v1/parent/overview").json()
        twin_a_ov = next(t for t in overview["twins"] if t["profile_id"] == "twin_a")
        ch_prog = twin_a_ov["chapter_progress"]
        assert [c["chapter_index"] for c in ch_prog] == list(range(1, 11))
        ch2 = ch_prog[1]
        assert ch2["stages_total"] == 1
        assert ch2["stages_cleared"] == 1
        assert ch2["stars_earned"] == 3
        assert ch2["stars_max"] == 3
        ch4 = ch_prog[3]
        assert ch4["stages_total"] == 4
        assert ch4["stages_cleared"] == 3

        direct_prog = [c.model_dump() for c in compute_chapter_progress(conn, pack, "twin_a")]
        assert ch_prog == direct_prog

        # /api/v1/parent/font-audit includes clock_face_v1 stage titles & panels
        fa = client.get("/api/v1/parent/font-audit").json()
        sources = {s["source"] for s in fa["strings"]}
        assert "stage:stg_clock_hour_half_016" in sources
        assert "v_s16_clk_1:panel_0" in sources
        assert "v_eco_01:question_cue" in sources


def _make_v12_math_variant(
    variant_id: str,
    pool_id: str,
    op: str,
    operands: list[int],
    layout_frame: str,
    lock1_options: list[str],
) -> dict[str, Any]:
    if op == "add":
        ans = operands[0] + operands[1]
        sig: list[Any] = ["add", sorted(operands)]
    elif op == "sub":
        ans = operands[0] - operands[1]
        sig = ["sub", list(operands)]
    elif op == "m_to_cm":
        ans = operands[0] * 100 + operands[1]
        sig = ["m_to_cm", list(operands)]
    elif op == "missing_mul":
        ans = operands[0] // operands[1]
        sig = ["missing_mul", list(operands)]
    elif op == "mul_add":
        ans = operands[0] * operands[1] + operands[2]
        sig = ["mul_add", list(operands)]
    elif op == "div_rem":
        ans = operands[0] % operands[1]
        sig = ["div_rem", list(operands)]
    else:
        raise ValueError(f"Unsupported op {op}")

    opts = [ans]
    cand = max(0, ans - 1)
    while len(opts) < 4:
        if cand not in opts:
            opts.append(cand)
        cand += 1

    return {
        "variant_id": variant_id,
        "pool_id": pool_id,
        "active": True,
        "canonical_signature": sig,
        "layout_frame": layout_frame,
        "story_panels": [
            {
                "partner_id": "patrol_blue",
                "item_id": "treat",
                "count": operands[0],
                "cue": _make_cue(f"Problem {variant_id}.", "任務題目", "任務題目"),
            }
        ],
        "payload": {
            "op": op,
            "operands": operands,
            "answer": ans,
            "lock1_options": lock1_options,
            "lock1_answer": op,
            "lock2_options": opts,
            "lock2_answer": ans,
            "visual_groups": list(operands),
            "en_text": f"Solve {op} with {operands}.",
            "zh_tw": "請問答案是多少？",
        },
    }


def _make_fraction_variant(
    variant_id: str,
    pool_id: str,
    numerator: int,
    denominator: int,
    *,
    compare_numerator: int | None = None,
    compare_goal: str | None = None,
    layout_frame: str = "fraction_pie_v1",
) -> dict[str, Any]:
    mode = "compare" if compare_numerator is not None else "identify"
    op = "fraction_compare" if mode == "compare" else "fraction_identify"
    if mode == "identify":
        l2_ans = f"{numerator}/{denominator}"
        vg = [numerator, denominator]
        sig = ["fraction_identify", [numerator, denominator]]
        l2_opts = [f"{n}/{denominator}" for n in range(1, denominator + 1)]
        for extra in ("1/2", "1/3", "1/4", "3/4"):
            if extra not in l2_opts and len(l2_opts) < 4:
                l2_opts.append(extra)
    else:
        assert compare_numerator is not None
        goal = compare_goal or "bigger"
        target = (
            max(numerator, compare_numerator)
            if goal == "bigger"
            else min(numerator, compare_numerator)
        )
        l2_ans = f"{target}/{denominator}"
        vg = [numerator, compare_numerator, denominator]
        sig = ["fraction_compare", [numerator, compare_numerator, denominator]]
        l2_opts = [f"{numerator}/{denominator}", f"{compare_numerator}/{denominator}"]
        for extra in ("1/2", "1/3", "2/3", "1/4", "3/4"):
            if extra not in l2_opts and len(l2_opts) < 4:
                l2_opts.append(extra)

    variant = {
        "variant_id": variant_id,
        "pool_id": pool_id,
        "active": True,
        "canonical_signature": sig,
        "layout_frame": layout_frame,
        "story_panels": [
            {
                "partner_id": "eco_green",
                "item_id": "treat",
                "count": numerator,
                "cue": _make_cue("Share equal parts.", "平分披薩", "平分披薩"),
            }
        ],
        "payload": {
            "op": op,
            "mode": mode,
            "numerator": numerator,
            "denominator": denominator,
            "compare_numerator": compare_numerator,
            "compare_goal": compare_goal,
            "lock1_options": ["equal_2", "equal_3", "equal_4", "unequal"],
            "lock1_answer": f"equal_{denominator}",
            "lock2_options": l2_opts[:4],
            "lock2_answer": l2_ans,
            "visual_groups": vg,
            "en_text": f"Share {numerator}/{denominator}.",
            "zh_tw": f"平分成{denominator}分之{numerator}。",
        },
    }
    FractionVariant.model_validate(variant)
    return variant


def _build_v12_test_pack(root: Path, version: str = "v1.2.0") -> Path:
    pack_dir = _build_multichapter_pack(root, version=version)
    manifest_path = pack_dir / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    files_sha: dict[str, str] = dict(manifest["files_sha256"])
    curriculum = json.loads((pack_dir / "curriculum_graph.json").read_text(encoding="utf-8"))

    v12_stages = [
        {
            "stage_id": "stg_math_add3d_hundreds_021",
            "order": 21,
            "title_zh": "第21關：整百加減法",
            "title_ivs": "第21關：整百加減法",
            "biome_id": "biome_hq",
            "dispatch_beat_id": "beat_s1",
            "unlock_after_stage_id": "stg_math_boss_final_020",
            "chapter": 5,
            "reward_part_ids": ["badge_rookie"],
            "slots": [
                {
                    "slot_id": "slot_s21_1",
                    "stage_id": "stg_math_add3d_hundreds_021",
                    "slot_kind": "drill",
                    "subject_id": "math",
                    "concept_id": "add3d",
                    "interaction_type": "two_lock_math_v1",
                    "pool_ref": "pool_s21_add3d",
                    "recharge_pool_ref": None,
                    "boss_damage_weight": 1,
                }
            ],
        },
        {
            "stage_id": "stg_math_coin_convert_026",
            "order": 26,
            "title_zh": "第26關：錢幣湊十",
            "title_ivs": "第26關：錢幣湊十",
            "biome_id": "biome_hq",
            "dispatch_beat_id": "beat_s1",
            "unlock_after_stage_id": "stg_math_add3d_hundreds_021",
            "chapter": 6,
            "reward_part_ids": ["badge_rookie"],
            "slots": [
                {
                    "slot_id": "slot_s26_1",
                    "stage_id": "stg_math_coin_convert_026",
                    "slot_kind": "drill",
                    "subject_id": "math",
                    "concept_id": "coin",
                    "interaction_type": "two_lock_math_v1",
                    "pool_ref": "pool_s26_coin",
                    "recharge_pool_ref": None,
                    "boss_damage_weight": 1,
                }
            ],
        },
        {
            "stage_id": "stg_math_len_m_team_034",
            "order": 34,
            "title_zh": "第34關：公尺與公分",
            "title_ivs": "第34關：公尺與公分",
            "biome_id": "biome_hq",
            "dispatch_beat_id": "beat_s1",
            "unlock_after_stage_id": None,
            "chapter": 7,
            "reward_part_ids": ["badge_rookie"],
            "slots": [
                {
                    "slot_id": "slot_s34_1",
                    "stage_id": "stg_math_len_m_team_034",
                    "slot_kind": "drill",
                    "subject_id": "math",
                    "concept_id": "m_to_cm",
                    "interaction_type": "two_lock_math_v1",
                    "pool_ref": "pool_s34_ruler",
                    "recharge_pool_ref": None,
                    "boss_damage_weight": 1,
                }
            ],
        },
        {
            "stage_id": "stg_math_mul_missing_037",
            "order": 37,
            "title_zh": "第37關：反推幾組",
            "title_ivs": "第37關：反推幾組",
            "biome_id": "biome_hq",
            "dispatch_beat_id": "beat_s1",
            "unlock_after_stage_id": None,
            "chapter": 8,
            "reward_part_ids": ["badge_rookie"],
            "slots": [
                {
                    "slot_id": "slot_s37_1",
                    "stage_id": "stg_math_mul_missing_037",
                    "slot_kind": "drill",
                    "subject_id": "math",
                    "concept_id": "missing_mul",
                    "interaction_type": "two_lock_math_v1",
                    "pool_ref": "pool_s37_missing",
                    "recharge_pool_ref": None,
                    "boss_damage_weight": 1,
                },
                {
                    "slot_id": "slot_s37_2",
                    "stage_id": "stg_math_mul_missing_037",
                    "slot_kind": "drill",
                    "subject_id": "math",
                    "concept_id": "mul_add",
                    "interaction_type": "two_lock_math_v1",
                    "pool_ref": "pool_s38_muladd",
                    "recharge_pool_ref": None,
                    "boss_damage_weight": 1,
                },
            ],
        },
        {
            "stage_id": "stg_math_div_remainder_043",
            "order": 43,
            "title_zh": "第43關：分裝看餘數",
            "title_ivs": "第43關：分裝看餘數",
            "biome_id": "biome_hq",
            "dispatch_beat_id": "beat_s1",
            "unlock_after_stage_id": None,
            "chapter": 9,
            "reward_part_ids": ["badge_rookie"],
            "slots": [
                {
                    "slot_id": "slot_s43_1",
                    "stage_id": "stg_math_div_remainder_043",
                    "slot_kind": "drill",
                    "subject_id": "math",
                    "concept_id": "div_rem",
                    "interaction_type": "two_lock_math_v1",
                    "pool_ref": "pool_s43_rem",
                    "recharge_pool_ref": None,
                    "boss_damage_weight": 1,
                }
            ],
        },
        {
            "stage_id": "stg_frac_half_unit_046",
            "order": 46,
            "title_zh": "第46關：認識一半與幾分之幾",
            "title_ivs": "第46關：認識一半與幾分之幾",
            "biome_id": "biome_hq",
            "dispatch_beat_id": "beat_s1",
            "unlock_after_stage_id": None,
            "chapter": 10,
            "reward_part_ids": ["badge_rookie"],
            "slots": [
                {
                    "slot_id": "slot_s46_1",
                    "stage_id": "stg_frac_half_unit_046",
                    "slot_kind": "drill",
                    "subject_id": "math",
                    "concept_id": "frac_id",
                    "interaction_type": "fraction_v1",
                    "pool_ref": "pool_s46_frac",
                    "recharge_pool_ref": None,
                    "boss_damage_weight": 1,
                },
                {
                    "slot_id": "slot_s46_2",
                    "stage_id": "stg_frac_half_unit_046",
                    "slot_kind": "drill",
                    "subject_id": "math",
                    "concept_id": "frac_cmp",
                    "interaction_type": "fraction_v1",
                    "pool_ref": "pool_s47_frac_cmp",
                    "recharge_pool_ref": None,
                    "boss_damage_weight": 1,
                },
            ],
        },
        {
            "stage_id": "stg_math_boss_halfway_050",
            "order": 50,
            "title_zh": "第50關：半途大挑戰魔王",
            "title_ivs": "第50關：半途大挑戰魔王",
            "biome_id": "biome_hq",
            "dispatch_beat_id": "beat_s1",
            "unlock_after_stage_id": None,
            "boss_id": "boss_1",
            "chapter": 10,
            "reward_part_ids": ["hat_gold_captain"],
            "slots": [
                {
                    "slot_id": "slot_s50_1",
                    "stage_id": "stg_math_boss_halfway_050",
                    "slot_kind": "boss_armor",
                    "subject_id": "math",
                    "concept_id": "coin",
                    "interaction_type": "two_lock_math_v1",
                    "pool_ref": "pool_s26_coin",
                    "recharge_pool_ref": "pool_recharge",
                    "boss_damage_weight": 1,
                },
                {
                    "slot_id": "slot_s50_2",
                    "stage_id": "stg_math_boss_halfway_050",
                    "slot_kind": "boss_armor",
                    "subject_id": "math",
                    "concept_id": "m_to_cm",
                    "interaction_type": "two_lock_math_v1",
                    "pool_ref": "pool_s34_ruler",
                    "recharge_pool_ref": "pool_recharge",
                    "boss_damage_weight": 1,
                },
                {
                    "slot_id": "slot_s50_3",
                    "stage_id": "stg_math_boss_halfway_050",
                    "slot_kind": "boss_armor",
                    "subject_id": "math",
                    "concept_id": "clock_basic",
                    "interaction_type": "clock_face_v1",
                    "pool_ref": "pool_s16_clock",
                    "recharge_pool_ref": "pool_recharge",
                    "boss_damage_weight": 1,
                },
                {
                    "slot_id": "slot_s50_4",
                    "stage_id": "stg_math_boss_halfway_050",
                    "slot_kind": "boss_armor",
                    "subject_id": "math",
                    "concept_id": "frac_id",
                    "interaction_type": "fraction_v1",
                    "pool_ref": "pool_s46_frac",
                    "recharge_pool_ref": "pool_recharge",
                    "boss_damage_weight": 1,
                },
            ],
        },
    ]
    curriculum["stages"].extend(v12_stages)

    v12_pools = {
        "pool_s21_add3d": {
            "pool_id": "pool_s21_add3d",
            "interaction_type": "two_lock_math_v1",
            "concept_id": "add3d",
            "variants": [
                _make_v12_math_variant(
                    f"v_s21_{i}",
                    "pool_s21_add3d",
                    "add",
                    [100 * i, 200],
                    "place_value_blocks_v1",
                    ["add", "sub"],
                )
                for i in range(1, 5)
            ],
        },
        "pool_s26_coin": {
            "pool_id": "pool_s26_coin",
            "interaction_type": "two_lock_math_v1",
            "concept_id": "coin",
            "variants": [
                _make_v12_math_variant(
                    f"v_s26_{i}",
                    "pool_s26_coin",
                    "add",
                    [10 * i, 5],
                    "coin_purse_v1",
                    ["add", "sub"],
                )
                for i in range(1, 5)
            ],
        },
        "pool_s34_ruler": {
            "pool_id": "pool_s34_ruler",
            "interaction_type": "two_lock_math_v1",
            "concept_id": "m_to_cm",
            "variants": [
                _make_v12_math_variant(
                    f"v_s34_{i}",
                    "pool_s34_ruler",
                    "m_to_cm",
                    [i, 25],
                    "ruler_measure_v1",
                    ["m_to_cm", "add"],
                )
                for i in range(1, 5)
            ],
        },
        "pool_s37_missing": {
            "pool_id": "pool_s37_missing",
            "interaction_type": "two_lock_math_v1",
            "concept_id": "missing_mul",
            "variants": [
                _make_v12_math_variant(
                    f"v_s37_{i}",
                    "pool_s37_missing",
                    "missing_mul",
                    [3 * (i + 1), 3],
                    "group_array_missing_v1",
                    ["missing_mul", "mul"],
                )
                for i in range(1, 5)
            ],
        },
        "pool_s38_muladd": {
            "pool_id": "pool_s38_muladd",
            "interaction_type": "two_lock_math_v1",
            "concept_id": "mul_add",
            "variants": [
                _make_v12_math_variant(
                    f"v_s38_{i}",
                    "pool_s38_muladd",
                    "mul_add",
                    [2 + i, 3, 2],
                    "group_array_2step_v1",
                    ["mul_add", "mul_sub"],
                )
                for i in range(1, 5)
            ],
        },
        "pool_s43_rem": {
            "pool_id": "pool_s43_rem",
            "interaction_type": "two_lock_math_v1",
            "concept_id": "div_rem",
            "variants": [
                _make_v12_math_variant(
                    f"v_s43_{i}",
                    "pool_s43_rem",
                    "div_rem",
                    [3 * i + 4, 3],
                    "group_basket_rem_v1",
                    ["div_rem", "div"],
                )
                for i in range(1, 5)
            ],
        },
        "pool_s46_frac": {
            "pool_id": "pool_s46_frac",
            "interaction_type": "fraction_v1",
            "concept_id": "frac_id",
            "variants": [
                _make_fraction_variant("v_s46_1", "pool_s46_frac", 1, 2),
                _make_fraction_variant("v_s46_2", "pool_s46_frac", 1, 3),
                _make_fraction_variant("v_s46_3", "pool_s46_frac", 2, 3),
                _make_fraction_variant("v_s46_4", "pool_s46_frac", 3, 4),
            ],
        },
        "pool_s47_frac_cmp": {
            "pool_id": "pool_s47_frac_cmp",
            "interaction_type": "fraction_v1",
            "concept_id": "frac_cmp",
            "variants": [
                _make_fraction_variant(
                    "v_s47_1",
                    "pool_s47_frac_cmp",
                    1,
                    3,
                    compare_numerator=2,
                    compare_goal="bigger",
                    layout_frame="fraction_bar_v1",
                ),
                _make_fraction_variant(
                    "v_s47_2",
                    "pool_s47_frac_cmp",
                    3,
                    4,
                    compare_numerator=1,
                    compare_goal="smaller",
                    layout_frame="fraction_bar_v1",
                ),
                _make_fraction_variant(
                    "v_s47_3",
                    "pool_s47_frac_cmp",
                    2,
                    4,
                    compare_numerator=3,
                    compare_goal="bigger",
                    layout_frame="fraction_pie_v1",
                ),
                _make_fraction_variant(
                    "v_s47_4",
                    "pool_s47_frac_cmp",
                    1,
                    2,
                    compare_numerator=2,
                    compare_goal="bigger",
                    layout_frame="fraction_pie_v1",
                ),
            ],
        },
    }

    def _write_tracked(rel: str, obj: Any) -> None:
        raw = json.dumps(obj, ensure_ascii=False, indent=2).encode("utf-8")
        (pack_dir / rel).write_bytes(raw)
        files_sha[rel] = _sha256_bytes(raw)

    _write_tracked("curriculum_graph.json", curriculum)
    for pid, pool_obj in v12_pools.items():
        _write_tracked(f"pools/{pid}.json", pool_obj)
    for stg in curriculum["stages"]:
        for slot in stg["slots"]:
            _write_tracked(f"slots/{slot['slot_id']}.json", slot)

    manifest["files_sha256"] = files_sha
    manifest_bytes = json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8")
    manifest_path.write_bytes(manifest_bytes)
    (root / "content_packs" / "active_pack.json").write_text(
        json.dumps(
            {
                "active_version": version,
                "manifest_sha256": _sha256_bytes(manifest_bytes),
                "updated_at": "2026-12-27T00:00:00Z",
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    return pack_dir


def test_v12_operators_fraction_closure_modes_and_s20_s21_compat(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _build_v12_test_pack(tmp_path, version="v1.2.0")
    settings = Settings(
        app_host="127.0.0.1",
        app_port=8000,
        vision_enabled=False,
        learning_db_path=tmp_path / "data" / "learning.db",
        biometrics_db_path=tmp_path / "data" / "biometrics.db",
        backup_dir=tmp_path / "backups",
        avatar_dir=tmp_path / "data" / "avatars",
        models_dir=tmp_path / "models",
        active_pack_path=tmp_path / "content_packs" / "active_pack.json",
        world_registry_dir=tmp_path / "world_registry",
        world_registry_local_dir=tmp_path / "world_registry" / "local",
        assets_manifest_path=tmp_path / "assets_manifest.json",
        parent_pin_initial="2468",
    )
    base_ts = int(datetime(2026, 12, 27, 12, 0, tzinfo=ZoneInfo("Asia/Taipei")).timestamp())
    monkeypatch.setattr("time.time", lambda: float(base_ts))

    app = create_app(settings)
    with TestClient(app) as client:
        conn: sqlite3.Connection = app.state.learning_conn
        loader: ContentLoader = app.state.content_loader
        pack = loader.active_pack
        assert pack is not None

        # Simulate pre-v1.2.0 SQLite DB where S1-S20 are cleared (no S21+ rows)
        for sid in (
            "stg_s1",
            "stg_s2",
            "stg_s4",
            "stg_math_boss_005",
            "stg_math_add2d_nocarry_006",
            "stg_math_mul_2_5_011",
            "stg_clock_hour_half_016",
            "stg_clock_5min_elapsed_017",
            "stg_math_div_share_018",
            "stg_math_boss_final_020",
        ):
            conn.execute(
                "INSERT INTO stage_progress "
                "(profile_id, stage_id, status, stars, independent_rate, cleared_at, updated_at) "
                "VALUES ('twin_a', ?, 'cleared', 3, 1.0, ?, ?);",
                (sid, base_ts, base_ts),
            )
        conn.commit()

        # S20 cleared -> S21 available, S26 locked, chapter_progress covers 1..10
        manifest = build_stage_manifest(conn, pack, "twin_a")
        stages_by_id = {s["stage_id"]: s for s in manifest["stages"]}
        assert stages_by_id["stg_math_add3d_hundreds_021"]["progress"]["status"] == "available"
        assert stages_by_id["stg_math_coin_convert_026"]["progress"]["status"] == "locked"
        ch_prog = compute_chapter_progress(conn, pack, "twin_a")
        assert [c.chapter_index for c in ch_prog] == list(range(1, 11))
        assert ch_prog[4].stages_total == 1
        assert ch_prog[4].stages[0].status == "available"

        pair_device(client)
        _start_twin_session(client, "twin_a")
        turn_seq = 0

        def _submit(
            stage_id: str,
            variant: dict[str, Any],
            lock_step: int,
            answer_payload: Any,
        ) -> dict[str, Any]:
            nonlocal turn_seq
            turn_seq += 1
            resp = client.post(
                "/api/v1/encounters/attempt",
                json={
                    "attempt_id": f"v12_att_{turn_seq}",
                    "turn_seq": turn_seq,
                    "stage_id": stage_id,
                    "slot_id": variant["slot_id"],
                    "variant_id": variant["variant_id"],
                    "lock_step": lock_step,
                    "answer_payload": answer_payload,
                    "latency_ms": 400,
                },
            )
            assert resp.status_code == 200, resp.text
            return cast(dict[str, Any], resp.json())

        # Clear S21 -> unlocks S26 (coin_purse_v1)
        s21 = client.post(
            "/api/v1/encounters/start", json={"stage_id": "stg_math_add3d_hundreds_021"}
        ).json()
        v21 = s21["variant"]
        _submit("stg_math_add3d_hundreds_021", v21, 1, v21["payload"]["lock1_answer"])
        assert (
            _submit("stg_math_add3d_hundreds_021", v21, 2, v21["payload"]["lock2_answer"])[
                "stage_cleared"
            ]
            is True
        )

        # Verify closure_spec.mode for coin_purse_v1, ruler_measure_v1,
        # missing_mul, mul_add, and div_rem
        expected_closures = [
            ("stg_math_coin_convert_026", "coin_demo"),
            ("stg_math_len_m_team_034", "ruler_demo"),
            ("stg_math_mul_missing_037", "group_demo"),
            ("stg_math_div_remainder_043", "share_demo"),
        ]
        for stg_id, expected_mode in expected_closures:
            started = client.post("/api/v1/encounters/start", json={"stage_id": stg_id}).json()
            var = started["variant"]
            wrong_l1 = next(
                opt
                for opt in var["payload"]["lock1_options"]
                if str(opt) != str(var["payload"]["lock1_answer"])
            )
            wrong_res = _submit(stg_id, var, 1, wrong_l1)
            assert wrong_res["is_correct"] is False
            assert wrong_res["closure_spec"]["mode"] == expected_mode
            var = wrong_res["next_variant"]
            _submit(stg_id, var, 1, var["payload"]["lock1_answer"])
            done = _submit(stg_id, var, 2, var["payload"]["lock2_answer"])
            if not done["stage_cleared"]:
                # Second slot on S37 (mul_add -> group_demo)
                v_s2 = done["next_variant"]
                wrong_s2 = _submit(stg_id, v_s2, 1, "mul_sub")
                assert wrong_s2["closure_spec"]["mode"] == "group_demo"
                v_s2 = wrong_s2["next_variant"]
                _submit(stg_id, v_s2, 1, v_s2["payload"]["lock1_answer"])
                done = _submit(stg_id, v_s2, 2, v_s2["payload"]["lock2_answer"])
            assert done["stage_cleared"] is True

        # Verify fraction_v1 two-lock evaluation (identify & compare) and fraction_demo closure
        s46 = client.post(
            "/api/v1/encounters/start", json={"stage_id": "stg_frac_half_unit_046"}
        ).json()
        v46 = s46["variant"]
        assert v46["interaction_type"] == "fraction_v1"
        assert v46["current_lock_step"] == 1

        # Premature Lock 2 -> 409
        turn_seq += 1
        premature = client.post(
            "/api/v1/encounters/attempt",
            json={
                "attempt_id": f"v12_att_{turn_seq}",
                "turn_seq": turn_seq,
                "stage_id": "stg_frac_half_unit_046",
                "slot_id": v46["slot_id"],
                "variant_id": v46["variant_id"],
                "lock_step": 2,
                "answer_payload": v46["payload"]["lock2_answer"],
                "latency_ms": 400,
            },
        )
        assert premature.status_code == 409

        # Wrong Lock 1 -> closure_spec.mode == "fraction_demo" & swaps variant
        wrong_frac = _submit("stg_frac_half_unit_046", v46, 1, "unequal")
        assert wrong_frac["is_correct"] is False
        assert wrong_frac["closure_spec"]["mode"] == "fraction_demo"
        v46 = wrong_frac["next_variant"]

        l1_frac = _submit("stg_frac_half_unit_046", v46, 1, v46["payload"]["lock1_answer"])
        assert l1_frac["is_correct"] is True
        assert l1_frac["next_variant"]["lock1_passed"] is True
        assert l1_frac["next_variant"]["current_lock_step"] == 2

        l2_frac = _submit(
            "stg_frac_half_unit_046", v46, 2, {"fraction": v46["payload"]["lock2_answer"]}
        )
        assert l2_frac["is_correct"] is True
        assert l2_frac["stage_cleared"] is False

        # Slot 2 (fraction_compare) solves via plain string payload
        v46_cmp = l2_frac["next_variant"]
        assert v46_cmp["payload"]["op"] == "fraction_compare"
        _submit("stg_frac_half_unit_046", v46_cmp, 1, v46_cmp["payload"]["lock1_answer"])
        s46_done = _submit(
            "stg_frac_half_unit_046", v46_cmp, 2, v46_cmp["payload"]["lock2_answer"]
        )
        assert s46_done["stage_cleared"] is True

        # S50 4-shield boss including coin_purse, m_to_cm, clock, and fraction_v1 clears to hp=0
        s50 = client.post(
            "/api/v1/encounters/start", json={"stage_id": "stg_math_boss_halfway_050"}
        ).json()
        assert s50["checkpoint"]["boss_hp_max"] == 4
        curr = s50["variant"]
        for armor_idx in range(4):
            l1_res = _submit(
                "stg_math_boss_halfway_050", curr, 1, curr["payload"]["lock1_answer"]
            )
            assert l1_res["is_correct"] is True
            l2_res = _submit(
                "stg_math_boss_halfway_050", curr, 2, curr["payload"]["lock2_answer"]
            )
            assert l2_res["boss_hp_current"] == 3 - armor_idx
            if armor_idx < 3:
                assert l2_res["stage_cleared"] is False
                curr = l2_res["next_variant"]
            else:
                assert l2_res["stage_cleared"] is True


def _build_v13_logic_pack(root: Path, version: str = "v1.3.0") -> Path:
    """Create a SHA-256 verified v1.3.0 pack alongside v1.2.0 in root."""
    if not (root / "content_packs" / "v1.2.0").is_dir():
        build_test_pack_and_world(root, version="v1.2.0")

    pack_dir = build_test_pack_and_world(root, version=version)
    manifest_path = pack_dir / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    files_sha: dict[str, str] = dict(manifest["files_sha256"])

    curriculum = json.loads((pack_dir / "curriculum_graph.json").read_text(encoding="utf-8"))
    curriculum["chapters"] = [
        {
            "chapter_index": 1,
            "title_zh": "第 1 章・20以內加減",
            "title_ivs": "20以內加減",
            "biome_id": "biome_hq",
        },
        {
            "chapter_index": 10,
            "title_zh": "第 10 章・分數與總挑戰",
            "title_ivs": "分數與總挑戰",
            "biome_id": "biome_hq",
        },
    ]
    for stg in curriculum["stages"]:
        stg["chapter"] = 1
        stg["stage_track"] = "core"

    hanoi_var = {
        "variant_id": "v_hanoi_2d_01",
        "pool_id": "pool_logic_hanoi2",
        "active": True,
        "story_panels": [],
        "payload": {
            "disk_count": 2,
            "start_peg": 0,
            "goal_peg": 2,
            "initial_pegs": [[2, 1], [], []],
            "optimal_steps": 3,
            "milestone_thresholds": [],
            "rule_badge_ids": ["badge_big_on_small", "badge_top_only"],
            "rule_check_templates": [
                {
                    "check_id": "chk_hanoi_big",
                    "rule_id": "RULE_BIG_ON_SMALL",
                    "prompt_cue": _make_cue("Smaller goes on top.", "小的在上面", "小的在上面"),
                    "options": [
                        {"option_id": "opt_ok", "is_correct": True},
                        {"option_id": "opt_bad", "is_correct": False},
                    ],
                }
            ],
            "onboarding_cues": [],
        },
    }
    grid_var = {
        "variant_id": "v_grid_3x3_01",
        "pool_id": "pool_logic_grid3",
        "active": True,
        "story_panels": [],
        "payload": {
            "grid_size": 3,
            "subgrid_shape": None,
            "symbol_set": ["fish", "apple", "star"],
            "given_cells": [
                {"row": 0, "col": 0, "symbol": "fish"},
                {"row": 0, "col": 1, "symbol": "apple"},
                {"row": 1, "col": 0, "symbol": "apple"},
                {"row": 2, "col": 1, "symbol": "fish"},
            ],
            "blocked_cells": [],
            "solution_grid": [
                ["fish", "apple", "star"],
                ["apple", "star", "fish"],
                ["star", "fish", "apple"],
            ],
            "optimal_steps": 5,
            "rule_badge_ids": ["badge_row_dup", "badge_col_dup"],
            "rule_check_templates": [],
            "onboarding_cues": [],
        },
    }

    curriculum["stages"].extend(
        [
            {
                "stage_id": "stg_logic_hanoi2_01",
                "order": 101,
                "title_zh": "疊塔初體驗",
                "title_ivs": "疊塔初體驗",
                "biome_id": "biome_hq",
                "dispatch_beat_id": "beat_s1",
                "unlock_after_stage_id": None,
                "boss_id": None,
                "chapter": 1,
                "stage_track": "logic_challenge",
                "onboarding_demo_id": "demo_hanoi_v1",
                "reward_part_ids": ["badge_logic_bronze"],
                "slots": [
                    {
                        "slot_id": "slot_logic_01_01",
                        "stage_id": "stg_logic_hanoi2_01",
                        "slot_kind": "logic_challenge",
                        "subject_id": "logic",
                        "concept_id": "logic_hanoi2",
                        "interaction_type": "tower_hanoi_v1",
                        "pool_ref": "pool_logic_hanoi2",
                        "recharge_pool_ref": None,
                        "boss_damage_weight": 0,
                    }
                ],
            },
            {
                "stage_id": "stg_logic_grid3_easy_02",
                "order": 102,
                "title_zh": "圖示小方陣",
                "title_ivs": "圖示小方陣",
                "biome_id": "biome_hq",
                "dispatch_beat_id": "beat_s1",
                "unlock_after_stage_id": None,
                "boss_id": None,
                "chapter": 1,
                "stage_track": "logic_challenge",
                "onboarding_demo_id": "demo_grid_v1",
                "reward_part_ids": [],
                "slots": [
                    {
                        "slot_id": "slot_logic_02_01",
                        "stage_id": "stg_logic_grid3_easy_02",
                        "slot_kind": "logic_challenge",
                        "subject_id": "logic",
                        "concept_id": "logic_grid3",
                        "interaction_type": "rule_grid_v1",
                        "pool_ref": "pool_logic_grid3",
                        "recharge_pool_ref": None,
                        "boss_damage_weight": 0,
                    }
                ],
            },
            {
                "stage_id": "stg_logic_master_10",
                "order": 110,
                "title_zh": "雙重總試煉",
                "title_ivs": "雙重總試煉",
                "biome_id": "biome_hq",
                "dispatch_beat_id": "beat_s1",
                "unlock_after_stage_id": None,
                "boss_id": None,
                "chapter": 10,
                "stage_track": "logic_challenge",
                "reward_part_ids": ["frame_logic_airship"],
                "slots": [
                    {
                        "slot_id": "slot_logic_10_01",
                        "stage_id": "stg_logic_master_10",
                        "slot_kind": "logic_challenge",
                        "subject_id": "logic",
                        "concept_id": "logic_grid3",
                        "interaction_type": "rule_grid_v1",
                        "pool_ref": "pool_logic_grid3",
                        "recharge_pool_ref": None,
                        "boss_damage_weight": 0,
                    },
                    {
                        "slot_id": "slot_logic_10_02",
                        "stage_id": "stg_logic_master_10",
                        "slot_kind": "logic_challenge",
                        "subject_id": "logic",
                        "concept_id": "logic_hanoi2",
                        "interaction_type": "tower_hanoi_v1",
                        "pool_ref": "pool_logic_hanoi2",
                        "recharge_pool_ref": None,
                        "boss_damage_weight": 0,
                    },
                ],
            },
        ]
    )

    from app.services.puzzle_engine import DEFAULT_RULE_FEEDBACK_CATALOG

    new_pools = {
        "pool_logic_hanoi2": {
            "pool_id": "pool_logic_hanoi2",
            "interaction_type": "tower_hanoi_v1",
            "concept_id": "logic_hanoi2",
            "variants": [hanoi_var],
        },
        "pool_logic_grid3": {
            "pool_id": "pool_logic_grid3",
            "interaction_type": "rule_grid_v1",
            "concept_id": "logic_grid3",
            "variants": [grid_var],
        },
    }

    def _write_tracked(rel: str, obj: Any) -> None:
        raw = json.dumps(obj, ensure_ascii=False, indent=2).encode("utf-8")
        (pack_dir / rel).write_bytes(raw)
        files_sha[rel] = _sha256_bytes(raw)

    _write_tracked("curriculum_graph.json", curriculum)
    _write_tracked("rule_feedback_catalog.json", DEFAULT_RULE_FEEDBACK_CATALOG)
    for pid, pobj in new_pools.items():
        _write_tracked(f"pools/{pid}.json", pobj)
    for stg in curriculum["stages"]:
        for slot in stg["slots"]:
            _write_tracked(f"slots/{slot['slot_id']}.json", slot)

    manifest["files_sha256"] = files_sha
    manifest_bytes = json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8")
    manifest_path.write_bytes(manifest_bytes)
    (root / "content_packs" / "active_pack.json").write_text(
        json.dumps(
            {
                "active_version": version,
                "manifest_sha256": _sha256_bytes(manifest_bytes),
                "updated_at": "2026-12-28T00:00:00Z",
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    # Register logic avatar parts in world_registry
    parts_path = root / "world_registry" / "avatar_parts.json"
    parts = json.loads(parts_path.read_text(encoding="utf-8"))
    parts["badge_logic_bronze"] = {
        "part_id": "badge_logic_bronze",
        "layer": "chest_badge",
        "name_zh": "銅級邏輯徽章",
        "name_ivs": "銅級邏輯徽章",
        "asset_path": "cat_patrol.svg",
        "unlock_stage_id": "stg_logic_hanoi2_01",
    }
    parts["frame_logic_airship"] = {
        "part_id": "frame_logic_airship",
        "layer": "vehicle_frame",
        "name_zh": "邏輯飛艇框",
        "name_ivs": "邏輯飛艇框",
        "asset_path": "cat_patrol.svg",
        "unlock_stage_id": "stg_logic_master_10",
    }
    parts_path.write_text(json.dumps(parts, ensure_ascii=False), encoding="utf-8")
    return pack_dir


def test_v13_puzzle_session_checkpoint_grace_dual_slot_and_rollback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _build_v13_logic_pack(tmp_path, version="v1.3.0")
    settings = Settings(
        app_host="127.0.0.1",
        app_port=8000,
        vision_enabled=False,
        learning_db_path=tmp_path / "data" / "learning.db",
        biometrics_db_path=tmp_path / "data" / "biometrics.db",
        backup_dir=tmp_path / "backups",
        avatar_dir=tmp_path / "data" / "avatars",
        models_dir=tmp_path / "models",
        active_pack_path=tmp_path / "content_packs" / "active_pack.json",
        world_registry_dir=tmp_path / "world_registry",
        world_registry_local_dir=tmp_path / "world_registry" / "local",
        assets_manifest_path=tmp_path / "assets_manifest.json",
        parent_pin_initial="2468",
    )
    now_box = {
        "ts": int(datetime(2026, 12, 28, 12, 0, tzinfo=ZoneInfo("Asia/Taipei")).timestamp())
    }
    monkeypatch.setattr("time.time", lambda: float(now_box["ts"]))

    app = create_app(settings)
    with TestClient(app) as client:
        conn: sqlite3.Connection = app.state.learning_conn
        loader: ContentLoader = app.state.content_loader
        pair_device(client)

        # 1. Start session -> stage_manifest includes chapters & rule_feedback_catalog
        sess0 = _start_twin_session(client, "twin_a")
        assert sess0["ui_phase"] == "STAGE_MAP"
        assert len(sess0["stage_manifest"]["chapters"]) == 2
        assert "RULE_BIG_ON_SMALL" in sess0["stage_manifest"]["rule_feedback_catalog"]
        assert "solution_grid" not in json.dumps(sess0)

        # 2. Start Hanoi challenge -> checkpoint_schema_version = 2 in SQLite
        h_start = client.post(
            "/api/v1/encounters/start",
            json={"stage_id": "stg_logic_hanoi2_01", "resume": False},
        )
        assert h_start.status_code == 200
        h_data = h_start.json()
        assert h_data["checkpoint"]["checkpoint_schema_version"] == 2
        assert h_data["variant"]["interaction_type"] == "tower_hanoi_v1"
        cp_row = conn.execute(
            "SELECT checkpoint_schema_version FROM active_encounter_checkpoint "
            "WHERE profile_id = 'twin_a';"
        ).fetchone()
        assert cp_row is not None and int(cp_row["checkpoint_schema_version"]) == 2

        # Missing expected_step_seq -> 400; non-null lock_step -> 400
        v_h = h_data["variant"]
        bad_missing_seq = client.post(
            "/api/v1/encounters/attempt",
            json={
                "attempt_id": "v13_missing_seq",
                "turn_seq": 1,
                "stage_id": "stg_logic_hanoi2_01",
                "slot_id": v_h["slot_id"],
                "variant_id": v_h["variant_id"],
                "lock_step": None,
                "answer_payload": {"action": "move", "from_peg": 0, "to_peg": 1},
                "latency_ms": 150,
            },
        )
        assert bad_missing_seq.status_code == 400

        bad_lock = client.post(
            "/api/v1/encounters/attempt",
            json={
                "attempt_id": "v13_bad_lock",
                "turn_seq": 1,
                "stage_id": "stg_logic_hanoi2_01",
                "slot_id": v_h["slot_id"],
                "variant_id": v_h["variant_id"],
                "lock_step": 1,
                "expected_step_seq": 0,
                "answer_payload": {"action": "move", "from_peg": 0, "to_peg": 1},
                "latency_ms": 150,
            },
        )
        assert bad_lock.status_code == 400

        # Apply 1 legal move (seq 0 -> 1)
        m1 = client.post(
            "/api/v1/encounters/attempt",
            json={
                "attempt_id": "v13_m1",
                "turn_seq": 1,
                "stage_id": "stg_logic_hanoi2_01",
                "slot_id": v_h["slot_id"],
                "variant_id": v_h["variant_id"],
                "lock_step": None,
                "expected_step_seq": 0,
                "answer_payload": {"action": "move", "from_peg": 0, "to_peg": 1},
                "latency_ms": 200,
            },
        )
        assert m1.status_code == 200
        assert m1.json()["step_status"] == "applied"
        assert m1.json()["board_step_seq"] == 1

        # Stale expected_step_seq (0 != 1) -> stale_seq_sync, skips receipts & last_turn_seq
        stale = client.post(
            "/api/v1/encounters/attempt",
            json={
                "attempt_id": "v13_stale",
                "turn_seq": 99,
                "stage_id": "stg_logic_hanoi2_01",
                "slot_id": v_h["slot_id"],
                "variant_id": v_h["variant_id"],
                "lock_step": None,
                "expected_step_seq": 0,
                "answer_payload": {"action": "move", "from_peg": 0, "to_peg": 2},
                "latency_ms": 100,
            },
        )
        assert stale.status_code == 200
        stale_json = stale.json()
        assert stale_json["step_status"] == "stale_seq_sync"
        assert stale_json["is_correct"] is False
        assert stale_json["client_sync_needed"] is True
        assert stale_json["board_step_seq"] == 1
        assert stale_json["board_state"] == {"pegs": [[2], [1], []]}
        assert (
            conn.execute(
                "SELECT 1 FROM attempt_receipts WHERE attempt_id = 'v13_stale';"
            ).fetchone()
            is None
        )

        # 3. Re-login with parked stateful checkpoint -> ui_phase == "STAGE_MAP"
        re_sess = _start_twin_session(client, "twin_a")
        assert re_sess["ui_phase"] == "STAGE_MAP"
        assert re_sess["checkpoint"] is not None
        assert re_sess["checkpoint"]["stage_id"] == "stg_logic_hanoi2_01"

        # 4. Quota guards on start_stage(resume=True/False)
        for blocked_status in ("turn_cooldown", "single_rest", "daily_locked"):
            conn.execute(
                "UPDATE daily_usage_ledger SET status = ?, "
                "turn_cooldown_until_ts = ?, daily_locked_until_ts = ? "
                "WHERE profile_id = 'twin_a';",
                (blocked_status, now_box["ts"] + 180, now_box["ts"] + 3600),
            )
            conn.commit()
            for r_flag in (True, False):
                resp_blk = client.post(
                    "/api/v1/encounters/start",
                    json={"stage_id": "stg_logic_hanoi2_01", "resume": r_flag},
                )
                assert resp_blk.status_code == 409, (blocked_status, r_flag)

        # Twilight & grace allow resume=True on SAME parked stage; deny False or other stage
        for tg_status in ("twilight", "grace"):
            conn.execute(
                "UPDATE daily_usage_ledger SET status = ?, "
                "turn_cooldown_until_ts = NULL, daily_locked_until_ts = NULL "
                "WHERE profile_id = 'twin_a';",
                (tg_status,),
            )
            conn.commit()
            ok_same = client.post(
                "/api/v1/encounters/start",
                json={"stage_id": "stg_logic_hanoi2_01", "resume": True},
            )
            assert ok_same.status_code == 200
            assert ok_same.json()["checkpoint"]["boss_frame"]["puzzle_state"]["board_step_seq"] == 1

            deny_restart = client.post(
                "/api/v1/encounters/start",
                json={"stage_id": "stg_logic_hanoi2_01", "resume": False},
            )
            assert deny_restart.status_code == 409

            deny_other = client.post(
                "/api/v1/encounters/start",
                json={"stage_id": "stg_logic_grid3_easy_02", "resume": True},
            )
            assert deny_other.status_code == 409

        # In grace mode, intermediate applied move does NOT settle grace (question_finished=False)
        conn.execute(
            "UPDATE daily_usage_ledger SET status = 'grace', "
            "turn_active_seconds = 700, grace_started_at_ts = ? WHERE profile_id = 'twin_a';",
            (now_box["ts"] - 10,),
        )
        conn.commit()
        m2_grace = client.post(
            "/api/v1/encounters/attempt",
            json={
                "attempt_id": "v13_m2_grace",
                "turn_seq": 2,
                "stage_id": "stg_logic_hanoi2_01",
                "slot_id": v_h["slot_id"],
                "variant_id": v_h["variant_id"],
                "lock_step": None,
                "expected_step_seq": 1,
                "answer_payload": {"action": "move", "from_peg": 0, "to_peg": 2},
                "latency_ms": 200,
            },
        )
        assert m2_grace.status_code == 200
        assert m2_grace.json()["step_status"] == "applied"
        assert m2_grace.json()["ui_phase"] == "ENCOUNTER"
        assert m2_grace.json()["ledger_status"] == "grace"

        # Solving in grace triggers settle_grace_or_cap -> ui_phase == "LOCKED"
        m3_grace_solve = client.post(
            "/api/v1/encounters/attempt",
            json={
                "attempt_id": "v13_m3_grace_solve",
                "turn_seq": 3,
                "stage_id": "stg_logic_hanoi2_01",
                "slot_id": v_h["slot_id"],
                "variant_id": v_h["variant_id"],
                "lock_step": None,
                "expected_step_seq": 2,
                "answer_payload": {"action": "move", "from_peg": 1, "to_peg": 2},
                "latency_ms": 200,
            },
        )
        assert m3_grace_solve.status_code == 200
        assert m3_grace_solve.json()["stage_cleared"] is True
        assert m3_grace_solve.json()["stars"] == 3
        assert m3_grace_solve.json()["ui_phase"] == "LOCKED"
        assert "badge_logic_bronze" in m3_grace_solve.json()["newly_unlocked_parts"]

        # Restore active quota & start Ch10 dual-slot stage (rule_grid_v1 -> tower_hanoi_v1)
        conn.execute(
            "UPDATE daily_usage_ledger SET status = 'active', "
            "turn_active_seconds = 0, grace_started_at_ts = NULL, "
            "turn_cooldown_until_ts = NULL, daily_locked_until_ts = NULL "
            "WHERE profile_id = 'twin_a';",
        )
        conn.commit()
        _start_twin_session(client, "twin_a")
        ch10 = client.post(
            "/api/v1/encounters/start",
            json={"stage_id": "stg_logic_master_10", "resume": False},
        )
        assert ch10.status_code == 200
        ch10_json = ch10.json()
        assert "solution_grid" not in json.dumps(ch10_json)
        v10_grid = ch10_json["variant"]
        assert v10_grid["interaction_type"] == "rule_grid_v1"

        # Use explicit hint once on slot 1 (L2 -> slot_score = 0.5) then solve grid
        turn = 10
        turn += 1
        h_resp = client.post(
            "/api/v1/encounters/attempt",
            json={
                "attempt_id": f"v13_ch10_{turn}",
                "turn_seq": turn,
                "stage_id": "stg_logic_master_10",
                "slot_id": v10_grid["slot_id"],
                "variant_id": v10_grid["variant_id"],
                "lock_step": None,
                "expected_step_seq": 0,
                "answer_payload": {"action": "hint"},
                "latency_ms": 100,
            },
        ).json()
        assert h_resp["scaffold_level"] == "L2"
        assert "solution_grid" not in json.dumps(h_resp)

        grid_steps = [
            (0, 2, "star"),
            (1, 1, "star"),
            (1, 2, "fish"),
            (2, 0, "star"),
            (2, 2, "apple"),
        ]
        slot1_done = None
        for seq, (r, c, sym) in enumerate(grid_steps):
            turn += 1
            slot1_done = client.post(
                "/api/v1/encounters/attempt",
                json={
                    "attempt_id": f"v13_ch10_{turn}",
                    "turn_seq": turn,
                    "stage_id": "stg_logic_master_10",
                    "slot_id": v10_grid["slot_id"],
                    "variant_id": v10_grid["variant_id"],
                    "lock_step": None,
                    "expected_step_seq": seq,
                    "answer_payload": {"action": "place", "row": r, "col": c, "symbol": sym},
                    "latency_ms": 150,
                },
            ).json()
            assert "solution_grid" not in json.dumps(slot1_done)

        assert slot1_done is not None
        assert slot1_done["step_status"] == "solved"
        assert slot1_done["stage_cleared"] is False
        v10_hanoi = slot1_done["next_variant"]
        assert v10_hanoi["interaction_type"] == "tower_hanoi_v1"

        # Solve slot 2 with L0 (slot_score = 1.0): mean = 0.75 -> 2 stars (< 0.85, >= 0.50)
        slot2_done = None
        for h_seq, (fp, tp) in enumerate(((0, 1), (0, 2), (1, 2))):
            turn += 1
            slot2_done = client.post(
                "/api/v1/encounters/attempt",
                json={
                    "attempt_id": f"v13_ch10_{turn}",
                    "turn_seq": turn,
                    "stage_id": "stg_logic_master_10",
                    "slot_id": v10_hanoi["slot_id"],
                    "variant_id": v10_hanoi["variant_id"],
                    "lock_step": None,
                    "expected_step_seq": h_seq,
                    "answer_payload": {"action": "move", "from_peg": fp, "to_peg": tp},
                    "latency_ms": 150,
                },
            ).json()

        assert slot2_done is not None
        assert slot2_done["stage_cleared"] is True
        assert slot2_done["stars"] == 2
        assert "frame_logic_airship" in slot2_done["newly_unlocked_parts"]

        # Equip v1.3.0-only parts + also grant badge_rookie & hat_patrol_blue for rollback test
        eq_resp = client.put(
            "/api/v1/profiles/twin_a/equipment",
            json={
                "equipped_parts": {
                    "chest_badge": "badge_logic_bronze",
                    "vehicle_frame": "frame_logic_airship",
                },
                "source": "reward_equip",
            },
        )
        assert eq_resp.status_code == 200
        conn.execute(
            "UPDATE profiles SET unlocked_parts_json = ? WHERE profile_id = 'twin_a';",
            (
                json.dumps(
                    [
                        "badge_rookie",
                        "hat_patrol_blue",
                        "badge_logic_bronze",
                        "frame_logic_airship",
                    ]
                ),
            ),
        )
        conn.commit()

        # Park a v1.3.0 logic checkpoint AND verify core checkpoint keeps ui_phase="ENCOUNTER"
        client.post("/api/v1/encounters/start", json={"stage_id": "stg_s1"})
        core_sess = _start_twin_session(client, "twin_a")
        assert core_sess["ui_phase"] == "ENCOUNTER"

        client.post(
            "/api/v1/encounters/start",
            json={"stage_id": "stg_logic_grid3_easy_02", "resume": False},
        )

        # 5. Simulate rollback to v1.2.0: orphan checkpoint deleted, profiles filtered,
        # and update_equipment preserves hidden v1.3.0 layers in SQLite.
        v12_manifest = (tmp_path / "content_packs" / "v1.2.0" / "manifest.json").read_bytes()
        (tmp_path / "content_packs" / "active_pack.json").write_text(
            json.dumps(
                {
                    "active_version": "v1.2.0",
                    "manifest_sha256": _sha256_bytes(v12_manifest),
                    "updated_at": "2026-12-28T01:00:00Z",
                }
            ),
            encoding="utf-8",
        )
        loader.reload()

        assert load_checkpoint_with_fallback(conn, loader, "twin_a") is None
        assert (
            conn.execute(
                "SELECT 1 FROM active_encounter_checkpoint WHERE profile_id = 'twin_a';"
            ).fetchone()
            is None
        )

        profs_v12 = client.get("/api/v1/profiles").json()
        twin_a_v12 = next(p for p in profs_v12["profiles"] if p["profile_id"] == "twin_a")
        assert "badge_logic_bronze" not in twin_a_v12["unlocked_parts"]
        assert "frame_logic_airship" not in twin_a_v12["unlocked_parts"]
        assert twin_a_v12["equipped_parts"] == {}

        # Update visible headgear under v1.2.0; hidden vehicle_frame & chest_badge remain in DB
        rb_sess = _start_twin_session(client, "twin_a")
        client.post(f"/api/v1/sessions/{rb_sess['session_id']}/locker/enter")
        upd_v12 = client.put(
            "/api/v1/profiles/twin_a/equipment",
            json={"equipped_parts": {"headgear": "hat_patrol_blue"}, "source": "gear_locker"},
        )
        assert upd_v12.status_code == 200
        assert upd_v12.json()["equipped_parts"] == {"headgear": "hat_patrol_blue"}

        persisted_eq = json.loads(
            conn.execute(
                "SELECT equipped_parts_json FROM profiles WHERE profile_id = 'twin_a';"
            ).fetchone()["equipped_parts_json"]
        )
        assert persisted_eq == {
            "headgear": "hat_patrol_blue",
            "chest_badge": "badge_logic_bronze",
            "vehicle_frame": "frame_logic_airship",
        }

        # Restore v1.3.0 -> hidden layers become visible again
        v13_manifest = (tmp_path / "content_packs" / "v1.3.0" / "manifest.json").read_bytes()
        (tmp_path / "content_packs" / "active_pack.json").write_text(
            json.dumps(
                {
                    "active_version": "v1.3.0",
                    "manifest_sha256": _sha256_bytes(v13_manifest),
                    "updated_at": "2026-12-28T02:00:00Z",
                }
            ),
            encoding="utf-8",
        )
        loader.reload()
        profs_v13 = client.get("/api/v1/profiles").json()
        twin_a_v13 = next(p for p in profs_v13["profiles"] if p["profile_id"] == "twin_a")
        assert twin_a_v13["equipped_parts"] == persisted_eq


def test_parent_font_audit_v13_pack_entries_ivs_ok(tmp_path: Path) -> None:
    repo_root = Path(__file__).resolve().parents[2]
    active_pack_path = repo_root / "content_packs" / "active_pack.json"
    if not active_pack_path.is_file():
        pytest.skip("active_pack.json missing")
    active_meta = json.loads(active_pack_path.read_text(encoding="utf-8"))
    if active_meta.get("active_version") != "v1.3.0":
        pytest.skip("v1.3.0 pack not currently active")

    settings = Settings(
        app_host="127.0.0.1",
        app_port=8000,
        vision_enabled=False,
        learning_db_path=tmp_path / "learning.db",
        biometrics_db_path=tmp_path / "biometrics.db",
        backup_dir=tmp_path / "backups",
        avatar_dir=tmp_path / "avatars",
        models_dir=tmp_path / "models",
        active_pack_path=active_pack_path,
        world_registry_dir=repo_root / "world_registry",
        world_registry_local_dir=tmp_path / "local_world",
        assets_manifest_path=repo_root / "content_src" / "assets_manifest.json",
        parent_pin_initial="2468",
    )
    app = create_app(settings)
    with TestClient(app) as client:
        login_parent(client)
        resp = client.get("/api/v1/parent/font-audit")
        assert resp.status_code == 200
        data = resp.json()
        assert data["pack_version"] == "v1.3.0"
        assert "solution_grid" not in json.dumps(data)

        strings = data["strings"]
        sources = {s["source"] for s in strings}
        assert any(src.startswith("chapter:") for src in sources)
        assert any(src.startswith("rule_catalog:") for src in sources)
        assert any(src.startswith("stage:stg_logic_") for src in sources)

        failed = [s for s in strings if s.get("ivs_ok") is not True]
        assert failed == [], f"Unexpected ivs_ok failures: {failed[:5]}"


def test_reasoning_telemetry_emission_and_parent_overview(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify server emits reasoning events (not lock1/lock2) and aggregates in parent overview."""
    _build_v13_logic_pack(tmp_path, version="v1.3.0")
    settings = Settings(
        app_host="127.0.0.1",
        app_port=8000,
        vision_enabled=False,
        learning_db_path=tmp_path / "data" / "learning.db",
        biometrics_db_path=tmp_path / "data" / "biometrics.db",
        backup_dir=tmp_path / "backups",
        avatar_dir=tmp_path / "data" / "avatars",
        models_dir=tmp_path / "models",
        active_pack_path=tmp_path / "content_packs" / "active_pack.json",
        world_registry_dir=tmp_path / "world_registry",
        world_registry_local_dir=tmp_path / "world_registry" / "local",
        assets_manifest_path=tmp_path / "assets_manifest.json",
        parent_pin_initial="2468",
    )
    now_box = {
        "ts": int(datetime(2026, 12, 29, 12, 0, tzinfo=ZoneInfo("Asia/Taipei")).timestamp())
    }
    monkeypatch.setattr("time.time", lambda: float(now_box["ts"]))

    app = create_app(settings)
    with TestClient(app) as client:
        conn: sqlite3.Connection = app.state.learning_conn
        pair_device(client)
        _start_twin_session(client, "twin_a")

        start_resp = client.post(
            "/api/v1/encounters/start",
            json={"stage_id": "stg_logic_hanoi2_01", "resume": False},
        )
        assert start_resp.status_code == 200
        v_h = start_resp.json()["variant"]

        # Move disk 1 from peg 0 to peg 1 (legal)
        m1 = client.post(
            "/api/v1/encounters/attempt",
            json={
                "attempt_id": "rt_m1",
                "turn_seq": 1,
                "stage_id": "stg_logic_hanoi2_01",
                "slot_id": v_h["slot_id"],
                "variant_id": v_h["variant_id"],
                "expected_step_seq": 0,
                "answer_payload": {"action": "move", "from_peg": 0, "to_peg": 1},
                "latency_ms": 200,
            },
        )
        assert m1.status_code == 200 and m1.json()["step_status"] == "applied"

        # Two consecutive RULE_BIG_ON_SMALL violations -> illegal_reverted then rule_check_required
        v1 = client.post(
            "/api/v1/encounters/attempt",
            json={
                "attempt_id": "rt_v1",
                "turn_seq": 2,
                "stage_id": "stg_logic_hanoi2_01",
                "slot_id": v_h["slot_id"],
                "variant_id": v_h["variant_id"],
                "expected_step_seq": 1,
                "answer_payload": {"action": "move", "from_peg": 0, "to_peg": 1},
                "latency_ms": 200,
            },
        )
        assert v1.status_code == 200 and v1.json()["step_status"] == "illegal_reverted"

        v2 = client.post(
            "/api/v1/encounters/attempt",
            json={
                "attempt_id": "rt_v2",
                "turn_seq": 3,
                "stage_id": "stg_logic_hanoi2_01",
                "slot_id": v_h["slot_id"],
                "variant_id": v_h["variant_id"],
                "expected_step_seq": 1,
                "answer_payload": {"action": "move", "from_peg": 0, "to_peg": 1},
                "latency_ms": 200,
            },
        )
        assert v2.status_code == 200 and v2.json()["step_status"] == "rule_check_required"
        rc_prompt = v2.json()["rule_check_prompt"]
        correct_opt = next(o["option_id"] for o in rc_prompt["options"] if o["is_correct"])

        rc_ans = client.post(
            "/api/v1/encounters/attempt",
            json={
                "attempt_id": "rt_rc",
                "turn_seq": 4,
                "stage_id": "stg_logic_hanoi2_01",
                "slot_id": v_h["slot_id"],
                "variant_id": v_h["variant_id"],
                "expected_step_seq": 1,
                "answer_payload": {
                    "action": "rule_check_answer",
                    "check_id": rc_prompt["check_id"],
                    "selected_option_id": correct_opt,
                },
                "latency_ms": 300,
            },
        )
        assert rc_ans.status_code == 200 and rc_ans.json()["step_status"] == "applied"

        # Zero attempt_lock1/attempt_lock2 emitted for stateful puzzle
        math_cnt = int(
            conn.execute(
                "SELECT COUNT(*) FROM telemetry_events "
                "WHERE event_type IN ('attempt_lock1', 'attempt_lock2');"
            ).fetchone()[0]
        )
        assert math_cnt == 0

        # Parent overview surfaces reasoning_diagnostics cleanly
        login_parent(client)
        ov = client.get("/api/v1/parent/overview")
        assert ov.status_code == 200
        twin_a = next(t for t in ov.json()["twins"] if t["profile_id"] == "twin_a")
        rd = twin_a["reasoning_diagnostics"]
        assert rd["total_violations"] == 2
        assert rd["violation_by_rule"]["RULE_BIG_ON_SMALL"] == 2
        assert rd["rule_check_total"] == 1
        assert rd["rule_check_first_try_correct"] == 1
        assert rd["rule_check_accuracy"] == pytest.approx(1.0)


def test_english_quest_v15_lifecycle_and_parent_audit(tmp_path: Path) -> None:
    """Full V1.5 english_quest_v1 lifecycle using a fast isolated tmp_path pack."""
    from tests.conftest import build_fast_v15_test_pack

    repo_root = Path(__file__).resolve().parents[2]
    packs_root = tmp_path / "packs"
    active_pack_path = build_fast_v15_test_pack(packs_root, version="v1.5.0-test")

    settings = Settings(
        app_host="127.0.0.1",
        app_port=8000,
        vision_enabled=False,
        learning_db_path=tmp_path / "learning.db",
        biometrics_db_path=tmp_path / "biometrics.db",
        backup_dir=tmp_path / "backups",
        avatar_dir=tmp_path / "avatars",
        models_dir=tmp_path / "models",
        active_pack_path=active_pack_path,
        world_registry_dir=repo_root / "world_registry",
        world_registry_local_dir=tmp_path / "local_world",
        assets_manifest_path=repo_root / "content_src" / "assets_manifest.json",
        tls_cert_file=None,
        tls_key_file=None,
        parent_pin_initial="2468",
    )
    app = create_app(settings)
    with TestClient(app) as client:
        # Pair & start session directly (no math stage cleared yet!)
        pair_device(client)
        sess = client.post(
            "/api/v1/sessions/start",
            json={"profile_id": "twin_a", "login_method": "fallback_tap"},
        )
        assert sess.status_code == 200
        stages = {s["stage_id"]: s for s in sess.json()["stage_manifest"]["stages"]}
        assert stages["stg_eng_01"]["progress"]["status"] == "available"
        assert stages["stg_eng_02"]["progress"]["status"] == "locked"

        # Start Day-1 unlocked English Stage 1 (7 wish-list animals)
        enc = client.post("/api/v1/encounters/start", json={"stage_id": "stg_eng_01"})
        assert enc.status_code == 200
        v1 = enc.json()["variant"]
        assert v1["interaction_type"] == "english_quest_v1"
        assert v1["payload"]["mode"] == "listen_picture"
        assert len(v1["payload"]["options"]) == 4

        # Wrong answer -> closure_spec.mode == english_demo + isomorphic swap
        wrong_opt = next(
            o["option_id"]
            for o in v1["payload"]["options"]
            if o["option_id"] != v1["payload"]["correct_option_id"]
        )
        r_wrong1 = client.post(
            "/api/v1/encounters/attempt",
            json={
                "attempt_id": "eng-w1",
                "turn_seq": 1,
                "stage_id": "stg_eng_01",
                "slot_id": v1["slot_id"],
                "variant_id": v1["variant_id"],
                "lock_step": None,
                "answer_payload": {"option_id": wrong_opt},
                "latency_ms": 400,
            },
        )
        assert r_wrong1.status_code == 200
        j1 = r_wrong1.json()
        assert j1["is_correct"] is False
        assert j1["closure_spec"]["mode"] == "english_demo"
        assert j1["next_variant"]["variant_id"] != v1["variant_id"]

        # 2nd wrong answer escalates scaffold to L2
        v1b = j1["next_variant"]
        wrong_opt2 = next(
            o["option_id"]
            for o in v1b["payload"]["options"]
            if o["option_id"] != v1b["payload"]["correct_option_id"]
        )
        r_wrong2 = client.post(
            "/api/v1/encounters/attempt",
            json={
                "attempt_id": "eng-w2",
                "turn_seq": 2,
                "stage_id": "stg_eng_01",
                "slot_id": v1b["slot_id"],
                "variant_id": v1b["variant_id"],
                "lock_step": None,
                "answer_payload": {"option_id": wrong_opt2},
                "latency_ms": 400,
            },
        )
        assert r_wrong2.status_code == 200
        assert r_wrong2.json()["scaffold_level"] == "L2"

        # Solve slot 1 (assisted) -> advances to slot 2 (phonics_letter)
        v1c = r_wrong2.json()["next_variant"]
        r_ok1 = client.post(
            "/api/v1/encounters/attempt",
            json={
                "attempt_id": "eng-ok1",
                "turn_seq": 3,
                "stage_id": "stg_eng_01",
                "slot_id": v1c["slot_id"],
                "variant_id": v1c["variant_id"],
                "lock_step": None,
                "answer_payload": {"option_id": v1c["payload"]["correct_option_id"]},
                "latency_ms": 600,
            },
        )
        assert r_ok1.status_code == 200
        v2 = r_ok1.json()["next_variant"]
        assert v2["payload"]["mode"] == "phonics_letter"

        # Solve slot 2 (independent) -> 2 stars (1/2 = 0.50), badge_eng_01 & stg_eng_02 unlocked
        r_ok2 = client.post(
            "/api/v1/encounters/attempt",
            json={
                "attempt_id": "eng-ok2",
                "turn_seq": 4,
                "stage_id": "stg_eng_01",
                "slot_id": v2["slot_id"],
                "variant_id": v2["variant_id"],
                "lock_step": None,
                "answer_payload": {"option_id": v2["payload"]["correct_option_id"]},
                "latency_ms": 600,
            },
        )
        assert r_ok2.status_code == 200
        j_clear = r_ok2.json()
        assert j_clear["stage_cleared"] is True
        assert j_clear["ui_phase"] == "REWARD_EQUIP"
        assert j_clear["stars"] == 2
        assert "badge_eng_01" in j_clear["newly_unlocked_parts"]

        # Parent overview surfaces english_quest stage_track & font-audit passes ivs_ok
        login_parent(client)
        ov = client.get("/api/v1/parent/overview").json()
        twin_a = next(t for t in ov["twins"] if t["profile_id"] == "twin_a")
        ch1 = next(c for c in twin_a["chapter_progress"] if c["chapter_index"] == 1)
        eng_row = next(s for s in ch1["stages"] if s["stage_id"] == "stg_eng_01")
        assert eng_row["stage_track"] == "english_quest"
        assert eng_row["status"] == "cleared"

        fa = client.get("/api/v1/parent/font-audit").json()
        eng_entries = [
            s
            for s in fa["strings"]
            if "stg_eng_01" in s["source"] or "pool_eng_01" in s["source"]
        ]
        assert eng_entries
        assert all(s["ivs_ok"] for s in eng_entries)


def test_partner_switch_idor_and_auto_anchor_endpoints(tmp_path: Path) -> None:
    """Validate child/parent partner switching to red_panda, IDOR 403, and auto-anchor API."""
    from tests.conftest import build_fast_v15_test_pack

    repo_root = Path(__file__).resolve().parents[2]
    active_pack_path = build_fast_v15_test_pack(
        tmp_path / "packs_partner", version="v1.5.0-partner"
    )
    settings = Settings(
        app_host="127.0.0.1",
        app_port=8000,
        vision_enabled=False,
        learning_db_path=tmp_path / "learning.db",
        biometrics_db_path=tmp_path / "biometrics.db",
        backup_dir=tmp_path / "backups",
        avatar_dir=tmp_path / "avatars",
        models_dir=tmp_path / "models",
        active_pack_path=active_pack_path,
        world_registry_dir=repo_root / "world_registry",
        world_registry_local_dir=tmp_path / "local_world",
        assets_manifest_path=repo_root / "content_src" / "assets_manifest.json",
        tls_cert_file=None,
        tls_key_file=None,
        parent_pin_initial="2468",
    )
    app = create_app(settings)
    with TestClient(app) as client:
        pair_device(client)
        sess = client.post(
            "/api/v1/sessions/start",
            json={"profile_id": "twin_a", "login_method": "fallback_tap"},
        )
        assert sess.status_code == 200

        # Child can switch own partner to red_panda
        r_ok = client.put(
            "/api/v1/profiles/twin_a/partner",
            json={"partner_id": "red_panda"},
        )
        assert r_ok.status_code == 200
        assert r_ok.json()["partner_id"] == "red_panda"
        assert r_ok.json()["theme_color"] == "#3B82F6"

        # IDOR: twin_a cannot mutate twin_b's partner
        r_idor = client.put(
            "/api/v1/profiles/twin_b/partner",
            json={"partner_id": "red_panda"},
        )
        assert r_idor.status_code == 403

        # Unknown partner rejected with 422
        r_bad = client.put(
            "/api/v1/profiles/twin_a/partner",
            json={"partner_id": "unknown_dragon"},
        )
        assert r_bad.status_code == 422

        # Parent dashboard can switch twin_b to red_panda and sees available_partners
        login_parent(client)
        r_parent_sw = client.put(
            "/api/v1/parent/profiles/twin_b/partner",
            json={"partner_id": "red_panda"},
        )
        assert r_parent_sw.status_code == 200
        assert r_parent_sw.json()["partner_id"] == "red_panda"

        ov = client.get("/api/v1/parent/overview").json()
        assert "red_panda" in ov["available_partners"]
        t_a = next(t for t in ov["twins"] if t["profile_id"] == "twin_a")
        t_b = next(t for t in ov["twins"] if t["profile_id"] == "twin_b")
        assert t_a["partner_id"] == "red_panda"
        assert t_b["partner_id"] == "red_panda"

        # Auto-anchor returns detected=False gracefully under M1 NullVisionPort
        r_auto = client.post(
            "/api/v1/parent/avatar/auto-anchor",
            content=make_jpeg_bytes(),
            headers={"Content-Type": "application/octet-stream"},
        )
        assert r_auto.status_code == 200
        auto_json = r_auto.json()
        assert auto_json["detected"] is False
        assert auto_json["anchor"]["cx"] == 0.5

        # Invalid image payload rejected with 400
        r_bad_img = client.post(
            "/api/v1/parent/avatar/auto-anchor",
            content=b"NOT_AN_IMAGE",
            headers={"Content-Type": "application/octet-stream"},
        )
        assert r_bad_img.status_code == 400


def test_chinese_quest_v16_all_modes_lifecycle_and_parent_audit(tmp_path: Path) -> None:
    """Validate V1.6 chinese_quest_v1 Day-1 stg_zh_01, stg_zh_02, vision/action & audit."""
    from tests.conftest import build_fast_v15_test_pack

    repo_root = Path(__file__).resolve().parents[2]
    active_pack_path = build_fast_v15_test_pack(
        tmp_path / "packs_zh", version="v1.6.0-zh-test"
    )
    settings = Settings(
        app_host="127.0.0.1",
        app_port=8000,
        vision_enabled=False,
        learning_db_path=tmp_path / "learning.db",
        biometrics_db_path=tmp_path / "biometrics.db",
        backup_dir=tmp_path / "backups",
        avatar_dir=tmp_path / "avatars",
        models_dir=tmp_path / "models",
        active_pack_path=active_pack_path,
        world_registry_dir=repo_root / "world_registry",
        world_registry_local_dir=tmp_path / "local_world",
        assets_manifest_path=repo_root / "content_src" / "assets_manifest.json",
        tls_cert_file=None,
        tls_key_file=None,
        parent_pin_initial="2468",
    )
    app = create_app(settings)
    with TestClient(app) as client:
        pair_device(client)
        sess = client.post(
            "/api/v1/sessions/start",
            json={"profile_id": "twin_a", "login_method": "fallback_tap"},
        )
        assert sess.status_code == 200
        stages = {s["stage_id"]: s for s in sess.json()["stage_manifest"]["stages"]}
        assert stages["stg_zh_01"]["progress"]["status"] == "available"
        assert stages["stg_zh_02"]["progress"]["status"] == "locked"

        # M1 POST /api/v1/vision/action returns graceful touch-fallback response
        r_va = client.post(
            "/api/v1/vision/action?expected_action=nod_yes",
            content=make_jpeg_bytes(),
            headers={"Content-Type": "application/octet-stream"},
        )
        assert r_va.status_code == 200
        assert r_va.json()["ml_available"] is False

        # Start Day-1 stg_zh_01 (slot 1: block_build, slot 2: condition_pick)
        enc = client.post("/api/v1/encounters/start", json={"stage_id": "stg_zh_01"})
        assert enc.status_code == 200
        v1 = enc.json()["variant"]
        assert v1["interaction_type"] == "chinese_quest_v1"
        assert v1["payload"]["mode"] == "block_build"

        # Wrong placement -> chinese_demo + isomorphic swap
        r_w1 = client.post(
            "/api/v1/encounters/attempt",
            json={
                "attempt_id": "zh-w1",
                "turn_seq": 1,
                "stage_id": "stg_zh_01",
                "slot_id": v1["slot_id"],
                "variant_id": v1["variant_id"],
                "lock_step": None,
                "answer_payload": {"placements": {"wrong": [0, 0]}},
                "latency_ms": 400,
            },
        )
        assert r_w1.status_code == 200
        assert r_w1.json()["is_correct"] is False
        assert r_w1.json()["closure_spec"]["mode"] == "chinese_demo"

        v1b = r_w1.json()["next_variant"]
        assert v1b["variant_id"] != v1["variant_id"]

        # Correct block_build -> advances to slot 2 (condition_pick)
        r_ok1 = client.post(
            "/api/v1/encounters/attempt",
            json={
                "attempt_id": "zh-ok1",
                "turn_seq": 2,
                "stage_id": "stg_zh_01",
                "slot_id": v1b["slot_id"],
                "variant_id": v1b["variant_id"],
                "lock_step": None,
                "answer_payload": {"placements": v1b["payload"]["expected_placements"]},
                "latency_ms": 600,
            },
        )
        assert r_ok1.status_code == 200 and r_ok1.json()["is_correct"] is True
        v2 = r_ok1.json()["next_variant"]
        assert v2["payload"]["mode"] == "condition_pick"

        # Correct condition_pick -> clears stg_zh_01, awards badge_zh_01
        r_ok2 = client.post(
            "/api/v1/encounters/attempt",
            json={
                "attempt_id": "zh-ok2",
                "turn_seq": 3,
                "stage_id": "stg_zh_01",
                "slot_id": v2["slot_id"],
                "variant_id": v2["variant_id"],
                "lock_step": None,
                "answer_payload": {"selected_ids": v2["payload"]["expected_ids"]},
                "latency_ms": 600,
            },
        )
        assert r_ok2.status_code == 200
        assert r_ok2.json()["stage_cleared"] is True
        assert "badge_zh_01" in r_ok2.json()["newly_unlocked_parts"]

        # Start stg_zh_02 (order_blocks) and verify exact sequence checking
        enc2 = client.post("/api/v1/encounters/start", json={"stage_id": "stg_zh_02"})
        assert enc2.status_code == 200
        vz2 = enc2.json()["variant"]
        assert vz2["payload"]["mode"] == "order_blocks"
        r_ord_ok = client.post(
            "/api/v1/encounters/attempt",
            json={
                "attempt_id": "zh2-ok1",
                "turn_seq": 4,
                "stage_id": "stg_zh_02",
                "slot_id": vz2["slot_id"],
                "variant_id": vz2["variant_id"],
                "lock_step": None,
                "answer_payload": {"order": vz2["payload"]["expected_order"]},
                "latency_ms": 500,
            },
        )
        assert r_ord_ok.status_code == 200 and r_ord_ok.json()["is_correct"] is True

        # Check parent overview & font-audit include chinese_quest
        login_parent(client)
        ov = client.get("/api/v1/parent/overview").json()
        ta = next(t for t in ov["twins"] if t["profile_id"] == "twin_a")
        ch1 = next(c for c in ta["chapter_progress"] if c["chapter_index"] == 1)
        zh_row = next(s for s in ch1["stages"] if s["stage_id"] == "stg_zh_01")
        assert zh_row["stage_track"] == "chinese_quest"
        assert zh_row["status"] == "cleared"

        fa = client.get("/api/v1/parent/font-audit").json()
        zh_entries = [
            s for s in fa["strings"] if "stg_zh_01" in s["source"] or "pool_zh_01" in s["source"]
        ]
        assert zh_entries
        assert all(s["ivs_ok"] for s in zh_entries)

