"""API integration tests for cute rewards, daily gift claim, star milestones, and parent SFX."""

from __future__ import annotations

import json
import time
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.db.connection import open_learning_db
from app.main import create_app
from app.services import reward_service
from tests.conftest import build_test_pack_and_world, login_parent, pair_device


def _build_api_client(tmp_path: Path) -> tuple[TestClient, Settings]:
    build_test_pack_and_world(tmp_path, version="v1.0.0")
    wr_parts_path = tmp_path / "world_registry" / "avatar_parts.json"
    parts = json.loads(wr_parts_path.read_text(encoding="utf-8"))
    parts["missing_stage_part"] = {
        "part_id": "missing_stage_part",
        "layer": "headgear",
        "name_zh": "未來帽",
        "name_ivs": "未來帽",
        "asset_path": "cat_patrol.svg",
        "unlock_stage_id": "stg_future",
        "unlock_source": "stage",
    }
    for pet_id in reward_service.WISHLIST_PET_PART_IDS:
        parts[pet_id] = {
            "part_id": pet_id,
            "layer": "pet_companion",
            "name_zh": f"夥伴{pet_id}",
            "name_ivs": "可愛夥伴",
            "asset_path": "cat_patrol.svg",
            "unlock_stage_id": None,
            "unlock_source": "daily_gift",
            "rarity": "special",
        }
    parts["bg_bamboo_5"] = {
        "part_id": "bg_bamboo_5",
        "layer": "scene_bg",
        "name_zh": "竹林",
        "name_ivs": "竹林",
        "asset_path": "cat_patrol.svg",
        "unlock_stage_id": None,
        "unlock_source": "star_milestone",
        "star_cost": 5,
        "rarity": "cute",
    }
    parts["bg_aurora_15"] = {
        "part_id": "bg_aurora_15",
        "layer": "scene_bg",
        "name_zh": "極光",
        "name_ivs": "極光",
        "asset_path": "cat_patrol.svg",
        "unlock_stage_id": None,
        "unlock_source": "star_milestone",
        "star_cost": 15,
        "rarity": "special",
    }
    wr_parts_path.write_text(json.dumps(parts, ensure_ascii=False), encoding="utf-8")

    settings = Settings(
        _env_file=None,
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
        tls_cert_file=None,
        tls_key_file=None,
        parent_pin_initial="2468",
    )
    app = create_app(settings)
    return TestClient(app), settings


def _solve_stg_s1(client: TestClient, prefix: str = "att") -> dict:
    enc = client.post("/api/v1/encounters/start", json={"stage_id": "stg_s1"})
    assert enc.status_code == 200, enc.text
    variant = enc.json()["variant"]
    seq = 1
    last_resp = {}
    while True:
        payload = variant["payload"]
        r1 = client.post(
            "/api/v1/encounters/attempt",
            json={
                "attempt_id": f"{prefix}_l1_{seq}",
                "turn_seq": seq,
                "stage_id": "stg_s1",
                "slot_id": variant["slot_id"],
                "variant_id": variant["variant_id"],
                "lock_step": 1,
                "answer_payload": payload["lock1_answer"],
                "latency_ms": 400,
            },
        )
        assert r1.status_code == 200, r1.text
        seq += 1

        r2 = client.post(
            "/api/v1/encounters/attempt",
            json={
                "attempt_id": f"{prefix}_l2_{seq}",
                "turn_seq": seq,
                "stage_id": "stg_s1",
                "slot_id": variant["slot_id"],
                "variant_id": variant["variant_id"],
                "lock_step": 2,
                "answer_payload": payload["lock2_answer"],
                "latency_ms": 500,
            },
        )
        assert r2.status_code == 200, r2.text
        last_resp = r2.json()
        seq += 1
        if last_resp["stage_cleared"] or last_resp["next_variant"] is None:
            break
        variant = last_resp["next_variant"]
    return last_resp


def test_session_start_retroactive_star_unlocks_and_visible_parts_filter(tmp_path: Path) -> None:
    client, settings = _build_api_client(tmp_path)
    with client:
        pair_device(client)

        # Seed 20 cumulative stars directly in learning.db before login
        conn = open_learning_db(settings.learning_db_path)
        try:
            now = int(time.time())
            for sid in ("stg_s1", "stg_s2", "stg_s4", "stg_s5", "stg_s6", "stg_s7", "stg_s8"):
                stars = 2 if sid == "stg_s8" else 3
                conn.execute(
                    "INSERT INTO stage_progress (profile_id, stage_id, status, stars, "
                    "independent_rate, cleared_at, updated_at) "
                    "VALUES ('twin_a', ?, 'cleared', ?, 1.0, ?, ?);",
                    (sid, stars, now, now),
                )
        finally:
            conn.close()

        resp = client.post(
            "/api/v1/sessions/start",
            json={"profile_id": "twin_a", "login_method": "fallback_tap"},
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()

        assert data["total_stars"] == 20
        assert data["retroactive_star_unlocks"] == ["bg_bamboo_5", "bg_aurora_15"]
        assert data["sfx_enabled"] is True
        assert data["daily_missions"] is not None
        assert len(data["daily_missions"]["missions"]) == 3
        for m in data["daily_missions"]["missions"]:
            assert "reason_code" not in m

        manifest_parts = data["world_manifest"]["avatar_parts"]
        assert "missing_stage_part" not in manifest_parts
        assert "pet_panda" in manifest_parts
        assert "bg_bamboo_5" in manifest_parts

        # Second login should not re-report retroactive_star_unlocks
        client.post(f"/api/v1/sessions/{data['session_id']}/end")
        resp2 = client.post(
            "/api/v1/sessions/start",
            json={"profile_id": "twin_a", "login_method": "fallback_tap"},
        )
        assert resp2.status_code == 200
        assert resp2.json()["retroactive_star_unlocks"] == []


def test_daily_gift_claim_idor_and_equip_without_locker(tmp_path: Path) -> None:
    client, _ = _build_api_client(tmp_path)
    with client:
        pair_device(client)
        s_a = client.post(
            "/api/v1/sessions/start",
            json={"profile_id": "twin_a", "login_method": "fallback_tap"},
        )
        assert s_a.status_code == 200
        sess_a = s_a.json()["session_id"]

        # Clear stg_s1 with 3 stars -> completes all 3 daily missions
        clear_data = _solve_stg_s1(client, prefix="gift")
        assert clear_data["stage_cleared"] is True
        assert clear_data["daily_gift_ready"] is True
        assert clear_data["unclaimed_gift_count"] == 1
        assert clear_data["reward_days_completed"] == 1

        # Claim daily gift for twin_a
        claim_resp = client.post(f"/api/v1/sessions/{sess_a}/daily-gift/claim")
        assert claim_resp.status_code == 200, claim_resp.text
        claim_data = claim_resp.json()
        assert claim_data["already_claimed"] is False
        assert claim_data["claimed_part_id"] in reward_service.WISHLIST_PET_PART_IDS
        assert claim_data["remaining_unclaimed_gifts"] == 0

        # Equip claimed pet with source="daily_gift" WITHOUT entering gear locker
        equip_resp = client.put(
            "/api/v1/profiles/twin_a/equipment",
            json={
                "equipped_parts": {"pet_companion": claim_data["claimed_part_id"]},
                "source": "daily_gift",
            },
        )
        assert equip_resp.status_code == 200, equip_resp.text
        assert equip_resp.json()["equipped_parts"]["pet_companion"] == claim_data["claimed_part_id"]

        # IDOR check: twin_a session cannot modify twin_b equipment or claim twin_b session
        idor_equip = client.put(
            "/api/v1/profiles/twin_b/equipment",
            json={"equipped_parts": {}, "source": "daily_gift"},
        )
        assert idor_equip.status_code == 403

        idor_claim = client.post("/api/v1/sessions/other_sess_id/daily-gift/claim")
        assert idor_claim.status_code == 403


def test_stage_clear_during_grace_persists_daily_gift(tmp_path: Path) -> None:
    """Review Focus #2: gift earned on a grace final question persists into LOCKED."""
    client, settings = _build_api_client(tmp_path)
    with client:
        pair_device(client)
        s_a = client.post(
            "/api/v1/sessions/start",
            json={"profile_id": "twin_a", "login_method": "fallback_tap"},
        )
        assert s_a.status_code == 200
        sess_a = s_a.json()["session_id"]

        # Start stg_s1 while active, solve slot 1, then enter grace before the final question
        enc = client.post("/api/v1/encounters/start", json={"stage_id": "stg_s1"})
        assert enc.status_code == 200
        v1 = enc.json()["variant"]
        client.post(
            "/api/v1/encounters/attempt",
            json={
                "attempt_id": "grace_s1_l1",
                "turn_seq": 1,
                "stage_id": "stg_s1",
                "slot_id": v1["slot_id"],
                "variant_id": v1["variant_id"],
                "lock_step": 1,
                "answer_payload": v1["payload"]["lock1_answer"],
                "latency_ms": 400,
            },
        )
        r_s1 = client.post(
            "/api/v1/encounters/attempt",
            json={
                "attempt_id": "grace_s1_l2",
                "turn_seq": 2,
                "stage_id": "stg_s1",
                "slot_id": v1["slot_id"],
                "variant_id": v1["variant_id"],
                "lock_step": 2,
                "answer_payload": v1["payload"]["lock2_answer"],
                "latency_ms": 500,
            },
        )
        v2 = r_s1.json()["next_variant"]
        assert v2 is not None

        # Force twin_a's ledger into grace right before finishing slot 2
        conn = open_learning_db(settings.learning_db_path)
        try:
            now = int(time.time())
            conn.execute(
                """
                UPDATE daily_usage_ledger
                SET turn_active_seconds = 900,
                    status = 'grace',
                    grace_started_at_ts = ?
                WHERE profile_id = 'twin_a';
                """,
                (now - 5,),
            )
        finally:
            conn.close()

        client.post(
            "/api/v1/encounters/attempt",
            json={
                "attempt_id": "grace_s2_l1",
                "turn_seq": 3,
                "stage_id": "stg_s1",
                "slot_id": v2["slot_id"],
                "variant_id": v2["variant_id"],
                "lock_step": 1,
                "answer_payload": v2["payload"]["lock1_answer"],
                "latency_ms": 400,
            },
        )
        r_final = client.post(
            "/api/v1/encounters/attempt",
            json={
                "attempt_id": "grace_s2_l2",
                "turn_seq": 4,
                "stage_id": "stg_s1",
                "slot_id": v2["slot_id"],
                "variant_id": v2["variant_id"],
                "lock_step": 2,
                "answer_payload": v2["payload"]["lock2_answer"],
                "latency_ms": 500,
            },
        )
        assert r_final.status_code == 200, r_final.text
        clear_data = r_final.json()
        assert clear_data["stage_cleared"] is True
        assert clear_data["ui_phase"] == "LOCKED"
        assert clear_data["daily_gift_ready"] is True
        assert clear_data["unclaimed_gift_count"] == 1
        assert clear_data["reward_days_completed"] == 1

        # Grant extra time via parent unlock_today and start a new session -> gift still claimable
        login_parent(client)
        unlock_resp = client.post(
            "/api/v1/parent/settings",
            json={
                "unlock_today": {
                    "profile_id": "twin_a",
                    "extra_active_seconds": 600,
                    "reset_cooldown": True,
                }
            },
        )
        assert unlock_resp.status_code == 200
        client.post(f"/api/v1/sessions/{sess_a}/end")

        s_a2 = client.post(
            "/api/v1/sessions/start",
            json={"profile_id": "twin_a", "login_method": "fallback_tap"},
        )
        assert s_a2.status_code == 200
        assert s_a2.json()["unclaimed_gift_count"] == 1

        claim_resp = client.post(f"/api/v1/sessions/{s_a2.json()['session_id']}/daily-gift/claim")
        assert claim_resp.status_code == 200
        assert claim_resp.json()["claimed_part_id"] is not None
        assert claim_resp.json()["remaining_unclaimed_gifts"] == 0


def test_parent_settings_sfx_toggle_and_overview_reason_code(tmp_path: Path) -> None:
    client, settings = _build_api_client(tmp_path)
    with client:
        pair_device(client)
        login_parent(client)

        # Default sfx_enabled is True
        s0 = client.get("/api/v1/parent/settings")
        assert s0.status_code == 200
        assert s0.json()["settings"]["sfx_enabled"] is True

        # Toggle sfx_enabled=False
        s1 = client.post("/api/v1/parent/settings", json={"sfx_enabled": False})
        assert s1.status_code == 200
        assert s1.json()["settings"]["sfx_enabled"] is False

        # Seed PUZZLED telemetry so parent overview shows reason_code="expression_puzzled"
        conn = open_learning_db(settings.learning_db_path)
        try:
            now_ms = int(time.time() * 1000)
            conn.execute(
                "INSERT INTO telemetry_events (event_uuid, ts_ms, profile_id, device_id, "
                "session_id, content_version, stage_id, slot_id, variant_id, event_type, "
                "payload_json) VALUES ('ev_parent_puzzled', ?, 'twin_a', 'dev', 'sess', "
                "'v1.0.0', 'stg_s1', 'slot', 'var', 'expression_reaction', "
                "'{\"label\":\"PUZZLED\"}');",
                (now_ms,),
            )
        finally:
            conn.close()

        ov = client.get("/api/v1/parent/overview")
        assert ov.status_code == 200, ov.text
        twins = {t["profile_id"]: t for t in ov.json()["twins"]}
        summary_a = twins["twin_a"]["daily_missions_summary"]
        assert summary_a is not None
        assert summary_a["missions"][1]["reason_code"] == "expression_puzzled"

        # Child session start sees sfx_enabled=False and NO reason_code
        sess = client.post(
            "/api/v1/sessions/start",
            json={"profile_id": "twin_a", "login_method": "fallback_tap"},
        )
        assert sess.status_code == 200
        assert sess.json()["sfx_enabled"] is False
        assert "reason_code" not in json.dumps(sess.json()["daily_missions"])
