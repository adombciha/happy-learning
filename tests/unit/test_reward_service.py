"""Unit tests for app/services/reward_service.py."""

from __future__ import annotations

import json
from pathlib import Path

from app.config import Settings
from app.db.connection import init_databases
from app.db.seed import seed_database
from app.services import reward_service
from app.services.content_loader import ContentLoader
from tests.conftest import build_test_pack_and_world


def _make_settings(root: Path) -> Settings:
    return Settings(
        _env_file=None,
        app_host="127.0.0.1",
        app_port=8000,
        vision_enabled=False,
        learning_db_path=root / "data" / "learning.db",
        biometrics_db_path=root / "data" / "biometrics.db",
        backup_dir=root / "backups",
        avatar_dir=root / "data" / "avatars",
        models_dir=root / "models",
        active_pack_path=root / "content_packs" / "active_pack.json",
        world_registry_dir=root / "world_registry",
        world_registry_local_dir=root / "world_registry" / "local",
        assets_manifest_path=root / "assets_manifest.json",
        tls_cert_file=None,
        tls_key_file=None,
        parent_pin_initial="2468",
    )


def _setup_world_with_rewards(root: Path) -> tuple[Settings, ContentLoader]:
    build_test_pack_and_world(root, version="v1.0.0")
    wr_parts_path = root / "world_registry" / "avatar_parts.json"
    parts = json.loads(wr_parts_path.read_text(encoding="utf-8"))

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

    settings = _make_settings(root)
    loader = ContentLoader(settings)
    loader.reload()
    return settings, loader


def test_weak_spot_waterfall_prefers_expression_puzzled_uppercase(tmp_path: Path) -> None:
    settings, loader = _setup_world_with_rewards(tmp_path)
    conn, bio = init_databases(settings)
    try:
        seed_database(conn, settings)
        now = 1_800_000_000

        conn.execute(
            "INSERT INTO devices (device_id, device_token_hash, ua_family, "
            "last_seen_at, created_at) VALUES ('dev_1', 'hash_1', 'chromium', ?, ?);",
            (now, now),
        )
        # Seed stg_s4 as cleared with low mastery; stg_s1 has recent PUZZLED reactions
        conn.execute(
            "INSERT INTO stage_progress (profile_id, stage_id, status, stars, "
            "independent_rate, cleared_at, updated_at) "
            "VALUES ('twin_a', 'stg_s1', 'cleared', 3, 1.0, ?, ?);",
            (now - 1000, now - 1000),
        )
        conn.execute(
            "INSERT INTO stage_progress (profile_id, stage_id, status, stars, "
            "independent_rate, cleared_at, updated_at) "
            "VALUES ('twin_a', 'stg_s4', 'cleared', 1, 0.5, ?, ?);",
            (now - 1000, now - 1000),
        )
        # Old (> 14 days) PUZZLED on stg_s5 should be ignored
        conn.execute(
            "INSERT INTO telemetry_events (event_uuid, ts_ms, profile_id, device_id, session_id, "
            "content_version, stage_id, slot_id, variant_id, event_type, payload_json) "
            "VALUES ('ev_old', ?, 'twin_a', 'dev_1', 's1', 'v1.0.0', 'stg_s5', 'slot', 'var', "
            "'expression_reaction', '{\"label\":\"PUZZLED\"}');",
            ((now - 20 * 86400) * 1000,),
        )
        # Recent PUZZLED + DISCOURAGED on stg_s1
        conn.execute(
            "INSERT INTO telemetry_events (event_uuid, ts_ms, profile_id, device_id, session_id, "
            "content_version, stage_id, slot_id, variant_id, event_type, payload_json) "
            "VALUES ('ev_p1', ?, 'twin_a', 'dev_1', 's1', 'v1.0.0', 'stg_s1', 'slot', 'var', "
            "'expression_reaction', '{\"label\":\"PUZZLED\"}');",
            ((now - 3600) * 1000,),
        )
        conn.execute(
            "INSERT INTO telemetry_events (event_uuid, ts_ms, profile_id, device_id, session_id, "
            "content_version, stage_id, slot_id, variant_id, event_type, payload_json) "
            "VALUES ('ev_p2', ?, 'twin_a', 'dev_1', 's1', 'v1.0.0', 'stg_s1', 'slot', 'var', "
            "'expression_reaction', '{\"label\":\"DISCOURAGED\"}');",
            ((now - 1800) * 1000,),
        )

        snap = reward_service.ensure_daily_missions(conn, loader, "twin_a", now_ts=now)
        assert len(snap.missions) == 3
        m2 = snap.missions[1]
        assert m2.kind == "animal_helper_review"
        assert m2.target_stage_id == "stg_s1"
        assert "reason_code" not in m2.model_dump()

        parent_summary = reward_service.build_parent_mission_summary(
            conn, loader, "twin_a", now_ts=now
        )
        assert parent_summary.missions[1].target_stage_id == "stg_s1"
        assert parent_summary.missions[1].reason_code == "expression_puzzled"
    finally:
        conn.close()
        bio.close()


def test_weak_spot_waterfall_fallbacks(tmp_path: Path) -> None:
    settings, loader = _setup_world_with_rewards(tmp_path)
    conn, bio = init_databases(settings)
    try:
        seed_database(conn, settings)
        now = 1_800_000_000

        # Tier 4 on fresh profile -> track_variety
        p_t4 = reward_service.build_parent_mission_summary(conn, loader, "twin_a", now_ts=now)
        assert p_t4.missions[1].reason_code == "track_variety"
        assert p_t4.missions[1].target_stage_id == "stg_s1"

        # Tier 3 on twin_b -> spaced_review (cleared > 5 days ago, high mastery)
        conn.execute(
            "INSERT INTO stage_progress (profile_id, stage_id, status, stars, "
            "independent_rate, cleared_at, updated_at) "
            "VALUES ('twin_b', 'stg_s4', 'cleared', 3, 1.0, ?, ?);",
            (now - 7 * 86400, now - 7 * 86400),
        )
        p_t3 = reward_service.build_parent_mission_summary(conn, loader, "twin_b", now_ts=now)
        assert p_t3.missions[1].reason_code == "spaced_review"
        assert p_t3.missions[1].target_stage_id == "stg_s4"

        # Tier 2 on twin_b next day -> low_mastery overrides spaced_review
        conn.execute(
            "INSERT INTO stage_progress (profile_id, stage_id, status, stars, "
            "independent_rate, cleared_at, updated_at) "
            "VALUES ('twin_b', 'stg_s1', 'cleared', 1, 0.5, ?, ?);",
            (now - 100, now - 100),
        )
        p_t2 = reward_service.build_parent_mission_summary(
            conn, loader, "twin_b", now_ts=now + 86400
        )
        assert p_t2.missions[1].reason_code == "low_mastery"
        assert p_t2.missions[1].target_stage_id == "stg_s1"
    finally:
        conn.close()
        bio.close()


def test_replay_3star_stage_counts_toward_mission3(tmp_path: Path) -> None:
    """Review Focus #1: replaying a previously 3-star stage still counts stars toward Mission 3."""
    settings, loader = _setup_world_with_rewards(tmp_path)
    conn, bio = init_databases(settings)
    try:
        seed_database(conn, settings)
        now = 1_800_000_000

        # stg_s1 already cleared with 3 stars previously
        conn.execute(
            "INSERT INTO stage_progress (profile_id, stage_id, status, stars, "
            "independent_rate, cleared_at, updated_at) "
            "VALUES ('twin_a', 'stg_s1', 'cleared', 3, 1.0, ?, ?);",
            (now - 86400, now - 86400),
        )
        snap0 = reward_service.ensure_daily_missions(conn, loader, "twin_a", now_ts=now)
        helper_stage = snap0.missions[1].target_stage_id or "stg_s1"

        snap1, _, gift_ready, unclaimed_cnt, days_done = reward_service.record_stage_clear_progress(
            conn, loader, "twin_a", helper_stage, stars_this_clear=3, now_ts=now + 60
        )
        assert snap1.missions[0].completed is True
        assert snap1.missions[1].completed is True
        assert snap1.missions[2].completed is True
        assert snap1.missions[2].current_count == 3
        assert snap1.completed_count == 3
        assert snap1.gift_earned is True
        assert gift_ready is True
        assert unclaimed_cnt == 1
        assert days_done == 1
    finally:
        conn.close()
        bio.close()


def test_mission3_two_clears_completes_even_with_1_star_each(tmp_path: Path) -> None:
    settings, loader = _setup_world_with_rewards(tmp_path)
    conn, bio = init_databases(settings)
    try:
        seed_database(conn, settings)
        now = 1_800_000_000
        snap1, _, _, _, _ = reward_service.record_stage_clear_progress(
            conn, loader, "twin_a", "stg_s4", stars_this_clear=1, now_ts=now
        )
        assert snap1.missions[2].completed is False
        assert snap1.missions[2].current_count == 1

        snap2, _, _, _, _ = reward_service.record_stage_clear_progress(
            conn, loader, "twin_a", "stg_s1", stars_this_clear=1, now_ts=now + 30
        )
        assert snap2.missions[2].completed is True
        assert snap2.missions[2].current_count == 3
    finally:
        conn.close()
        bio.close()


def test_gift_persists_across_grace_lock_and_next_day(tmp_path: Path) -> None:
    """Review Focus #2: gift earned on day 1 stays unclaimed and is claimable on day 2."""
    settings, loader = _setup_world_with_rewards(tmp_path)
    conn, bio = init_databases(settings)
    try:
        seed_database(conn, settings)
        day1 = 1_800_000_000
        snap = reward_service.ensure_daily_missions(conn, loader, "twin_a", now_ts=day1)
        helper_stage = snap.missions[1].target_stage_id or "stg_s1"

        _, _, ready, unclaimed_cnt, days_done = reward_service.record_stage_clear_progress(
            conn, loader, "twin_a", helper_stage, stars_this_clear=3, now_ts=day1 + 100
        )
        assert ready is True
        assert unclaimed_cnt == 1
        assert days_done == 1

        # Same-day another clear must NOT increment reward_days_completed again
        _, _, _, unclaimed_cnt2, days_done2 = reward_service.record_stage_clear_progress(
            conn, loader, "twin_a", "stg_s4", stars_this_clear=3, now_ts=day1 + 200
        )
        assert unclaimed_cnt2 == 1
        assert days_done2 == 1

        # Advance to day 2 and claim day 1's gift
        day2 = day1 + 86400
        claim = reward_service.claim_daily_gift(conn, loader, "twin_a", now_ts=day2)
        assert claim.already_claimed is False
        assert claim.claimed_part_id is not None
        assert claim.claimed_date is not None
        assert claim.remaining_unclaimed_gifts == 0
        assert claim.reward_days_completed == 1
        assert claim.claimed_part_id in claim.unlocked_parts
    finally:
        conn.close()
        bio.close()


def test_sync_star_milestones_retroactive_idempotent(tmp_path: Path) -> None:
    """Review Focus #3: cumulative star milestones unlock retroactively and idempotently."""
    settings, loader = _setup_world_with_rewards(tmp_path)
    conn, bio = init_databases(settings)
    try:
        seed_database(conn, settings)
        now = 1_800_000_000
        for idx, sid in enumerate(("stg_s1", "stg_s2", "stg_s4", "stg_s5", "stg_s6"), start=1):
            conn.execute(
                "INSERT INTO stage_progress (profile_id, stage_id, status, stars, "
                "independent_rate, cleared_at, updated_at) "
                "VALUES ('twin_a', ?, 'cleared', 3, 1.0, ?, ?);",
                (sid, now + idx, now + idx),
            )

        total_stars, newly1 = reward_service.sync_star_milestones(conn, loader, "twin_a")
        assert total_stars == 15
        assert newly1 == ["bg_bamboo_5", "bg_aurora_15"]

        # Second call is idempotent
        total_stars2, newly2 = reward_service.sync_star_milestones(conn, loader, "twin_a")
        assert total_stars2 == 15
        assert newly2 == []
    finally:
        conn.close()
        bio.close()


def test_claim_daily_gift_odd_claims_prioritize_wishlist_pets(tmp_path: Path) -> None:
    settings, loader = _setup_world_with_rewards(tmp_path)
    conn, bio = init_databases(settings)
    try:
        seed_database(conn, settings)
        day1 = 1_800_000_000

        # Seed 2 unclaimed gift dates
        for offset in (0, 86400):
            ts = day1 + offset
            snap = reward_service.ensure_daily_missions(conn, loader, "twin_a", now_ts=ts)
            helper = snap.missions[1].target_stage_id or "stg_s1"
            reward_service.record_stage_clear_progress(
                conn, loader, "twin_a", helper, stars_this_clear=3, now_ts=ts + 10
            )

        # Claim #1 (odd) -> must pick a wishlist pet
        c1 = reward_service.claim_daily_gift(conn, loader, "twin_a", now_ts=day1 + 20)
        assert c1.claimed_part_id in reward_service.WISHLIST_PET_PART_IDS
        assert c1.remaining_unclaimed_gifts == 1

        # Claim #2 (even) -> picks from remaining daily_gift pool (non-duplicate)
        c2 = reward_service.claim_daily_gift(conn, loader, "twin_a", now_ts=day1 + 86420)
        assert c2.claimed_part_id is not None
        assert c2.claimed_part_id != c1.claimed_part_id
        assert c2.remaining_unclaimed_gifts == 0
    finally:
        conn.close()
        bio.close()


def test_claim_daily_gift_exhausted_pool_and_idempotent(tmp_path: Path) -> None:
    """Review Focus #4: exhausted pool falls back cleanly and returns already_collected_all."""
    settings, loader = _setup_world_with_rewards(tmp_path)
    conn, bio = init_databases(settings)
    try:
        seed_database(conn, settings)
        day1 = 1_800_000_000

        # Pre-own all daily_gift items; leave only bg_aurora_15 from star_milestone
        all_owned = list(reward_service.WISHLIST_PET_PART_IDS) + ["prop_bubble", "bg_bamboo_5"]
        conn.execute(
            "UPDATE profiles SET unlocked_parts_json = ? WHERE profile_id = 'twin_a';",
            (json.dumps(all_owned),),
        )

        # Earn 2 gifts across 2 days
        for offset in (0, 86400):
            ts = day1 + offset
            snap = reward_service.ensure_daily_missions(conn, loader, "twin_a", now_ts=ts)
            helper = snap.missions[1].target_stage_id or "stg_s1"
            reward_service.record_stage_clear_progress(
                conn, loader, "twin_a", helper, stars_this_clear=3, now_ts=ts + 10
            )

        # First claim falls back to unowned star_milestone bg_aurora_15
        c1 = reward_service.claim_daily_gift(conn, loader, "twin_a", now_ts=day1 + 20)
        assert c1.claimed_part_id == "bg_aurora_15"
        assert c1.already_collected_all is False

        # Second claim has 0 unowned items -> already_collected_all=True, no error
        c2 = reward_service.claim_daily_gift(conn, loader, "twin_a", now_ts=day1 + 86420)
        assert c2.claimed_part_id is None
        assert c2.already_collected_all is True
        assert c2.already_claimed is False
        assert c2.remaining_unclaimed_gifts == 0

        # Third claim with no pending gifts -> already_claimed=True
        c3 = reward_service.claim_daily_gift(conn, loader, "twin_a", now_ts=day1 + 86430)
        assert c3.already_claimed is True
        assert c3.claimed_part_id is None
    finally:
        conn.close()
        bio.close()


def test_load_rewards_copy_reads_disk_and_falls_back(tmp_path: Path) -> None:
    settings, loader = _setup_world_with_rewards(tmp_path)
    # Without rewards_copy.json -> returns built-in fallback
    fallback = reward_service.load_rewards_copy(loader)
    assert fallback["missions"]["explore_new"]["title_zh"] == "今天完成一關冒險"

    # With rewards_copy.json on disk -> merges disk values
    copy_path = settings.world_registry_dir / "rewards_copy.json"
    copy_path.write_text(
        json.dumps(
            {
                "missions": {
                    "explore_new": {
                        "title_zh": "自訂探索任務",
                        "title_ivs": "自訂探索任務",
                    }
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    loaded = reward_service.load_rewards_copy(loader)
    assert loaded["missions"]["explore_new"]["title_zh"] == "自訂探索任務"
    assert loaded["missions"]["earn_stars"]["title_zh"] == "收集閃亮星星或完成兩關"
