"""Unit tests for Migration 005, M1 reward schemas, and visible_avatar_parts filtering."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.config import Settings
from app.db.connection import init_databases
from app.db.seed import seed_database
from app.schemas import AvatarPartSpec, EquipmentUpdateRequest
from app.services.content_loader import ContentLoader
from app.services.encounter_service import visible_avatar_parts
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


def test_migration_005_creates_reward_tables(tmp_path: Path) -> None:
    settings = _make_settings(tmp_path)
    learning_conn, biometrics_conn = init_databases(settings)
    try:
        seed_database(learning_conn, settings)
        assert int(learning_conn.execute("PRAGMA user_version;").fetchone()[0]) == 5

        tables = {
            row["name"]
            for row in learning_conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table';"
            ).fetchall()
        }
        assert {
            "daily_missions",
            "profile_reward_meta",
            "profile_outfits",
            "profile_secret_base",
        }.issubset(tables)

        for bad_slot in (0, 4):
            with pytest.raises(sqlite3.IntegrityError):
                learning_conn.execute(
                    """
                    INSERT INTO profile_outfits (
                        profile_id, slot_index, label, partner_id, equipped_parts_json, updated_at
                    ) VALUES ('twin_a', ?, 'BAD', 'patrol_blue', '{}', 1000);
                    """,
                    (bad_slot,),
                )

        learning_conn.execute(
            """
            INSERT INTO profile_outfits (
                profile_id, slot_index, label, partner_id, equipped_parts_json, updated_at
            ) VALUES ('twin_a', 1, '最愛1', 'patrol_blue', '{}', 1000);
            """
        )
        row = learning_conn.execute(
            "SELECT label FROM profile_outfits WHERE profile_id='twin_a' AND slot_index=1;"
        ).fetchone()
        assert row is not None and row["label"] == "最愛1"
    finally:
        learning_conn.close()
        biometrics_conn.close()


def test_avatar_part_spec_backward_compatible_and_new_layers() -> None:
    legacy = AvatarPartSpec.model_validate(
        {
            "part_id": "badge_rookie",
            "layer": "chest_badge",
            "name_zh": "新兵小徽章",
            "name_ivs": "新兵小徽章",
            "asset_path": "parts/badge_rookie.svg",
            "unlock_stage_id": "stg_s1",
        }
    )
    assert legacy.unlock_source == "stage"
    assert legacy.star_cost is None
    assert legacy.rarity == "common"

    pet = AvatarPartSpec.model_validate(
        {
            "part_id": "pet_panda",
            "layer": "pet_companion",
            "name_zh": "圓滾熊貓",
            "name_ivs": "圓滾熊貓",
            "asset_path": "parts/pet_panda.svg",
            "unlock_stage_id": None,
            "unlock_source": "daily_gift",
            "rarity": "special",
        }
    )
    assert pet.layer == "pet_companion"
    assert pet.unlock_source == "daily_gift"

    scene = AvatarPartSpec.model_validate(
        {
            "part_id": "bg_bamboo",
            "layer": "scene_bg",
            "name_zh": "竹林秘境",
            "name_ivs": "竹林秘境",
            "asset_path": "parts/bg_bamboo.svg",
            "unlock_source": "star_milestone",
            "star_cost": 15,
            "rarity": "cute",
        }
    )
    assert scene.layer == "scene_bg"
    assert scene.star_cost == 15

    prop = AvatarPartSpec.model_validate(
        {
            "part_id": "prop_wand",
            "layer": "hand_prop",
            "name_zh": "星星仙女棒",
            "name_ivs": "星星仙女棒",
            "asset_path": "parts/prop_wand.svg",
            "unlock_source": "daily_gift",
        }
    )
    assert prop.layer == "hand_prop"

    req = EquipmentUpdateRequest(
        equipped_parts={"pet_companion": "pet_panda", "scene_bg": "bg_bamboo"},
        source="daily_gift",
    )
    assert req.source == "daily_gift"


def test_visible_avatar_parts_always_includes_daily_gift_and_star_milestone(tmp_path: Path) -> None:
    build_test_pack_and_world(tmp_path, version="v1.0.0")
    wr_parts_path = tmp_path / "world_registry" / "avatar_parts.json"
    parts = json.loads(wr_parts_path.read_text(encoding="utf-8"))
    parts["missing_stage_part"] = {
        "part_id": "missing_stage_part",
        "layer": "headgear",
        "name_zh": "未來帽",
        "name_ivs": "未來帽",
        "asset_path": "cat_patrol.svg",
        "unlock_stage_id": "stg_not_in_pack",
        "unlock_source": "stage",
    }
    parts["pet_panda"] = {
        "part_id": "pet_panda",
        "layer": "pet_companion",
        "name_zh": "熊貓",
        "name_ivs": "熊貓",
        "asset_path": "cat_patrol.svg",
        "unlock_stage_id": None,
        "unlock_source": "daily_gift",
    }
    parts["bg_bamboo"] = {
        "part_id": "bg_bamboo",
        "layer": "scene_bg",
        "name_zh": "竹林",
        "name_ivs": "竹林",
        "asset_path": "cat_patrol.svg",
        "unlock_stage_id": None,
        "unlock_source": "star_milestone",
        "star_cost": 10,
    }
    wr_parts_path.write_text(json.dumps(parts, ensure_ascii=False), encoding="utf-8")

    loader = ContentLoader(_make_settings(tmp_path))
    loader.reload()
    visible = visible_avatar_parts(loader)

    assert "badge_rookie" in visible
    assert "missing_stage_part" not in visible
    assert "pet_panda" in visible
    assert "bg_bamboo" in visible

    # Also verify when active_pack has only stg_s1
    fake_loader = SimpleNamespace(
        active_pack=SimpleNamespace(
            curriculum=SimpleNamespace(stages=[SimpleNamespace(stage_id="stg_s1")])
        ),
        world=loader.world,
    )
    visible_filtered = visible_avatar_parts(fake_loader)  # type: ignore[arg-type]
    assert "badge_rookie" in visible_filtered
    assert "hat_patrol_blue" not in visible_filtered
    assert "pet_panda" in visible_filtered
    assert "bg_bamboo" in visible_filtered
