"""Unit tests for M2 offline content pipeline, BpmfIVS validation, and mock TTS."""

from __future__ import annotations

import copy
import io
import json
import math
import shutil
import struct
import subprocess
import sys
import wave
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.services.puzzle_engine import (
    evaluate_math_path_payload,
    solve_rule_grid_unique_naked_single,
)
from scripts.fetch_assets import compute_sha256, download_with_verify, fetch_from_manifest
from tools import build_audio_gemini, build_pack
from tools.build_audio_gemini import (
    AudioBuildError,
    build_audio_assets,
    collect_audio_cues,
    compute_tts_cache_key,
    generate_gcp_tts_audio,
    generate_gemini_tts_audio,
    probe_audio_duration_ms,
    synthesize_mock_silence_m4a,
    transcode_tts_to_m4a,
)
from tools.build_pack import (
    PackBuildError,
    build_content_pack,
    rollback_active_pack,
    verify_pack_integrity,
)
from tools.compile_bpmf_font import (
    BpmfValidationError,
    collect_and_validate_pack_texts,
    compile_bpmf_font,
    count_visible_chars,
    load_bpmfvs_map,
    load_polyphone_watchlist,
    validate_ivs_text,
    verify_woff2_cmap,
)
from tools.expand_and_validate import (
    ContentValidationError,
    canonical_signature,
    compute_math_answer,
    expand_and_validate_all,
    extract_numbers_from_english,
    extract_numbers_from_zh,
    lint_role_callsign,
    lint_singular_plural,
    validate_boss_convergence,
    validate_clock_variant,
    validate_english_quest_pool,
    validate_fraction_variant,
    validate_math_variant,
    validate_mission_dispatch_cues,
    validate_world_asset_references,
)
from tools.generate_placeholder_assets import generate_all_placeholders

REPO_ROOT = Path(__file__).resolve().parents[2]
CONTENT_SRC = REPO_ROOT / "content_src"
WORLD_DIR = REPO_ROOT / "world_registry"


def test_expand_and_validate_all_s1_s50_and_boss_convergence() -> None:
    expanded = expand_and_validate_all(CONTENT_SRC, WORLD_DIR)
    stages = expanded["curriculum_graph"]["stages"]
    chapters = expanded["curriculum_graph"].get("chapters", [])
    assert len(chapters) == 20
    assert [c["chapter_index"] for c in chapters] == list(range(1, 21))

    core_stages = [s for s in stages if s.get("stage_track", "core") == "core"]
    logic_stages = [s for s in stages if s.get("stage_track") == "logic_challenge"]
    english_stages = [s for s in stages if s.get("stage_track") == "english_quest"]
    chinese_stages = [s for s in stages if s.get("stage_track") == "chinese_quest"]
    assert len(stages) == 160
    assert len(core_stages) == 100
    assert len(logic_stages) == 20
    assert len(english_stages) == 20
    assert len(chinese_stages) == 20
    assert len(expanded["pools"]) == 330
    assert len(expanded["slots"]) == 364

    # All 20 english_quest stages span order 201..220, chapters 1..20, non-boss, Day-1 S1 unlocked
    assert [int(s["order"]) for s in english_stages] == list(range(201, 221))
    assert [int(s["chapter"]) for s in english_stages] == list(range(1, 21))
    assert english_stages[0]["stage_id"] == "stg_eng_01"
    assert english_stages[0]["unlock_after_stage_id"] is None
    for idx, estg in enumerate(english_stages, start=1):
        assert estg["boss_id"] is None
        assert f"beat_eng_{idx:02d}" in expanded["mission_dispatch"]
        for slot in estg["slots"]:
            assert slot["slot_kind"] == "english_quest"
            assert slot["subject_id"] == "english"
            assert slot["interaction_type"] == "english_quest_v1"
            assert slot["boss_damage_weight"] == 0

    # S1-S5 must have explicit chapter == 1 while preserving core invariants
    for order_idx in range(1, 6):
        stg = next(s for s in core_stages if int(s["order"]) == order_idx)
        assert stg["chapter"] == 1

    # All 20 logic_challenge stages span order 101..120, chapters 1..20, non-boss
    assert [int(s["order"]) for s in logic_stages] == list(range(101, 121))
    assert [int(s["chapter"]) for s in logic_stages] == list(range(1, 21))
    for idx, lstg in enumerate(logic_stages, start=1):
        assert lstg["boss_id"] is None
        assert f"beat_logic_{idx:02d}" in expanded["mission_dispatch"]
        for slot in lstg["slots"]:
            assert slot["slot_kind"] == "logic_challenge"
            assert slot["boss_damage_weight"] == 0

    # S6 unlocks after S5, S21 after S20, and S51 after S50 for learning.db compatibility
    s6 = next(s for s in stages if s["stage_id"] == "stg_math_add2d_nocarry_006")
    assert s6["unlock_after_stage_id"] == "stg_math_boss_005"
    s21 = next(s for s in stages if s["stage_id"] == "stg_math_add3d_hundreds_021")
    assert s21["unlock_after_stage_id"] == "stg_math_boss_final_020"
    assert s21["chapter"] == 5
    s51 = next(s for s in core_stages if int(s["order"]) == 51)
    assert s51["unlock_after_stage_id"] == "stg_math_boss_halfway_050"
    assert s51["chapter"] == 11

    # S4, S9, S14, S19, S24, S29, S34, S39, S44, S49 must include their ethics micro-comics
    expected_ethics = {
        "stg_math_cmp_eco_004": "pool_ethics_eco_01",
        "stg_math_2d_quiet_009": "pool_ethics_quiet_01",
        "stg_math_mul_safety_014": "pool_ethics_safety_01",
        "stg_math_daily_traffic_019": "pool_ethics_traffic_01",
        "stg_math_3d_water_024": "pool_ethics_water_01",
        "stg_math_coin_honesty_029": "pool_ethics_honesty_01",
        "stg_math_len_m_team_034": "pool_ethics_teamwork_01",
        "stg_math_mul_2step_emotion_039": "pool_ethics_emotion_01",
        "stg_math_time_cyber_044": "pool_ethics_cybersafety_01",
        "stg_frac_share_respect_049": "pool_ethics_respect_01",
    }
    for stage_id, comic_pool in expected_ethics.items():
        stg = next(s for s in stages if s["stage_id"] == stage_id)
        stg_pools = {slot["pool_ref"] for slot in stg["slots"]}
        assert comic_pool in stg_pools, stage_id

    # All 20 boss stages (S5..S100) must have 4 boss_armor slots with valid recharge_pool_ref
    boss_stages = [s for s in core_stages if int(s["order"]) % 5 == 0]
    assert len(boss_stages) == 20
    for bstg in boss_stages:
        boss_stage_id = bstg["stage_id"]
        armor_slots = [slot for slot in bstg["slots"] if slot["slot_kind"] == "boss_armor"]
        assert len(armor_slots) == 4, boss_stage_id
        assert all(slot["recharge_pool_ref"] for slot in armor_slots), boss_stage_id

    # S20 slot 4 must be clock_face_v1 and reward ultimate gear
    s20 = next(s for s in stages if s["stage_id"] == "stg_math_boss_final_020")
    assert s20["slots"][3]["interaction_type"] == "clock_face_v1"
    assert {"hat_ultimate_hero", "frame_ultimate_skyship"}.issubset(set(s20["reward_part_ids"]))

    # S50 comprehensive boss covers math, clock, fraction & unlocks 6-piece legendary prism set
    s50 = next(s for s in stages if s["stage_id"] == "stg_math_boss_halfway_050")
    assert [sl["interaction_type"] for sl in s50["slots"]] == [
        "two_lock_math_v1",
        "two_lock_math_v1",
        "clock_face_v1",
        "fraction_v1",
    ]
    assert {
        "hat_legend_prism",
        "goggles_legend_prism",
        "vest_legend_prism",
        "cape_legend_prism",
        "badge_legend_prism",
        "frame_legend_prism",
    }.issubset(set(s50["reward_part_ids"]))

    # Every math, clock, fraction, hanoi, and rule_grid pool has >= 6 valid variants
    for pool_id, pool in expanded["pools"].items():
        itype = pool["interaction_type"]
        if itype in ("two_lock_math_v1", "clock_face_v1", "fraction_v1"):
            assert len(pool["variants"]) >= 6, pool_id
            sigs = [
                (v["canonical_signature"][0], tuple(v["canonical_signature"][1]))
                for v in pool["variants"]
            ]
            assert len(set(sigs)) == len(sigs), f"Duplicate signature in {pool_id}"
        elif itype == "tower_hanoi_v1":
            assert len(pool["variants"]) >= 6, pool_id
            peg_pairs = {
                (v["payload"]["start_peg"], v["payload"]["goal_peg"])
                for v in pool["variants"]
            }
            assert len(peg_pairs) == 6, pool_id
        elif itype == "rule_grid_v1":
            assert len(pool["variants"]) >= 6, pool_id
            for v in pool["variants"]:
                sol = solve_rule_grid_unique_naked_single(v["payload"])
                assert sol["valid_setup"] is True, f"{pool_id}/{v['variant_id']}: {sol['errors']}"
                assert sol["solution_count"] == 1, v["variant_id"]
                assert sol["naked_single_solvable"] is True, v["variant_id"]
        elif itype == "math_path_v1":
            assert len(pool["variants"]) >= 6, pool_id
            for v in pool["variants"]:
                ev = evaluate_math_path_payload(v["payload"])
                assert ev["valid_setup"] is True, f"{pool_id}/{v['variant_id']}: {ev['errors']}"
                assert len(ev["winning_paths"]) >= 1, v["variant_id"]
                assert len(ev["losing_paths"]) >= 1, v["variant_id"]

    # Confirm Phase 2 5x5 and 6x6 zone_zoom rule_grid pools exist
    zone_sizes = {
        int(v["payload"]["grid_size"])
        for pool in expanded["pools"].values()
        if pool["interaction_type"] == "rule_grid_v1"
        for v in pool["variants"]
        if v["payload"].get("focus_mode") == "zone_zoom"
    }
    assert {5, 6}.issubset(zone_sizes)

    # Validate closed-set 8-rule feedback catalog (6 <= visible_chars <= 10)
    catalog_path = CONTENT_SRC / "rule_feedback_catalog.json"
    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    expected_rules = {
        "RULE_BIG_ON_SMALL",
        "RULE_TOP_ONLY",
        "RULE_ROW_DUP",
        "RULE_COL_DUP",
        "RULE_BOX_DUP",
        "RULE_CELL_BLOCKED",
        "RULE_GIVEN_LOCKED",
        "RULE_DEAD_END",
    }
    assert set(catalog.keys()) == expected_rules
    for rid, entry in catalog.items():
        ivs = entry["cue"]["transcript"]["zh_tw"]["ivs"]
        assert 6 <= count_visible_chars(ivs) <= 10, rid

    # All 100 mission dispatch beats present and all world asset references valid
    for idx in range(1, 101):
        assert f"beat_s{idx}_01" in expanded["mission_dispatch"]
    validate_world_asset_references(expanded["curriculum_graph"], expanded["pools"], WORLD_DIR)


def test_mul_div_clock_expansion_and_four_way_errors() -> None:
    assert compute_math_answer("mul", 7, 8) == 56
    assert compute_math_answer("div", 24, 6) == 4
    with pytest.raises(ContentValidationError, match="Invalid exact division"):
        compute_math_answer("div", 25, 6)

    assert canonical_signature("clock_read", [2, 15, 20]) == ("clock_read", [2, 15, 20])
    assert extract_numbers_from_english("Twenty-four treats and thirty six cookies at 3:30.") == [
        24,
        36,
        3,
        30,
    ]
    assert extract_numbers_from_zh("從2點15分開始，過了20分鐘是幾點？") == [2, 15, 20]

    lint_singular_plural("1 group with 5 treats each.", 1, "group", "groups", context="dual_a")
    lint_singular_plural("1 group with 5 treats each.", 5, "treat", "treats", context="dual_b")

    expanded = expand_and_validate_all(CONTENT_SRC, WORLD_DIR)

    # Ordered op (mul) rejects swapped operands in en_text / zh_tw
    mul_var = copy.deepcopy(expanded["pools"]["pool_s11_01"]["variants"][0])
    assert mul_var["payload"]["op"] == "mul"
    a, b = mul_var["payload"]["operands"]
    bad_mul_en = copy.deepcopy(mul_var)
    bad_mul_en["payload"]["en_text"] = f"{b} groups with {a} treats each."
    with pytest.raises(ContentValidationError, match="4-way mismatch en_text"):
        validate_math_variant(
            bad_mul_en,
            singular_a="group",
            plural_a="groups",
            singular_b="treat",
            plural_b="treats",
        )

    bad_mul_vg = copy.deepcopy(mul_var)
    bad_mul_vg["payload"]["visual_groups"] = [b, a]
    with pytest.raises(ContentValidationError, match="4-way mismatch visual_groups"):
        validate_math_variant(bad_mul_vg)

    # Ordered op (div) rejects quotient mismatch / operand swap
    div_var = copy.deepcopy(expanded["pools"]["pool_s18_01"]["variants"][0])
    assert div_var["payload"]["op"] == "div"
    da, db = div_var["payload"]["operands"]
    bad_div_zh = copy.deepcopy(div_var)
    bad_div_zh["payload"]["zh_tw"] = f"把{db}顆莓果平分放進{da}個籃子，每籃有幾顆？"
    with pytest.raises(ContentValidationError, match="4-way mismatch zh_tw"):
        validate_math_variant(bad_div_zh)

    # Clock read (elapsed == 0 anti-spoiler and elapsed > 0 4-way + target anti-spoiler)
    clock_read = copy.deepcopy(expanded["pools"]["pool_s16_02"]["variants"][0])
    validate_clock_variant(clock_read)
    assert clock_read["canonical_signature"] == ["clock_read", [2, 30, 0]]
    bad_clock_zh = copy.deepcopy(clock_read)
    bad_clock_zh["payload"]["zh_tw"] = "現在是9點00分，時鐘是幾點幾分？"
    with pytest.raises(ContentValidationError, match="must not reveal time answer"):
        validate_clock_variant(bad_clock_zh)
    bad_clock_en = copy.deepcopy(clock_read)
    bad_clock_en["payload"]["en_text"] = "The clock shows 2:30."
    with pytest.raises(ContentValidationError, match="must not reveal time answer"):
        validate_clock_variant(bad_clock_en)
    bad_clock_panel = copy.deepcopy(clock_read)
    bad_clock_panel["story_panels"][0]["cue"]["transcript"]["zh_tw"]["plain"] = "現在是2點半喔！"
    with pytest.raises(ContentValidationError, match="must not reveal time answer"):
        validate_clock_variant(bad_clock_panel)

    clock_elapsed = copy.deepcopy(expanded["pools"]["pool_s17_02"]["variants"][0])
    validate_clock_variant(clock_elapsed)
    assert clock_elapsed["payload"]["elapsed_minutes"] == 20
    assert clock_elapsed["payload"]["lock2_answer"] == "2:35"
    bad_elapsed_spoiler = copy.deepcopy(clock_elapsed)
    bad_elapsed_spoiler["payload"]["zh_tw"] = "從2點15分開始，過了20分鐘到2點35分？"
    with pytest.raises(ContentValidationError, match="must not reveal target time"):
        validate_clock_variant(bad_elapsed_spoiler)
    bad_target = copy.deepcopy(clock_elapsed)
    bad_target["payload"]["target_minute"] = 55
    with pytest.raises(ContentValidationError, match="target time"):
        validate_clock_variant(bad_target)

    # Boss convergence rejects missing recharge_pool_ref
    bad_curr = copy.deepcopy(expanded["curriculum_graph"])
    s20 = next(s for s in bad_curr["stages"] if s["stage_id"] == "stg_math_boss_final_020")
    s20["slots"][3]["recharge_pool_ref"] = None
    with pytest.raises(ContentValidationError, match="missing recharge_pool_ref"):
        validate_boss_convergence(bad_curr, expanded["pools"])


def test_four_way_consistency_negative_cases() -> None:
    expanded = expand_and_validate_all(CONTENT_SRC, WORLD_DIR)
    sample = copy.deepcopy(expanded["pools"]["pool_s2_01"]["variants"][0])

    # Break (b) en_text number mismatch
    bad_en = copy.deepcopy(sample)
    bad_en["payload"]["en_text"] = "99 treats and 5 treats altogether."
    with pytest.raises(ContentValidationError, match="4-way mismatch en_text"):
        validate_math_variant(bad_en, singular="treat", plural="treats")

    # Break (c) zh_tw number mismatch
    bad_zh = copy.deepcopy(sample)
    bad_zh["payload"]["zh_tw"] = "99個餅乾和5個餅乾，一共有幾個？"
    with pytest.raises(ContentValidationError, match="4-way mismatch zh_tw"):
        validate_math_variant(bad_zh, singular="treat", plural="treats")

    # Break (d) visual_groups mismatch
    bad_vg = copy.deepcopy(sample)
    bad_vg["payload"]["visual_groups"] = [1, 1]
    with pytest.raises(ContentValidationError, match="4-way mismatch visual_groups"):
        validate_math_variant(bad_vg, singular="treat", plural="treats")


def test_role_callsign_linter_positive_and_negative() -> None:
    lint_role_callsign("Captain calling! Patrol Cat, go!", context="positive_test")
    lint_role_callsign("Great job, Eco Cat!", context="positive_test")

    for forbidden in ("Milo", "Bobo", "Akamaru", "Yaya", "Chase"):
        with pytest.raises(ContentValidationError, match="Role-Callsign Linter"):
            lint_role_callsign(f"Captain calling! {forbidden}, go!", context="negative_test")

    dispatch_data = json.loads((WORLD_DIR / "mission_dispatch.json").read_text(encoding="utf-8"))
    validate_mission_dispatch_cues(dispatch_data)
    bad_dispatch = copy.deepcopy(dispatch_data)
    bad_dispatch["beat_s20_01"]["dispatch_cue"]["transcript"]["en"] = "Milo calling! Go!"
    with pytest.raises(ContentValidationError, match="Role-Callsign Linter"):
        validate_mission_dispatch_cues(bad_dispatch)


def test_bpmf_ivs_validation_and_negative_cases(tmp_path: Path) -> None:
    dict_dir = CONTENT_SRC / "dict"
    bpmfvs_map = load_bpmfvs_map(dict_dir)
    watchlist = load_polyphone_watchlist(dict_dir)

    # Full pack & world_registry passes
    base_cps, ivs_pairs = collect_and_validate_pack_texts(
        content_src_dir=CONTENT_SRC,
        world_dir=WORLD_DIR,
    )
    assert len(base_cps) > 100
    assert (ord("長"), 0xE01E1) in ivs_pairs
    assert (ord("數"), 0xE01E1) in ivs_pairs

    # Visible char count ignores IVS and punctuation
    assert count_visible_chars("隊長\U000e01e1呼叫！小貓出發！") == 8

    # Negative 1: unmarked watchlist polyphone outside safe words
    with pytest.raises(BpmfValidationError, match="Unmarked watchlist polyphone"):
        validate_ivs_text(
            "你來幫我數餅乾！",
            context="neg_polyphone",
            bpmfvs_map=bpmfvs_map,
            watchlist=watchlist,
            enforce_visible_len=True,
        )

    # Negative 2: U+E01E0 hide-only misuse in ivs_required text
    with pytest.raises(BpmfValidationError, match="U\\+E01E0 hide-only selector misuse"):
        validate_ivs_text(
            "隊長\U000e01e0呼叫！小貓出發！",
            context="neg_e01e0_text",
            bpmfvs_map=bpmfvs_map,
            watchlist=watchlist,
            enforce_visible_len=True,
            zh_display_mode="ivs_required",
        )

    # Negative 3: U+E01E0 mapped in bpmfvs_map.json
    bad_dict_dir = tmp_path / "dict"
    shutil.copytree(dict_dir, bad_dict_dir)
    bad_map = json.loads((bad_dict_dir / "bpmfvs_map.json").read_text(encoding="utf-8"))
    bad_map["數"]["ㄕㄨˋ"] = "E01E0"
    (bad_dict_dir / "bpmfvs_map.json").write_text(json.dumps(bad_map), encoding="utf-8")
    with pytest.raises(BpmfValidationError, match="U\\+E01E0 hide-only"):
        load_bpmfvs_map(bad_dict_dir)

    # Corrupt biomes.json name_ivs with unmarked watchlist polyphone -> must fail
    bad_world = tmp_path / "bad_world"
    shutil.copytree(WORLD_DIR, bad_world)
    biomes = json.loads((bad_world / "biomes.json").read_text(encoding="utf-8"))
    biomes["biome_builder_yard"]["name_ivs"] = "數餅乾工地"
    (bad_world / "biomes.json").write_text(json.dumps(biomes, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(BpmfValidationError, match="Unmarked watchlist polyphone"):
        collect_and_validate_pack_texts(content_src_dir=CONTENT_SRC, world_dir=bad_world)

    # Negative 4: visible character count < 6 or > 10
    with pytest.raises(BpmfValidationError, match="Visible char count"):
        validate_ivs_text(
            "小貓出發！",
            context="neg_short",
            bpmfvs_map=bpmfvs_map,
            watchlist=watchlist,
            enforce_visible_len=True,
        )


def test_woff2_fallback_stub_and_missing_format14_pair(tmp_path: Path) -> None:
    pytest.importorskip("fontTools")
    from fontTools.ttLib import TTFont

    font_out_dir = tmp_path / "font_out"
    meta = compile_bpmf_font(
        output_dir=font_out_dir,
        content_src_dir=CONTENT_SRC,
        world_dir=WORLD_DIR,
        font_ttf_path=tmp_path / "nonexistent.ttf",
        strict=False,
    )
    assert meta["font_source"] == "fallback_stub"
    assert meta["ivs_verified"] is False
    woff2_path = font_out_dir / meta["font_file"]
    assert woff2_path.is_file()

    tt_ok = TTFont(str(woff2_path))
    assert "glyf" in tt_ok and len(tt_ok.getTableData("glyf")) > 0
    tt_ok.close()

    # Negative: missing Format 14 pair must fail verify_woff2_cmap
    missing_pair_list = [*[(int(b), int(i)) for b, i in meta["ivs_pairs"]], (0x4E00, 0xE01E5)]
    with pytest.raises(BpmfValidationError, match="cmap Format 14 missing"):
        verify_woff2_cmap(woff2_path, meta["base_codepoints"], missing_pair_list)

    # Negative: removing Format 14 subtable completely must fail
    broken_woff2 = tmp_path / "broken.woff2"
    tt = TTFont(str(woff2_path))
    tt["cmap"].tables = [t for t in tt["cmap"].tables if t.format != 14]
    tt.flavor = "woff2"
    tt.save(str(broken_woff2))
    tt.close()
    with pytest.raises(BpmfValidationError, match="missing cmap Format 14"):
        verify_woff2_cmap(
            broken_woff2,
            meta["base_codepoints"],
            [(int(b), int(i)) for b, i in meta["ivs_pairs"]],
        )

    # --strict without BpmfGenSenRounded-Regular.ttf must fail
    with pytest.raises(FileNotFoundError, match="fetch_assets"):
        compile_bpmf_font(
            output_dir=font_out_dir,
            content_src_dir=CONTENT_SRC,
            world_dir=WORLD_DIR,
            font_ttf_path=tmp_path / "nonexistent.ttf",
            strict=True,
        )


def test_placeholder_assets_and_fetch_manifest(tmp_path: Path) -> None:
    tmp_world = tmp_path / "world_registry"
    shutil.copytree(WORLD_DIR, tmp_world)
    written = generate_all_placeholders(tmp_world)
    assert len(written) >= 25
    assert (tmp_world / "assets" / "characters" / "patrol_blue.svg").is_file()
    assert (tmp_world / "assets" / "parts" / "hat_patrol_blue.svg").is_file()
    assert (tmp_world / "assets" / "items" / "treat.svg").is_file()
    assert (tmp_world / "assets" / "sfx" / "sfx_click.wav").is_file()

    # Check assets_manifest dry-run reads external manifest dynamically
    manifest_results = fetch_from_manifest(
        CONTENT_SRC / "assets_manifest.json",
        root_dir=tmp_path,
        with_vision=True,
        dry_run=True,
    )
    asset_names = {entry["asset"] for entry in manifest_results}
    assert {"bpmf_font", "vision:yunet", "vision:sface", "vision:landmarker"}.issubset(asset_names)
    assert compute_sha256(CONTENT_SRC / "assets_manifest.json")


def test_mock_silence_audio_and_cache_keys(tmp_path: Path) -> None:
    if shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None:
        pytest.skip("ffmpeg/ffprobe not installed")

    expanded = expand_and_validate_all(CONTENT_SRC, WORLD_DIR)
    cues = collect_audio_cues(expanded)
    assert "aud_dispatch_s1_01" in cues
    assert "aud_victory_s5_01" in cues
    assert "aud_eco_question_01" in cues

    k1 = compute_tts_cache_key("Hello!", model="m1", voice="v1", prompt_version="v1")
    k2 = compute_tts_cache_key("Hello!", model="m2", voice="v1", prompt_version="v1")
    assert k1 != k2

    sample_m4a = tmp_path / "sample.m4a"
    dur_ms = synthesize_mock_silence_m4a("Captain calling! Patrol Cat, go!", sample_m4a)
    assert 400 <= dur_ms <= 6000
    assert probe_audio_duration_ms(sample_m4a) == dur_ms


def test_mock_silence_full_pack_build_and_rollback(tmp_path: Path) -> None:
    pytest.importorskip("fontTools")
    if shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None:
        pytest.skip("ffmpeg/ffprobe not installed")

    packs_dir = tmp_path / "content_packs"
    cache_dir = tmp_path / "tts_cache"
    res1 = build_content_pack(
        "v1.0.0",
        content_src_dir=CONTENT_SRC,
        world_dir=WORLD_DIR,
        packs_dir=packs_dir,
        cache_dir=cache_dir,
        font_ttf_path=tmp_path / "missing.ttf",
        mock_silence=True,
    )
    assert res1["pack_version"] == "v1.0.0"
    active_ptr = json.loads((packs_dir / "active_pack.json").read_text(encoding="utf-8"))
    assert active_ptr["active_version"] == "v1.0.0"

    manifest = verify_pack_integrity(packs_dir / "v1.0.0")
    assert manifest["pack_version"] == "v1.0.0"
    assert (packs_dir / "v1.0.0" / "audio_manifest.json").is_file()
    assert "rule_feedback_catalog.json" in manifest["files_sha256"]
    built_cg = json.loads(
        (packs_dir / "v1.0.0" / "curriculum_graph.json").read_text(encoding="utf-8")
    )
    assert len(built_cg.get("chapters", [])) == 20

    # Build v1.0.1 and then rollback to v1.0.0
    build_content_pack(
        "v1.0.1",
        content_src_dir=CONTENT_SRC,
        world_dir=WORLD_DIR,
        packs_dir=packs_dir,
        cache_dir=cache_dir,
        font_ttf_path=tmp_path / "missing.ttf",
        mock_silence=True,
    )
    assert json.loads((packs_dir / "active_pack.json").read_text())["active_version"] == "v1.0.1"

    rollback_active_pack("v1.0.0", packs_dir=packs_dir)
    assert json.loads((packs_dir / "active_pack.json").read_text())["active_version"] == "v1.0.0"

    # CLI entrypoint --version and --rollback
    rc_build = build_pack.main(
        [
            "--version",
            "v1.0.2",
            "--mock-silence",
            "--content-src",
            str(CONTENT_SRC),
            "--world-dir",
            str(WORLD_DIR),
            "--packs-dir",
            str(packs_dir),
            "--cache-dir",
            str(cache_dir),
            "--font-ttf",
            str(tmp_path / "missing.ttf"),
        ]
    )
    assert rc_build == 0
    assert json.loads((packs_dir / "active_pack.json").read_text())["active_version"] == "v1.0.2"

    rc_rb = build_pack.main(["--rollback", "v1.0.0", "--packs-dir", str(packs_dir)])
    assert rc_rb == 0
    assert json.loads((packs_dir / "active_pack.json").read_text())["active_version"] == "v1.0.0"


def test_build_pack_integrity_and_rollback_errors(tmp_path: Path) -> None:
    pytest.importorskip("fontTools")
    if shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None:
        pytest.skip("ffmpeg/ffprobe not installed")

    packs_dir = tmp_path / "content_packs"
    with pytest.raises(PackBuildError, match="Invalid pack version"):
        build_content_pack("1.0.0", packs_dir=packs_dir, mock_silence=True)

    with pytest.raises(PackBuildError, match="does not exist"):
        rollback_active_pack("v9.9.9", packs_dir=packs_dir)

    with pytest.raises(PackBuildError, match="Missing manifest.json"):
        verify_pack_integrity(tmp_path / "empty_pack")

    build_content_pack(
        "v1.0.0",
        content_src_dir=CONTENT_SRC,
        world_dir=WORLD_DIR,
        packs_dir=packs_dir,
        cache_dir=tmp_path / "cache",
        font_ttf_path=tmp_path / "missing.ttf",
        mock_silence=True,
    )
    pack_dir = packs_dir / "v1.0.0"
    manifest = json.loads((pack_dir / "manifest.json").read_text(encoding="utf-8"))

    # Corrupt a pool file -> SHA mismatch
    first_pool = next(p for p in manifest["files_sha256"] if p.startswith("pools/"))
    (pack_dir / first_pool).write_text("{}", encoding="utf-8")
    with pytest.raises(PackBuildError, match="SHA-256 mismatch"):
        verify_pack_integrity(pack_dir)

    # Delete that pool file -> missing pack file
    (pack_dir / first_pool).unlink()
    with pytest.raises(PackBuildError, match="Missing pack file"):
        verify_pack_integrity(pack_dir)

    # Corrupt font file -> font SHA mismatch; delete -> missing font file
    font_path = pack_dir / manifest["font_file"]
    font_path.write_bytes(b"corrupt")
    with pytest.raises(PackBuildError, match="Font SHA-256 mismatch"):
        verify_pack_integrity(pack_dir)
    font_path.unlink()
    with pytest.raises(PackBuildError, match="Missing font file"):
        verify_pack_integrity(pack_dir)


def test_micro_comic_payload_panels_ivs_validated() -> None:
    expanded = expand_and_validate_all(CONTENT_SRC, WORLD_DIR)
    bad_expanded = copy.deepcopy(expanded)
    eco_var = bad_expanded["pools"]["pool_ethics_eco_01"]["variants"][0]
    eco_var["payload"]["panels"][0]["cue"]["transcript"]["zh_tw"]["ivs"] = "你來幫我數餅乾！"
    with pytest.raises(BpmfValidationError, match="Unmarked watchlist polyphone"):
        collect_and_validate_pack_texts(
            content_src_dir=CONTENT_SRC,
            world_dir=WORLD_DIR,
            expanded=bad_expanded,
        )


def _make_wav_bytes(duration_sec: float = 1.0, sample_rate: int = 24000) -> bytes:
    buf = io.BytesIO()
    num_samples = int(sample_rate * duration_sec)
    samples = [
        int(8000 * math.sin(2.0 * math.pi * 440.0 * (i / sample_rate)))
        for i in range(num_samples)
    ]
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(struct.pack(f"<{num_samples}h", *samples))
    return buf.getvalue()


def test_build_audio_gemini_cache_retry_transcode_and_bounds(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    if shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None:
        pytest.skip("ffmpeg/ffprobe not installed")

    # Conflicting asset_id text error
    bad_exp = {
        "pools": {},
        "mission_dispatch": {
            "b1": {
                "dispatch_cue": {
                    "audio": {"asset_id": "aud_same", "locale": "en-US"},
                    "transcript": {"en": "First cue."},
                },
                "victory_cue": {
                    "audio": {"asset_id": "aud_same", "locale": "en-US"},
                    "transcript": {"en": "Second cue."},
                },
            }
        },
    }
    with pytest.raises(AudioBuildError, match="Conflicting text"):
        collect_audio_cues(bad_exp)

    # Probe bounds errors: empty file & out-of-range durations
    empty_file = tmp_path / "empty.m4a"
    empty_file.write_bytes(b"")
    with pytest.raises(AudioBuildError, match="missing or empty"):
        probe_audio_duration_ms(empty_file)

    short_m4a = tmp_path / "short.m4a"
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "anullsrc=r=48000:cl=mono",
            "-t",
            "0.15",
            "-c:a",
            "aac",
            str(short_m4a),
        ],
        check=True,
    )
    with pytest.raises(AudioBuildError, match="out of bounds"):
        probe_audio_duration_ms(short_m4a)

    # Missing / empty API key & missing model checks in live mode
    minimal_exp = {
        "pools": {},
        "mission_dispatch": {
            "b1": {
                "dispatch_cue": {
                    "audio": {"asset_id": "aud_test_01", "locale": "en-US", "duration_ms": 0},
                    "transcript": {"en": "Captain calling! Patrol Cat, go!"},
                },
                "victory_cue": {
                    "audio": {"asset_id": "aud_test_02", "locale": "en-US", "duration_ms": 0},
                    "transcript": {"en": "Great job, Patrol Cat!"},
                },
            }
        },
    }
    with pytest.raises(AudioBuildError, match="GEMINI_API_KEY_FILE"):
        build_audio_assets(
            minimal_exp,
            output_dir=tmp_path / "no_key",
            cache_dir=tmp_path / "cache",
            mock_silence=False,
            api_key_file=tmp_path / "missing.key",
            model="test-model",
        )

    key_file = tmp_path / "gemini.key"
    key_file.write_text("", encoding="utf-8")
    with pytest.raises(AudioBuildError, match="Empty API key"):
        build_audio_assets(
            minimal_exp,
            output_dir=tmp_path / "empty_key",
            cache_dir=tmp_path / "cache",
            mock_silence=False,
            api_key_file=key_file,
            model="test-model",
        )

    key_file.write_text("dummy-test-key", encoding="utf-8")
    with pytest.raises(AudioBuildError, match="GEMINI_TTS_MODEL"):
        build_audio_assets(
            minimal_exp,
            output_dir=tmp_path / "no_model",
            cache_dir=tmp_path / "cache",
            mock_silence=False,
            api_key_file=key_file,
            model="",
        )

    # Mock google.genai Client with 2x HTTP 429 retries then valid WAV payload
    wav_bytes = _make_wav_bytes(1.2)
    attempts = {"count": 0}
    sleeps: list[float] = []
    seen_contents: list[object] = []

    class _RateLimitError(RuntimeError):
        status_code = 429

    class _FakeModels:
        def generate_content(self, **kwargs: object) -> object:
            seen_contents.append(kwargs.get("contents"))
            attempts["count"] += 1
            if attempts["count"] <= 2:
                raise _RateLimitError("429 Resource Exhausted")
            part = SimpleNamespace(
                inline_data=SimpleNamespace(data=wav_bytes, mime_type="audio/wav")
            )
            return SimpleNamespace(
                candidates=[SimpleNamespace(content=SimpleNamespace(parts=[part]))]
            )

    seen_http_options: list[object] = []

    class _FakeClient:
        def __init__(self, api_key: str, http_options: object = None) -> None:
            assert api_key == "dummy-test-key"
            seen_http_options.append(http_options)
            self.models = _FakeModels()

    fake_types = SimpleNamespace(
        HttpOptions=lambda **kw: kw,
        SpeechConfig=lambda **kw: kw,
        VoiceConfig=lambda **kw: kw,
        PrebuiltVoiceConfig=lambda **kw: kw,
        GenerateContentConfig=lambda **kw: kw,
    )
    fake_genai = SimpleNamespace(Client=_FakeClient, types=fake_types)
    fake_google = SimpleNamespace(genai=fake_genai)
    monkeypatch.setitem(sys.modules, "google", fake_google)
    monkeypatch.setitem(sys.modules, "google.genai", fake_genai)
    monkeypatch.setitem(sys.modules, "google.genai.types", fake_types)

    raw_out, mime = generate_gemini_tts_audio(
        "Hello!",
        api_key="dummy-test-key",
        model="dyn-tts-model",
        voice="dyn-voice",
        prompt_version="v1",
        sleep_fn=sleeps.append,
    )
    assert raw_out == wav_bytes
    assert mime == "audio/wav"
    assert sleeps == [2.0, 5.0]
    assert seen_contents[-1] == "Hello!"
    assert seen_http_options[-1] == {"api_version": "v1beta"}

    # Explicit api_version override passes through to Client http_options
    attempts["count"] = 2
    generate_gemini_tts_audio(
        "Hello again!",
        api_key="dummy-test-key",
        model="dyn-tts-model",
        voice="dyn-voice",
        prompt_version="v1",
        api_version="v1alpha",
        sleep_fn=sleeps.append,
    )
    assert seen_http_options[-1] == {"api_version": "v1alpha"}

    # Transient empty audio payload (e.g. FinishReason.OTHER) retries cleanly with Say fallback
    empty_calls = {"count": 0}
    empty_sleeps: list[float] = []
    empty_contents: list[object] = []

    class _EmptyThenOkModels:
        def generate_content(self, **kwargs: object) -> object:
            empty_contents.append(kwargs.get("contents"))
            empty_calls["count"] += 1
            if empty_calls["count"] == 1:
                return SimpleNamespace(
                    candidates=[
                        SimpleNamespace(
                            finish_reason="OTHER",
                            content=SimpleNamespace(parts=[]),
                        )
                    ]
                )
            part = SimpleNamespace(
                inline_data=SimpleNamespace(data=wav_bytes, mime_type="audio/wav")
            )
            return SimpleNamespace(
                candidates=[SimpleNamespace(content=SimpleNamespace(parts=[part]))]
            )

    class _EmptyThenOkClient:
        def __init__(self, api_key: str, http_options: object = None) -> None:
            self.models = _EmptyThenOkModels()

    fake_genai.Client = _EmptyThenOkClient
    raw_empty_retry, mime_empty_retry = generate_gemini_tts_audio(
        "Patrol Cat keeps 450 stickers.",
        api_key="dummy-test-key",
        model="dyn-tts-model",
        voice="dyn-voice",
        prompt_version="v1",
        sleep_fn=empty_sleeps.append,
    )
    assert raw_empty_retry == wav_bytes
    assert mime_empty_retry == "audio/wav"
    assert empty_calls["count"] == 2
    assert empty_sleeps == [2.0]
    assert empty_contents == [
        "Patrol Cat keeps 450 stickers.",
        'Say: "Patrol Cat keeps 450 stickers."',
    ]
    fake_genai.Client = _FakeClient

    # Transcode WAV -> M4A via ffmpeg atempo=0.85 + loudnorm + ffprobe
    transcoded = tmp_path / "transcoded.m4a"
    t_ms = transcode_tts_to_m4a(wav_bytes, "audio/wav", transcoded)
    assert 1000 <= t_ms <= 2000

    # Transcode raw s16le PCM with explicit rate=24000 mime parameter
    import math
    import struct

    pcm_bytes = struct.pack(
        "<" + "h" * 24000,
        *(int(12000 * math.sin(2.0 * math.pi * 440.0 * i / 24000.0)) for i in range(24000)),
    )  # 1.0s 440Hz tone at 24kHz mono s16le
    pcm_out = tmp_path / "transcoded_pcm.m4a"
    pcm_ms = transcode_tts_to_m4a(pcm_bytes, "audio/L16;codec=pcm;rate=24000", pcm_out)
    assert pcm_out.is_file() and 1000 <= pcm_ms <= 2000

    # Full build_audio_assets live cache miss -> cache hit with human_verified preserved
    attempts["count"] = 0
    monkeypatch.setattr(
        build_audio_gemini,
        "generate_gemini_tts_audio",
        lambda *args, **kwargs: (
            attempts.__setitem__("count", attempts["count"] + 1) or (wav_bytes, "audio/wav")
        ),
    )
    cache_dir = tmp_path / "live_cache"
    manifest1 = build_audio_assets(
        minimal_exp,
        output_dir=tmp_path / "live_out_1",
        cache_dir=cache_dir,
        mock_silence=False,
        api_key_file=key_file,
        model="dyn-tts-model",
        voice="dyn-voice",
        prompt_version="v1",
    )
    assert attempts["count"] == 2
    assert len(manifest1["files"]) == 2
    assert manifest1["generated_new"] == 2
    assert manifest1["cached_reused"] == 0
    assert manifest1["remaining_uncached"] == 0
    assert minimal_exp["mission_dispatch"]["b1"]["dispatch_cue"]["audio"]["duration_ms"] > 0

    # Batch pre-warming (--max-new) and pacing (--delay-sec)
    batch_sleeps: list[float] = []
    batch_calls = {"count": 0}
    monkeypatch.setattr(
        build_audio_gemini,
        "generate_gemini_tts_audio",
        lambda *args, **kwargs: (
            batch_calls.__setitem__("count", batch_calls["count"] + 1) or (wav_bytes, "audio/wav")
        ),
    )
    batch_cache = tmp_path / "batch_cache"
    batch1 = build_audio_assets(
        minimal_exp,
        output_dir=tmp_path / "batch_out_1",
        cache_dir=batch_cache,
        mock_silence=False,
        api_key_file=key_file,
        model="dyn-tts-model",
        voice="dyn-voice",
        prompt_version="v1",
        delay_sec=0.25,
        max_new=1,
        sleep_fn=batch_sleeps.append,
    )
    assert batch_calls["count"] == 1
    assert batch1["generated_new"] == 1
    assert batch1["cached_reused"] == 0
    assert batch1["remaining_uncached"] == 1
    assert batch_sleeps == []

    batch2 = build_audio_assets(
        minimal_exp,
        output_dir=tmp_path / "batch_out_2",
        cache_dir=batch_cache,
        mock_silence=False,
        api_key_file=key_file,
        model="dyn-tts-model",
        voice="dyn-voice",
        prompt_version="v1",
        delay_sec=0.25,
        max_new=5,
        sleep_fn=batch_sleeps.append,
    )
    assert batch_calls["count"] == 2
    assert batch2["generated_new"] == 1
    assert batch2["cached_reused"] == 1
    assert batch2["remaining_uncached"] == 0
    assert batch_sleeps == []

    # Pacing sleeps between consecutive live requests
    pace_sleeps: list[float] = []
    build_audio_assets(
        minimal_exp,
        output_dir=tmp_path / "pace_out",
        cache_dir=tmp_path / "pace_cache",
        mock_silence=False,
        api_key_file=key_file,
        model="dyn-tts-model",
        voice="dyn-voice",
        prompt_version="v1",
        delay_sec=0.5,
        sleep_fn=pace_sleeps.append,
    )
    assert pace_sleeps == [0.5]

    # Mark one cached metadata file as human_verified=True and confirm cache hit skips TTS call
    monkeypatch.setattr(
        build_audio_gemini,
        "generate_gemini_tts_audio",
        lambda *args, **kwargs: (
            attempts.__setitem__("count", attempts["count"] + 1) or (wav_bytes, "audio/wav")
        ),
    )
    k1 = compute_tts_cache_key(
        "Captain calling! Patrol Cat, go!",
        model="dyn-tts-model",
        voice="dyn-voice",
        prompt_version="v1",
        mock_silence=False,
    )
    meta_path = cache_dir / f"{k1}.json"
    meta_obj = json.loads(meta_path.read_text(encoding="utf-8"))
    meta_obj["human_verified"] = True
    meta_path.write_text(json.dumps(meta_obj), encoding="utf-8")

    manifest2 = build_audio_assets(
        minimal_exp,
        output_dir=tmp_path / "live_out_2",
        cache_dir=cache_dir,
        mock_silence=False,
        strict=True,
        api_key_file=key_file,
        model="dyn-tts-model",
        voice="dyn-voice",
        prompt_version="v1",
    )
    assert attempts["count"] == 2  # Cache hit: zero new TTS calls
    assert manifest2["files"]["aud_test_01"]["human_verified"] is True
    assert manifest2["files"]["aud_test_02"]["human_verified"] is False


def test_fetch_assets_zip_member_and_errors(tmp_path: Path) -> None:
    payload = b"fake-bpmf-ttf-bytes-for-zip-extraction"
    archive_path = tmp_path / "font_release.zip"
    with zipfile.ZipFile(archive_path, "w") as zf:
        zf.writestr("BpmfGenSenRounded-R.ttf", payload)
        zf.writestr("LICENSE.txt", b"OFL-1.1")

    expected_sha = compute_sha256(archive_path)
    assert expected_sha

    dest = tmp_path / "out" / "BpmfGenSenRounded-Regular.ttf"
    res = download_with_verify(
        archive_path.as_uri(),
        dest,
        zip_member="BpmfGenSenRounded-R.ttf",
    )
    assert res["status"] == "downloaded"
    assert dest.read_bytes() == payload
    assert not dest.with_name(f".{dest.name}.zip.tmp").exists()

    # SHA-256 match on cached file
    cached = download_with_verify(
        archive_path.as_uri(),
        dest,
        expected_sha256=res["sha256"],
        zip_member="BpmfGenSenRounded-R.ttf",
    )
    assert cached["status"] == "cached"

    # Missing zip member raises ValueError and cleans temp archive
    missing_dest = tmp_path / "out" / "missing.ttf"
    with pytest.raises(ValueError, match="not found in archive"):
        download_with_verify(
            archive_path.as_uri(),
            missing_dest,
            zip_member="DoesNotExist.ttf",
        )
    assert not missing_dest.exists()
    assert not missing_dest.with_name(f".{missing_dest.name}.zip.tmp").exists()

    # Path traversal member rejected before download
    with pytest.raises(ValueError, match="Unsafe zip_member"):
        download_with_verify(
            archive_path.as_uri(),
            missing_dest,
            zip_member="../evil.ttf",
        )

    # Dry-run via manifest preserves zip_member metadata
    manifest_file = tmp_path / "manifest.json"
    manifest_file.write_text(
        json.dumps(
            {
                "core_assets": {
                    "bpmf_font": {
                        "target_path": "fonts/font.ttf",
                        "url": archive_path.as_uri(),
                        "zip_member": "BpmfGenSenRounded-R.ttf",
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    dry = fetch_from_manifest(manifest_file, root_dir=tmp_path, dry_run=True)
    assert dry[0]["zip_member"] == "BpmfGenSenRounded-R.ttf"
    live = fetch_from_manifest(manifest_file, root_dir=tmp_path)
    assert live[0]["status"] == "downloaded"
    assert (tmp_path / "fonts" / "font.ttf").read_bytes() == payload


def test_v12_operators_fraction_four_way_and_world_asset_checks(tmp_path: Path) -> None:
    # 1. Explicit arithmetic for new V1.2.0 operators (no eval())
    assert compute_math_answer("m_to_cm", 2, 35) == 235
    assert compute_math_answer("missing_mul", 18, 3) == 6
    assert compute_math_answer("mul_add", 3, 4, 5) == 17
    assert compute_math_answer("mul_sub", 4, 5, 3) == 17
    assert compute_math_answer("div_rem", 17, 5) == 2

    with pytest.raises(ContentValidationError, match="m_to_cm bounds"):
        compute_math_answer("m_to_cm", 1, 100)
    with pytest.raises(ContentValidationError, match="missing_mul"):
        compute_math_answer("missing_mul", 19, 3)
    with pytest.raises(ContentValidationError, match="mul_add"):
        compute_math_answer("mul_add", 3, 4, 0)
    with pytest.raises(ContentValidationError, match="mul_sub"):
        compute_math_answer("mul_sub", 2, 3, 6)
    with pytest.raises(ContentValidationError, match="div_rem"):
        compute_math_answer("div_rem", 12, 4)

    # 2. Canonical signatures for new 2-op, 3-op, and fraction operators
    assert canonical_signature("m_to_cm", [3, 45]) == ("m_to_cm", [3, 45])
    assert canonical_signature("missing_mul", [24, 6]) == ("missing_mul", [24, 6])
    assert canonical_signature("div_rem", [14, 4]) == ("div_rem", [14, 4])
    assert canonical_signature("mul_add", [3, 5, 2]) == ("mul_add", [3, 5, 2])
    assert canonical_signature("mul_sub", [4, 6, 3]) == ("mul_sub", [4, 6, 3])
    assert canonical_signature("fraction_identify", [3, 4]) == ("fraction_identify", [3, 4])
    assert canonical_signature("fraction_compare", [1, 3, 4]) == (
        "fraction_compare",
        [1, 3, 4],
    )

    expanded = expand_and_validate_all(CONTENT_SRC, WORLD_DIR)

    # 3. 3-digit add/sub bounds <= 999
    for pool_id in ("pool_s21_01", "pool_s22_02", "pool_s23_02"):
        for var in expanded["pools"][pool_id]["variants"]:
            validate_math_variant(var)
            assert 0 <= int(var["payload"]["answer"]) <= 999

    # 4. Validate new operators in live v1.2.0 pools & negative 4-way checks
    for pool_id in ("pool_s34_01", "pool_s37_01", "pool_s38_01", "pool_s39_01", "pool_s43_01"):
        for var in expanded["pools"][pool_id]["variants"]:
            validate_math_variant(var)

    # Negative: missing_mul swapped operands in en_text rejected
    mm_var = copy.deepcopy(expanded["pools"]["pool_s37_01"]["variants"][0])
    ma, mb = mm_var["payload"]["operands"]
    bad_mm = copy.deepcopy(mm_var)
    bad_mm["payload"]["en_text"] = f"{mb} treats, {ma} in each group."
    with pytest.raises(ContentValidationError, match="4-way mismatch en_text"):
        validate_math_variant(bad_mm)

    # Negative: 3-operand mul_add mismatch in story_panels & zh_tw
    madd_var = copy.deepcopy(expanded["pools"]["pool_s38_01"]["variants"][0])
    bad_madd_panels = copy.deepcopy(madd_var)
    bad_madd_panels["story_panels"][2]["count"] = 99
    with pytest.raises(ContentValidationError, match="story_panels counts"):
        validate_math_variant(bad_madd_panels)

    bad_madd_zh = copy.deepcopy(madd_var)
    bad_madd_zh["payload"]["zh_tw"] = "先算1組1個再加1個"
    with pytest.raises(ContentValidationError, match="4-way mismatch zh_tw"):
        validate_math_variant(bad_madd_zh)

    # Negative: div_rem remainder mismatch
    rem_var = copy.deepcopy(expanded["pools"]["pool_s43_01"]["variants"][0])
    bad_rem = copy.deepcopy(rem_var)
    bad_rem["payload"]["visual_groups"] = [
        rem_var["payload"]["operands"][1],
        rem_var["payload"]["operands"][0],
    ]
    with pytest.raises(ContentValidationError, match="4-way mismatch visual_groups"):
        validate_math_variant(bad_rem)

    # 5. Fraction identify anti-spoiler & compare Mandarin "X分之Y" 4-way validation
    frac_id = copy.deepcopy(expanded["pools"]["pool_s46_01"]["variants"][0])
    validate_fraction_variant(frac_id)

    bad_frac_zh = copy.deepcopy(frac_id)
    bad_frac_zh["payload"]["zh_tw"] = "塗色佔了3分之1，這是多少？"
    with pytest.raises(ContentValidationError, match="must not reveal fraction answer"):
        validate_fraction_variant(bad_frac_zh)

    bad_frac_en = copy.deepcopy(frac_id)
    bad_frac_en["payload"]["en_text"] = "Eco Cat shades 1/3 of the pizza."
    with pytest.raises(ContentValidationError, match="must not reveal fraction answer"):
        validate_fraction_variant(bad_frac_en)

    frac_cmp = copy.deepcopy(expanded["pools"]["pool_s47_01"]["variants"][0])
    validate_fraction_variant(frac_cmp)

    bad_frac_cmp_zh = copy.deepcopy(frac_cmp)
    bad_frac_cmp_zh["payload"]["zh_tw"] = "比較4分之1和4分之3，哪一個比較大？"
    with pytest.raises(ContentValidationError, match="fraction 4-way mismatch"):
        validate_fraction_variant(bad_frac_cmp_zh)

    bad_frac_goal = copy.deepcopy(frac_cmp)
    bad_frac_goal["payload"]["compare_goal"] = (
        "smaller" if bad_frac_goal["payload"]["compare_goal"] == "bigger" else "bigger"
    )
    with pytest.raises(ContentValidationError, match="compare lock2_answer mismatch"):
        validate_fraction_variant(bad_frac_goal)

    # 6. Boss convergence negative test on Ch10 S50 boss
    bad_curr = copy.deepcopy(expanded["curriculum_graph"])
    s50 = next(s for s in bad_curr["stages"] if s["stage_id"] == "stg_math_boss_halfway_050")
    s50["slots"][3]["recharge_pool_ref"] = "pool_s46_01"  # fraction_v1 not allowed for recharge
    with pytest.raises(ContentValidationError, match="two_lock_math_v1"):
        validate_boss_convergence(bad_curr, expanded["pools"])

    # 7. World asset reference negative checks (missing item SVG & missing boss_id)
    tmp_world = tmp_path / "world_check"
    shutil.copytree(WORLD_DIR, tmp_world)
    (tmp_world / "assets" / "items" / "pizza.svg").unlink()
    with pytest.raises(ContentValidationError, match="missing item SVG"):
        validate_world_asset_references(expanded["curriculum_graph"], expanded["pools"], tmp_world)

    bad_stage_curr = copy.deepcopy(expanded["curriculum_graph"])
    bad_stage_curr["stages"][49]["boss_id"] = "boss_nonexistent_050"
    with pytest.raises(ContentValidationError, match="unknown boss_id"):
        validate_world_asset_references(bad_stage_curr, expanded["pools"], WORLD_DIR)


def test_build_audio_gcp_tts_auth_retry_and_cache(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    if shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None:
        pytest.skip("ffmpeg/ffprobe not installed")

    import base64
    import urllib.error

    wav_bytes = _make_wav_bytes(1.1)
    audio_b64 = base64.b64encode(wav_bytes).decode("ascii")

    class _FakeCreds:
        valid = True
        token = "fake-oauth-token"
        quota_project_id = "demo-quota-proj"

        def refresh(self, request: object) -> None:
            self.valid = True
            self.token = "fake-oauth-token"

    class _FakeResp:
        def __init__(self, payload: dict[str, object]) -> None:
            self._data = json.dumps(payload).encode("utf-8")

        def read(self) -> bytes:
            return self._data

        def __enter__(self) -> _FakeResp:
            return self

        def __exit__(self, *args: object) -> bool:
            return False

    seen_reqs: list[tuple[dict[str, str], dict[str, object]]] = []
    calls = {"count": 0}
    sleeps: list[float] = []

    def _urlopen_429_then_ok(req: object, timeout: int = 30) -> _FakeResp:
        headers = {k.lower(): v for k, v in req.header_items()}  # type: ignore[attr-defined]
        body = json.loads(req.data.decode("utf-8"))  # type: ignore[attr-defined]
        seen_reqs.append((headers, body))
        calls["count"] += 1
        if calls["count"] == 1:
            raise urllib.error.HTTPError(
                req.full_url,  # type: ignore[attr-defined]
                429,
                "Too Many Requests",
                hdrs=None,  # type: ignore[arg-type]
                fp=io.BytesIO(b"rate limit, retry-after: 3s"),
            )
        return _FakeResp({"audioContent": audio_b64})

    raw_out, mime = generate_gcp_tts_audio(
        "Captain calling! Patrol Cat, go!",
        voice="en-US-Chirp3-HD-Kore",
        locale="en-US",
        credentials=_FakeCreds(),
        sleep_fn=sleeps.append,
        urlopen_fn=_urlopen_429_then_ok,
    )
    assert raw_out == wav_bytes
    assert mime == "audio/wav"
    assert calls["count"] == 2
    assert sleeps == [3.0]
    req_headers, req_body = seen_reqs[0]
    assert req_headers["authorization"] == "Bearer fake-oauth-token"
    assert req_headers["x-goog-user-project"] == "demo-quota-proj"
    assert req_body["voice"] == {"languageCode": "en-US", "name": "en-US-Chirp3-HD-Kore"}
    assert req_body["audioConfig"] == {"audioEncoding": "LINEAR16", "sampleRateHertz": 24000}

    # HTTP 403 must fail fast without retrying/sleeping
    err_sleeps: list[float] = []

    def _urlopen_403(req: object, timeout: int = 30) -> _FakeResp:
        raise urllib.error.HTTPError(
            req.full_url,  # type: ignore[attr-defined]
            403,
            "Forbidden",
            hdrs=None,  # type: ignore[arg-type]
            fp=io.BytesIO(b"Cloud Text-to-Speech API has not been used"),
        )

    with pytest.raises(AudioBuildError, match="HTTP 403"):
        generate_gcp_tts_audio(
            "Hello!",
            voice="en-US-Neural2-F",
            credentials=_FakeCreds(),
            sleep_fn=err_sleeps.append,
            urlopen_fn=_urlopen_403,
        )
    assert err_sleeps == []

    # Engine & voice validation
    minimal_exp = {
        "pools": {},
        "mission_dispatch": {
            "b1": {
                "dispatch_cue": {
                    "audio": {"asset_id": "aud_gcp_01", "locale": "en-US", "duration_ms": 0},
                    "transcript": {"en": "Hello rescue team!"},
                },
                "victory_cue": {
                    "audio": {"asset_id": "aud_gcp_02", "locale": "en-US", "duration_ms": 0},
                    "transcript": {"en": "Great job!"},
                },
            }
        },
    }
    with pytest.raises(AudioBuildError, match="Unsupported TTS engine"):
        build_audio_assets(
            minimal_exp,
            output_dir=tmp_path / "bad_engine",
            cache_dir=tmp_path / "cache",
            mock_silence=False,
            tts_engine="unknown",
        )
    with pytest.raises(AudioBuildError, match="Voice name must be set"):
        build_audio_assets(
            minimal_exp,
            output_dir=tmp_path / "no_voice",
            cache_dir=tmp_path / "cache",
            mock_silence=False,
            tts_engine="gcp-tts",
            voice="",
        )

    # End-to-end cache miss -> transcode -> cache hit with distinct gcp-tts cache key
    k_gemini = compute_tts_cache_key(
        "Hello rescue team!", model="m1", voice="v1", prompt_version="v1"
    )
    k_gcp = compute_tts_cache_key(
        "Hello rescue team!", model="gcp-tts", voice="v1", prompt_version="v1"
    )
    assert k_gemini != k_gcp

    gen_calls = {"count": 0}
    monkeypatch.setattr(build_audio_gemini, "_load_gcp_credentials", lambda _p: _FakeCreds())
    monkeypatch.setattr(
        build_audio_gemini,
        "generate_gcp_tts_audio",
        lambda *args, **kwargs: (
            gen_calls.__setitem__("count", gen_calls["count"] + 1) or (wav_bytes, "audio/wav")
        ),
    )
    cache_dir = tmp_path / "gcp_cache"
    m1 = build_audio_assets(
        minimal_exp,
        output_dir=tmp_path / "gcp_out_1",
        cache_dir=cache_dir,
        mock_silence=False,
        tts_engine="gcp-tts",
        voice="en-US-Neural2-F",
        prompt_version="v1",
    )
    assert gen_calls["count"] == 2
    assert m1["generated_new"] == 2
    assert m1["cached_reused"] == 0

    m2 = build_audio_assets(
        minimal_exp,
        output_dir=tmp_path / "gcp_out_2",
        cache_dir=cache_dir,
        mock_silence=False,
        tts_engine="gcp-tts",
        voice="en-US-Neural2-F",
        prompt_version="v1",
    )
    assert gen_calls["count"] == 2
    assert m2["generated_new"] == 0
    assert m2["cached_reused"] == 2


def test_build_audio_voice_map_per_speaker(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    if shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None:
        pytest.skip("ffmpeg/ffprobe not installed")

    wav_bytes = _make_wav_bytes(1.1)
    voice_map_path = tmp_path / "voice_map.json"
    voice_map_path.write_text(
        json.dumps(
            {
                "default_voice": "en-US-Chirp3-HD-Kore",
                "speakers": {
                    "captain_milo": "en-US-Chirp3-HD-Charon",
                    "patrol_blue": "en-US-Chirp3-HD-Kore",
                    "eco_green": "en-US-Chirp3-HD-Enceladus",
                    "sky_pink": "en-US-Chirp3-HD-Leda",
                    "narrator": "en-US-Chirp3-HD-Kore",
                },
            }
        ),
        encoding="utf-8",
    )

    exp = {
        "pools": {
            "p1": {
                "interaction_type": "two_lock_math_v1",
                "variants": [
                    {
                        "variant_id": "v1",
                        "story_panels": [
                            {
                                "partner_id": "eco_green",
                                "cue": {
                                    "audio": {"asset_id": "aud_eco", "locale": "en-US"},
                                    "transcript": {"en": "Eco cat counts 3 apples."},
                                },
                            },
                            {
                                "partner_id": "sky_pink",
                                "cue": {
                                    "audio": {"asset_id": "aud_sky", "locale": "en-US"},
                                    "transcript": {"en": "Sky cat finds 2 stars."},
                                },
                            },
                            {
                                "partner_id": "eco_green",
                                "cue": {
                                    "audio": {"asset_id": "aud_shared", "locale": "en-US"},
                                    "transcript": {"en": "Count together!"},
                                },
                            },
                            {
                                "partner_id": "sky_pink",
                                "cue": {
                                    "audio": {"asset_id": "aud_shared", "locale": "en-US"},
                                    "transcript": {"en": "Count together!"},
                                },
                            },
                        ],
                    }
                ],
            }
        },
        "mission_dispatch": {
            "b1": {
                "partner_id": "patrol_blue",
                "dispatch_cue": {
                    "audio": {"asset_id": "aud_disp", "locale": "en-US", "duration_ms": 0},
                    "transcript": {"en": "Captain calling! Go!"},
                },
                "victory_cue": {
                    "audio": {"asset_id": "aud_vic", "locale": "en-US", "duration_ms": 0},
                    "transcript": {"en": "Mission clear!"},
                },
            }
        },
    }

    seen_voices: dict[str, str] = {}

    class _FakeCreds:
        valid = True
        token = "fake-tok"
        quota_project_id = None

    monkeypatch.setattr(build_audio_gemini, "_load_gcp_credentials", lambda _p: _FakeCreds())

    def _fake_gcp(en_text: str, *, voice: str, **kwargs: object) -> tuple[bytes, str]:
        seen_voices[en_text] = voice
        return wav_bytes, "audio/wav"

    monkeypatch.setattr(build_audio_gemini, "generate_gcp_tts_audio", _fake_gcp)

    manifest = build_audio_assets(
        exp,
        output_dir=tmp_path / "vm_out_1",
        cache_dir=tmp_path / "vm_cache",
        mock_silence=False,
        tts_engine="gcp-tts",
        voice_map_file=voice_map_path,
    )
    assert seen_voices["Captain calling! Go!"] == "en-US-Chirp3-HD-Charon"
    assert seen_voices["Mission clear!"] == "en-US-Chirp3-HD-Kore"
    assert seen_voices["Eco cat counts 3 apples."] == "en-US-Chirp3-HD-Enceladus"
    assert seen_voices["Sky cat finds 2 stars."] == "en-US-Chirp3-HD-Leda"
    # Shared across male (eco_green) + female (sky_pink) -> neutral narrator/default
    assert seen_voices["Count together!"] == "en-US-Chirp3-HD-Kore"
    assert manifest["files"]["aud_shared"]["speaker_id"] == "narrator"
    assert manifest["files"]["aud_eco"]["voice"] == "en-US-Chirp3-HD-Enceladus"

    # Re-run hits 100% cache
    seen_voices.clear()
    m2 = build_audio_assets(
        exp,
        output_dir=tmp_path / "vm_out_2",
        cache_dir=tmp_path / "vm_cache",
        mock_silence=False,
        tts_engine="gcp-tts",
        voice_map_file=voice_map_path,
    )
    assert seen_voices == {}
    assert m2["cached_reused"] == 5

    # Missing / invalid voice map file errors clearly
    with pytest.raises(AudioBuildError, match="does not exist"):
        build_audio_assets(
            exp,
            output_dir=tmp_path / "vm_missing",
            cache_dir=tmp_path / "vm_cache",
            mock_silence=False,
            tts_engine="gcp-tts",
            voice_map_file=tmp_path / "missing_vm.json",
        )
    bad_vm = tmp_path / "bad_vm.json"
    bad_vm.write_text('{"speakers": "not-a-dict"}', encoding="utf-8")
    with pytest.raises(AudioBuildError, match="must be an object"):
        build_audio_assets(
            exp,
            output_dir=tmp_path / "vm_bad",
            cache_dir=tmp_path / "vm_cache",
            mock_silence=False,
            tts_engine="gcp-tts",
            voice_map_file=bad_vm,
        )


def test_v15_english_quest_validation_wishlist_animals_and_typo_regressions() -> None:
    expanded = expand_and_validate_all(CONTENT_SRC, WORLD_DIR)
    expected_animals = {
        "eagle",
        "panda",
        "sheep",
        "polar_bear",
        "penguin",
        "taiwan_black_bear",
        "reindeer",
    }

    # All 7 wish-list animal SVGs exist and appear in Stage 1 & Stage 7 rescue stories
    items_dir = WORLD_DIR / "assets" / "items"
    for animal in expected_animals:
        assert (items_dir / f"{animal}.svg").is_file(), f"Missing {animal}.svg"

    p1_targets = {
        v["payload"]["target_item_id"]
        for v in expanded["pools"]["pool_eng_01_01"]["variants"]
    }
    p7_targets = {
        v["payload"]["target_item_id"]
        for v in expanded["pools"]["pool_eng_07_02"]["variants"]
    }
    assert expected_animals.issubset(p1_targets)
    assert expected_animals.issubset(p7_targets)

    # Every english_quest_v1 pool has >= 6 valid variants
    eng_pools = [
        p for p in expanded["pools"].values() if p["interaction_type"] == "english_quest_v1"
    ]
    assert len(eng_pools) == 40
    for pool in eng_pools:
        validate_english_quest_pool(pool["pool_id"], pool["variants"], min_k=6)

    # Negative: phonics anti-spoiler blocks revealing the starting letter
    bad_phonics = copy.deepcopy(expanded["pools"]["pool_eng_01_02"]["variants"])
    bad_phonics[0]["payload"]["prompt_cue"]["transcript"]["en"] = "E is for eagle!"
    with pytest.raises(ContentValidationError, match="must not reveal answer letter"):
        validate_english_quest_pool("pool_eng_01_02", bad_phonics, min_k=6)

    # Negative: duplicate option icon_item_id rejected for listen_picture
    bad_listen = copy.deepcopy(expanded["pools"]["pool_eng_01_01"]["variants"])
    bad_listen[0]["payload"]["options"][1]["icon_item_id"] = (
        bad_listen[0]["payload"]["options"][0]["icon_item_id"]
    )
    with pytest.raises(ContentValidationError, match="unique icon_item_id required"):
        validate_english_quest_pool("pool_eng_01_01", bad_listen, min_k=6)

    # Regression: fixed typos in Ch11-Ch20 ethics, math templates & mission_dispatch stay gone
    banned_typos = [
        "要要幾組",
        "本書本",
        "瓶水瓶",
        "一起來一起幫忙",
        "處聽",
        "整聽",
        "回算",
        "真神",
        "學律",
        "起起啦",
        "六六八九",
        "合合兩步驟",
        "Shaun",
    ]
    for path in list((CONTENT_SRC / "templates").glob("*.json")) + [
        WORLD_DIR / "mission_dispatch.json"
    ]:
        txt = path.read_text(encoding="utf-8")
        for typo in banned_typos:
            assert typo not in txt, f"Found regressed typo {typo!r} in {path.name}"

    # Verify 7th squad member Red Panda (小貓熊) registration, SVG asset & Day-1 dispatch
    chars = json.loads((WORLD_DIR / "characters.json").read_text(encoding="utf-8"))
    assert "red_panda" in chars
    assert chars["red_panda"]["display_name"] == "小貓熊"
    assert chars["red_panda"]["asset_path"] == "characters/red_panda.svg"
    rp_svg = WORLD_DIR / "assets" / "characters" / "red_panda.svg"
    assert rp_svg.is_file()
    assert "<svg" in rp_svg.read_text(encoding="utf-8")
    dispatch = json.loads((WORLD_DIR / "mission_dispatch.json").read_text(encoding="utf-8"))
    assert dispatch["beat_eng_01"]["partner_id"] == "red_panda"
    assert dispatch["beat_eng_07"]["partner_id"] == "red_panda"


def test_v16_chinese_quest_validation_all_four_modes_and_tiers() -> None:
    """Validate V1.6.0 chinese_quest_v1 pools, all 4 modes, 4 difficulty tiers & negatives."""
    from tools.expand_and_validate import validate_chinese_quest_pool

    expanded = expand_and_validate_all(CONTENT_SRC, WORLD_DIR)
    stages = expanded["curriculum_graph"]["stages"]
    zh_stages = [s for s in stages if s.get("stage_track") == "chinese_quest"]
    assert len(zh_stages) == 20
    assert [int(s["order"]) for s in zh_stages] == list(range(301, 321))
    assert zh_stages[0]["stage_id"] == "stg_zh_01"
    assert zh_stages[0]["unlock_after_stage_id"] is None

    modes_seen: set[str] = set()
    tiers_seen: set[int] = set()
    total_variants = 0
    for ch_idx in range(1, 21):
        assert f"beat_zh_{ch_idx:02d}" in expanded["mission_dispatch"]
        for slot_idx in (1, 2):
            pid = f"pool_zh_{ch_idx:02d}_{slot_idx:02d}"
            pool = expanded["pools"][pid]
            assert pool["interaction_type"] == "chinese_quest_v1"
            assert len(pool["variants"]) >= 6
            total_variants += len(pool["variants"])
            for v in pool["variants"]:
                modes_seen.add(v["payload"]["mode"])
                tiers_seen.add(int(v["payload"]["difficulty_tier"]))
    assert total_variants >= 240
    assert modes_seen == {"block_build", "order_blocks", "condition_pick", "body_action"}
    assert tiers_seen == {1, 2, 3, 4}

    # Day-1 stg_zh_01 includes all 7 wish-list animals
    wishlist = {"eagle", "panda", "sheep", "polar_bear", "penguin", "taiwan_black_bear", "reindeer"}
    z1_items = {
        v["payload"]["blocks"][0]["icon_item_id"]
        for v in expanded["pools"]["pool_zh_01_01"]["variants"]
    }
    assert wishlist.issubset(z1_items)

    # Negative: block_build placement colliding with anchor rejected
    bad_block = copy.deepcopy(expanded["pools"]["pool_zh_01_01"]["variants"])
    ab = bad_block[0]["payload"]["anchor_blocks"][0]
    bid = bad_block[0]["payload"]["blocks"][0]["block_id"]
    bad_block[0]["payload"]["expected_placements"][bid] = [ab["row"], ab["col"]]
    with pytest.raises(ContentValidationError, match="collides"):
        validate_chinese_quest_pool("pool_zh_01_01", bad_block, min_k=6)

    # Negative: body_action missing expected_action in options rejected
    bad_action = copy.deepcopy(expanded["pools"]["pool_zh_04_01"]["variants"])
    bad_action[0]["payload"]["expected_action"] = "closed_fist"
    with pytest.raises(ContentValidationError, match="expected_action"):
        validate_chinese_quest_pool("pool_zh_04_01", bad_action, min_k=6)


def test_font_audit_includes_micro_comic_payload_panels_and_no_option_duplicates(
    tmp_path: Path,
) -> None:
    """get_font_audit_data includes micro_comic payload.panels and visits options once."""
    from app.config import Settings
    from app.services.content_loader import ContentLoader
    from app.services.parent_service import get_font_audit_data
    from tests.conftest import build_test_pack_and_world

    build_test_pack_and_world(tmp_path, version="v1.0.0")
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
    loader = ContentLoader(settings)
    loader.reload()

    # Inject distinct IVS markers in micro_comic_v1 payload.panels and options
    eco_pool = loader.active_pack.pools_by_id["pool_eco"]
    eco_var = eco_pool.variants[0]
    eco_var["payload"]["panels"] = [
        {
            "partner_id": "eco_green",
            "item_id": "leaf",
            "count": 1,
            "cue": {
                "cue_role": "narration",
                "audio": {
                    "asset_id": "aud_eco_panel_custom",
                    "locale": "en-US",
                    "duration_ms": 500,
                },
                "transcript": {
                    "en": "Eco Cat picks up a bottle.",
                    "zh_tw": {"plain": "小貓撿起空瓶子", "ivs": "小貓撿起空瓶子"},
                },
                "zh_display_mode": "ivs_required",
            },
        }
    ]
    eco_var["payload"]["options"] = [
        {
            "option_id": "opt_recycle",
            "label_zh": "放進資源回收箱",
            "label_ivs": "放進資源回收箱",
        },
        {
            "option_id": "opt_trash",
            "label_zh": "隨手丟在草地上",
            "label_ivs": "隨手丟在草地上",
        },
    ]

    audit = get_font_audit_data(loader)
    strings = audit["strings"]

    # (a) payload.panels[].cue MUST be included
    payload_panel_entries = [s for s in strings if s["source"] == "v_eco_01:payload_panel_0"]
    assert len(payload_panel_entries) == 1
    assert payload_panel_entries[0]["ivs"] == "小貓撿起空瓶子"

    # (b) payload.options MUST NOT be double-iterated
    opt_sources = [s["source"] for s in strings if s["source"].startswith("v_eco_01:opt_")]
    assert opt_sources == ["v_eco_01:opt_0", "v_eco_01:opt_1"]


def test_pack_walker_and_public_world_registry_helpers(tmp_path: Path) -> None:
    """Verify pack_walker wrapper/exemption rules and public world SHA-8 skipping local/."""
    from app.services.content_loader import (
        build_public_world_manifest,
        compute_world_assets_sha8,
    )
    from app.services.pack_walker import (
        collect_cue_asset_and_variant_ids,
        iter_pack_ivs_texts,
    )

    # 1. iter_pack_ivs_texts unwraps {"schema_version", "cues"} and keeps exemptions
    expanded = {
        "curriculum_graph": {
            "chapters": [{"chapter_index": 1, "title_zh": "第1章", "title_ivs": "第1章"}],
            "stages": [
                {
                    "stage_id": "stg_1",
                    "order": 1,
                    "title_zh": "關卡標題一二",
                    "title_ivs": "關卡標題一二",
                    "slots": [],
                }
            ],
        },
        "pools": {
            "pool_zh": {
                "interaction_type": "chinese_quest_v1",
                "variants": [
                    {
                        "variant_id": "v_zh_1",
                        "story_panels": [],
                        "payload": {
                            "story_lines_zh": ["故事第一行六字"],
                            "story_lines_ivs": ["故事第一行六字"],
                            "evidence_zh": "證據",
                            "evidence_ivs": "證據",
                            "blocks": [{"label_zh": "方塊", "label_ivs": "方塊"}],
                            "anchor_blocks": [{"label_zh": "錨點", "label_ivs": "錨點"}],
                            "action_options": [{"label_zh": "點頭", "label_ivs": "點頭"}],
                        },
                    }
                ],
            }
        },
        "rule_feedback_catalog": {
            "schema_version": "1.0",
            "cues": {
                "RULE_BIG_ON_SMALL": {
                    "rule_id": "RULE_BIG_ON_SMALL",
                    "cue": {
                        "transcript": {
                            "zh_tw": {"plain": "大的不能放上面", "ivs": "大的不能放上面"}
                        },
                    },
                }
            },
        },
    }
    refs = list(iter_pack_ivs_texts(expanded))
    by_ctx = {r.context: r for r in refs}
    assert by_ctx["curriculum.chapter_1.title_ivs"].enforce_len is False
    assert by_ctx["curriculum.stg_1.title_ivs"].enforce_len is True
    assert by_ctx["pool_zh.v_zh_1.evidence_ivs"].enforce_len is False
    assert by_ctx["pool_zh.v_zh_1.blocks[0]"].enforce_len is False
    assert by_ctx["pool_zh.v_zh_1.anchor_blocks[0]"].enforce_len is False
    assert by_ctx["pool_zh.v_zh_1.action_options[0]"].enforce_len is False
    assert "rule_feedback_catalog.RULE_BIG_ON_SMALL" in by_ctx

    # 2. collect_cue_asset_and_variant_ids collects variant_id across ALL interaction types
    aids: set[str] = set()
    vids: set[str] = set()
    collect_cue_asset_and_variant_ids(
        {
            "pool_id": "p1",
            "interaction_type": "two_lock_math_v1",
            "variants": [{"variant_id": "v_math_1", "story_panels": []}],
        },
        aids,
        vids,
    )
    assert vids == {"v_math_1"}

    # 3. compute_world_assets_sha8(..., include_local=False) ignores local/ under world_dir
    world_dir = tmp_path / "world"
    (world_dir / "assets").mkdir(parents=True)
    (world_dir / "local").mkdir(parents=True)
    (world_dir / "characters.json").write_text(
        json.dumps({"c1": {"character_id": "c1", "role_callsign": "Hero"}}),
        encoding="utf-8",
    )
    sha_before = compute_world_assets_sha8(world_dir, include_local=False)
    (world_dir / "local" / "names.json").write_text(
        json.dumps({"hq_name": "Secret"}),
        encoding="utf-8",
    )
    sha_after = compute_world_assets_sha8(world_dir, include_local=False)
    assert sha_before == sha_after
    wm = build_public_world_manifest(world_dir)
    assert wm["world_assets_sha8"] == sha_before
    assert wm["characters"]["c1"]["display_name_en"] == "Hero"


def test_media_controller_extract_cues_single_owner_and_chapter_defaults_purity() -> None:
    """Verify JS extractCuesFromStageData and Node-safe chapter_defaults.js."""
    media_url = (REPO_ROOT / "web" / "js" / "media_controller.js").as_uri()
    chapters_url = (REPO_ROOT / "web" / "js" / "chapter_defaults.js").as_uri()
    harness = f"""
import assert from "node:assert/strict";
const {{ extractCuesFromStageData }} = await import({json.dumps(media_url)});
const {{
  DEFAULT_CHAPTER_TITLES,
  DEFAULT_CHAPTER_TITLES_EN,
}} = await import({json.dumps(chapters_url)});

assert.equal(Object.keys(DEFAULT_CHAPTER_TITLES).length, 10);
assert.equal(Object.keys(DEFAULT_CHAPTER_TITLES_EN).length, 10);

const extracted = extractCuesFromStageData({{
  stage_id: "stg_logic_01",
  dispatch_beat: {{
    dispatch_cue: {{ audio: {{ asset_id: "aud_disp" }} }},
    victory_cue: {{ audio: {{ asset_id: "aud_vic" }} }},
  }},
  variant: {{
    variant_id: "v_zh_1",
    interaction_type: "chinese_quest_v1",
    story_panels: [{{ cue: {{ audio: {{ asset_id: "aud_sp" }} }} }}],
    payload: {{
      panels: [{{ cue: {{ audio: {{ asset_id: "aud_pp" }} }} }}],
      prompt_cue: {{ audio: {{ asset_id: "aud_pr" }} }},
      closure_cue: {{ audio: {{ asset_id: "aud_cl" }} }},
      onboarding_cues: [{{ audio: {{ asset_id: "aud_ob" }} }}],
      rule_check_templates: [{{ prompt_cue: {{ audio: {{ asset_id: "aud_rc" }} }} }}],
    }},
  }},
  rule_feedback_catalog: {{
    RULE_X: {{ cue: {{ audio: {{ asset_id: "aud_cat" }} }} }},
  }},
}});

assert.deepEqual(extracted.assetIds, [
  "aud_disp",
  "aud_vic",
  "aud_sp",
  "aud_pp",
  "aud_pr",
  "aud_cl",
  "aud_ob",
  "aud_rc",
  "aud_cat",
]);
assert.ok(extracted.zhKeys.includes("zh_story_v_zh_1"));
assert.ok(extracted.zhKeys.includes("zh_evidence_v_zh_1"));
console.log(JSON.stringify({{ ok: true }}));
"""
    proc = subprocess.run(
        ["node", "--input-type=module", "-e", harness],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=True,
    )
    assert json.loads(proc.stdout.strip())["ok"] is True

