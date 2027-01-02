"""Unit & API tests for Milestone M2-A: 3 favorite outfits and 5-slot Secret Base."""

from __future__ import annotations

import json
import time
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import GEAR_LOCKER_MAX_SEC, Settings
from app.db.connection import open_learning_db
from app.main import create_app
from app.services import reward_service
from tests.conftest import build_test_pack_and_world, pair_device


def _build_m2_client(tmp_path: Path) -> tuple[TestClient, Settings]:
    build_test_pack_and_world(tmp_path, version="v1.0.0")
    wr_parts_path = tmp_path / "world_registry" / "avatar_parts.json"
    parts = json.loads(wr_parts_path.read_text(encoding="utf-8"))

    # Add items across allowed & disallowed Secret Base layers + scene_bg
    for idx, pet_id in enumerate(reward_service.WISHLIST_PET_PART_IDS[:5]):
        parts[pet_id] = {
            "part_id": pet_id,
            "layer": "pet_companion",
            "name_zh": f"夥伴{idx}",
            "name_ivs": "可愛夥伴",
            "asset_path": "cat_patrol.svg",
            "unlock_stage_id": None,
            "unlock_source": "daily_gift",
            "rarity": "special",
        }
    parts["prop_bubble"] = {
        "part_id": "prop_bubble",
        "layer": "hand_prop",
        "name_zh": "泡泡棒",
        "name_ivs": "泡泡棒",
        "asset_path": "cat_patrol.svg",
        "unlock_stage_id": None,
        "unlock_source": "daily_gift",
        "rarity": "cute",
    }
    parts["bg_bamboo_5"] = {
        "part_id": "bg_bamboo_5",
        "layer": "scene_bg",
        "name_zh": "竹林秘境",
        "name_ivs": "竹林秘境",
        "asset_path": "cat_patrol.svg",
        "unlock_stage_id": None,
        "unlock_source": "star_milestone",
        "star_cost": 5,
        "rarity": "cute",
    }
    parts["locked_pet"] = {
        "part_id": "locked_pet",
        "layer": "pet_companion",
        "name_zh": "未解鎖夥伴",
        "name_ivs": "未解鎖夥伴",
        "asset_path": "cat_patrol.svg",
        "unlock_stage_id": None,
        "unlock_source": "daily_gift",
        "rarity": "cute",
    }
    parts["missing_pack_pet"] = {
        "part_id": "missing_pack_pet",
        "layer": "pet_companion",
        "name_zh": "隱藏夥伴",
        "name_ivs": "隱藏夥伴",
        "asset_path": "cat_patrol.svg",
        "unlock_stage_id": "stg_not_in_pack",
        "unlock_source": "stage",
        "rarity": "cute",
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
    return TestClient(create_app(settings)), settings


def _unlock_all_test_parts(settings: Settings, profile_id: str, extra_parts: list[str]) -> None:
    conn = open_learning_db(settings.learning_db_path)
    try:
        conn.execute(
            "UPDATE profiles SET unlocked_parts_json = ? WHERE profile_id = ?;",
            (json.dumps(extra_parts), profile_id),
        )
    finally:
        conn.close()


def _start_and_enter_locker(client: TestClient, profile_id: str = "twin_a") -> str:
    sess_resp = client.post(
        "/api/v1/sessions/start",
        json={"profile_id": profile_id, "login_method": "fallback_tap"},
    )
    assert sess_resp.status_code == 200, sess_resp.text
    sid = str(sess_resp.json()["session_id"])
    enter_resp = client.post(f"/api/v1/sessions/{sid}/locker/enter")
    assert enter_resp.status_code == 200, enter_resp.text
    return sid


def test_secret_base_rejects_disallowed_layers(tmp_path: Path) -> None:
    """Review Focus #1: vehicle_frame, headgear, and uniform_body are rejected with HTTP 400."""
    client, settings = _build_m2_client(tmp_path)
    with client:
        pair_device(client)
        _unlock_all_test_parts(
            settings,
            "twin_a",
            ["frame_rescue_cruiser", "hat_patrol_blue", "vest_eco_green", "bg_bamboo_5"],
        )
        _start_and_enter_locker(client, "twin_a")

        for disallowed_part in ("frame_rescue_cruiser", "hat_patrol_blue", "vest_eco_green"):
            resp = client.put(
                "/api/v1/profiles/twin_a/secret-base",
                json={
                    "scene_bg_part_id": "bg_bamboo_5",
                    "placed_items": [{"part_id": disallowed_part, "slot_index": 0}],
                },
            )
            assert resp.status_code == 400, f"{disallowed_part}: {resp.text}"

        # Also reject non-scene_bg item as scene_bg_part_id
        bad_bg = client.put(
            "/api/v1/profiles/twin_a/secret-base",
            json={
                "scene_bg_part_id": "hat_patrol_blue",
                "placed_items": [],
            },
        )
        assert bad_bg.status_code == 400


def test_secret_base_rejects_duplicates_and_bad_slots(tmp_path: Path) -> None:
    """Review Focus #2: duplicate part_id, duplicate slot_index, out-of-range slot, >5 items."""
    client, settings = _build_m2_client(tmp_path)
    with client:
        pair_device(client)
        pets = list(reward_service.WISHLIST_PET_PART_IDS[:5])
        _unlock_all_test_parts(settings, "twin_a", [*pets, "prop_bubble", "badge_rookie"])
        _start_and_enter_locker(client, "twin_a")

        # Duplicate part_id
        dup_part = client.put(
            "/api/v1/profiles/twin_a/secret-base",
            json={
                "placed_items": [
                    {"part_id": pets[0], "slot_index": 0},
                    {"part_id": pets[0], "slot_index": 1},
                ]
            },
        )
        assert dup_part.status_code == 400

        # Duplicate slot_index
        dup_slot = client.put(
            "/api/v1/profiles/twin_a/secret-base",
            json={
                "placed_items": [
                    {"part_id": pets[0], "slot_index": 2},
                    {"part_id": pets[1], "slot_index": 2},
                ]
            },
        )
        assert dup_slot.status_code == 400

        # Out-of-bounds slot_index=5
        bad_slot = client.put(
            "/api/v1/profiles/twin_a/secret-base",
            json={"placed_items": [{"part_id": pets[0], "slot_index": 5}]},
        )
        assert bad_slot.status_code in (400, 422)

        # More than 5 items
        six_items = client.put(
            "/api/v1/profiles/twin_a/secret-base",
            json={
                "placed_items": [
                    {"part_id": pid, "slot_index": i % 5}
                    for i, pid in enumerate([*pets, "prop_bubble"])
                ]
            },
        )
        assert six_items.status_code in (400, 422)


def test_outfits_and_base_require_active_locker_window(tmp_path: Path) -> None:
    """Review Focus #3: writes fail 403 before locker/enter and 409 after 60s expiry."""
    client, settings = _build_m2_client(tmp_path)
    with client:
        pair_device(client)
        _unlock_all_test_parts(settings, "twin_a", ["badge_rookie", "prop_bubble"])

        sess_resp = client.post(
            "/api/v1/sessions/start",
            json={"profile_id": "twin_a", "login_method": "fallback_tap"},
        )
        assert sess_resp.status_code == 200
        sid = str(sess_resp.json()["session_id"])

        # Before locker/enter -> 403
        no_win_outfit = client.put(
            "/api/v1/profiles/twin_a/outfits/1",
            json={
                "label": "穿搭 1",
                "partner_id": "patrol_blue",
                "equipped_parts": {"chest_badge": "badge_rookie"},
                "source": "gear_locker",
            },
        )
        assert no_win_outfit.status_code == 403

        no_win_base = client.put(
            "/api/v1/profiles/twin_a/secret-base",
            json={"placed_items": [{"part_id": "prop_bubble", "slot_index": 0}]},
        )
        assert no_win_base.status_code == 403

        # Enter locker then backdate locker_opened_at_ts beyond 60s -> 409 expired
        assert client.post(f"/api/v1/sessions/{sid}/locker/enter").status_code == 200
        conn = open_learning_db(settings.learning_db_path)
        try:
            conn.execute(
                "UPDATE daily_usage_ledger SET locker_opened_at_ts = ? "
                "WHERE profile_id = 'twin_a';",
                (int(time.time()) - GEAR_LOCKER_MAX_SEC - 5,),
            )
        finally:
            conn.close()

        exp_outfit = client.put(
            "/api/v1/profiles/twin_a/outfits/1",
            json={
                "label": "穿搭 1",
                "partner_id": "patrol_blue",
                "equipped_parts": {"chest_badge": "badge_rookie"},
                "source": "gear_locker",
            },
        )
        assert exp_outfit.status_code == 409

        # Re-seed expired window (since assert_gear_locker_window_active cleared it) -> 409
        conn = open_learning_db(settings.learning_db_path)
        try:
            conn.execute(
                "UPDATE daily_usage_ledger SET locker_opened_at_ts = ? "
                "WHERE profile_id = 'twin_a';",
                (int(time.time()) - GEAR_LOCKER_MAX_SEC - 5,),
            )
        finally:
            conn.close()

        exp_base = client.put(
            "/api/v1/profiles/twin_a/secret-base",
            json={"placed_items": [{"part_id": "prop_bubble", "slot_index": 0}]},
        )
        assert exp_base.status_code == 409

        # reward_equip source is permitted without locker window
        reward_outfit = client.put(
            "/api/v1/profiles/twin_a/outfits/1",
            json={
                "label": "過關穿搭",
                "partner_id": "patrol_blue",
                "equipped_parts": {"chest_badge": "badge_rookie"},
                "source": "reward_equip",
            },
        )
        assert reward_outfit.status_code == 200


def test_outfit_idor_and_ownership_guards(tmp_path: Path) -> None:
    """Review Focus #4: IDOR 403, unowned 403, layer mismatch 400, safe failure on stale outfit."""
    client, settings = _build_m2_client(tmp_path)
    with client:
        pair_device(client)
        _unlock_all_test_parts(
            settings,
            "twin_a",
            ["badge_rookie", "hat_patrol_blue", "missing_pack_pet"],
        )
        _start_and_enter_locker(client, "twin_a")

        # IDOR across profiles -> 403
        idor_outfit = client.put(
            "/api/v1/profiles/twin_b/outfits/1",
            json={
                "label": "壞心",
                "partner_id": "patrol_blue",
                "equipped_parts": {},
                "source": "gear_locker",
            },
        )
        assert idor_outfit.status_code == 403

        idor_base = client.put(
            "/api/v1/profiles/twin_b/secret-base",
            json={"placed_items": []},
        )
        assert idor_base.status_code == 403

        # Unowned part -> 403
        unowned = client.put(
            "/api/v1/profiles/twin_a/outfits/1",
            json={
                "label": "鎖住",
                "partner_id": "patrol_blue",
                "equipped_parts": {"pet_companion": "locked_pet"},
                "source": "gear_locker",
            },
        )
        assert unowned.status_code == 403

        # Layer mismatch -> 400
        mismatch = client.put(
            "/api/v1/profiles/twin_a/outfits/1",
            json={
                "label": "錯層",
                "partner_id": "patrol_blue",
                "equipped_parts": {"headgear": "badge_rookie"},
                "source": "gear_locker",
            },
        )
        assert mismatch.status_code == 400

        # Part not visible in active pack -> 400
        hidden_part = client.put(
            "/api/v1/profiles/twin_a/outfits/1",
            json={
                "label": "隱藏",
                "partner_id": "patrol_blue",
                "equipped_parts": {"pet_companion": "missing_pack_pet"},
                "source": "gear_locker",
            },
        )
        assert hidden_part.status_code == 400

        # Invalid slot_index (0 or 4) -> 400
        bad_idx = client.put(
            "/api/v1/profiles/twin_a/outfits/4",
            json={
                "label": "第四格",
                "partner_id": "patrol_blue",
                "equipped_parts": {"chest_badge": "badge_rookie"},
                "source": "gear_locker",
            },
        )
        assert bad_idx.status_code == 400

        # Save valid outfit, equip chest_badge, then remove unlock and verify applying fails safely
        ok_save = client.put(
            "/api/v1/profiles/twin_a/outfits/2",
            json={
                "label": "藍盾探險",
                "partner_id": "patrol_blue",
                "equipped_parts": {"headgear": "hat_patrol_blue"},
                "source": "gear_locker",
            },
        )
        assert ok_save.status_code == 200

        eq_ok = client.put(
            "/api/v1/profiles/twin_a/equipment",
            json={"equipped_parts": {"chest_badge": "badge_rookie"}, "source": "gear_locker"},
        )
        assert eq_ok.status_code == 200

        # Revoke hat_patrol_blue ownership in DB and attempt to apply outfit -> 403, original kept
        _unlock_all_test_parts(settings, "twin_a", ["badge_rookie"])
        eq_fail = client.put(
            "/api/v1/profiles/twin_a/equipment",
            json={"equipped_parts": ok_save.json()["equipped_parts"], "source": "gear_locker"},
        )
        assert eq_fail.status_code == 403

        conn = open_learning_db(settings.learning_db_path)
        try:
            row = conn.execute(
                "SELECT equipped_parts_json FROM profiles WHERE profile_id = 'twin_a';"
            ).fetchone()
            assert json.loads(row["equipped_parts_json"]) == {"chest_badge": "badge_rookie"}
        finally:
            conn.close()


def test_valid_outfit_and_secret_base_persist_across_session_start(tmp_path: Path) -> None:
    """Valid outfit slots & 5-slot secret base round-trip cleanly across sessions."""
    client, settings = _build_m2_client(tmp_path)
    with client:
        pair_device(client)
        pets = list(reward_service.WISHLIST_PET_PART_IDS[:3])
        _unlock_all_test_parts(
            settings,
            "twin_a",
            ["badge_rookie", "hat_patrol_blue", "prop_bubble", "bg_bamboo_5", *pets],
        )
        sid = _start_and_enter_locker(client, "twin_a")

        outfit_resp = client.put(
            "/api/v1/profiles/twin_a/outfits/1",
            json={
                "label": "樹屋派對",
                "partner_id": "eco_green",
                "equipped_parts": {
                    "chest_badge": "badge_rookie",
                    "headgear": "hat_patrol_blue",
                    "pet_companion": pets[0],
                },
                "source": "gear_locker",
            },
        )
        assert outfit_resp.status_code == 200, outfit_resp.text
        assert outfit_resp.json()["slot_index"] == 1
        assert outfit_resp.json()["label"] == "樹屋派對"

        base_resp = client.put(
            "/api/v1/profiles/twin_a/secret-base",
            json={
                "scene_bg_part_id": "bg_bamboo_5",
                "placed_items": [
                    {"part_id": pets[0], "slot_index": 0},
                    {"part_id": "prop_bubble", "slot_index": 2},
                    {"part_id": "badge_rookie", "slot_index": 4},
                ],
            },
        )
        assert base_resp.status_code == 200, base_resp.text
        assert base_resp.json()["scene_bg_part_id"] == "bg_bamboo_5"
        assert len(base_resp.json()["placed_items"]) == 3

        # End session and start a new one -> outfits and secret_base persist
        assert client.post(f"/api/v1/sessions/{sid}/end").status_code == 200
        sess2 = client.post(
            "/api/v1/sessions/start",
            json={"profile_id": "twin_a", "login_method": "fallback_tap"},
        )
        assert sess2.status_code == 200, sess2.text
        data2 = sess2.json()
        assert len(data2["outfits"]) == 1
        assert data2["outfits"][0]["label"] == "樹屋派對"
        assert data2["outfits"][0]["partner_id"] == "eco_green"
        assert data2["secret_base"]["scene_bg_part_id"] == "bg_bamboo_5"
        assert [i["slot_index"] for i in data2["secret_base"]["placed_items"]] == [0, 2, 4]
