"""Shared pytest fixtures for Meow Quest M1 backend & OpenAPI contract tests."""

from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.config import Settings
from app.main import create_app


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def make_png_bytes(
    width: int = 64, height: int = 64, color: tuple[int, int, int] = (80, 160, 240)
) -> bytes:
    """Create valid minimal PNG bytes in memory for upload tests."""
    buf = io.BytesIO()
    Image.new("RGB", (width, height), color=color).save(buf, format="PNG")
    return buf.getvalue()


def make_jpeg_bytes(
    width: int = 64, height: int = 64, color: tuple[int, int, int] = (240, 160, 80)
) -> bytes:
    """Create valid minimal JPEG bytes in memory for upload tests."""
    buf = io.BytesIO()
    Image.new("RGB", (width, height), color=color).save(buf, format="JPEG")
    return buf.getvalue()


def _make_cue(
    text_en: str, plain_zh: str, ivs_zh: str, asset_id: str = "aud_test"
) -> dict[str, Any]:
    return {
        "cue_role": "prompt",
        "audio": {"asset_id": asset_id, "locale": "en-US", "duration_ms": 900},
        "transcript": {
            "en": text_en,
            "zh_tw": {"plain": plain_zh, "ivs": ivs_zh},
        },
        "zh_display_mode": "ivs_required",
    }


def _make_math_variant(
    variant_id: str,
    pool_id: str,
    op: str,
    a: int,
    b: int,
) -> dict[str, Any]:
    if op == "add":
        ans = a + b
        sig = ["add", sorted([a, b])]
        frame = "ten_frame_merge_v1"
        l1_opts = ["add", "sub"]
    elif op == "sub":
        ans = a - b
        sig = ["sub", [a, b]]
        frame = "ten_frame_take_v1"
        l1_opts = ["add", "sub"]
    else:
        ans = abs(a - b)
        sig = ["cmp_diff", [a, b]]
        frame = "bar_compare_v1"
        l1_opts = ["cmp_diff", "add"]

    # Ensure 4 unique non-negative options
    unique_opts: list[int] = []
    candidate = max(0, ans - 1)
    unique_opts.append(ans)
    while len(unique_opts) < 4:
        if candidate not in unique_opts:
            unique_opts.append(candidate)
        candidate += 1

    return {
        "variant_id": variant_id,
        "pool_id": pool_id,
        "active": True,
        "canonical_signature": sig,
        "layout_frame": frame,
        "story_panels": [
            {
                "partner_id": "patrol_blue",
                "item_id": "treat",
                "count": a,
                "cue": _make_cue(f"{a} treats.", f"有{a}個餅乾", f"有{a}個餅乾"),
            }
        ],
        "payload": {
            "op": op,
            "operands": [a, b],
            "answer": ans,
            "lock1_options": l1_opts,
            "lock1_answer": op,
            "lock2_options": unique_opts,
            "lock2_answer": ans,
            "visual_groups": [a, b],
            "en_text": f"{a} and {b} treats.",
            "zh_tw": "一共有幾個餅乾？",
        },
    }


def build_test_pack_and_world(root: Path, version: str = "v1.0.0") -> Path:
    """Create a complete SHA-256 verified test pack and world_registry under root."""
    pack_dir = root / "content_packs" / version
    (pack_dir / "pools").mkdir(parents=True, exist_ok=True)
    (pack_dir / "slots").mkdir(parents=True, exist_ok=True)
    (pack_dir / "audio").mkdir(parents=True, exist_ok=True)

    font_name = "bpmf_subset.12345678.woff2"
    font_bytes = b"wOF2" + b"\x00" * 64
    (pack_dir / font_name).write_bytes(font_bytes)

    audio_rel = "audio/aud_test.12345678.m4a"
    audio_bytes = b"FTYP_M4A_TEST_AUDIO_" + bytes(range(256)) * 2
    (pack_dir / audio_rel).write_bytes(audio_bytes)

    audio_manifest = {
        "schema_version": "1.0",
        "files": {
            "aud_test": {
                "file": audio_rel,
                "sha256": _sha256_bytes(audio_bytes),
                "duration_ms": 900,
                "locale": "en-US",
                "text": "Patrol Cat, go!",
                "human_verified": True,
            }
        },
    }

    curriculum = {
        "schema_version": "1.0",
        "stages": [
            {
                "stage_id": "stg_s1",
                "order": 1,
                "title_zh": "一號暖身任務",
                "title_ivs": "一號暖身任務",
                "biome_id": "biome_hq",
                "dispatch_beat_id": "beat_s1",
                "unlock_after_stage_id": None,
                "reward_part_ids": ["badge_rookie"],
                "slots": [
                    {
                        "slot_id": "slot_s1_1",
                        "stage_id": "stg_s1",
                        "slot_kind": "drill",
                        "subject_id": "math",
                        "concept_id": "add10",
                        "interaction_type": "two_lock_math_v1",
                        "pool_ref": "pool_s1_add",
                        "recharge_pool_ref": None,
                        "boss_damage_weight": 1,
                    },
                    {
                        "slot_id": "slot_s1_2",
                        "stage_id": "stg_s1",
                        "slot_kind": "drill",
                        "subject_id": "math",
                        "concept_id": "sub10",
                        "interaction_type": "two_lock_math_v1",
                        "pool_ref": "pool_s1_sub",
                        "recharge_pool_ref": None,
                        "boss_damage_weight": 1,
                    },
                ],
            },
            {
                "stage_id": "stg_s2",
                "order": 2,
                "title_zh": "二號湊十任務",
                "title_ivs": "二號湊十任務",
                "biome_id": "biome_hq",
                "dispatch_beat_id": "beat_s1",
                "unlock_after_stage_id": "stg_s1",
                "reward_part_ids": ["hat_patrol_blue"],
                "slots": [
                    {
                        "slot_id": "slot_s2_1",
                        "stage_id": "stg_s2",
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
                "stage_id": "stg_s4",
                "order": 4,
                "title_zh": "四號環保任務",
                "title_ivs": "四號環保任務",
                "biome_id": "biome_eco",
                "dispatch_beat_id": "beat_s1",
                "unlock_after_stage_id": None,
                "reward_part_ids": ["vest_eco_green"],
                "slots": [
                    {
                        "slot_id": "slot_s4_math",
                        "stage_id": "stg_s4",
                        "slot_kind": "drill",
                        "subject_id": "math",
                        "concept_id": "cmp20",
                        "interaction_type": "two_lock_math_v1",
                        "pool_ref": "pool_s4_cmp",
                        "recharge_pool_ref": None,
                        "boss_damage_weight": 1,
                    },
                    {
                        "slot_id": "slot_s4_eco",
                        "stage_id": "stg_s4",
                        "slot_kind": "story_beat",
                        "subject_id": "ethics",
                        "concept_id": "eco_sort",
                        "interaction_type": "micro_comic_v1",
                        "pool_ref": "pool_eco",
                        "recharge_pool_ref": None,
                        "boss_damage_weight": 0,
                    },
                ],
            },
            {
                "stage_id": "stg_s5",
                "order": 5,
                "title_zh": "五號頭目大戰",
                "title_ivs": "五號頭目大戰",
                "biome_id": "biome_boss",
                "dispatch_beat_id": "beat_s1",
                "unlock_after_stage_id": None,
                "reward_part_ids": ["hat_gold_captain", "frame_rescue_cruiser"],
                "slots": [
                    {
                        "slot_id": f"slot_s5_{i}",
                        "stage_id": "stg_s5",
                        "slot_kind": "boss_armor",
                        "subject_id": "math",
                        "concept_id": "add20",
                        "interaction_type": "two_lock_math_v1",
                        "pool_ref": "pool_s2_add",
                        "recharge_pool_ref": "pool_recharge",
                        "boss_damage_weight": 1,
                    }
                    for i in range(1, 5)
                ],
            },
        ],
    }

    pools = {
        "pool_s1_add": {
            "pool_id": "pool_s1_add",
            "interaction_type": "two_lock_math_v1",
            "concept_id": "add10",
            "variants": [
                _make_math_variant(f"v_s1_add_{i}", "pool_s1_add", "add", 2 + i, 3)
                for i in range(1, 5)
            ],
        },
        "pool_s1_sub": {
            "pool_id": "pool_s1_sub",
            "interaction_type": "two_lock_math_v1",
            "concept_id": "sub10",
            "variants": [
                _make_math_variant(f"v_s1_sub_{i}", "pool_s1_sub", "sub", 6 + i, 2)
                for i in range(1, 5)
            ],
        },
        "pool_s2_add": {
            "pool_id": "pool_s2_add",
            "interaction_type": "two_lock_math_v1",
            "concept_id": "add20",
            "variants": [
                _make_math_variant(f"v_s2_add_{i}", "pool_s2_add", "add", 7 + i, 6)
                for i in range(1, 5)
            ],
        },
        "pool_s4_cmp": {
            "pool_id": "pool_s4_cmp",
            "interaction_type": "two_lock_math_v1",
            "concept_id": "cmp20",
            "variants": [
                _make_math_variant(f"v_s4_cmp_{i}", "pool_s4_cmp", "cmp_diff", 10 + i, 4)
                for i in range(1, 5)
            ],
        },
        "pool_recharge": {
            "pool_id": "pool_recharge",
            "interaction_type": "two_lock_math_v1",
            "concept_id": "add10",
            "variants": [
                _make_math_variant(f"v_rec_{i}", "pool_recharge", "add", 1 + i, 2)
                for i in range(1, 5)
            ],
        },
        "pool_eco": {
            "pool_id": "pool_eco",
            "interaction_type": "micro_comic_v1",
            "concept_id": "eco_sort",
            "variants": [
                {
                    "variant_id": "v_eco_01",
                    "pool_id": "pool_eco",
                    "active": True,
                    "story_panels": [
                        {
                            "partner_id": "eco_green",
                            "item_id": "bottle",
                            "count": 1,
                            "cue": _make_cue("Sort the bottle.", "資源回收分類", "資源回收分類"),
                        }
                    ],
                    "payload": {
                        "panels": [
                            {
                                "partner_id": "eco_green",
                                "item_id": "bottle",
                                "count": 1,
                                "cue": _make_cue(
                                    "Sort the bottle.", "資源回收分類", "資源回收分類"
                                ),
                            }
                        ],
                        "question_cue": _make_cue("Which bin?", "要放哪一桶？", "要放哪一桶？"),
                        "options": [
                            {"option_id": "opt_recycle", "label": "Recycle"},
                            {"option_id": "opt_trash", "label": "Trash"},
                        ],
                        "correct_option_id": "opt_recycle",
                        "closure_cue": _make_cue(
                            "Into recycle bin!", "放進回收桶！", "放進回收桶！"
                        ),
                    },
                }
            ],
        },
    }

    files_sha: dict[str, str] = {}

    def _write_json(rel: str, obj: Any) -> None:
        raw = json.dumps(obj, ensure_ascii=False, indent=2).encode("utf-8")
        target = pack_dir / rel
        target.write_bytes(raw)
        files_sha[rel] = _sha256_bytes(raw)

    _write_json("curriculum_graph.json", curriculum)
    _write_json("audio_manifest.json", audio_manifest)
    files_sha[audio_rel] = _sha256_bytes(audio_bytes)

    for pid, pool_obj in pools.items():
        _write_json(f"pools/{pid}.json", pool_obj)

    for stg in curriculum["stages"]:
        for slot in stg["slots"]:
            _write_json(f"slots/{slot['slot_id']}.json", slot)

    # Collect codepoints from test strings + valid Chinese override sample
    sample_chars = set(
        "喵樹屋基地波赤丸橘寶桃芽一二三四五六七八九十個餅乾號暖身任務湊拆環保頭目大戰資源回收分類要放哪桶進共有幾數還"
    )
    base_codepoints = sorted({ord(c) for c in sample_chars} | set(range(ord("0"), ord("9") + 1)))
    ivs_pairs = [(ord("數"), 0xE01E1), (ord("還"), 0xE01E1)]

    manifest = {
        "content_schema_version": "1.0",
        "pack_version": version,
        "font_file": font_name,
        "font_sha256": _sha256_bytes(font_bytes),
        "font_source": "fallback_stub",
        "ivs_verified": False,
        "base_codepoints": base_codepoints,
        "ivs_pairs": ivs_pairs,
        "files_sha256": files_sha,
        "created_at": "2026-12-27T00:00:00Z",
    }
    manifest_bytes = json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8")
    (pack_dir / "manifest.json").write_bytes(manifest_bytes)

    active_pointer = {
        "active_version": version,
        "manifest_sha256": _sha256_bytes(manifest_bytes),
        "updated_at": "2026-12-27T00:00:00Z",
    }
    (root / "content_packs" / "active_pack.json").write_text(
        json.dumps(active_pointer, indent=2), encoding="utf-8"
    )

    # World registry
    wr = root / "world_registry"
    (wr / "assets").mkdir(parents=True, exist_ok=True)
    (wr / "assets" / "cat_patrol.svg").write_text(
        "<svg xmlns='http://www.w3.org/2000/svg'/>", encoding="utf-8"
    )

    (wr / "characters.json").write_text(
        json.dumps(
            {
                "patrol_blue": {"character_id": "patrol_blue", "display_name": "波波"},
                "fire_red": {"character_id": "fire_red", "display_name": "赤丸"},
                "eco_green": {"character_id": "eco_green", "display_name": "芽芽"},
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    (wr / "vehicles.json").write_text(json.dumps({"cruiser": {"id": "cruiser"}}), encoding="utf-8")
    (wr / "bosses.json").write_text(json.dumps({"boss_1": {"id": "boss_1"}}), encoding="utf-8")
    (wr / "biomes.json").write_text(json.dumps({"biome_hq": {"id": "biome_hq"}}), encoding="utf-8")
    (wr / "sfx.json").write_text(json.dumps({"chime": {"id": "chime"}}), encoding="utf-8")
    (wr / "mission_dispatch.json").write_text(
        json.dumps(
            {
                "beat_s1": {
                    "beat_id": "beat_s1",
                    "stage_id": "stg_s1",
                    "partner_id": "patrol_blue",
                    "dispatch_cue": _make_cue("Patrol Cat, go!", "出發救援！", "出發救援！"),
                    "victory_cue": _make_cue("Great rescue!", "任務完成！", "任務完成！"),
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    (wr / "avatar_parts.json").write_text(
        json.dumps(
            {
                "badge_rookie": {
                    "part_id": "badge_rookie",
                    "layer": "chest_badge",
                    "name_zh": "新手徽章",
                    "name_ivs": "新手徽章",
                    "asset_path": "cat_patrol.svg",
                    "unlock_stage_id": "stg_s1",
                },
                "hat_patrol_blue": {
                    "part_id": "hat_patrol_blue",
                    "layer": "headgear",
                    "name_zh": "偵探帽",
                    "name_ivs": "偵探帽",
                    "asset_path": "cat_patrol.svg",
                    "unlock_stage_id": "stg_s2",
                },
                "vest_eco_green": {
                    "part_id": "vest_eco_green",
                    "layer": "uniform_body",
                    "name_zh": "環保背心",
                    "name_ivs": "環保背心",
                    "asset_path": "cat_patrol.svg",
                    "unlock_stage_id": "stg_s4",
                },
                "hat_gold_captain": {
                    "part_id": "hat_gold_captain",
                    "layer": "headgear",
                    "name_zh": "金隊長帽",
                    "name_ivs": "金隊長帽",
                    "asset_path": "cat_patrol.svg",
                    "unlock_stage_id": "stg_s5",
                },
                "frame_rescue_cruiser": {
                    "part_id": "frame_rescue_cruiser",
                    "layer": "vehicle_frame",
                    "name_zh": "救援車框",
                    "name_ivs": "救援車框",
                    "asset_path": "cat_patrol.svg",
                    "unlock_stage_id": "stg_s5",
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    return pack_dir


@pytest.fixture()
def test_workspace(tmp_path: Path) -> Path:
    build_test_pack_and_world(tmp_path, version="v1.0.0")
    return tmp_path


@pytest.fixture()
def app_settings(test_workspace: Path) -> Settings:
    return Settings(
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
        world_registry_local_dir=test_workspace / "world_registry" / "local",
        assets_manifest_path=test_workspace / "assets_manifest.json",
        tls_cert_file=None,
        tls_key_file=None,
        parent_pin_initial="2468",
    )


@pytest.fixture()
def fastapi_app(app_settings: Settings) -> Any:
    return create_app(app_settings)


@pytest.fixture()
def client(fastapi_app: Any) -> Any:
    with TestClient(fastapi_app) as c:
        yield c


def login_parent(client: TestClient, pin: str = "2468") -> None:
    resp = client.post("/api/v1/parent/login", json={"pin": pin})
    assert resp.status_code == 200, resp.text


def pair_device(client: TestClient, ua_family: str = "chromium") -> str:
    login_parent(client)
    code_resp = client.post("/api/v1/parent/devices/pair-code")
    assert code_resp.status_code == 200
    code = code_resp.json()["pair_code"]
    pair_resp = client.post(
        "/api/v1/auth/pair-device",
        json={"pair_code": code, "ua_family": ua_family},
    )
    assert pair_resp.status_code == 200, pair_resp.text
    return str(pair_resp.json()["device_id"])


def build_fast_v15_test_pack(
    packs_root: Path,
    version: str = "v1.5.0-test",
    *,
    include_zh_audio: bool = False,
) -> Path:
    """Build a verified test pack in ~1s using shared silent .m4a file(s)."""
    from datetime import UTC, datetime

    from tools.build_audio_gemini import (
        collect_audio_cues,
        collect_zh_audio_cues,
        synthesize_mock_silence_m4a,
    )
    from tools.compile_bpmf_font import compile_bpmf_font
    from tools.expand_and_validate import expand_and_validate_all

    repo_root = Path(__file__).resolve().parents[1]
    content_src_dir = repo_root / "content_src"
    world_dir = repo_root / "world_registry"

    expanded = expand_and_validate_all(content_src_dir, world_dir)
    pack_dir = packs_root / version
    (pack_dir / "audio").mkdir(parents=True, exist_ok=True)
    (pack_dir / "pools").mkdir(parents=True, exist_ok=True)
    (pack_dir / "slots").mkdir(parents=True, exist_ok=True)

    font_meta = compile_bpmf_font(
        content_src_dir=content_src_dir,
        world_dir=world_dir,
        output_dir=pack_dir,
        strict=True,
        expanded=expanded,
    )

    mock_rel = "audio/shared_mock.m4a"
    mock_path = pack_dir / mock_rel
    dur_ms = synthesize_mock_silence_m4a("hello", mock_path)
    mock_sha = _sha256_bytes(mock_path.read_bytes())

    cues = collect_audio_cues(expanded)
    audio_files: dict[str, Any] = {}
    for asset_id, cue in cues.items():
        audio_files[asset_id] = {
            "file": mock_rel,
            "sha256": mock_sha,
            "duration_ms": dur_ms,
            "locale": cue["locale"],
            "text": cue["text"],
            "voice": "mock",
            "speaker_id": cue["speaker_id"],
            "human_verified": False,
        }

    # Patch duration_ms inside expanded cues
    for pool in expanded["pools"].values():
        for var in pool["variants"]:
            for panel in var.get("story_panels", []):
                panel["cue"]["audio"]["duration_ms"] = dur_ms
            pay = var.get("payload", {})
            for k in ("prompt_cue", "question_cue", "closure_cue"):
                if isinstance(pay.get(k), dict):
                    pay[k]["audio"]["duration_ms"] = dur_ms

    files_sha: dict[str, str] = {
        mock_rel: mock_sha,
        font_meta["font_file"]: font_meta["font_sha256"],
    }

    zh_audio_files: dict[str, Any] = {}
    if include_zh_audio:
        zh_dir = pack_dir / "audio" / "zh"
        zh_dir.mkdir(parents=True, exist_ok=True)
        zh_mock_rel = "audio/zh/shared_mock_zh.m4a"
        zh_mock_path = pack_dir / zh_mock_rel
        zh_dur_ms = synthesize_mock_silence_m4a("你好", zh_mock_path, is_zh=True)
        zh_mock_sha = _sha256_bytes(zh_mock_path.read_bytes())
        files_sha[zh_mock_rel] = zh_mock_sha
        for zk, zc in collect_zh_audio_cues(expanded).items():
            zh_audio_files[zk] = {
                "file": zh_mock_rel,
                "sha256": zh_mock_sha,
                "duration_ms": zh_dur_ms,
                "locale": "cmn-TW",
                "text": zc["text"],
                "voice": "mock-zh",
                "speaker_id": zc["speaker_id"],
                "human_verified": False,
            }

    def _write_json(rel: str, obj: Any) -> None:
        raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        dest = pack_dir / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(raw)
        files_sha[rel] = _sha256_bytes(raw)

    _write_json("curriculum_graph.json", expanded["curriculum_graph"])
    _write_json("rule_feedback_catalog.json", expanded.get("rule_feedback_catalog", {}))
    _write_json(
        "audio_manifest.json",
        {
            "schema_version": "1.0",
            "mock_silence": True,
            "generated_new": 1 + (1 if include_zh_audio else 0),
            "cached_reused": 0,
            "remaining_uncached": 0,
            "files": audio_files,
            "zh_files": zh_audio_files,
            "zh_audio_count": len(zh_audio_files),
        },
    )
    for slot_id, slot_obj in expanded["slots"].items():
        _write_json(f"slots/{slot_id}.json", slot_obj)
    for pool_id, pool_obj in expanded["pools"].items():
        _write_json(f"pools/{pool_id}.json", pool_obj)

    manifest = {
        "content_schema_version": "1.0",
        "pack_version": version,
        "font_file": font_meta["font_file"],
        "font_sha256": font_meta["font_sha256"],
        "font_source": font_meta["font_source"],
        "ivs_verified": font_meta["ivs_verified"],
        "base_codepoints": font_meta["base_codepoints"],
        "ivs_pairs": font_meta["ivs_pairs"],
        "files_sha256": files_sha,
        "created_at": datetime.now(UTC).isoformat(),
    }
    manifest_raw = json.dumps(manifest, ensure_ascii=False).encode("utf-8")
    (pack_dir / "manifest.json").write_bytes(manifest_raw)

    active_pack_path = packs_root / "active_pack.json"
    active_pack_path.write_text(
        json.dumps(
            {
                "active_version": version,
                "manifest_sha256": _sha256_bytes(manifest_raw),
                "updated_at": datetime.now(UTC).isoformat(),
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    return active_pack_path
