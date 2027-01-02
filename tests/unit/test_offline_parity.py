"""Cross-language parity tests: Python backend services vs pure-JS offline engines."""

from __future__ import annotations

import copy
import hashlib
import json
import subprocess
from pathlib import Path
from typing import Any

from app.config import Settings
from app.db.connection import init_databases
from app.db.seed import seed_database
from app.schemas import (
    EncounterAttemptRequest,
    OutfitSaveRequest,
    ProfileCreateRequest,
    ProfileUpdateRequest,
    SecretBasePlacedItem,
    SecretBaseUpdateRequest,
)
from app.services import (
    encounter_service,
    profile_service,
    puzzle_engine,
    reward_service,
    telemetry_service,
)
from app.services.content_loader import ContentLoader
from app.services.quota_service import enter_gear_locker

REPO_ROOT = Path(__file__).resolve().parents[2]
OFFLINE_DIR = REPO_ROOT / "web" / "js" / "offline"


def _run_node_json(script_body: str) -> Any:
    """Execute an ES module script in Node.js and parse its last JSON stdout line."""
    proc = subprocess.run(
        ["node", "--input-type=module", "-e", script_body],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert proc.returncode == 0, (
        f"Node parity script failed (rc={proc.returncode}):\n"
        f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    )
    lines = [ln for ln in proc.stdout.strip().splitlines() if ln.strip()]
    return json.loads(lines[-1])


def _py_step_to_dict(res: puzzle_engine.PuzzleStepResult) -> dict[str, Any]:
    return {
        "step_status": res.step_status,
        "is_correct": res.is_correct,
        "board_state": res.board_state,
        "board_step_seq": res.board_step_seq,
        "puzzle_state": res.puzzle_state,
        "violated_rule_id": res.violated_rule_id,
        "conflict_targets": res.conflict_targets,
        "rule_explanation_cue": res.rule_explanation_cue,
        "rule_check_prompt": res.rule_check_prompt,
        "hint_spec": res.hint_spec,
        "board_solvable": res.board_solvable,
        "scaffold_level": res.scaffold_level,
        "slot_score": res.slot_score,
    }


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _make_cue(text_en: str, plain_zh: str, asset_id: str = "aud_test") -> dict[str, Any]:
    return {
        "cue_role": "prompt",
        "audio": {"asset_id": asset_id, "locale": "en-US", "duration_ms": 500},
        "transcript": {
            "en": text_en,
            "zh_tw": {"plain": plain_zh, "ivs": plain_zh},
        },
        "zh_display_mode": "ivs_required",
    }


def _make_math_variant(variant_id: str, pool_id: str, a: int, b: int) -> dict[str, Any]:
    ans = a + b
    return {
        "variant_id": variant_id,
        "pool_id": pool_id,
        "active": True,
        "canonical_signature": ["add", sorted([a, b])],
        "layout_frame": "ten_frame_merge_v1",
        "story_panels": [
            {
                "partner_id": "patrol_blue",
                "item_id": "treat",
                "count": a,
                "cue": _make_cue(f"{a} treats.", f"有{a}個餅乾"),
            }
        ],
        "payload": {
            "op": "add",
            "operands": [a, b],
            "answer": ans,
            "lock1_options": ["add", "sub"],
            "lock1_answer": "add",
            "lock2_options": [ans, ans + 1, ans + 2, max(0, ans - 1)],
            "lock2_answer": ans,
            "visual_groups": [a, b],
            "en_text": f"{a} and {b} treats.",
            "zh_tw": "一共有幾個？",
        },
    }


def _make_clock_variant(variant_id: str, pool_id: str, hour: int, minute: int) -> dict[str, Any]:
    return {
        "variant_id": variant_id,
        "pool_id": pool_id,
        "active": True,
        "canonical_signature": ["clock", [hour, minute]],
        "layout_frame": "clock_face_v1",
        "story_panels": [],
        "payload": {
            "op": "clock_read",
            "hour": hour,
            "minute": minute,
            "elapsed_minutes": 0,
            "target_hour": hour,
            "target_minute": minute,
            "lock1_options": [hour, (hour % 12) + 1],
            "lock1_answer": hour,
            "lock2_options": [minute, (minute + 15) % 60, (minute + 30) % 60],
            "lock2_answer": minute,
            "visual_groups": [hour, minute],
            "en_text": "What time is it?",
            "zh_tw": "現在幾點幾分？",
        },
    }


def _make_fraction_variant(variant_id: str, pool_id: str, num: int, den: int) -> dict[str, Any]:
    frac = f"{num}/{den}"
    return {
        "variant_id": variant_id,
        "pool_id": pool_id,
        "active": True,
        "canonical_signature": ["frac", [num, den]],
        "layout_frame": "fraction_pie_v1",
        "story_panels": [],
        "payload": {
            "op": "fraction_identify",
            "mode": "identify",
            "numerator": num,
            "denominator": den,
            "lock1_options": ["equal_parts", "unequal"],
            "lock1_answer": "equal_parts",
            "lock2_options": [frac, f"1/{den + 1}", f"{den}/{den}"],
            "lock2_answer": frac,
            "visual_groups": [num, den],
            "en_text": "Pick the fraction.",
            "zh_tw": "這是幾分之幾？",
        },
    }


def _make_hanoi_variant(
    variant_id: str = "v_hanoi_2",
    pool_id: str = "pool_hanoi",
    disk_count: int = 2,
) -> dict[str, Any]:
    pegs = [list(range(disk_count, 0, -1)), [], []]
    milestones = (
        [
            {"id": 1, "kind": "goal_prefix", "disks": [4]},
            {"id": 2, "kind": "goal_prefix", "disks": [4, 3]},
        ]
        if disk_count == 4
        else []
    )
    return {
        "variant_id": variant_id,
        "pool_id": pool_id,
        "active": True,
        "interaction_type": "tower_hanoi_v1",
        "payload": {
            "disk_count": disk_count,
            "start_peg": 0,
            "goal_peg": 2,
            "initial_pegs": pegs,
            "optimal_steps": (1 << disk_count) - 1,
            "milestone_thresholds": milestones,
            "rule_badge_ids": ["badge_big_on_small", "badge_top_only"],
            "rule_check_templates": [
                {
                    "check_id": "chk_big_on_small",
                    "rule_id": "RULE_BIG_ON_SMALL",
                    "prompt_cue": puzzle_engine.DEFAULT_RULE_FEEDBACK_CATALOG[
                        "RULE_BIG_ON_SMALL"
                    ]["cue"],
                    "options": [
                        {"option_id": "opt_ok", "is_correct": True},
                        {"option_id": "opt_bad", "is_correct": False},
                    ],
                }
            ],
            "onboarding_cues": [],
        },
    }


def _make_rule_grid_variant(
    variant_id: str = "v_grid3",
    pool_id: str = "pool_grid3",
) -> dict[str, Any]:
    return {
        "variant_id": variant_id,
        "pool_id": pool_id,
        "active": True,
        "interaction_type": "rule_grid_v1",
        "payload": {
            "grid_size": 3,
            "subgrid_shape": None,
            "focus_mode": "none",
            "symbol_set": ["fish", "apple", "star"],
            "given_cells": [
                {"row": 0, "col": 0, "symbol": "fish"},
                {"row": 0, "col": 1, "symbol": "apple"},
                {"row": 1, "col": 0, "symbol": "apple"},
            ],
            "blocked_cells": [{"row": 1, "col": 1}],
            "solution_grid": [
                ["fish", "apple", "star"],
                ["apple", None, "fish"],
                ["star", "fish", "apple"],
            ],
            "optimal_steps": 5,
            "rule_badge_ids": ["badge_row_dup", "badge_col_dup"],
            "rule_check_templates": [],
            "onboarding_cues": [],
        },
    }


def _make_rule_grid4_variant() -> dict[str, Any]:
    return {
        "variant_id": "v_grid4",
        "pool_id": "pool_grid4",
        "active": True,
        "interaction_type": "rule_grid_v1",
        "payload": {
            "grid_size": 4,
            "subgrid_shape": [2, 2],
            "focus_mode": "none",
            "symbol_set": ["A", "B", "C", "D"],
            "given_cells": [
                {"row": 0, "col": 0, "symbol": "A"},
                {"row": 0, "col": 1, "symbol": "B"},
                {"row": 1, "col": 0, "symbol": "C"},
            ],
            "blocked_cells": [],
            "solution_grid": [
                ["A", "B", "C", "D"],
                ["C", "D", "A", "B"],
                ["B", "A", "D", "C"],
                ["D", "C", "B", "A"],
            ],
            "optimal_steps": 13,
            "rule_badge_ids": ["badge_box_dup"],
            "rule_check_templates": [],
            "onboarding_cues": [],
        },
    }


def _make_math_path_variant(
    variant_id: str = "v_mpath",
    pool_id: str = "pool_mpath",
) -> dict[str, Any]:
    return {
        "variant_id": variant_id,
        "pool_id": pool_id,
        "active": True,
        "interaction_type": "math_path_v1",
        "payload": {
            "start_value": 4,
            "boss_target": 14,
            "layers": [
                [
                    {"node_id": "L1_mul3", "op": "mul", "operand": 3, "label": "×3"},
                    {"node_id": "L1_add1", "op": "add", "operand": 1, "label": "+1"},
                ],
                [
                    {"node_id": "L2_add4", "op": "add", "operand": 4, "label": "+4"},
                    {"node_id": "L2_div2", "op": "div", "operand": 2, "label": "÷2"},
                ],
            ],
            "optimal_steps": 2,
            "rule_badge_ids": ["badge_top_only"],
            "rule_check_templates": [],
            "onboarding_cues": [],
        },
    }


def _build_all9_pack_and_world(
    root: Path, version: str = "v1.0.0"
) -> tuple[Settings, ContentLoader]:
    """Create a complete pack with all 4 tracks, all 9 interaction types, and reward parts."""
    pack_dir = root / "content_packs" / version
    (pack_dir / "pools").mkdir(parents=True, exist_ok=True)
    (pack_dir / "audio").mkdir(parents=True, exist_ok=True)

    font_bytes = b"wOF2" + b"\x00" * 32
    font_name = "bpmf_subset.12345678.woff2"
    (pack_dir / font_name).write_bytes(font_bytes)

    audio_rel = "audio/aud_test.12345678.m4a"
    audio_bytes = b"FTYP_M4A_TEST"
    (pack_dir / audio_rel).write_bytes(audio_bytes)

    audio_manifest = {
        "schema_version": "1.0",
        "files": {
            "aud_test": {
                "file": audio_rel,
                "sha256": _sha256_bytes(audio_bytes),
                "duration_ms": 500,
                "locale": "en-US",
                "text": "Go!",
                "human_verified": True,
            }
        },
        "zh_files": {},
    }

    pools: dict[str, dict[str, Any]] = {
        "pool_math_a": {
            "pool_id": "pool_math_a",
            "interaction_type": "two_lock_math_v1",
            "concept_id": "add10",
            "variants": [
                _make_math_variant("v_m_1", "pool_math_a", 2, 3),
                _make_math_variant("v_m_2", "pool_math_a", 4, 1),
                _make_math_variant("v_m_3", "pool_math_a", 3, 5),
                _make_math_variant("v_m_4", "pool_math_a", 1, 6),
                _make_math_variant("v_m_5", "pool_math_a", 5, 2),
                _make_math_variant("v_m_6", "pool_math_a", 6, 3),
            ],
        },
        "pool_recharge": {
            "pool_id": "pool_recharge",
            "interaction_type": "two_lock_math_v1",
            "concept_id": "add5",
            "variants": [
                _make_math_variant("v_rec_1", "pool_recharge", 1, 2),
                _make_math_variant("v_rec_2", "pool_recharge", 2, 2),
            ],
        },
        "pool_clock": {
            "pool_id": "pool_clock",
            "interaction_type": "clock_face_v1",
            "concept_id": "clock_read",
            "variants": [
                _make_clock_variant("v_clk_1", "pool_clock", 3, 30),
                _make_clock_variant("v_clk_2", "pool_clock", 6, 0),
            ],
        },
        "pool_frac": {
            "pool_id": "pool_frac",
            "interaction_type": "fraction_v1",
            "concept_id": "frac_id",
            "variants": [
                _make_fraction_variant("v_fr_1", "pool_frac", 1, 2),
                _make_fraction_variant("v_fr_2", "pool_frac", 3, 4),
            ],
        },
        "pool_comic": {
            "pool_id": "pool_comic",
            "interaction_type": "micro_comic_v1",
            "concept_id": "eco",
            "variants": [
                {
                    "variant_id": "v_ec_1",
                    "pool_id": "pool_comic",
                    "active": True,
                    "story_panels": [],
                    "payload": {
                        "panels": [],
                        "question_cue": _make_cue("Pick eco!", "選環保"),
                        "options": [{"option_id": "eco_yes"}, {"option_id": "eco_no"}],
                        "correct_option_id": "eco_yes",
                        "closure_cue": _make_cue("Good!", "好棒"),
                    },
                }
            ],
        },
        "pool_eng": {
            "pool_id": "pool_eng",
            "interaction_type": "english_quest_v1",
            "concept_id": "eng_1",
            "variants": [
                {
                    "variant_id": "v_eng_1",
                    "pool_id": "pool_eng",
                    "active": True,
                    "canonical_signature": ["eng", ["cat"]],
                    "story_panels": [],
                    "payload": {
                        "mode": "listen_picture",
                        "target_en": "cat",
                        "prompt_cue": _make_cue("cat", "貓咪"),
                        "options": [
                            {"option_id": "opt_cat", "label_en": "cat"},
                            {"option_id": "opt_dog", "label_en": "dog"},
                        ],
                        "correct_option_id": "opt_cat",
                        "closure_cue": _make_cue("cat!", "是貓咪"),
                    },
                }
            ],
        },
        "pool_zh": {
            "pool_id": "pool_zh",
            "interaction_type": "chinese_quest_v1",
            "concept_id": "zh_1",
            "variants": [
                {
                    "variant_id": "v_zh_body",
                    "pool_id": "pool_zh",
                    "active": True,
                    "canonical_signature": ["zh_body", ["nod_yes"]],
                    "story_panels": [],
                    "payload": {
                        "mode": "body_action",
                        "difficulty_tier": 1,
                        "story_lines_zh": ["點頭答應"],
                        "story_lines_ivs": ["點頭答應"],
                        "question_zh": "要做哪個動作？",
                        "question_ivs": "要做哪個動作？",
                        "prompt_cue": _make_cue("Nod yes", "點點頭"),
                        "closure_cue": _make_cue("Great", "太棒了"),
                        "expected_action": "nod_yes",
                        "action_options": [
                            {"action_code": "nod_yes", "label_zh": "點頭", "label_ivs": "點頭"},
                            {"action_code": "shake_no", "label_zh": "搖頭", "label_ivs": "搖頭"},
                        ],
                    },
                }
            ],
        },
        "pool_hanoi": {
            "pool_id": "pool_hanoi",
            "interaction_type": "tower_hanoi_v1",
            "concept_id": "hanoi_2",
            "variants": [_make_hanoi_variant("v_hanoi_2", "pool_hanoi", 2)],
        },
        "pool_grid3": {
            "pool_id": "pool_grid3",
            "interaction_type": "rule_grid_v1",
            "concept_id": "grid_3",
            "variants": [_make_rule_grid_variant("v_grid3", "pool_grid3")],
        },
        "pool_mpath": {
            "pool_id": "pool_mpath",
            "interaction_type": "math_path_v1",
            "concept_id": "mpath_2",
            "variants": [_make_math_path_variant("v_mpath", "pool_mpath")],
        },
    }

    curriculum = {
        "schema_version": "1.0",
        "chapters": [
            {"chapter_index": 1, "title_zh": "第 1 章", "title_ivs": "第1章", "biome_id": "b1"},
        ],
        "stages": [
            {
                "stage_id": "stg_core_boss",
                "order": 1,
                "chapter": 1,
                "stage_track": "core",
                "title_zh": "核心關卡",
                "title_ivs": "核心關卡",
                "biome_id": "b1",
                "dispatch_beat_id": "beat_1",
                "unlock_after_stage_id": None,
                "reward_part_ids": ["badge_rookie"],
                "slots": [
                    {
                        "slot_id": "sl_math_drill",
                        "stage_id": "stg_core_boss",
                        "slot_kind": "drill",
                        "subject_id": "math",
                        "concept_id": "add10",
                        "interaction_type": "two_lock_math_v1",
                        "pool_ref": "pool_math_a",
                        "recharge_pool_ref": None,
                        "boss_damage_weight": 0,
                    },
                    {
                        "slot_id": "sl_boss_armor",
                        "stage_id": "stg_core_boss",
                        "slot_kind": "boss_armor",
                        "subject_id": "math",
                        "concept_id": "add10",
                        "interaction_type": "two_lock_math_v1",
                        "pool_ref": "pool_math_a",
                        "recharge_pool_ref": "pool_recharge",
                        "boss_damage_weight": 1,
                    },
                ],
            },
            {
                "stage_id": "stg_core_variety",
                "order": 2,
                "chapter": 1,
                "stage_track": "core",
                "title_zh": "時鐘分數生態",
                "title_ivs": "時鐘分數生態",
                "biome_id": "b1",
                "dispatch_beat_id": "beat_1",
                "unlock_after_stage_id": "stg_core_boss",
                "reward_part_ids": ["hat_patrol_blue"],
                "slots": [
                    {
                        "slot_id": "sl_clock",
                        "stage_id": "stg_core_variety",
                        "slot_kind": "drill",
                        "subject_id": "math",
                        "concept_id": "clock_read",
                        "interaction_type": "clock_face_v1",
                        "pool_ref": "pool_clock",
                        "boss_damage_weight": 0,
                    },
                    {
                        "slot_id": "sl_frac",
                        "stage_id": "stg_core_variety",
                        "slot_kind": "drill",
                        "subject_id": "math",
                        "concept_id": "frac_id",
                        "interaction_type": "fraction_v1",
                        "pool_ref": "pool_frac",
                        "boss_damage_weight": 0,
                    },
                    {
                        "slot_id": "sl_comic",
                        "stage_id": "stg_core_variety",
                        "slot_kind": "story_beat",
                        "subject_id": "eco",
                        "concept_id": "eco",
                        "interaction_type": "micro_comic_v1",
                        "pool_ref": "pool_comic",
                        "boss_damage_weight": 0,
                    },
                ],
            },
            {
                "stage_id": "stg_eng",
                "order": 3,
                "chapter": 1,
                "stage_track": "english_quest",
                "title_zh": "英語任務",
                "title_ivs": "英語任務",
                "biome_id": "b1",
                "dispatch_beat_id": "beat_1",
                "unlock_after_stage_id": None,
                "reward_part_ids": [],
                "slots": [
                    {
                        "slot_id": "sl_eng",
                        "stage_id": "stg_eng",
                        "slot_kind": "english_quest",
                        "subject_id": "english",
                        "concept_id": "eng_1",
                        "interaction_type": "english_quest_v1",
                        "pool_ref": "pool_eng",
                        "boss_damage_weight": 0,
                    }
                ],
            },
            {
                "stage_id": "stg_zh",
                "order": 4,
                "chapter": 1,
                "stage_track": "chinese_quest",
                "title_zh": "國語任務",
                "title_ivs": "國語任務",
                "biome_id": "b1",
                "dispatch_beat_id": "beat_1",
                "unlock_after_stage_id": None,
                "reward_part_ids": [],
                "slots": [
                    {
                        "slot_id": "sl_zh",
                        "stage_id": "stg_zh",
                        "slot_kind": "chinese_quest",
                        "subject_id": "chinese",
                        "concept_id": "zh_1",
                        "interaction_type": "chinese_quest_v1",
                        "pool_ref": "pool_zh",
                        "boss_damage_weight": 0,
                    }
                ],
            },
            {
                "stage_id": "stg_logic_all",
                "order": 5,
                "chapter": 1,
                "stage_track": "logic_challenge",
                "title_zh": "邏輯綜合",
                "title_ivs": "邏輯綜合",
                "biome_id": "b1",
                "dispatch_beat_id": "beat_1",
                "unlock_after_stage_id": None,
                "reward_part_ids": [],
                "slots": [
                    {
                        "slot_id": "sl_hanoi",
                        "stage_id": "stg_logic_all",
                        "slot_kind": "logic_challenge",
                        "subject_id": "logic",
                        "concept_id": "hanoi_2",
                        "interaction_type": "tower_hanoi_v1",
                        "pool_ref": "pool_hanoi",
                        "boss_damage_weight": 0,
                    },
                    {
                        "slot_id": "sl_grid3",
                        "stage_id": "stg_logic_all",
                        "slot_kind": "logic_challenge",
                        "subject_id": "logic",
                        "concept_id": "grid_3",
                        "interaction_type": "rule_grid_v1",
                        "pool_ref": "pool_grid3",
                        "boss_damage_weight": 0,
                    },
                    {
                        "slot_id": "sl_mpath",
                        "stage_id": "stg_logic_all",
                        "slot_kind": "logic_challenge",
                        "subject_id": "logic",
                        "concept_id": "mpath_2",
                        "interaction_type": "math_path_v1",
                        "pool_ref": "pool_mpath",
                        "boss_damage_weight": 0,
                    },
                ],
            },
        ],
    }

    files_sha: dict[str, str] = {}
    for pid, pdata in pools.items():
        pfile = pack_dir / "pools" / f"{pid}.json"
        raw = json.dumps(pdata, ensure_ascii=False).encode("utf-8")
        pfile.write_bytes(raw)
        files_sha[f"pools/{pid}.json"] = _sha256_bytes(raw)

    for fname, obj in (
        ("curriculum_graph.json", curriculum),
        ("audio_manifest.json", audio_manifest),
        ("rule_feedback_catalog.json", puzzle_engine.DEFAULT_RULE_FEEDBACK_CATALOG),
    ):
        raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        (pack_dir / fname).write_bytes(raw)
        files_sha[fname] = _sha256_bytes(raw)

    manifest = {
        "content_schema_version": "1.0",
        "pack_version": version,
        "font_file": font_name,
        "font_sha256": _sha256_bytes(font_bytes),
        "font_source": "BpmfGenSenRounded-Regular",
        "ivs_verified": True,
        "base_codepoints": [0x4E00],
        "ivs_pairs": [],
        "files_sha256": files_sha,
        "created_at": "2027-01-02T00:00:00Z",
    }
    (pack_dir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    (root / "content_packs" / "active_pack.json").write_text(
        json.dumps({"pack_version": version}), encoding="utf-8"
    )

    world_dir = root / "world_registry"
    (world_dir / "assets").mkdir(parents=True, exist_ok=True)
    (world_dir / "assets" / "cat.svg").write_text("<svg/>", encoding="utf-8")
    (world_dir / "characters.json").write_text(
        json.dumps(
            {
                "patrol_blue": {"character_id": "patrol_blue", "display_name": "波波"},
                "captain_milo": {"character_id": "captain_milo", "display_name": "米樂"},
            }
        ),
        encoding="utf-8",
    )
    (world_dir / "vehicles.json").write_text("{}", encoding="utf-8")
    (world_dir / "bosses.json").write_text("{}", encoding="utf-8")
    (world_dir / "biomes.json").write_text("{}", encoding="utf-8")
    (world_dir / "sfx.json").write_text("{}", encoding="utf-8")
    (world_dir / "mission_dispatch.json").write_text(
        json.dumps(
            {
                "beat_1": {
                    "beat_id": "beat_1",
                    "stage_id": "stg_core_boss",
                    "partner_id": "patrol_blue",
                    "dispatch_cue": _make_cue("Go!", "出發"),
                    "victory_cue": _make_cue("Win!", "成功"),
                }
            }
        ),
        encoding="utf-8",
    )
    avatar_parts = {
        "badge_rookie": {
            "part_id": "badge_rookie",
            "layer": "chest_badge",
            "name_zh": "新兵徽章",
            "name_ivs": "新兵徽章",
            "asset_path": "cat.svg",
            "unlock_stage_id": "stg_core_boss",
            "unlock_source": "stage",
            "rarity": "common",
        },
        "hat_patrol_blue": {
            "part_id": "hat_patrol_blue",
            "layer": "headgear",
            "name_zh": "小藍帽",
            "name_ivs": "小藍帽",
            "asset_path": "cat.svg",
            "unlock_stage_id": "stg_core_variety",
            "unlock_source": "stage",
            "rarity": "common",
        },
        "bg_star_5": {
            "part_id": "bg_star_5",
            "layer": "scene_bg",
            "name_zh": "星空基地",
            "name_ivs": "星空基地",
            "asset_path": "cat.svg",
            "unlock_stage_id": None,
            "unlock_source": "star_milestone",
            "star_cost": 5,
            "rarity": "cute",
        },
        "prop_wand": {
            "part_id": "prop_wand",
            "layer": "hand_prop",
            "name_zh": "星星魔杖",
            "name_ivs": "星星魔杖",
            "asset_path": "cat.svg",
            "unlock_stage_id": None,
            "unlock_source": "daily_gift",
            "rarity": "cute",
        },
    }
    for pet_id in reward_service.WISHLIST_PET_PART_IDS:
        avatar_parts[pet_id] = {
            "part_id": pet_id,
            "layer": "pet_companion",
            "name_zh": pet_id,
            "name_ivs": pet_id,
            "asset_path": "cat.svg",
            "unlock_stage_id": None,
            "unlock_source": "daily_gift",
            "rarity": "special",
        }
    (world_dir / "avatar_parts.json").write_text(json.dumps(avatar_parts), encoding="utf-8")

    settings = Settings(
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
        world_registry_dir=world_dir,
        world_registry_local_dir=world_dir / "local",
        assets_manifest_path=root / "assets_manifest.json",
        tls_cert_file=None,
        tls_key_file=None,
        parent_pin_initial="2468",
    )
    loader = ContentLoader(settings)
    loader.reload()
    return settings, loader


def _js_mock_pack_store_snippet(pack_dir: Path, world_dir: Path, version: str = "v1.0.0") -> str:
    """Return JS code creating an initialized PackStore reading files from tmp_path."""
    pack_store_url = (OFFLINE_DIR / "pack_store.js").as_uri()
    wm = {
        "world_assets_sha8": "12345678",
        "hq_name": "喵喵樹屋基地",
        "characters": json.loads((world_dir / "characters.json").read_text(encoding="utf-8")),
        "avatar_parts": json.loads((world_dir / "avatar_parts.json").read_text(encoding="utf-8")),
        "rewards_copy": reward_service.DEFAULT_REWARDS_COPY,
    }
    fixtures: dict[str, Any] = {
        "./pack-assets/curriculum_graph.json": json.loads(
            (pack_dir / "curriculum_graph.json").read_text(encoding="utf-8")
        ),
        "./pack-assets/audio_manifest.json": json.loads(
            (pack_dir / "audio_manifest.json").read_text(encoding="utf-8")
        ),
        "./pack-assets/rule_feedback_catalog.json": json.loads(
            (pack_dir / "rule_feedback_catalog.json").read_text(encoding="utf-8")
        ),
        "./world-assets/world_manifest.json": wm,
    }
    for pool_file in (pack_dir / "pools").glob("*.json"):
        fixtures[f"./pack-assets/pools/{pool_file.name}"] = json.loads(
            pool_file.read_text(encoding="utf-8")
        )

    return f"""
    import {{ PackStore }} from {json.dumps(pack_store_url)};
    const _fixtures = {json.dumps(fixtures)};
    const _fetchFn = async (url) => {{
      if (!(url in _fixtures)) {{
        return {{ ok: false, status: 404, json: async () => ({{}}) }};
      }}
      return {{ ok: true, status: 200, json: async () => _fixtures[url] }};
    }};
    const packStore = new PackStore({{
      config: {{ assetBase: ".", packVersion: {json.dumps(version)} }},
      fetchFn: _fetchFn,
    }});
    await packStore.loadBootstrap();
    """


def test_puzzle_engine_parity_all_three_modes() -> None:
    """Verify exact Python vs JS parity across tower_hanoi_v1, rule_grid_v1, and math_path_v1."""
    puzzle_js_url = (OFFLINE_DIR / "puzzle_engine.js").as_uri()
    hanoi2 = _make_hanoi_variant("v_h2", "p_h2", 2)
    hanoi4 = _make_hanoi_variant("v_h4", "p_h4", 4)
    grid3 = _make_rule_grid_variant("v_g3", "p_g3")
    grid4 = _make_rule_grid4_variant()
    mpath = _make_math_path_variant("v_mp", "p_mp")

    # 1. Tower of Hanoi: 2-disk violations -> rule_check -> undo -> reset -> loop + 4-disk
    py_h2_actions = [
        {"action": "move", "from_peg": 0, "to_peg": 1, "selected_disk": 2},  # RULE_TOP_ONLY
        {"action": "move", "from_peg": 0, "to_peg": 1},  # legal (disk 1 -> peg 1)
        {"action": "move", "from_peg": 0, "to_peg": 1},  # RULE_BIG_ON_SMALL (viol #1)
        {"action": "move", "from_peg": 0, "to_peg": 1},  # viol #2 -> rule_check
        {"action": "move", "from_peg": 0, "to_peg": 2},  # blocked while rule_check pending
        {
            "action": "rule_check_answer",
            "check_id": "chk_big_on_small",
            "selected_option_id": "opt_bad",
        },
        {
            "action": "rule_check_answer",
            "check_id": "chk_big_on_small",
            "selected_option_id": "opt_ok",
        },
        {"action": "undo"},
        {"action": "reset"},
        # Oscillation loop rescue: (0->1, 1->0, 0->1, 1->0)
        {"action": "move", "from_peg": 0, "to_peg": 1},
        {"action": "move", "from_peg": 1, "to_peg": 0},
        {"action": "move", "from_peg": 0, "to_peg": 1},
        {"action": "move", "from_peg": 1, "to_peg": 0},
        # Solve cleanly after loop rescue (max_scaffold_used="L2")
        {"action": "move", "from_peg": 0, "to_peg": 1},
        {"action": "move", "from_peg": 0, "to_peg": 2},
        {"action": "move", "from_peg": 1, "to_peg": 2},
    ]

    py_h2_init = puzzle_engine.initial_puzzle_state(hanoi2)
    py_h2_results = []
    st = copy.deepcopy(py_h2_init)
    for act in py_h2_actions:
        res = puzzle_engine.apply_action(hanoi2, st, act)
        py_h2_results.append(_py_step_to_dict(res))
        st = res.puzzle_state

    # 4-disk milestone check + hint escalation to guided_step (score=0.25)
    h4_moves = [
        {"action": "move", "from_peg": 0, "to_peg": 1},
        {"action": "move", "from_peg": 0, "to_peg": 2},
        {"action": "move", "from_peg": 1, "to_peg": 2},
        {"action": "move", "from_peg": 0, "to_peg": 1},
        {"action": "move", "from_peg": 2, "to_peg": 0},
        {"action": "move", "from_peg": 2, "to_peg": 1},
        {"action": "move", "from_peg": 0, "to_peg": 1},
        {"action": "move", "from_peg": 0, "to_peg": 2},  # disk 4 on goal peg -> milestone 1
        {"action": "hint"},  # L0 -> L2
        {"action": "hint"},  # L2 -> guided_step
    ]
    py_h4_init = puzzle_engine.initial_puzzle_state(hanoi4)
    py_h4_results = []
    st4 = copy.deepcopy(py_h4_init)
    for act in h4_moves:
        res = puzzle_engine.apply_action(hanoi4, st4, act)
        py_h4_results.append(_py_step_to_dict(res))
        st4 = res.puzzle_state
    py_h4_score = puzzle_engine.compute_logic_slot_score(st4)

    # 2. Rule Grid 3x3 + 4x4 + sanitizeVariantForClient
    py_grid3_sanitized = puzzle_engine.sanitize_variant_for_client(grid3)
    assert "solution_grid" not in py_grid3_sanitized["payload"]

    py_g3_actions = [
        {"action": "place", "row": 0, "col": 0, "symbol": "star"},  # RULE_GIVEN_LOCKED
        {"action": "place", "row": 1, "col": 1, "symbol": "star"},  # RULE_CELL_BLOCKED
        {"action": "place", "row": 0, "col": 2, "symbol": "fish"},  # RULE_ROW_DUP
        {"action": "place", "row": 2, "col": 0, "symbol": "fish"},  # RULE_COL_DUP
        {"action": "hint"},
        {"action": "reset"},
        {"action": "place", "row": 0, "col": 2, "symbol": "star"},
        {"action": "place", "row": 0, "col": 2, "symbol": "star"},  # idempotent no-op
        {"action": "place", "row": 1, "col": 2, "symbol": "fish"},
        {"action": "place", "row": 2, "col": 0, "symbol": "star"},
        {"action": "place", "row": 2, "col": 1, "symbol": "fish"},
        {"action": "place", "row": 2, "col": 2, "symbol": "apple"},  # solved
    ]
    py_g3_init = puzzle_engine.initial_puzzle_state(grid3)
    py_g3_results = []
    stg3 = copy.deepcopy(py_g3_init)
    for act in py_g3_actions:
        res = puzzle_engine.apply_action(grid3, stg3, act)
        py_g3_results.append(_py_step_to_dict(res))
        stg3 = res.puzzle_state

    # 4x4 subgrid box dup + dead-end check
    py_g4_actions = [
        {"action": "place", "row": 1, "col": 1, "symbol": "A"},  # RULE_BOX_DUP
        {"action": "place", "row": 0, "col": 2, "symbol": "C"},
        {"action": "place", "row": 1, "col": 1, "symbol": "D"},
        {"action": "place", "row": 2, "col": 3, "symbol": "D"},  # check solvability
    ]
    py_g4_init = puzzle_engine.initial_puzzle_state(grid4)
    py_g4_results = []
    stg4 = copy.deepcopy(py_g4_init)
    for act in py_g4_actions:
        res = puzzle_engine.apply_action(grid4, stg4, act)
        py_g4_results.append(_py_step_to_dict(res))
        stg4 = res.puzzle_state

    # 3. Math Path: out-of-order violation, losing dead-end, undo, hint, solve
    py_mp_actions = [
        {"action": "choose_node", "layer_index": 1, "node_id": "L2_add4"},  # RULE_TOP_ONLY
        {"action": "choose_node", "layer_index": 0, "node_id": "L1_add1"},  # dead-end (5+4=9 <= 14)
        {"action": "hint"},  # dead_end_undo
        {"action": "undo"},
        {"action": "hint"},  # path_node L1_mul3
        {"action": "choose_node", "layer_index": 0, "node_id": "L1_mul3"},  # 12
        {"action": "choose_node", "layer_index": 1, "node_id": "L2_add4"},  # 16 > 14 -> solved
    ]
    py_mp_init = puzzle_engine.initial_puzzle_state(mpath)
    py_mp_results = []
    stmp = copy.deepcopy(py_mp_init)
    for act in py_mp_actions:
        res = puzzle_engine.apply_action(mpath, stmp, act)
        py_mp_results.append(_py_step_to_dict(res))
        stmp = res.puzzle_state

    js_out = _run_node_json(
        f"""
        import {{
          initPuzzleState,
          applyPuzzleMove,
          computeLogicSlotScore,
          sanitizeVariantForClient,
        }} from {json.dumps(puzzle_js_url)};

        function runSeq(variant, actions) {{
          const init = initPuzzleState(variant);
          const steps = [];
          let st = structuredClone(init);
          for (const act of actions) {{
            const res = applyPuzzleMove(variant, st, act);
            steps.push(res);
            st = res.puzzle_state;
          }}
          return {{ init, steps, finalScore: computeLogicSlotScore(st) }};
        }}

        const h2 = runSeq({json.dumps(hanoi2)}, {json.dumps(py_h2_actions)});
        const h4 = runSeq({json.dumps(hanoi4)}, {json.dumps(h4_moves)});
        const g3 = runSeq({json.dumps(grid3)}, {json.dumps(py_g3_actions)});
        const g4 = runSeq({json.dumps(grid4)}, {json.dumps(py_g4_actions)});
        const mp = runSeq({json.dumps(mpath)}, {json.dumps(py_mp_actions)});
        const g3San = sanitizeVariantForClient({json.dumps(grid3)});

        console.log(JSON.stringify({{ h2, h4, g3, g4, mp, g3San }}));
        """
    )

    assert js_out["g3San"] == py_grid3_sanitized
    assert js_out["h2"]["init"] == py_h2_init
    assert js_out["h2"]["steps"] == py_h2_results
    assert js_out["h4"]["init"] == py_h4_init
    assert js_out["h4"]["steps"] == py_h4_results
    assert js_out["h4"]["finalScore"] == py_h4_score == 0.25
    assert js_out["g3"]["init"] == py_g3_init
    assert js_out["g3"]["steps"] == py_g3_results
    assert js_out["g4"]["init"] == py_g4_init
    assert js_out["g4"]["steps"] == py_g4_results
    assert js_out["mp"]["init"] == py_mp_init
    assert js_out["mp"]["steps"] == py_mp_results


def test_encounter_engine_parity_all_9_types_scaffold_idempotency_and_telemetry(
    tmp_path: Path,
) -> None:
    """Verify exact Python vs JS parity for all 9 interaction types, scaffold, recharge,
    Chinese body_action touch fallback, FIFO-100 receipts, fallback checkpoint, and telemetry."""
    settings, loader = _build_all9_pack_and_world(tmp_path)
    conn, bio = init_databases(settings)
    now = 1_800_000_000
    try:
        seed_database(conn, settings)
        conn.execute(
            "INSERT INTO devices (device_id, device_token_hash, ua_family, "
            "last_seen_at, created_at) VALUES ('dev_1', 'h', 'chromium', ?, ?);",
            (now, now),
        )
        conn.execute(
            "INSERT INTO sessions (session_id, profile_id, device_id, session_token_hash, "
            "content_pack_version, status, last_heartbeat_ts, lease_expires_at, created_at) "
            "VALUES ('sess_1', 'twin_a', 'dev_1', 'tok_h', 'v1.0.0', 'active', ?, ?, ?);",
            (now, now + 3600, now),
        )
        session = {
            "session_id": "sess_1",
            "profile_id": "twin_a",
            "device_id": "dev_1",
            "content_pack_version": "v1.0.0",
        }

        # --- Part A: core boss stage (drill + boss_armor + recharge + L2 + 2-charge break) ---
        py_start_core = encounter_service.start_stage(
            conn,
            loader,
            profile_id="twin_a",
            stage_id="stg_core_boss",
            pack_version="v1.0.0",
            now_ts=now,
        ).model_dump()

        # Solve drill slot (lock1 -> lock2)
        v1 = py_start_core["variant"]
        py_r1 = encounter_service.submit_attempt(
            conn,
            loader,
            session=session,
            req=EncounterAttemptRequest(
                attempt_id="a_1",
                turn_seq=1,
                stage_id="stg_core_boss",
                slot_id=v1["slot_id"],
                variant_id=v1["variant_id"],
                lock_step=1,
                answer_payload={"op": v1["payload"]["lock1_answer"]},
                latency_ms=400,
            ),
            now_ts=now + 1,
        ).model_dump()
        py_r2 = encounter_service.submit_attempt(
            conn,
            loader,
            session=session,
            req=EncounterAttemptRequest(
                attempt_id="a_2",
                turn_seq=2,
                stage_id="stg_core_boss",
                slot_id=v1["slot_id"],
                variant_id=v1["variant_id"],
                lock_step=2,
                answer_payload={"answer": v1["payload"]["lock2_answer"]},
                latency_ms=500,
            ),
            now_ts=now + 2,
        ).model_dump()

        # Boss armor slot: miss lock1 twice -> enter recharge_subround with outer L2 queued
        vb1 = py_r2["next_variant"]
        py_r3 = encounter_service.submit_attempt(
            conn,
            loader,
            session=session,
            req=EncounterAttemptRequest(
                attempt_id="a_3",
                turn_seq=3,
                stage_id="stg_core_boss",
                slot_id=vb1["slot_id"],
                variant_id=vb1["variant_id"],
                lock_step=1,
                answer_payload={"op": "sub"},
                latency_ms=300,
            ),
            now_ts=now + 3,
        ).model_dump()
        vb2 = py_r3["next_variant"]
        py_r4 = encounter_service.submit_attempt(
            conn,
            loader,
            session=session,
            req=EncounterAttemptRequest(
                attempt_id="a_4",
                turn_seq=4,
                stage_id="stg_core_boss",
                slot_id=vb2["slot_id"],
                variant_id=vb2["variant_id"],
                lock_step=1,
                answer_payload={"op": "sub"},
                latency_ms=300,
            ),
            now_ts=now + 4,
        ).model_dump()
        assert py_r4["next_variant"]["slot_kind"] == "diagnostic_recharge"

        # Solve recharge question -> +1 recharge_charge, return to outer L2 boss_armor
        vrec = py_r4["next_variant"]
        py_r5 = encounter_service.submit_attempt(
            conn,
            loader,
            session=session,
            req=EncounterAttemptRequest(
                attempt_id="a_5",
                turn_seq=5,
                stage_id="stg_core_boss",
                slot_id=vrec["slot_id"],
                variant_id=vrec["variant_id"],
                lock_step=1,
                answer_payload={"op": vrec["payload"]["lock1_answer"]},
                latency_ms=300,
            ),
            now_ts=now + 5,
        ).model_dump()
        py_r6 = encounter_service.submit_attempt(
            conn,
            loader,
            session=session,
            req=EncounterAttemptRequest(
                attempt_id="a_6",
                turn_seq=6,
                stage_id="stg_core_boss",
                slot_id=vrec["slot_id"],
                variant_id=vrec["variant_id"],
                lock_step=2,
                answer_payload={"answer": vrec["payload"]["lock2_answer"]},
                latency_ms=300,
            ),
            now_ts=now + 6,
        ).model_dump()
        assert py_r6["recharge_charges"] == 1
        assert py_r6["next_variant"]["scaffold_level"] == "L2"

        # Solve outer L2 question -> 2nd charge breaks armor & clears stg_core_boss!
        vout = py_r6["next_variant"]
        py_r7 = encounter_service.submit_attempt(
            conn,
            loader,
            session=session,
            req=EncounterAttemptRequest(
                attempt_id="a_7",
                turn_seq=7,
                stage_id="stg_core_boss",
                slot_id=vout["slot_id"],
                variant_id=vout["variant_id"],
                lock_step=1,
                answer_payload={"op": vout["payload"]["lock1_answer"]},
                latency_ms=300,
            ),
            now_ts=now + 7,
        ).model_dump()
        py_r8 = encounter_service.submit_attempt(
            conn,
            loader,
            session=session,
            req=EncounterAttemptRequest(
                attempt_id="a_8",
                turn_seq=8,
                stage_id="stg_core_boss",
                slot_id=vout["slot_id"],
                variant_id=vout["variant_id"],
                lock_step=2,
                answer_payload={"answer": vout["payload"]["lock2_answer"]},
                latency_ms=300,
            ),
            now_ts=now + 8,
        ).model_dump()
        assert py_r8["stage_cleared"] is True
        assert py_r8["stars"] == 1
        assert "badge_rookie" in py_r8["newly_unlocked_parts"]

        # --- Part B: clock_face_v1, fraction_v1, micro_comic_v1 (stg_core_variety) ---
        py_var_start = encounter_service.start_stage(
            conn,
            loader,
            profile_id="twin_a",
            stage_id="stg_core_variety",
            pack_version="v1.0.0",
            now_ts=now + 10,
        ).model_dump()
        vc1 = py_var_start["variant"]
        py_c1 = encounter_service.submit_attempt(
            conn,
            loader,
            session=session,
            req=EncounterAttemptRequest(
                attempt_id="vc_1",
                turn_seq=1,
                stage_id="stg_core_variety",
                slot_id=vc1["slot_id"],
                variant_id=vc1["variant_id"],
                lock_step=1,
                answer_payload={"hour": vc1["payload"]["lock1_answer"]},
                latency_ms=200,
            ),
            now_ts=now + 11,
        ).model_dump()
        py_c2 = encounter_service.submit_attempt(
            conn,
            loader,
            session=session,
            req=EncounterAttemptRequest(
                attempt_id="vc_2",
                turn_seq=2,
                stage_id="stg_core_variety",
                slot_id=vc1["slot_id"],
                variant_id=vc1["variant_id"],
                lock_step=2,
                answer_payload={"minute": vc1["payload"]["lock2_answer"]},
                latency_ms=200,
            ),
            now_ts=now + 12,
        ).model_dump()
        vf1 = py_c2["next_variant"]
        py_f1 = encounter_service.submit_attempt(
            conn,
            loader,
            session=session,
            req=EncounterAttemptRequest(
                attempt_id="vf_1",
                turn_seq=3,
                stage_id="stg_core_variety",
                slot_id=vf1["slot_id"],
                variant_id=vf1["variant_id"],
                lock_step=1,
                answer_payload={"answer": vf1["payload"]["lock1_answer"]},
                latency_ms=200,
            ),
            now_ts=now + 13,
        ).model_dump()
        py_f2 = encounter_service.submit_attempt(
            conn,
            loader,
            session=session,
            req=EncounterAttemptRequest(
                attempt_id="vf_2",
                turn_seq=4,
                stage_id="stg_core_variety",
                slot_id=vf1["slot_id"],
                variant_id=vf1["variant_id"],
                lock_step=2,
                answer_payload={"fraction": vf1["payload"]["lock2_answer"]},
                latency_ms=200,
            ),
            now_ts=now + 14,
        ).model_dump()
        veco = py_f2["next_variant"]
        py_eco = encounter_service.submit_attempt(
            conn,
            loader,
            session=session,
            req=EncounterAttemptRequest(
                attempt_id="ve_1",
                turn_seq=5,
                stage_id="stg_core_variety",
                slot_id=veco["slot_id"],
                variant_id=veco["variant_id"],
                lock_step=None,
                answer_payload={"option_id": "eco_yes"},
                latency_ms=200,
            ),
            now_ts=now + 15,
        ).model_dump()
        assert py_eco["stage_cleared"] is True and py_eco["stars"] == 3

        # --- Part C: english_quest_v1 & chinese_quest_v1 body_action pure-tap ---
        py_eng_start = encounter_service.start_stage(
            conn,
            loader,
            profile_id="twin_a",
            stage_id="stg_eng",
            pack_version="v1.0.0",
            now_ts=now + 20,
        ).model_dump()
        py_eng_end = encounter_service.submit_attempt(
            conn,
            loader,
            session=session,
            req=EncounterAttemptRequest(
                attempt_id="eng_1",
                turn_seq=1,
                stage_id="stg_eng",
                slot_id="sl_eng",
                variant_id="v_eng_1",
                lock_step=None,
                answer_payload={"option_id": "opt_cat"},
                latency_ms=200,
            ),
            now_ts=now + 21,
        ).model_dump()
        assert py_eng_end["stage_cleared"] is True

        py_zh_start = encounter_service.start_stage(
            conn,
            loader,
            profile_id="twin_a",
            stage_id="stg_zh",
            pack_version="v1.0.0",
            now_ts=now + 22,
        ).model_dump()
        py_zh_end = encounter_service.submit_attempt(
            conn,
            loader,
            session=session,
            req=EncounterAttemptRequest(
                attempt_id="zh_1",
                turn_seq=1,
                stage_id="stg_zh",
                slot_id="sl_zh",
                variant_id="v_zh_body",
                lock_step=None,
                answer_payload={"action": "nod_yes", "via": "touch"},
                latency_ms=200,
            ),
            now_ts=now + 23,
        ).model_dump()
        assert py_zh_end["stage_cleared"] is True

        # --- Part D: logic_challenge all 3 puzzle types + telemetry + stale_seq_sync ---
        py_log_start = encounter_service.start_stage(
            conn,
            loader,
            profile_id="twin_a",
            stage_id="stg_logic_all",
            pack_version="v1.0.0",
            now_ts=now + 30,
        ).model_dump()
        # Stale seq test
        py_stale = encounter_service.submit_attempt(
            conn,
            loader,
            session=session,
            req=EncounterAttemptRequest(
                attempt_id="lg_stale",
                turn_seq=1,
                stage_id="stg_logic_all",
                slot_id="sl_hanoi",
                variant_id="v_hanoi_2",
                expected_step_seq=99,
                answer_payload={"action": "move", "from_peg": 0, "to_peg": 1},
                latency_ms=100,
            ),
            now_ts=now + 31,
        ).model_dump()
        assert py_stale["step_status"] == "stale_seq_sync"

        logic_steps = [
            # Hanoi: 2 violations -> rule_check -> solve (slot_score=0.8)
            ("lg_1", "sl_hanoi", "v_hanoi_2", 0, {"action": "move", "from_peg": 0, "to_peg": 1}),
            ("lg_2", "sl_hanoi", "v_hanoi_2", 1, {"action": "move", "from_peg": 0, "to_peg": 1}),
            ("lg_3", "sl_hanoi", "v_hanoi_2", 1, {"action": "move", "from_peg": 0, "to_peg": 1}),
            (
                "lg_4",
                "sl_hanoi",
                "v_hanoi_2",
                1,
                {
                    "action": "rule_check_answer",
                    "check_id": "chk_big_on_small",
                    "selected_option_id": "opt_ok",
                },
            ),
            ("lg_5", "sl_hanoi", "v_hanoi_2", 2, {"action": "move", "from_peg": 0, "to_peg": 2}),
            ("lg_6", "sl_hanoi", "v_hanoi_2", 3, {"action": "move", "from_peg": 1, "to_peg": 2}),
            # Grid3: solve 5 cells
            (
                "lg_7", "sl_grid3", "v_grid3", 0,
                {"action": "place", "row": 0, "col": 2, "symbol": "star"},
            ),
            (
                "lg_8", "sl_grid3", "v_grid3", 1,
                {"action": "place", "row": 1, "col": 2, "symbol": "fish"},
            ),
            (
                "lg_9", "sl_grid3", "v_grid3", 2,
                {"action": "place", "row": 2, "col": 0, "symbol": "star"},
            ),
            (
                "lg_10", "sl_grid3", "v_grid3", 3,
                {"action": "place", "row": 2, "col": 1, "symbol": "fish"},
            ),
            (
                "lg_11", "sl_grid3", "v_grid3", 4,
                {"action": "place", "row": 2, "col": 2, "symbol": "apple"},
            ),
            # MathPath: solve
            (
                "lg_12", "sl_mpath", "v_mpath", 0,
                {"action": "choose_node", "layer_index": 0, "node_id": "L1_mul3"},
            ),
            (
                "lg_13", "sl_mpath", "v_mpath", 1,
                {"action": "choose_node", "layer_index": 1, "node_id": "L2_add4"},
            ),
        ]
        py_logic_res = []
        for idx, (aid, sl_id, vid, exp_seq, apay) in enumerate(logic_steps):
            r = encounter_service.submit_attempt(
                conn, loader, session=session,
                req=EncounterAttemptRequest(
                    attempt_id=aid, turn_seq=idx + 1, stage_id="stg_logic_all",
                    slot_id=sl_id, variant_id=vid, expected_step_seq=exp_seq,
                    answer_payload=apay, latency_ms=100,
                ), now_ts=now + 32 + idx,
            ).model_dump()
            py_logic_res.append(r)
        assert py_logic_res[-1]["stage_cleared"] is True

        # Idempotent replay check
        py_replay = encounter_service.submit_attempt(
            conn, loader, session=session,
            req=EncounterAttemptRequest(
                attempt_id="a_8", turn_seq=8, stage_id="stg_core_boss",
                slot_id=vout["slot_id"], variant_id=vout["variant_id"],
                lock_step=2, answer_payload={"answer": vout["payload"]["lock2_answer"]},
                latency_ms=300,
            ), now_ts=now + 99,
        ).model_dump()

        # Run identical sequence in Node.js
        storage_url = (OFFLINE_DIR / "storage_idb.js").as_uri()
        enc_url = (OFFLINE_DIR / "encounter_engine.js").as_uri()
        pack_dir = tmp_path / "content_packs" / "v1.0.0"
        world_dir = tmp_path / "world_registry"

        js_out = _run_node_json(
            f"""
            import assert from "node:assert/strict";
            import {{ OfflineStorage }} from {json.dumps(storage_url)};
            import {{
              startEncounter,
              submitAttempt,
              loadCheckpointWithFallback,
            }} from {json.dumps(enc_url)};
            {_js_mock_pack_store_snippet(pack_dir, world_dir, "v1.0.0")}

            const storage = new OfflineStorage({{ inMemory: true, mode: "full" }});
            await storage.open();
            const profile = {{
              profile_id: "twin_a",
              display_name: "Twin A",
              partner_id: "patrol_blue",
              theme_color: "#3B82F6",
              is_active: 1,
              unlocked_parts: [],
              equipped_parts: {{}},
            }};
            await storage.put("profiles", profile);
            const now = {now};

            const sCore = await startEncounter(
              storage, packStore, profile, "stg_core_boss", {{ nowTs: now }}
            );
            const v1 = sCore.variant;
            const r1 = await submitAttempt(storage, packStore, profile, {{
              attempt_id: "a_1", turn_seq: 1, stage_id: "stg_core_boss",
              slot_id: v1.slot_id, variant_id: v1.variant_id, lock_step: 1,
              answer_payload: {{ op: v1.payload.lock1_answer }}, latency_ms: 400,
            }}, {{ nowTs: now + 1 }});
            const r2 = await submitAttempt(storage, packStore, profile, {{
              attempt_id: "a_2", turn_seq: 2, stage_id: "stg_core_boss",
              slot_id: v1.slot_id, variant_id: v1.variant_id, lock_step: 2,
              answer_payload: {{ answer: v1.payload.lock2_answer }}, latency_ms: 500,
            }}, {{ nowTs: now + 2 }});

            const vb1 = r2.next_variant;
            const r3 = await submitAttempt(storage, packStore, profile, {{
              attempt_id: "a_3", turn_seq: 3, stage_id: "stg_core_boss",
              slot_id: vb1.slot_id, variant_id: vb1.variant_id, lock_step: 1,
              answer_payload: {{ op: "sub" }}, latency_ms: 300,
            }}, {{ nowTs: now + 3 }});
            const vb2 = r3.next_variant;
            const r4 = await submitAttempt(storage, packStore, profile, {{
              attempt_id: "a_4", turn_seq: 4, stage_id: "stg_core_boss",
              slot_id: vb2.slot_id, variant_id: vb2.variant_id, lock_step: 1,
              answer_payload: {{ op: "sub" }}, latency_ms: 300,
            }}, {{ nowTs: now + 4 }});

            const vrec = r4.next_variant;
            const r5 = await submitAttempt(storage, packStore, profile, {{
              attempt_id: "a_5", turn_seq: 5, stage_id: "stg_core_boss",
              slot_id: vrec.slot_id, variant_id: vrec.variant_id, lock_step: 1,
              answer_payload: {{ op: vrec.payload.lock1_answer }}, latency_ms: 300,
            }}, {{ nowTs: now + 5 }});
            const r6 = await submitAttempt(storage, packStore, profile, {{
              attempt_id: "a_6", turn_seq: 6, stage_id: "stg_core_boss",
              slot_id: vrec.slot_id, variant_id: vrec.variant_id, lock_step: 2,
              answer_payload: {{ answer: vrec.payload.lock2_answer }}, latency_ms: 300,
            }}, {{ nowTs: now + 6 }});

            const vout = r6.next_variant;
            const r7 = await submitAttempt(storage, packStore, profile, {{
              attempt_id: "a_7", turn_seq: 7, stage_id: "stg_core_boss",
              slot_id: vout.slot_id, variant_id: vout.variant_id, lock_step: 1,
              answer_payload: {{ op: vout.payload.lock1_answer }}, latency_ms: 300,
            }}, {{ nowTs: now + 7 }});
            const r8 = await submitAttempt(storage, packStore, profile, {{
              attempt_id: "a_8", turn_seq: 8, stage_id: "stg_core_boss",
              slot_id: vout.slot_id, variant_id: vout.variant_id, lock_step: 2,
              answer_payload: {{ answer: vout.payload.lock2_answer }}, latency_ms: 300,
            }}, {{ nowTs: now + 8 }});

            // Variety stage (clock, fraction, micro_comic)
            const sVar = await startEncounter(
              storage, packStore, profile, "stg_core_variety", {{ nowTs: now + 10 }}
            );
            const vc1 = sVar.variant;
            const c1 = await submitAttempt(storage, packStore, profile, {{
              attempt_id: "vc_1", turn_seq: 1, stage_id: "stg_core_variety",
              slot_id: vc1.slot_id, variant_id: vc1.variant_id, lock_step: 1,
              answer_payload: {{ hour: vc1.payload.lock1_answer }}, latency_ms: 200,
            }}, {{ nowTs: now + 11 }});
            const c2 = await submitAttempt(storage, packStore, profile, {{
              attempt_id: "vc_2", turn_seq: 2, stage_id: "stg_core_variety",
              slot_id: vc1.slot_id, variant_id: vc1.variant_id, lock_step: 2,
              answer_payload: {{ minute: vc1.payload.lock2_answer }}, latency_ms: 200,
            }}, {{ nowTs: now + 12 }});
            const vf1 = c2.next_variant;
            const f1 = await submitAttempt(storage, packStore, profile, {{
              attempt_id: "vf_1", turn_seq: 3, stage_id: "stg_core_variety",
              slot_id: vf1.slot_id, variant_id: vf1.variant_id, lock_step: 1,
              answer_payload: {{ answer: vf1.payload.lock1_answer }}, latency_ms: 200,
            }}, {{ nowTs: now + 13 }});
            const f2 = await submitAttempt(storage, packStore, profile, {{
              attempt_id: "vf_2", turn_seq: 4, stage_id: "stg_core_variety",
              slot_id: vf1.slot_id, variant_id: vf1.variant_id, lock_step: 2,
              answer_payload: {{ fraction: vf1.payload.lock2_answer }}, latency_ms: 200,
            }}, {{ nowTs: now + 14 }});
            const veco = f2.next_variant;
            const eco = await submitAttempt(storage, packStore, profile, {{
              attempt_id: "ve_1", turn_seq: 5, stage_id: "stg_core_variety",
              slot_id: veco.slot_id, variant_id: veco.variant_id, lock_step: null,
              answer_payload: {{ option_id: "eco_yes" }}, latency_ms: 200,
            }}, {{ nowTs: now + 15 }});

            // English + Chinese body_action pure-tap
            const sEng = await startEncounter(
              storage, packStore, profile, "stg_eng", {{ nowTs: now + 20 }}
            );
            const engEnd = await submitAttempt(storage, packStore, profile, {{
              attempt_id: "eng_1", turn_seq: 1, stage_id: "stg_eng",
              slot_id: "sl_eng", variant_id: "v_eng_1", lock_step: null,
              answer_payload: {{ option_id: "opt_cat" }}, latency_ms: 200,
            }}, {{ nowTs: now + 21 }});
            const sZh = await startEncounter(
              storage, packStore, profile, "stg_zh", {{ nowTs: now + 22 }}
            );
            const zhEnd = await submitAttempt(storage, packStore, profile, {{
              attempt_id: "zh_1", turn_seq: 1, stage_id: "stg_zh",
              slot_id: "sl_zh", variant_id: "v_zh_body", lock_step: null,
              answer_payload: {{ action: "nod_yes", via: "touch" }}, latency_ms: 200,
            }}, {{ nowTs: now + 23 }});

            // Logic stage + stale sync + telemetry
            const sLog = await startEncounter(
              storage, packStore, profile, "stg_logic_all", {{ nowTs: now + 30 }}
            );
            const stale = await submitAttempt(storage, packStore, profile, {{
              attempt_id: "lg_stale", turn_seq: 1, stage_id: "stg_logic_all",
              slot_id: "sl_hanoi", variant_id: "v_hanoi_2", expected_step_seq: 99,
              answer_payload: {{ action: "move", from_peg: 0, to_peg: 1 }}, latency_ms: 100,
            }}, {{ nowTs: now + 31 }});

            const logicSteps = {json.dumps(logic_steps)};
            const logicRes = [];
            for (let i = 0; i < logicSteps.length; i += 1) {{
              const [aid, slId, vid, expSeq, apay] = logicSteps[i];
              const r = await submitAttempt(storage, packStore, profile, {{
                attempt_id: aid, turn_seq: i + 1, stage_id: "stg_logic_all",
                slot_id: slId, variant_id: vid, expected_step_seq: expSeq,
                answer_payload: apay, latency_ms: 100,
              }}, {{ nowTs: now + 32 + i }});
              logicRes.push(r);
            }}

            // Idempotent replay
            const replay = await submitAttempt(storage, packStore, profile, {{
              attempt_id: "a_8", turn_seq: 8, stage_id: "stg_core_boss",
              slot_id: vout.slot_id, variant_id: vout.variant_id, lock_step: 2,
              answer_payload: {{ answer: vout.payload.lock2_answer }}, latency_ms: 300,
            }}, {{ nowTs: now + 99 }});

            // FIFO-100 receipt cap verification
            await storage.put("parent_settings", {{
              key: "__receipts:twin_a",
              value: Array.from({{ length: 105 }}, (_, i) => ({{
                attempt_id: `old_${{i}}`,
                response: {{ ok: i }},
                created_at: i,
              }})),
            }});
            // Trigger one more attempt on a fresh stage to verify slice(-100)
            await startEncounter(storage, packStore, profile, "stg_eng", {{ nowTs: now + 100 }});
            await submitAttempt(storage, packStore, profile, {{
              attempt_id: "eng_fifo", turn_seq: 1, stage_id: "stg_eng",
              slot_id: "sl_eng", variant_id: "v_eng_1", lock_step: null,
              answer_payload: {{ option_id: "opt_cat" }}, latency_ms: 200,
            }}, {{ nowTs: now + 101 }});
            const receiptsRow = await storage.get("parent_settings", "__receipts:twin_a");
            assert.equal(receiptsRow.value.length, 100);
            assert.equal(receiptsRow.value[0].attempt_id, "old_6");
            assert.equal(receiptsRow.value[99].attempt_id, "eng_fifo");

            // loadCheckpointWithFallback: missing variant redraw & orphan stage deletion
            await storage.put("active_encounter_checkpoint", {{
              profile_id: "twin_a",
              checkpoint_schema_version: 1,
              content_pack_version: "v1.0.0",
              stage_id: "stg_core_boss",
              phase: "boss_frame",
              boss_hp_current: 1,
              boss_hp_max: 1,
              recharge_charges: 0,
              boss_frame: {{
                slot_id: "sl_math_drill",
                slot_index: 0,
                completed_slot_ids: [],
                independent_slot_ids: [],
                assisted_slot_ids: [],
                active_variant_id: "vanished_variant_999",
                current_lock_step: 1,
                lock1_passed: false,
                consecutive_misses: 0,
                scaffold_level: "L0",
              }},
              recharge_frame: null,
              last_turn_seq: 0,
              updated_at: now + 110,
            }});
            const recoveredCp = await loadCheckpointWithFallback(
              storage, packStore, profile, null, {{ nowTs: now + 110 }}
            );
            assert.ok(recoveredCp !== null);
            assert.notEqual(recoveredCp.active_variant.variant_id, "vanished_variant_999");

            await storage.put("active_encounter_checkpoint", {{
              profile_id: "twin_a",
              checkpoint_schema_version: 1,
              content_pack_version: "v1.0.0",
              stage_id: "vanished_stage_999",
              phase: "boss_frame",
              boss_frame: {{ slot_id: "x" }},
            }});
            const orphanCp = await loadCheckpointWithFallback(
              storage, packStore, profile, null, {{ nowTs: now + 111 }}
            );
            assert.equal(orphanCp, null);
            assert.equal(await storage.get("active_encounter_checkpoint", "twin_a"), null);

            const telEvents = await storage.getAll("telemetry_events");
            const telTypes = telEvents.map((e) => e.event_type).sort();

            console.log(JSON.stringify({{
              sCore, r1, r2, r3, r4, r5, r6, r7, r8,
              sVar, c1, c2, f1, f2, eco,
              sEng, engEnd, sZh, zhEnd,
              sLog, stale, logicRes, replay, telTypes,
            }}));
            """
        )

        # Exact Python vs JS parity assertions across every turn!
        assert js_out["sCore"] == py_start_core
        for js_key, py_val in (
            ("r1", py_r1), ("r2", py_r2), ("r3", py_r3), ("r4", py_r4),
            ("r5", py_r5), ("r6", py_r6), ("r7", py_r7), ("r8", py_r8),
            ("sVar", py_var_start), ("c1", py_c1), ("c2", py_c2),
            ("f1", py_f1), ("f2", py_f2), ("eco", py_eco),
            ("sEng", py_eng_start), ("engEnd", py_eng_end),
            ("sZh", py_zh_start), ("zhEnd", py_zh_end),
            ("sLog", py_log_start), ("stale", py_stale), ("replay", py_replay),
        ):
            assert js_out[js_key] == py_val, f"Mismatch on {js_key}"
        assert js_out["logicRes"] == py_logic_res

        py_tel_rows = conn.execute(
            "SELECT event_type FROM telemetry_events WHERE profile_id = 'twin_a';"
        ).fetchall()
        py_tel_types = sorted(str(r["event_type"]) for r in py_tel_rows)
        assert js_out["telTypes"] == py_tel_types
        assert "puzzle_step_violation" in py_tel_types
        assert "puzzle_rule_check" in py_tel_types
    finally:
        conn.close()
        bio.close()


def test_reward_engine_parity_missions_waterfall_gifts_outfits_and_secret_base(
    tmp_path: Path,
) -> None:
    """Verify exact Python vs JS parity for daily missions, 4-tier weak-spot waterfall,
    star milestones, odd-claim wishlist gift, outfits, and secret base validation."""
    settings, loader = _build_all9_pack_and_world(tmp_path)
    conn, bio = init_databases(settings)
    now = 1_800_000_000
    try:
        seed_database(conn, settings)
        conn.execute(
            "INSERT INTO devices (device_id, device_token_hash, ua_family, "
            "last_seen_at, created_at) VALUES ('dev_1', 'h', 'chromium', ?, ?);",
            (now, now),
        )
        conn.execute(
            "INSERT INTO sessions (session_id, profile_id, device_id, session_token_hash, "
            "content_pack_version, status, last_heartbeat_ts, lease_expires_at, created_at) "
            "VALUES ('sess_1', 'twin_a', 'dev_1', 'tok_h', 'v1.0.0', 'active', ?, ?, ?);",
            (now, now + 3600, now),
        )
        # Seed progress + PUZZLED expression event to test Tier 1 waterfall
        conn.execute(
            "INSERT INTO stage_progress (profile_id, stage_id, status, stars, "
            "independent_rate, cleared_at, updated_at) "
            "VALUES ('twin_a', 'stg_core_boss', 'cleared', 3, 1.0, ?, ?);",
            (now - 200, now - 200),
        )
        conn.execute(
            "INSERT INTO stage_progress (profile_id, stage_id, status, stars, "
            "independent_rate, cleared_at, updated_at) "
            "VALUES ('twin_a', 'stg_core_variety', 'cleared', 2, 0.70, ?, ?);",
            (now - 200, now - 200),
        )
        conn.execute(
            "INSERT INTO telemetry_events (event_uuid, ts_ms, profile_id, device_id, session_id, "
            "content_version, stage_id, slot_id, variant_id, event_type, payload_json) "
            "VALUES ('e_puz', ?, 'twin_a', 'dev_1', 's1', 'v1.0.0', 'stg_core_boss', 'sl', 'v', "
            "'expression_reaction', ?);",
            ((now - 13 * 86400 - 43200) * 1000, json.dumps({"label": "PUZZLED"})),
        )

        # Tier 1: expression_puzzled
        py_m1 = reward_service.build_parent_mission_summary(
            conn, loader, "twin_a", now_ts=now
        ).model_dump()
        # Clear stg_core_boss with 3 stars -> completes missions & unlocks bg_star_5 (5 stars)
        py_clear = reward_service.record_stage_clear_progress(
            conn, loader, "twin_a", "stg_core_boss", 3, now_ts=now + 10
        )
        py_clear_dict = {
            "daily_missions": py_clear[0].model_dump(),
            "newly_unlocked_star_parts": py_clear[1],
            "daily_gift_ready": py_clear[2],
            "unclaimed_gift_count": py_clear[3],
            "reward_days_completed": py_clear[4],
        }
        # Claim daily gift #1 (odd -> WISHLIST_PET_PART_IDS)
        py_gift1 = reward_service.claim_daily_gift(
            conn, loader, "twin_a", now_ts=now + 20
        ).model_dump()
        assert py_gift1["claimed_part_id"] in reward_service.WISHLIST_PET_PART_IDS

        # Day 2 (low_mastery on stg_core_variety -> stars 2, indep 0.70 < 0.75)
        day2 = now + 86400
        py_m2 = reward_service.build_parent_mission_summary(
            conn, loader, "twin_a", now_ts=day2
        ).model_dump()
        # Clear 2 stages with 1 star each -> earn_stars completes via clears_today >= 2
        reward_service.record_stage_clear_progress(
            conn, loader, "twin_a", "stg_core_variety", 1, now_ts=day2 + 5
        )
        py_clear2 = reward_service.record_stage_clear_progress(
            conn, loader, "twin_a", "stg_eng", 1, now_ts=day2 + 10
        )
        assert py_clear2[0].completed_count == 3
        # Claim daily gift #2 (even -> unowned_daily including prop_wand or wishlist)
        py_gift2 = reward_service.claim_daily_gift(
            conn, loader, "twin_a", now_ts=day2 + 20
        ).model_dump()

        # Enter gear locker and save valid outfit & secret base
        enter_gear_locker(conn, "twin_a", now_ts=day2 + 30)
        session = {"profile_id": "twin_a", "session_id": "s1"}
        py_outfit = reward_service.save_profile_outfit(
            conn,
            loader,
            session=session,
            target_profile_id="twin_a",
            slot_index=1,
            req=OutfitSaveRequest(
                label="探險裝",
                partner_id="patrol_blue",
                equipped_parts={
                    "scene_bg": "bg_star_5",
                    "pet_companion": py_gift1["claimed_part_id"],
                },
                source="gear_locker",
            ),
            now_ts=day2 + 35,
        ).model_dump()
        py_base = reward_service.save_secret_base(
            conn,
            loader,
            session=session,
            target_profile_id="twin_a",
            req=SecretBaseUpdateRequest(
                scene_bg_part_id="bg_star_5",
                placed_items=[
                    SecretBasePlacedItem(part_id=py_gift1["claimed_part_id"], slot_index=2)
                ],
            ),
            now_ts=day2 + 40,
        ).model_dump()

        storage_url = (OFFLINE_DIR / "storage_idb.js").as_uri()
        reward_url = (OFFLINE_DIR / "reward_engine.js").as_uri()
        quota_url = (OFFLINE_DIR / "quota_engine.js").as_uri()
        pack_dir = tmp_path / "content_packs" / "v1.0.0"
        world_dir = tmp_path / "world_registry"

        js_out = _run_node_json(
            f"""
            import assert from "node:assert/strict";
            import {{ OfflineStorage }} from {json.dumps(storage_url)};
            import {{ startLockerWindow }} from {json.dumps(quota_url)};
            import {{
              WISHLIST_PET_PART_IDS,
              buildParentMissionSummary,
              recordStageClearForRewards,
              claimDailyGift,
              validateAndSaveOutfit,
              validateAndSaveSecretBase,
              selectHelperReviewStage,
              getTodayLedger,
            }} from {json.dumps(reward_url)};
            {_js_mock_pack_store_snippet(pack_dir, world_dir, "v1.0.0")}

            const storage = new OfflineStorage({{ inMemory: true, mode: "full" }});
            await storage.open();
            const profile = {{
              profile_id: "twin_a",
              display_name: "Twin A",
              partner_id: "patrol_blue",
              theme_color: "#3B82F6",
              is_active: 1,
              unlocked_parts: [],
              equipped_parts: {{}},
            }};
            await storage.put("profiles", profile);
            const now = {now};

            await storage.put("stage_progress", {{
              profile_id: "twin_a", stage_id: "stg_core_boss",
              status: "cleared", stars: 3, independent_rate: 1.0,
              cleared_at: now - 200, updated_at: now - 200,
            }});
            await storage.put("stage_progress", {{
              profile_id: "twin_a", stage_id: "stg_core_variety",
              status: "cleared", stars: 2, independent_rate: 0.70,
              cleared_at: now - 200, updated_at: now - 200,
            }});
            await storage.put("telemetry_events", {{
              event_uuid: "e_puz", ts_ms: (now - 13 * 86400 - 43200) * 1000,
              profile_id: "twin_a", stage_id: "stg_core_boss",
              event_type: "expression_reaction", payload: {{ label: "PUZZLED" }},
            }});

            const m1 = await buildParentMissionSummary(
              storage, packStore, "twin_a", {{ nowTs: now }}
            );
            const clear1 = await recordStageClearForRewards(
              storage, packStore, "twin_a", "stg_core_boss", 3, {{ nowTs: now + 10 }}
            );
            const gift1 = await claimDailyGift(
              storage, packStore, "twin_a", {{ nowTs: now + 20 }}
            );
            assert.ok(WISHLIST_PET_PART_IDS.includes(gift1.claimed_part_id));

            const day2 = now + 86400;
            const m2 = await buildParentMissionSummary(
              storage, packStore, "twin_a", {{ nowTs: day2 }}
            );
            await recordStageClearForRewards(
              storage, packStore, "twin_a", "stg_core_variety", 1, {{ nowTs: day2 + 5 }}
            );
            const clear2 = await recordStageClearForRewards(
              storage, packStore, "twin_a", "stg_eng", 1, {{ nowTs: day2 + 10 }}
            );
            assert.equal(clear2.daily_missions.completed_count, 3);
            const gift2 = await claimDailyGift(
              storage, packStore, "twin_a", {{ nowTs: day2 + 20 }}
            );

            // Check waterfall Tier 3 (spaced_review) & Tier 4 (track_variety) on clean profile
            const pT3 = {{
              profile_id: "p_t3", display_name: "T3", partner_id: "patrol_blue",
              is_active: 1, unlocked_parts: [],
            }};
            await storage.put("profiles", pT3);
            await storage.put("stage_progress", {{
              profile_id: "p_t3", stage_id: "stg_core_boss", status: "cleared",
              stars: 3, independent_rate: 1.0,
              cleared_at: now - 6 * 86400, updated_at: now - 6 * 86400,
            }});
            const wT3 = await selectHelperReviewStage(storage, packStore, "p_t3", now);
            assert.equal(wT3.reason_code, "spaced_review");

            const pT4 = {{
              profile_id: "p_t4", display_name: "T4", partner_id: "patrol_blue",
              is_active: 1, unlocked_parts: [],
            }};
            await storage.put("profiles", pT4);
            await storage.put("stage_progress", {{
              profile_id: "p_t4", stage_id: "stg_core_boss", status: "cleared",
              stars: 3, independent_rate: 1.0, cleared_at: now - 10, updated_at: now - 10,
            }});
            const wT4 = await selectHelperReviewStage(storage, packStore, "p_t4", now);
            assert.equal(wT4.reason_code, "track_variety");
            assert.notEqual(wT4.target_stage_id, "stg_core_boss");

            // Exhausted gift pool check -> already_collected_all: true
            const pAll = {{
              profile_id: "p_all", display_name: "All", partner_id: "patrol_blue", is_active: 1,
              unlocked_parts: [...WISHLIST_PET_PART_IDS, "prop_wand", "bg_star_5"],
            }};
            await storage.put("profiles", pAll);
            await storage.put("profile_reward_meta", {{
              profile_id: "p_all", reward_days_completed: 1, last_reward_date: "2027-01-01",
              unclaimed_gift_dates: ["2027-01-01"],
            }});
            await storage.put("daily_missions", {{
              profile_id: "p_all", local_date: "2027-01-01", missions: [], completed_count: 3,
              gift_earned: true, gift_claimed_at: null,
            }});
            const giftExhausted = await claimDailyGift(
              storage, packStore, "p_all", {{ nowTs: now }}
            );
            assert.equal(giftExhausted.already_collected_all, true);
            assert.equal(giftExhausted.claimed_part_id, null);

            // Locker guard + outfits + secret base validation
            await assert.rejects(
              () => validateAndSaveOutfit(storage, packStore, "twin_a", 1, {{
                label: "X", partner_id: "patrol_blue", equipped_parts: {{}}, source: "gear_locker"
              }}, {{ nowTs: day2 + 30, sessionProfileId: "twin_a" }}),
              /not active/
            );
            const {{ ledger, ledgerKey }} = await getTodayLedger(storage, "twin_a", day2 + 30);
            const opened = startLockerWindow(ledger, day2 + 30);
            await storage.put("parent_settings", {{ key: ledgerKey, value: opened.ledger }});

            const outfit = await validateAndSaveOutfit(storage, packStore, "twin_a", 1, {{
              label: "探險裝",
              partner_id: "patrol_blue",
              equipped_parts: {{ scene_bg: "bg_star_5", pet_companion: gift1.claimed_part_id }},
              source: "gear_locker",
            }}, {{ nowTs: day2 + 35, sessionProfileId: "twin_a" }});

            // Reject disallowed layer (scene_bg in placed_items), duplicate slot/part, >5 items
            await assert.rejects(
              () => validateAndSaveSecretBase(storage, packStore, "twin_a", {{
                scene_bg_part_id: "bg_star_5",
                placed_items: [{{ part_id: "bg_star_5", slot_index: 0 }}],
              }}, {{ nowTs: day2 + 36, sessionProfileId: "twin_a" }}),
              /not allowed/
            );
            await assert.rejects(
              () => validateAndSaveSecretBase(storage, packStore, "twin_a", {{
                scene_bg_part_id: "bg_star_5",
                placed_items: [
                  {{ part_id: gift1.claimed_part_id, slot_index: 0 }},
                  {{ part_id: gift1.claimed_part_id, slot_index: 1 }},
                ],
              }}, {{ nowTs: day2 + 37, sessionProfileId: "twin_a" }}),
              /Duplicate part_id/
            );
            await assert.rejects(
              () => validateAndSaveSecretBase(storage, packStore, "twin_a", {{
                scene_bg_part_id: "bg_star_5",
                placed_items: [
                  {{ part_id: gift1.claimed_part_id, slot_index: 5 }},
                ],
              }}, {{ nowTs: day2 + 38, sessionProfileId: "twin_a" }}),
              /must be in 0..4/
            );

            const base = await validateAndSaveSecretBase(storage, packStore, "twin_a", {{
              scene_bg_part_id: "bg_star_5",
              placed_items: [{{ part_id: gift1.claimed_part_id, slot_index: 2 }}],
            }}, {{ nowTs: day2 + 40, sessionProfileId: "twin_a" }});

            console.log(JSON.stringify({{ m1, clear1, gift1, m2, gift2, outfit, base }}));
            """
        )

        assert js_out["m1"] == py_m1
        assert js_out["clear1"] == py_clear_dict
        assert js_out["gift1"] == py_gift1
        assert js_out["m2"] == py_m2
        assert js_out["gift2"] == py_gift2
        assert js_out["outfit"] == py_outfit
        assert js_out["base"] == py_base
    finally:
        conn.close()
        bio.close()


def test_encounter_escalation_chinese_modes_and_loop_rescue_telemetry_parity(
    tmp_path: Path,
) -> None:
    """Verify L0 -> L2 -> guided_completion at 2 & 5 misses, Chinese quest modes,
    puzzle_loop_rescue telemetry, buildStageManifest, and syncStarMilestones parity."""
    settings, loader = _build_all9_pack_and_world(tmp_path)
    # Add a 3-mode Chinese pool and a math drill stage to verify 5-miss guided_completion
    pack_dir = tmp_path / "content_packs" / "v1.0.0"
    zh_multi_pool = {
        "pool_id": "pool_zh_multi",
        "interaction_type": "chinese_quest_v1",
        "concept_id": "zh_multi",
        "variants": [
            {
                "variant_id": "v_zh_blk",
                "pool_id": "pool_zh_multi",
                "active": True,
                "canonical_signature": ["zh_blk", ["b1"]],
                "story_panels": [],
                "payload": {
                    "mode": "block_build",
                    "difficulty_tier": 1,
                    "story_lines_zh": ["造句"],
                    "story_lines_ivs": ["造句"],
                    "question_zh": "排積木",
                    "question_ivs": "排積木",
                    "prompt_cue": _make_cue("Build", "組句"),
                    "closure_cue": _make_cue("Ok", "好"),
                    "blocks": [{"block_id": "b1", "label_zh": "貓", "label_ivs": "貓"}],
                    "expected_placements": {"b1": [0, 1]},
                },
            },
            {
                "variant_id": "v_zh_ord",
                "pool_id": "pool_zh_multi",
                "active": True,
                "canonical_signature": ["zh_ord", ["o1"]],
                "story_panels": [],
                "payload": {
                    "mode": "order_blocks",
                    "difficulty_tier": 2,
                    "story_lines_zh": ["順序"],
                    "story_lines_ivs": ["順序"],
                    "question_zh": "排順序",
                    "question_ivs": "排順序",
                    "prompt_cue": _make_cue("Order", "排序"),
                    "closure_cue": _make_cue("Ok", "好"),
                    "blocks": [
                        {"block_id": "b1", "label_zh": "先", "label_ivs": "先"},
                        {"block_id": "b2", "label_zh": "後", "label_ivs": "後"},
                    ],
                    "expected_order": ["b1", "b2"],
                },
            },
            {
                "variant_id": "v_zh_cond",
                "pool_id": "pool_zh_multi",
                "active": True,
                "canonical_signature": ["zh_cond", ["c1"]],
                "story_panels": [],
                "payload": {
                    "mode": "condition_pick",
                    "difficulty_tier": 3,
                    "story_lines_zh": ["條件"],
                    "story_lines_ivs": ["條件"],
                    "question_zh": "選條件",
                    "question_ivs": "選條件",
                    "prompt_cue": _make_cue("Pick", "挑選"),
                    "closure_cue": _make_cue("Ok", "好"),
                    "blocks": [
                        {"block_id": "c1", "label_zh": "雨傘", "label_ivs": "雨傘"},
                        {"block_id": "c2", "label_zh": "太陽", "label_ivs": "太陽"},
                    ],
                    "expected_ids": ["c1"],
                },
            },
        ],
    }
    (pack_dir / "pools" / "pool_zh_multi.json").write_text(
        json.dumps(zh_multi_pool, ensure_ascii=False), encoding="utf-8"
    )
    cg_path = pack_dir / "curriculum_graph.json"
    cg = json.loads(cg_path.read_text(encoding="utf-8"))
    cg["stages"].append(
        {
            "stage_id": "stg_zh_multi",
            "order": 6,
            "chapter": 1,
            "stage_track": "chinese_quest",
            "title_zh": "國語三模式",
            "title_ivs": "國語三模式",
            "biome_id": "b1",
            "dispatch_beat_id": "beat_1",
            "unlock_after_stage_id": None,
            "reward_part_ids": [],
            "slots": [
                {
                    "slot_id": "sl_zh_1",
                    "stage_id": "stg_zh_multi",
                    "slot_kind": "chinese_quest",
                    "subject_id": "chinese",
                    "concept_id": "zh_multi",
                    "interaction_type": "chinese_quest_v1",
                    "pool_ref": "pool_zh_multi",
                    "boss_damage_weight": 0,
                }
            ],
        }
    )
    cg_path.write_text(json.dumps(cg, ensure_ascii=False), encoding="utf-8")
    manifest_path = pack_dir / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["files_sha256"]["curriculum_graph.json"] = _sha256_bytes(cg_path.read_bytes())
    manifest["files_sha256"]["pools/pool_zh_multi.json"] = _sha256_bytes(
        (pack_dir / "pools" / "pool_zh_multi.json").read_bytes()
    )
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    loader = ContentLoader(settings)
    loader.reload()

    conn, bio = init_databases(settings)
    now = 1_800_000_000
    try:
        seed_database(conn, settings)
        conn.execute(
            "INSERT INTO devices (device_id, device_token_hash, ua_family, "
            "last_seen_at, created_at) VALUES ('dev_1', 'h', 'chromium', ?, ?);",
            (now, now),
        )
        conn.execute(
            "INSERT INTO sessions (session_id, profile_id, device_id, session_token_hash, "
            "content_pack_version, status, last_heartbeat_ts, lease_expires_at, created_at) "
            "VALUES ('sess_1', 'twin_a', 'dev_1', 'tok_h', 'v1.0.0', 'active', ?, ?, ?);",
            (now, now + 3600, now),
        )
        session = {
            "session_id": "sess_1",
            "profile_id": "twin_a",
            "device_id": "dev_1",
            "content_pack_version": "v1.0.0",
        }

        # 5 misses on stg_core_boss drill slot -> L0 -> L2 (at 2) -> guided_completion (at 5)
        st_start = encounter_service.start_stage(
            conn,
            loader,
            profile_id="twin_a",
            stage_id="stg_core_boss",
            pack_version="v1.0.0",
            now_ts=now,
        ).model_dump()
        cur_v = st_start["variant"]
        py_scaffolds = []
        for idx in range(5):
            resp = encounter_service.submit_attempt(
                conn,
                loader,
                session=session,
                req=EncounterAttemptRequest(
                    attempt_id=f"miss_{idx}",
                    turn_seq=idx + 1,
                    stage_id="stg_core_boss",
                    slot_id=cur_v["slot_id"],
                    variant_id=cur_v["variant_id"],
                    lock_step=1,
                    answer_payload={"op": "sub"},
                    latency_ms=200,
                ),
                now_ts=now + 1 + idx,
            ).model_dump()
            py_scaffolds.append(resp["scaffold_level"])
            cur_v = resp["next_variant"]
        assert py_scaffolds == ["L0", "L2", "L2", "L2", "guided_completion"]

        # Trigger loop_rescue telemetry on stg_logic_all
        encounter_service.start_stage(
            conn,
            loader,
            profile_id="twin_a",
            stage_id="stg_logic_all",
            pack_version="v1.0.0",
            now_ts=now + 10,
        )
        for idx, (fp, tp) in enumerate([(0, 1), (1, 0), (0, 1), (1, 0)]):
            encounter_service.submit_attempt(
                conn,
                loader,
                session=session,
                req=EncounterAttemptRequest(
                    attempt_id=f"osc_{idx}",
                    turn_seq=idx + 1,
                    stage_id="stg_logic_all",
                    slot_id="sl_hanoi",
                    variant_id="v_hanoi_2",
                    expected_step_seq=idx,
                    answer_payload={"action": "move", "from_peg": fp, "to_peg": tp},
                    latency_ms=100,
                ),
                now_ts=now + 11 + idx,
            )

        # Solve Chinese multi-mode variant deterministically
        zh_s = encounter_service.start_stage(
            conn,
            loader,
            profile_id="twin_a",
            stage_id="stg_zh_multi",
            pack_version="v1.0.0",
            now_ts=now + 20,
        ).model_dump()
        zh_v = zh_s["variant"]
        zh_ans_map = {
            "v_zh_blk": {"placements": {"b1": [0, 1]}},
            "v_zh_ord": {"order": ["b1", "b2"]},
            "v_zh_cond": {"selected_ids": ["c1"]},
        }
        py_zh_clear = encounter_service.submit_attempt(
            conn, loader, session=session,
            req=EncounterAttemptRequest(
                attempt_id="zh_m1", turn_seq=1, stage_id="stg_zh_multi",
                slot_id=zh_v["slot_id"], variant_id=zh_v["variant_id"],
                lock_step=None, answer_payload=zh_ans_map[zh_v["variant_id"]], latency_ms=200,
            ), now_ts=now + 21,
        ).model_dump()
        assert py_zh_clear["stage_cleared"] is True

        # Star milestone retroactive unlock + stage manifest parity
        conn.execute(
            "INSERT OR REPLACE INTO stage_progress (profile_id, stage_id, status, stars, "
            "independent_rate, cleared_at, updated_at) "
            "VALUES ('twin_a', 'stg_core_boss', 'cleared', 3, 1.0, ?, ?), "
            "('twin_a', 'stg_core_variety', 'cleared', 2, 0.8, ?, ?);",
            (now, now, now, now),
        )
        py_stars, py_retro = reward_service.sync_star_milestones(conn, loader, "twin_a")
        assert "bg_star_5" in py_retro
        py_manifest = encounter_service.build_stage_manifest(conn, loader.active_pack, "twin_a")

        storage_url = (OFFLINE_DIR / "storage_idb.js").as_uri()
        enc_url = (OFFLINE_DIR / "encounter_engine.js").as_uri()
        rew_url = (OFFLINE_DIR / "reward_engine.js").as_uri()
        world_dir = tmp_path / "world_registry"

        js_out = _run_node_json(
            f"""
            import assert from "node:assert/strict";
            import {{ OfflineStorage }} from {json.dumps(storage_url)};
            import {{
              startEncounter,
              submitAttempt,
              buildStageManifest,
            }} from {json.dumps(enc_url)};
            import {{ syncStarMilestones }} from {json.dumps(rew_url)};
            {_js_mock_pack_store_snippet(pack_dir, world_dir, "v1.0.0")}

            const storage = new OfflineStorage({{ inMemory: true, mode: "full" }});
            await storage.open();
            await storage.put("profiles", {{
              profile_id: "twin_a", display_name: "Twin A", partner_id: "patrol_blue",
              theme_color: "#3B82F6", is_active: 1, unlocked_parts: [], equipped_parts: {{}},
            }});
            const now = {now};

            const sStart = await startEncounter(
              storage, packStore, "twin_a", "stg_core_boss", {{ nowTs: now }}
            );
            let curV = sStart.variant;
            const scaffolds = [];
            for (let i = 0; i < 5; i += 1) {{
              const resp = await submitAttempt(storage, packStore, "twin_a", {{
                attempt_id: `miss_${{i}}`, turn_seq: i + 1, stage_id: "stg_core_boss",
                slot_id: curV.slot_id, variant_id: curV.variant_id,
                lock_step: 1, answer_payload: {{ op: "sub" }}, latency_ms: 200,
              }}, {{ nowTs: now + 1 + i }});
              scaffolds.push(resp.scaffold_level);
              curV = resp.next_variant;
            }}

            await startEncounter(
              storage, packStore, "twin_a", "stg_logic_all", {{ nowTs: now + 10 }}
            );
            const oscMoves = [[0, 1], [1, 0], [0, 1], [1, 0]];
            for (let i = 0; i < oscMoves.length; i += 1) {{
              await submitAttempt(storage, packStore, "twin_a", {{
                attempt_id: `osc_${{i}}`, turn_seq: i + 1, stage_id: "stg_logic_all",
                slot_id: "sl_hanoi", variant_id: "v_hanoi_2", expected_step_seq: i,
                answer_payload: {{
                  action: "move", from_peg: oscMoves[i][0], to_peg: oscMoves[i][1]
                }},
                latency_ms: 100,
              }}, {{ nowTs: now + 11 + i }});
            }}

            const zhS = await startEncounter(
              storage, packStore, "twin_a", "stg_zh_multi", {{ nowTs: now + 20 }}
            );
            const zhAnsMap = {json.dumps(zh_ans_map)};
            const zhClear = await submitAttempt(storage, packStore, "twin_a", {{
              attempt_id: "zh_m1", turn_seq: 1, stage_id: "stg_zh_multi",
              slot_id: zhS.variant.slot_id, variant_id: zhS.variant.variant_id,
              lock_step: null, answer_payload: zhAnsMap[zhS.variant.variant_id], latency_ms: 200,
            }}, {{ nowTs: now + 21 }});

            await storage.put("stage_progress", {{
              profile_id: "twin_a", stage_id: "stg_core_boss",
              status: "cleared", stars: 3, independent_rate: 1.0, cleared_at: now, updated_at: now,
            }});
            await storage.put("stage_progress", {{
              profile_id: "twin_a", stage_id: "stg_core_variety",
              status: "cleared", stars: 2, independent_rate: 0.8, cleared_at: now, updated_at: now,
            }});
            const starRes = await syncStarMilestones(storage, packStore, "twin_a");
            const manifest = await buildStageManifest(storage, packStore, "twin_a");
            const telEvents = await storage.getAll("telemetry_events");
            const loopTel = telEvents
              .filter((e) => e.event_type === "puzzle_loop_rescue")
              .map((e) => e.payload);

            console.log(JSON.stringify({{ scaffolds, zhClear, starRes, manifest, loopTel }}));
            """
        )

        assert js_out["scaffolds"] == py_scaffolds
        assert js_out["zhClear"] == py_zh_clear
        assert js_out["starRes"]["total_stars"] == py_stars
        assert js_out["starRes"]["newly_unlocked"] == py_retro
        assert [s["progress"] for s in js_out["manifest"]["stages"]] == [
            s["progress"] for s in py_manifest["stages"]
        ]
        py_loop_rows = [
            json.loads(r["payload_json"])
            for r in conn.execute(
                "SELECT payload_json FROM telemetry_events "
                "WHERE profile_id = 'twin_a' AND event_type = 'puzzle_loop_rescue';"
            ).fetchall()
        ]
        assert js_out["loopTel"] == py_loop_rows and len(py_loop_rows) >= 1
    finally:
        conn.close()
        bio.close()


def test_dual_axis_display_prefs_and_rewards_copy_parity(tmp_path: Path) -> None:
    """Verify Python profile_service/reward_service vs JS OfflineApiClient dual-axis i18n parity."""
    settings, loader = _build_all9_pack_and_world(tmp_path)
    pack_dir = tmp_path / "content_packs" / "v1.0.0"
    cg_path = pack_dir / "curriculum_graph.json"
    cg = json.loads(cg_path.read_text(encoding="utf-8"))
    cg["chapters"][0]["title_en"] = "Chapter 1: Parity Test"
    for stg in cg["stages"]:
        stg["title_en"] = f"EN:{stg['stage_id']}"
    cg_path.write_text(json.dumps(cg, ensure_ascii=False), encoding="utf-8")
    manifest_path = pack_dir / "manifest.json"
    pack_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    pack_manifest["files_sha256"]["curriculum_graph.json"] = _sha256_bytes(cg_path.read_bytes())
    manifest_path.write_text(json.dumps(pack_manifest), encoding="utf-8")
    loader = ContentLoader(settings)
    loader.reload()

    conn, bio = init_databases(settings)
    now = 1_800_000_000
    try:
        seed_database(conn, settings, now_ts=now)

        # 1. Global settings: en-US + cmn-TW (independent cross-combination)
        conn.execute(
            "INSERT OR REPLACE INTO parent_settings (key, value_json) "
            "VALUES ('ui_language', '\"en-US\"'), ('show_zhuyin', 'false'), "
            "('voice_locale', '\"cmn-TW\"'), ('zh_speech_mode', '\"off\"');"
        )
        conn.commit()

        twin_a_row = conn.execute(
            "SELECT * FROM profiles WHERE profile_id = 'twin_a';"
        ).fetchone()
        py_prefs_inherit = profile_service.resolve_effective_display_prefs(conn, twin_a_row)

        # 2. Explicit new-axis profile creation (must NOT be clobbered by default 'inherit')
        py_created_en = profile_service.create_profile(
            conn,
            ProfileCreateRequest(
                display_name="Kid En",
                partner_id="patrol_blue",
                profile_id="kid_en",
                ui_language_override="zh-TW",
                voice_locale_override="en-US+cmn-TW-tap",
            ),
            valid_partner_ids={"patrol_blue", "captain_milo"},
            now_ts=now,
        ).model_dump()
        kid_en_row = conn.execute(
            "SELECT * FROM profiles WHERE profile_id = 'kid_en';"
        ).fetchone()
        py_prefs_kid_en = profile_service.resolve_effective_display_prefs(conn, kid_en_row)

        # 3. Legacy-only update mirroring on twin_b
        py_updated_legacy = profile_service.update_profile(
            conn,
            "twin_b",
            ProfileUpdateRequest(
                show_zhuyin_override="off",
                zh_speech_mode_override="auto",
            ),
            valid_partner_ids={"patrol_blue", "captain_milo", "fire_red"},
        ).model_dump()
        twin_b_row = conn.execute(
            "SELECT * FROM profiles WHERE profile_id = 'twin_b';"
        ).fetchone()
        py_prefs_legacy = profile_service.resolve_effective_display_prefs(conn, twin_b_row)

        # 4. Update kid_en via new-axis only (must mirror legacy fields cleanly)
        py_updated_new = profile_service.update_profile(
            conn,
            "kid_en",
            ProfileUpdateRequest(
                ui_language_override="en-US",
                voice_locale_override="off",
            ),
            valid_partner_ids={"patrol_blue", "captain_milo"},
        ).model_dump()
        kid_en_after = conn.execute(
            "SELECT * FROM profiles WHERE profile_id = 'kid_en';"
        ).fetchone()
        py_prefs_kid_en_after = profile_service.resolve_effective_display_prefs(
            conn, kid_en_after
        )

        py_chapters = [
            c.model_dump()
            for c in telemetry_service.compute_chapter_progress(conn, loader.active_pack, "twin_a")
        ]
        py_missions = reward_service.build_parent_mission_summary(
            conn, loader, "twin_a", now_ts=now
        ).model_dump()

        offline_client_url = (OFFLINE_DIR / "offline_api_client.js").as_uri()
        storage_url = (OFFLINE_DIR / "storage_idb.js").as_uri()
        pack_store_url = (OFFLINE_DIR / "pack_store.js").as_uri()
        locales_index = json.loads(
            (REPO_ROOT / "web" / "locales" / "index.json").read_text(encoding="utf-8")
        )
        world_dir = tmp_path / "world_registry"
        wm_obj = {
            "world_assets_sha8": "12345678",
            "hq_name": "喵喵樹屋基地",
            "hq_name_en": "Cat Tree HQ",
            "characters": json.loads((world_dir / "characters.json").read_text(encoding="utf-8")),
            "avatar_parts": json.loads(
                (world_dir / "avatar_parts.json").read_text(encoding="utf-8")
            ),
            "rewards_copy": reward_service.DEFAULT_REWARDS_COPY,
        }

        audio_json = json.loads((pack_dir / "audio_manifest.json").read_text(encoding="utf-8"))
        rule_cat_json = json.loads(
            (pack_dir / "rule_feedback_catalog.json").read_text(encoding="utf-8")
        )
        cg_json = json.loads(cg_path.read_text(encoding="utf-8"))

        js_out = _run_node_json(
            f"""
            import assert from "node:assert/strict";
            import {{ OfflineApiClient }} from {json.dumps(offline_client_url)};
            import {{ OfflineStorage }} from {json.dumps(storage_url)};
            import {{ PackStore }} from {json.dumps(pack_store_url)};

            const curriculumObj = {json.dumps(cg_json)};
            const audioObj = {json.dumps(audio_json)};
            const ruleCatObj = {json.dumps(rule_cat_json)};
            const worldObj = {json.dumps(wm_obj)};
            const localesIndex = {json.dumps(locales_index)};

            const fetchFn = async (rawUrl) => {{
              const s = String(rawUrl);
              const ok = (data) => ({{ ok: true, status: 200, async json() {{ return data; }} }});
              if (s.includes("locales/index.json")) return ok(localesIndex);
              if (s.includes("curriculum_graph.json")) return ok(curriculumObj);
              if (s.includes("audio_manifest.json")) return ok(audioObj);
              if (s.includes("rule_feedback_catalog.json")) return ok(ruleCatObj);
              if (s.includes("world_manifest.json")) return ok(worldObj);
              return {{ ok: false, status: 404, async json() {{ return {{}}; }} }};
            }};

            const storage = new OfflineStorage({{ inMemory: true, mode: "full" }});
            await storage.open();
            await storage.put("profiles", {{
              profile_id: "twin_a", display_name: "哥哥", partner_id: "patrol_blue",
              theme_color: "#3B82F6", is_active: 1, sort_order: 0,
              unlocked_parts: [], equipped_parts: {{}},
            }});
            await storage.put("profiles", {{
              profile_id: "twin_b", display_name: "弟弟", partner_id: "fire_red",
              theme_color: "#EF4444", is_active: 1, sort_order: 1,
              unlocked_parts: [], equipped_parts: {{}},
            }});

            const packStore = new PackStore({{ config: {{ assetBase: "." }}, fetchFn }});
            await packStore.loadBootstrap();

            const client = new OfflineApiClient(
              {{ mode: "full", assetBase: ".", packVersion: "v1.0.0" }},
              {{ storage, packStore, fetchFn, sessionStorage: null, nowFn: () => {now} }}
            );
            await client.setupInitialPin("2468");

            await client.updateParentSettings({{
              ui_language: "en-US",
              voice_locale: "cmn-TW",
            }});

            const localesPayload = await client.getLocales();
            assert.equal(localesPayload.active_global_language, "en-US");
            assert.equal(localesPayload.active_global_voice, "cmn-TW");

            const twinAProf = await storage.get("profiles", "twin_a");
            const prefsInherit = await client._resolveDisplayPrefs(twinAProf);

            const createdEn = await client.createParentProfile({{
              display_name: "Kid En",
              partner_id: "patrol_blue",
              profile_id: "kid_en",
              ui_language_override: "zh-TW",
              voice_locale_override: "en-US+cmn-TW-tap",
              show_zhuyin_override: "inherit",
              zh_speech_mode_override: "inherit",
            }});
            const kidEnProf = await storage.get("profiles", "kid_en");
            const prefsKidEn = await client._resolveDisplayPrefs(kidEnProf);

            const updatedLegacy = await client.updateParentProfile("twin_b", {{
              show_zhuyin_override: "off",
              zh_speech_mode_override: "auto",
            }});
            const twinBProf = await storage.get("profiles", "twin_b");
            const prefsLegacy = await client._resolveDisplayPrefs(twinBProf);

            const updatedNew = await client.updateParentProfile("kid_en", {{
              ui_language_override: "en-US",
              voice_locale_override: "off",
            }});
            const kidEnAfter = await storage.get("profiles", "kid_en");
            const prefsKidEnAfter = await client._resolveDisplayPrefs(kidEnAfter);

            const overview = await client.getParentOverview();
            const twinADiag = overview.twins.find((t) => t.profile_id === "twin_a");
            const sessA = await client.startSession("twin_a", "fallback_tap");
            const reportJson = JSON.parse((await client.exportReportData("json")).content);
            const reportCsv = (await client.exportReportData("csv")).content;

            console.log(JSON.stringify({{
              prefsInherit,
              createdEn,
              prefsKidEn,
              updatedLegacy,
              prefsLegacy,
              updatedNew,
              prefsKidEnAfter,
              chapters: twinADiag.chapter_progress,
              missions: twinADiag.daily_missions_summary,
              rewardsCopy: overview.rewards_copy,
              sessDisplayPrefs: sessA.display_prefs,
              sessChapterTitleEn: sessA.stage_manifest.chapters[0].title_en,
              sessStageTitleEn: sessA.stage_manifest.stages[0].title_en,
              reportLocale: reportJson.locale,
              reportCsvHasHeader: reportCsv.startsWith("record_type,profile_id"),
            }}));
            """
        )

        assert js_out["prefsInherit"] == py_prefs_inherit
        assert (
            js_out["createdEn"]["ui_language_override"]
            == py_created_en["ui_language_override"]
        )
        assert (
            js_out["createdEn"]["voice_locale_override"]
            == py_created_en["voice_locale_override"]
        )
        assert (
            js_out["createdEn"]["show_zhuyin_override"]
            == py_created_en["show_zhuyin_override"]
        )
        assert (
            js_out["createdEn"]["zh_speech_mode_override"]
            == py_created_en["zh_speech_mode_override"]
        )
        assert js_out["prefsKidEn"] == py_prefs_kid_en
        assert (
            js_out["updatedLegacy"]["ui_language_override"]
            == py_updated_legacy["ui_language_override"]
        )
        assert (
            js_out["updatedLegacy"]["voice_locale_override"]
            == py_updated_legacy["voice_locale_override"]
        )
        assert js_out["prefsLegacy"] == py_prefs_legacy
        assert (
            js_out["updatedNew"]["ui_language_override"]
            == py_updated_new["ui_language_override"]
        )
        assert (
            js_out["updatedNew"]["voice_locale_override"]
            == py_updated_new["voice_locale_override"]
        )
        assert js_out["prefsKidEnAfter"] == py_prefs_kid_en_after
        assert js_out["chapters"] == py_chapters
        assert js_out["missions"] == py_missions
        assert js_out["rewardsCopy"] == reward_service.DEFAULT_REWARDS_COPY
        assert js_out["sessDisplayPrefs"] == py_prefs_inherit
        assert js_out["sessChapterTitleEn"] == "Chapter 1: Parity Test"
        assert js_out["sessStageTitleEn"].startswith("EN:")
        assert js_out["reportLocale"] == "en-US"
        assert js_out["reportCsvHasHeader"] is True
    finally:
        conn.close()
        bio.close()
