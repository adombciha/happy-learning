"""Unit & API tests for v0.23.0 dual-axis profile/settings, migration 006, rewards & vision."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from app.config import Settings
from app.db.connection import (
    MIGRATIONS_DIR,
    _list_migrations,
    _split_sql_statements,
    init_databases,
    open_learning_db,
    run_migrations,
)
from app.db.seed import seed_database
from app.schemas import ProfileCreateRequest, ProfileUpdateRequest
from app.services import reward_service
from app.services.content_loader import ContentLoader, load_world_registry
from app.services.profile_service import create_profile, update_profile
from app.services.vision_port import NullVisionPort
from app.vision.attention_engine import AttentionEngine
from app.vision.manager import VisionManager
from tests.conftest import build_test_pack_and_world, login_parent, pair_device

REPO_ROOT = Path(__file__).resolve().parents[2]
LOCALES_DIR = REPO_ROOT / "web" / "locales"

EXPECTED_VISION_FEEDBACK_CODES = {
    "touch_only_mode",
    "detection_busy",
    "gesture_model_missing",
    "low_light",
    "face_or_hand_missing",
    "action_matched",
    "nod_progress",
    "nod_prompt",
    "shake_progress",
    "shake_prompt",
    "hold_progress",
    "action_prompt",
}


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


def _apply_learning_migrations_up_to(conn: sqlite3.Connection, max_version: int) -> None:
    for version, sql_path in _list_migrations("learning"):
        if version > max_version:
            break
        sql_text = sql_path.read_text(encoding="utf-8")
        for stmt in _split_sql_statements(sql_text):
            conn.execute(stmt)
        conn.execute(f"PRAGMA user_version = {version};")


def test_migration_006_backfills_legacy_overrides_and_keeps_null_as_inherit(
    tmp_path: Path,
) -> None:
    assert (MIGRATIONS_DIR / "006_learning_ui_locale.sql").is_file()
    db_path = tmp_path / "v5_to_v6.db"
    conn = open_learning_db(db_path)
    try:
        _apply_learning_migrations_up_to(conn, 5)
        assert int(conn.execute("PRAGMA user_version;").fetchone()[0]) == 5

        conn.execute(
            """
            INSERT INTO profiles (
                profile_id, display_name, theme_color, partner_id,
                is_active, sort_order, show_zhuyin, zh_speech_mode, created_at
            ) VALUES
                ('p_bpmf', '注音娃', '#10B981', 'patrol_blue', 1, 0, 1, 'off', 1000),
                ('p_plain', '國字娃', '#3B82F6', 'fire_red', 1, 1, 0, 'on_tap', 1001),
                ('p_auto', '雙語音', '#F59E0B', 'eco_green', 1, 2, NULL, 'auto', 1002),
                ('p_inherit', '全繼承', '#8B5CF6', 'red_panda', 1, 3, NULL, NULL, 1003);
            """
        )

        final_ver = run_migrations(conn, "learning")
        assert final_ver == 6
        assert int(conn.execute("PRAGMA user_version;").fetchone()[0]) == 6

        rows = {
            str(r["profile_id"]): dict(r)
            for r in conn.execute(
                "SELECT profile_id, ui_language, voice_locale FROM profiles;"
            ).fetchall()
        }
        assert rows["p_bpmf"]["ui_language"] == "zh-TW-bpmf"
        assert rows["p_bpmf"]["voice_locale"] == "en-US"

        assert rows["p_plain"]["ui_language"] == "zh-TW"
        assert rows["p_plain"]["voice_locale"] == "en-US+cmn-TW-tap"

        assert rows["p_auto"]["ui_language"] is None
        assert rows["p_auto"]["voice_locale"] == "en-US+cmn-TW-auto"

        assert rows["p_inherit"]["ui_language"] is None
        assert rows["p_inherit"]["voice_locale"] is None

        # No hardcoded SQL CHECK enum should block future locale codes like 'ja-JP'
        conn.execute(
            """
            INSERT INTO profiles (
                profile_id, display_name, theme_color, partner_id,
                ui_language, voice_locale, created_at
            ) VALUES ('p_future', 'Future', '#10B981', 'red_panda', 'ja-JP', 'ja-JP', 1004);
            """
        )
        fut = conn.execute(
            "SELECT ui_language, voice_locale FROM profiles WHERE profile_id = 'p_future';"
        ).fetchone()
        assert fut["ui_language"] == "ja-JP"
        assert fut["voice_locale"] == "ja-JP"
    finally:
        conn.close()


def test_legacy_write_mirroring_and_model_fields_set_handling(tmp_path: Path) -> None:
    settings = _make_settings(tmp_path)
    conn, bio = init_databases(settings)
    try:
        seed_database(conn, settings)
        valid_partners = {"patrol_blue", "fire_red", "eco_green", "red_panda"}

        # 1. Create with ONLY ui_language_override + voice_locale_override:
        #    defaulted show_zhuyin_override="inherit" & zh_speech_mode_override="inherit"
        #    must NOT overwrite the new overrides!
        created = create_profile(
            conn,
            ProfileCreateRequest(
                profile_id="child_dual",
                display_name="Alex",
                theme_color="#10B981",
                partner_id="patrol_blue",
                ui_language_override="en-US",
                voice_locale_override="cmn-TW",
            ),
            valid_partner_ids=valid_partners,
        )
        assert created.ui_language_override == "en-US"
        assert created.voice_locale_override == "cmn-TW"
        assert created.show_zhuyin_override == "off"
        assert created.zh_speech_mode_override == "off"

        # 2. Patch ONLY ui_language_override -> must NOT reset voice_locale_override to inherit
        patched_lang = update_profile(
            conn,
            "child_dual",
            ProfileUpdateRequest(ui_language_override="zh-TW-bpmf"),
            valid_partner_ids=valid_partners,
        )
        assert patched_lang.ui_language_override == "zh-TW-bpmf"
        assert patched_lang.show_zhuyin_override == "on"
        assert patched_lang.voice_locale_override == "cmn-TW"
        assert patched_lang.zh_speech_mode_override == "off"

        # 3. Patch ONLY legacy show_zhuyin_override="off" -> mirrors ui_language_override="zh-TW"
        patched_legacy_zh = update_profile(
            conn,
            "child_dual",
            ProfileUpdateRequest(show_zhuyin_override="off"),
            valid_partner_ids=valid_partners,
        )
        assert patched_legacy_zh.ui_language_override == "zh-TW"
        assert patched_legacy_zh.show_zhuyin_override == "off"
        assert patched_legacy_zh.voice_locale_override == "cmn-TW"

        # 4. Patch ONLY legacy zh_speech_mode_override="on_tap" -> mirrors en-US+cmn-TW-tap
        patched_legacy_sp = update_profile(
            conn,
            "child_dual",
            ProfileUpdateRequest(zh_speech_mode_override="on_tap"),
            valid_partner_ids=valid_partners,
        )
        assert patched_legacy_sp.voice_locale_override == "en-US+cmn-TW-tap"
        assert patched_legacy_sp.zh_speech_mode_override == "on_tap"
        assert patched_legacy_sp.ui_language_override == "zh-TW"

        # 5. Patch ONLY voice_locale_override="inherit" -> clears override to NULL/inherit
        patched_inherit = update_profile(
            conn,
            "child_dual",
            ProfileUpdateRequest(voice_locale_override="inherit"),
            valid_partner_ids=valid_partners,
        )
        assert patched_inherit.voice_locale_override == "inherit"
        assert patched_inherit.zh_speech_mode_override == "inherit"
        assert patched_inherit.ui_language_override == "zh-TW"
    finally:
        conn.close()
        bio.close()


def test_independent_dual_axis_combinations_and_validation_api(client: TestClient) -> None:
    pair_device(client)
    login_parent(client)

    # Unknown ui_language / voice_locale rejected with 422
    r_bad_set = client.post("/api/v1/parent/settings", json={"ui_language": "xx-BAD"})
    assert r_bad_set.status_code == 422
    r_bad_voice = client.post("/api/v1/parent/settings", json={"voice_locale": "yy-BAD"})
    assert r_bad_voice.status_code == 422
    r_bad_prof = client.patch(
        "/api/v1/parent/profiles/twin_a",
        json={"ui_language_override": "zz-BAD"},
    )
    assert r_bad_prof.status_code == 422

    # Global: en-US language x cmn-TW voice (independent axes, no coupling)
    r_set = client.post(
        "/api/v1/parent/settings",
        json={"ui_language": "en-US", "voice_locale": "cmn-TW"},
    )
    assert r_set.status_code == 200, r_set.text
    s_data = r_set.json()["settings"]
    assert s_data["ui_language"] == "en-US"
    assert s_data["voice_locale"] == "cmn-TW"
    assert s_data["show_zhuyin"] is False
    assert s_data["zh_speech_mode"] == "off"

    # Patch only voice_locale on global settings -> ui_language stays en-US
    r_set2 = client.post("/api/v1/parent/settings", json={"voice_locale": "en-US+cmn-TW-auto"})
    assert r_set2.status_code == 200
    assert r_set2.json()["settings"]["ui_language"] == "en-US"
    assert r_set2.json()["settings"]["voice_locale"] == "en-US+cmn-TW-auto"
    assert r_set2.json()["settings"]["zh_speech_mode"] == "auto"

    # Per-child independent combinations:
    # twin_a inherits global (en-US x en-US+cmn-TW-auto)
    # twin_b overrides to zh-TW x off
    r_tb = client.patch(
        "/api/v1/parent/profiles/twin_b",
        json={"ui_language_override": "zh-TW", "voice_locale_override": "off"},
    )
    assert r_tb.status_code == 200
    assert r_tb.json()["ui_language_override"] == "zh-TW"
    assert r_tb.json()["voice_locale_override"] == "off"

    profs = {p["profile_id"]: p for p in client.get("/api/v1/profiles").json()["profiles"]}
    assert profs["twin_a"]["ui_language"] == "en-US"
    assert profs["twin_a"]["voice_locale"] == "en-US+cmn-TW-auto"
    assert profs["twin_a"]["show_zhuyin"] is False
    assert profs["twin_a"]["zh_speech_mode"] == "auto"

    assert profs["twin_b"]["ui_language"] == "zh-TW"
    assert profs["twin_b"]["voice_locale"] == "off"
    assert profs["twin_b"]["show_zhuyin"] is False
    assert profs["twin_b"]["zh_speech_mode"] == "off"

    # Session start echoes independent display_prefs
    sa = client.post(
        "/api/v1/sessions/start",
        json={"profile_id": "twin_a", "login_method": "fallback_tap"},
    ).json()
    assert sa["display_prefs"]["ui_language"] == "en-US"
    assert sa["display_prefs"]["voice_locale"] == "en-US+cmn-TW-auto"

    sb = client.post(
        "/api/v1/sessions/start",
        json={"profile_id": "twin_b", "login_method": "fallback_tap"},
    ).json()
    assert sb["display_prefs"]["ui_language"] == "zh-TW"
    assert sb["display_prefs"]["voice_locale"] == "off"

    # Legacy settings write mirroring on /api/v1/parent/settings
    r_leg = client.post(
        "/api/v1/parent/settings",
        json={"show_zhuyin": True, "zh_speech_mode": "on_tap"},
    )
    assert r_leg.status_code == 200
    assert r_leg.json()["settings"]["ui_language"] == "zh-TW-bpmf"
    assert r_leg.json()["settings"]["voice_locale"] == "en-US+cmn-TW-tap"


def test_local_names_preserves_public_display_name_en_and_manifest_rewards_copy(
    tmp_path: Path,
) -> None:
    build_test_pack_and_world(tmp_path, version="v1.0.0")
    chars_path = tmp_path / "world_registry" / "characters.json"
    chars = json.loads(chars_path.read_text(encoding="utf-8"))
    if isinstance(chars, list):
        for entry in chars:
            if (
                entry.get("partner_id") == "patrol_blue"
                or entry.get("character_id") == "patrol_blue"
            ):
                entry["display_name_en"] = "Patrol Cat"
                entry["role_callsign"] = "Blue Patrol"
    elif isinstance(chars, dict) and "patrol_blue" in chars:
        chars["patrol_blue"]["display_name_en"] = "Patrol Cat"
        chars["patrol_blue"]["role_callsign"] = "Blue Patrol"
    chars_path.write_text(json.dumps(chars, ensure_ascii=False), encoding="utf-8")

    # Local family override provides private zh name only (no display_name_en)
    local_dir = tmp_path / "world_registry" / "local"
    local_dir.mkdir(parents=True, exist_ok=True)
    (local_dir / "names.json").write_text(
        json.dumps(
            {
                "hq_name": "小貓秘密樹屋",
                "characters": {
                    "patrol_blue": {
                        "display_name": "私有小名",
                        "zh_ivs": "私有小名",
                    }
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    settings = _make_settings(tmp_path)
    world = load_world_registry(settings)
    manifest_dict = world.to_manifest_dict()

    # Public display_name_en & role_callsign must be preserved untouched
    chars_out = manifest_dict["characters"]
    if isinstance(chars_out, dict):
        pb = chars_out["patrol_blue"]
    else:
        pb = next(
            c
            for c in chars_out
            if (c.get("character_id") or c.get("partner_id")) == "patrol_blue"
        )
    assert pb["display_name"] == "私有小名"
    assert pb["display_name_en"] == "Patrol Cat"
    assert pb["role_callsign"] == "Blue Patrol"
    assert manifest_dict["hq_name"] == "小貓秘密樹屋"
    assert manifest_dict["hq_name_en"] == "Cat Tree HQ"

    assert "rewards_copy" in manifest_dict
    rc = manifest_dict["rewards_copy"]
    assert "title_en" in rc["missions"]["explore_new"]
    assert "text_en" in rc["unlock_hints"]["daily_gift"]
    assert "heading_en" in rc["gift_unbox"]


def test_parent_overview_rewards_copy_title_en_and_dynamic_daily_missions(
    client: TestClient,
    tmp_path: Path,
) -> None:
    pair_device(client)
    login_parent(client)

    # Seed a legacy daily_missions row missing title_en to verify dynamic enrichment by kind
    learning_conn = client.app.state.learning_conn  # type: ignore[attr-defined]
    local_date = reward_service.get_local_date_and_next_midnight(learning_conn)[0]
    legacy_missions = [
        {
            "mission_id": "m1",
            "kind": "explore_new",
            "title_zh": "舊任務標題",
            "title_ivs": "舊任務標題",
            "target_count": 1,
            "current_count": 0,
            "completed": False,
        },
        {
            "mission_id": "m2",
            "kind": "animal_helper_review",
            "title_zh": "舊複習標題",
            "title_ivs": "舊複習標題",
            "target_count": 1,
            "current_count": 1,
            "completed": True,
        },
        {
            "mission_id": "m3",
            "kind": "earn_stars",
            "title_zh": "舊星星標題",
            "title_ivs": "舊星星標題",
            "target_count": 2,
            "current_count": 1,
            "completed": False,
        },
    ]
    learning_conn.execute(
        """
        INSERT INTO daily_missions (
            profile_id, local_date, missions_json, completed_count,
            gift_earned, created_at, updated_at
        ) VALUES ('twin_a', ?, ?, 1, 0, 1000, 1000)
        ON CONFLICT(profile_id, local_date) DO UPDATE SET missions_json = excluded.missions_json;
        """,
        (local_date, json.dumps(legacy_missions, ensure_ascii=False)),
    )

    ov = client.get("/api/v1/parent/overview")
    assert ov.status_code == 200, ov.text
    data = ov.json()

    assert "rewards_copy" in data
    assert "missions" in data["rewards_copy"]
    assert "unlock_hints" in data["rewards_copy"]
    assert "gift_unbox" in data["rewards_copy"]

    twin_a = next(t for t in data["twins"] if t["profile_id"] == "twin_a")
    assert "ui_language_override" in twin_a
    assert "voice_locale_override" in twin_a

    # Dynamic daily_missions title_en resolved by kind from rewards_copy
    missions = twin_a["daily_missions_summary"]["missions"]
    assert len(missions) == 3
    for m in missions:
        assert isinstance(m.get("title_en"), str) and m["title_en"].strip() != ""

    # Chapter progress carries fallback title_en; stages carry title_en field
    assert len(twin_a["chapter_progress"]) >= 1
    for ch in twin_a["chapter_progress"]:
        assert isinstance(ch.get("title_en"), str) and ch["title_en"].strip() != ""
        for stg in ch.get("stages", []):
            assert "title_en" in stg

    # Verify compute_chapter_progress populates stage.title_en when pack stages have title_en
    from app.services.telemetry_service import compute_chapter_progress

    active_pack = client.app.state.content_loader.active_pack  # type: ignore[attr-defined]
    assert active_pack is not None
    orig_title_en = active_pack.curriculum.stages[0].title_en
    try:
        active_pack.curriculum.stages[0].title_en = "Warm-up Mission 1"
        chapters_with_en = compute_chapter_progress(learning_conn, active_pack, "twin_a")
        first_stage = chapters_with_en[0].stages[0]
        assert first_stage.title_en == "Warm-up Mission 1"
    finally:
        active_pack.curriculum.stages[0].title_en = orig_title_en

    # Child reward snapshot also resolves title_en dynamically by kind
    loader = ContentLoader(_make_settings(tmp_path))
    snapshot = reward_service._to_child_snapshot(  # noqa: SLF001
        {
            "local_date": local_date,
            "missions_json": json.dumps(legacy_missions, ensure_ascii=False),
            "completed_count": 1,
            "gift_earned": 0,
            "gift_claimed_at": None,
            "gift_part_id": None,
        },
        {"reward_days_completed": 0, "unclaimed_gift_dates_json": "[]"},
        content_loader=loader,
    )
    for item in snapshot.missions:
        assert isinstance(item.title_en, str) and item.title_en.strip() != ""


def test_all_12_vision_feedback_codes_produced_and_match_locales() -> None:
    produced_codes: set[str] = set()

    # 1. NullVisionPort -> touch_only_mode
    null_resp = NullVisionPort().detect_body_action(
        "sess_1", "dev_1", b"frame", expected_action="nod_yes"
    )
    assert null_resp.feedback_code == "touch_only_mode"
    produced_codes.add(null_resp.feedback_code)

    # 2. VisionManager busy/dropped -> detection_busy
    mgr = VisionManager.__new__(VisionManager)
    mgr._enqueue_job = lambda *args, **kwargs: ({"dropped": True}, False)  # type: ignore[method-assign]
    busy_resp = mgr.detect_body_action(
        "sess_1", "dev_1", b"frame", expected_action="nod_yes"
    )
    assert busy_resp.feedback_code == "detection_busy"
    produced_codes.add(busy_resp.feedback_code)

    # 3. AttentionEngine -> remaining 10 codes
    engine = AttentionEngine()

    r_gest = engine.evaluate_body_action(
        "s_gest",
        "thumb_up",
        faces_count=1,
        luma=120.0,
        yaw=0.0,
        pitch=0.0,
        gesture_available=False,
        baseline_yaw=0.0,
        baseline_pitch=0.0,
        now=10.0,
    )
    assert r_gest.feedback_code == "gesture_model_missing"
    produced_codes.add(r_gest.feedback_code)

    r_dark = engine.evaluate_body_action(
        "s_dark",
        "nod_yes",
        faces_count=1,
        luma=5.0,
        yaw=0.0,
        pitch=0.0,
        gesture_available=True,
        baseline_yaw=0.0,
        baseline_pitch=0.0,
        now=10.0,
    )
    assert r_dark.feedback_code == "low_light"
    produced_codes.add(r_dark.feedback_code)

    r_noface = engine.evaluate_body_action(
        "s_noface",
        "nod_yes",
        faces_count=0,
        luma=120.0,
        yaw=None,
        pitch=None,
        gesture_available=True,
        baseline_yaw=0.0,
        baseline_pitch=0.0,
        now=10.0,
    )
    assert r_noface.feedback_code == "face_or_hand_missing"
    produced_codes.add(r_noface.feedback_code)

    # nod_prompt -> nod_progress -> action_matched
    r_nod_prompt = engine.evaluate_body_action(
        "s_nod",
        "nod_yes",
        faces_count=1,
        luma=120.0,
        yaw=0.0,
        pitch=0.0,
        gesture_available=True,
        baseline_yaw=0.0,
        baseline_pitch=0.0,
        now=10.0,
    )
    assert r_nod_prompt.feedback_code == "nod_prompt"
    produced_codes.add(r_nod_prompt.feedback_code)

    r_nod_prog = engine.evaluate_body_action(
        "s_nod",
        "nod_yes",
        faces_count=1,
        luma=120.0,
        yaw=0.0,
        pitch=-15.0,
        gesture_available=True,
        baseline_yaw=0.0,
        baseline_pitch=0.0,
        now=10.5,
    )
    assert r_nod_prog.feedback_code == "nod_progress"
    produced_codes.add(r_nod_prog.feedback_code)

    r_nod_done = engine.evaluate_body_action(
        "s_nod",
        "nod_yes",
        faces_count=1,
        luma=120.0,
        yaw=0.0,
        pitch=0.0,
        gesture_available=True,
        baseline_yaw=0.0,
        baseline_pitch=0.0,
        now=11.0,
    )
    assert r_nod_done.feedback_code == "action_matched"
    produced_codes.add(r_nod_done.feedback_code)

    # shake_prompt -> shake_progress -> action_matched
    r_shake_prompt = engine.evaluate_body_action(
        "s_shake",
        "shake_no",
        faces_count=1,
        luma=120.0,
        yaw=0.0,
        pitch=0.0,
        gesture_available=True,
        baseline_yaw=0.0,
        baseline_pitch=0.0,
        now=20.0,
    )
    assert r_shake_prompt.feedback_code == "shake_prompt"
    produced_codes.add(r_shake_prompt.feedback_code)

    r_shake_prog = engine.evaluate_body_action(
        "s_shake",
        "shake_no",
        faces_count=1,
        luma=120.0,
        yaw=-20.0,
        pitch=0.0,
        gesture_available=True,
        baseline_yaw=0.0,
        baseline_pitch=0.0,
        now=20.5,
    )
    assert r_shake_prog.feedback_code == "shake_progress"
    produced_codes.add(r_shake_prog.feedback_code)

    # action_prompt -> hold_progress -> action_matched
    r_act_prompt = engine.evaluate_body_action(
        "s_hold",
        "look_left",
        faces_count=1,
        luma=120.0,
        yaw=0.0,
        pitch=0.0,
        gesture_available=True,
        baseline_yaw=0.0,
        baseline_pitch=0.0,
        now=30.0,
    )
    assert r_act_prompt.feedback_code == "action_prompt"
    produced_codes.add(r_act_prompt.feedback_code)

    r_hold_prog = engine.evaluate_body_action(
        "s_hold",
        "look_left",
        faces_count=1,
        luma=120.0,
        yaw=-20.0,
        pitch=0.0,
        gesture_available=True,
        baseline_yaw=0.0,
        baseline_pitch=0.0,
        now=30.5,
    )
    assert r_hold_prog.feedback_code == "hold_progress"
    produced_codes.add(r_hold_prog.feedback_code)

    assert produced_codes == EXPECTED_VISION_FEEDBACK_CODES

    # Every code must exist in every registered locale dictionary under vision_feedback
    manifest = json.loads((LOCALES_DIR / "index.json").read_text(encoding="utf-8"))
    for lang in manifest["languages"]:
        dict_data: dict[str, Any] = json.loads(
            (LOCALES_DIR / lang["resource_file"]).read_text(encoding="utf-8")
        )
        vf = dict_data.get("vision_feedback", {})
        missing = sorted(EXPECTED_VISION_FEEDBACK_CODES - set(vf.keys()))
        assert not missing, f"{lang['resource_file']} missing vision_feedback keys: {missing}"
