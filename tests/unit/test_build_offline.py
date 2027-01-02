"""Unit tests for tools/build_offline.py, PWA manifest/SW, and hard privacy audit gate."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from collections import deque
from pathlib import Path

import pytest

from tools.build_offline import (
    OfflineBuildError,
    PrivacyAuditError,
    build_offline,
    main,
    run_privacy_audit,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
PACK_V190 = REPO_ROOT / "content_packs" / "v1.9.0"

EXPECTED_9_INTERACTION_TYPES = {
    "two_lock_math_v1",
    "micro_comic_v1",
    "clock_face_v1",
    "fraction_v1",
    "tower_hanoi_v1",
    "rule_grid_v1",
    "math_path_v1",
    "english_quest_v1",
    "chinese_quest_v1",
}
EXPECTED_4_TRACKS = {"core", "logic_challenge", "english_quest", "chinese_quest"}


def _extract_offline_config(html_text: str) -> dict:
    match = re.search(
        r'<script\s+id="mq-offline-config"\s+type="application/json">(.*?)</script>',
        html_text,
        re.DOTALL,
    )
    assert match is not None, "Missing <script id='mq-offline-config'> block"
    return json.loads(match.group(1))


def _dir_size_bytes(root: Path) -> int:
    return sum(p.stat().st_size for p in root.rglob("*") if p.is_file())


def _create_synthetic_pack(
    packs_dir: Path,
    world_dir: Path,
    web_dir: Path,
    version: str = "v0.0.1-test",
) -> None:
    """Create a minimal self-contained synthetic pack + world + web fixture in tmp_path."""
    pack_dir = packs_dir / version
    (pack_dir / "pools").mkdir(parents=True, exist_ok=True)
    (pack_dir / "audio" / "zh").mkdir(parents=True, exist_ok=True)

    font_file = "bpmf_subset.test.woff2"
    (pack_dir / font_file).write_bytes(b"wOF2-TEST-FONT")

    # Two dummy audio files
    (pack_dir / "audio" / "aud_1.m4a").write_bytes(b"M4A-EN-1")
    (pack_dir / "audio" / "aud_2.m4a").write_bytes(b"M4A-EN-2")
    (pack_dir / "audio" / "zh" / "aud_1.m4a").write_bytes(b"M4A-ZH-1")
    (pack_dir / "audio" / "zh" / "zh_story_v1.m4a").write_bytes(b"M4A-ZH-STORY-1")

    (pack_dir / "manifest.json").write_text(
        json.dumps(
            {
                "content_schema_version": "1.0",
                "pack_version": version,
                "font_file": font_file,
                "font_source": "BpmfGenSenRounded-Regular",
                "ivs_verified": True,
            }
        ),
        encoding="utf-8",
    )
    (pack_dir / "audio_manifest.json").write_text(
        json.dumps(
            {
                "schema_version": "1.0",
                "files": {
                    "aud_1": {"file": "audio/aud_1.m4a", "locale": "en-US", "duration_ms": 500},
                    "aud_2": {"file": "audio/aud_2.m4a", "locale": "en-US", "duration_ms": 500},
                },
                "zh_files": {
                    "aud_1": {"file": "audio/zh/aud_1.m4a", "locale": "cmn-TW", "duration_ms": 500},
                    "zh_story_v1": {
                        "file": "audio/zh/zh_story_v1.m4a",
                        "locale": "cmn-TW",
                        "duration_ms": 500,
                    },
                },
                "zh_audio_count": 2,
            }
        ),
        encoding="utf-8",
    )
    (pack_dir / "rule_feedback_catalog.json").write_text(
        json.dumps({"schema_version": "1.0", "cues": {}}),
        encoding="utf-8",
    )
    (pack_dir / "pools" / "pool_core_1.json").write_text(
        json.dumps(
            {
                "pool_id": "pool_core_1",
                "interaction_type": "two_lock_math_v1",
                "concept_id": "math_add",
                "variants": [
                    {
                        "variant_id": "v1",
                        "story_panels": [{"cue": {"audio": {"asset_id": "aud_1"}}}],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    (pack_dir / "pools" / "pool_logic_1.json").write_text(
        json.dumps(
            {
                "pool_id": "pool_logic_1",
                "interaction_type": "tower_hanoi_v1",
                "concept_id": "logic_hanoi",
                "variants": [
                    {
                        "variant_id": "v2",
                        "payload": {"onboarding_cues": [{"audio": {"asset_id": "aud_2"}}]},
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    (pack_dir / "curriculum_graph.json").write_text(
        json.dumps(
            {
                "schema_version": "1.0",
                "chapters": [
                    {
                        "chapter_index": 1,
                        "title_zh": "第 1 章",
                        "title_ivs": "第1章",
                        "biome_id": "b1",
                    },
                    {
                        "chapter_index": 2,
                        "title_zh": "第 2 章",
                        "title_ivs": "第2章",
                        "biome_id": "b1",
                    },
                ],
                "stages": [
                    {
                        "stage_id": "syn_core_1",
                        "order": 1,
                        "chapter": 1,
                        "title_zh": "Core 1",
                        "title_ivs": "Core 1",
                        "biome_id": "b1",
                        "dispatch_beat_id": "beat_1",
                        "unlock_after_stage_id": None,
                        "reward_part_ids": ["badge_test"],
                        "slots": [
                            {
                                "slot_id": "s1",
                                "stage_id": "syn_core_1",
                                "slot_kind": "drill",
                                "subject_id": "math",
                                "concept_id": "math_add",
                                "interaction_type": "two_lock_math_v1",
                                "pool_ref": "pool_core_1",
                            }
                        ],
                    },
                    {
                        "stage_id": "syn_core_2",
                        "order": 2,
                        "chapter": 1,
                        "title_zh": "Core 2",
                        "title_ivs": "Core 2",
                        "biome_id": "b1",
                        "dispatch_beat_id": "beat_1",
                        "unlock_after_stage_id": "syn_core_1",
                        "reward_part_ids": [],
                        "slots": [
                            {
                                "slot_id": "s2",
                                "stage_id": "syn_core_2",
                                "slot_kind": "drill",
                                "subject_id": "math",
                                "concept_id": "math_add",
                                "interaction_type": "two_lock_math_v1",
                                "pool_ref": "pool_core_1",
                            }
                        ],
                    },
                    {
                        "stage_id": "syn_logic_1",
                        "order": 3,
                        "chapter": 2,
                        "stage_track": "logic_challenge",
                        "title_zh": "Logic 1",
                        "title_ivs": "Logic 1",
                        "biome_id": "b1",
                        "dispatch_beat_id": "beat_1",
                        "unlock_after_stage_id": "syn_core_2",
                        "reward_part_ids": [],
                        "slots": [
                            {
                                "slot_id": "s3",
                                "stage_id": "syn_logic_1",
                                "slot_kind": "logic_challenge",
                                "subject_id": "logic",
                                "concept_id": "logic_hanoi",
                                "interaction_type": "tower_hanoi_v1",
                                "pool_ref": "pool_logic_1",
                            }
                        ],
                    },
                ],
            }
        ),
        encoding="utf-8",
    )

    # Minimal public world_registry
    (world_dir / "assets" / "characters").mkdir(parents=True, exist_ok=True)
    (world_dir / "assets" / "characters" / "captain_milo.svg").write_text(
        "<svg xmlns='http://www.w3.org/2000/svg'/>", encoding="utf-8"
    )
    (world_dir / "characters.json").write_text(
        json.dumps(
            {
                "captain_milo": {
                    "character_id": "captain_milo",
                    "display_name": "米樂隊長",
                    "zh_ivs": "米樂隊長",
                    "theme_color": "#F59E0B",
                    "asset_path": "characters/captain_milo.svg",
                }
            }
        ),
        encoding="utf-8",
    )
    (world_dir / "avatar_parts.json").write_text(
        json.dumps(
            {
                "badge_test": {
                    "part_id": "badge_test",
                    "layer": "chest_badge",
                    "name_zh": "測試徽章",
                    "name_ivs": "測試徽章",
                    "asset_path": "characters/captain_milo.svg",
                    "unlock_stage_id": "syn_core_1",
                }
            }
        ),
        encoding="utf-8",
    )
    for empty_name in (
        "vehicles.json",
        "bosses.json",
        "biomes.json",
        "sfx.json",
        "mission_dispatch.json",
    ):
        (world_dir / empty_name).write_text("{}", encoding="utf-8")

    # Minimal web dir (copy real manifest.webmanifest and sw.js + minimal html/styles/js)
    (web_dir / "styles").mkdir(parents=True, exist_ok=True)
    (web_dir / "js").mkdir(parents=True, exist_ok=True)
    (web_dir / "styles" / "base.css").write_text("body{}", encoding="utf-8")
    (web_dir / "js" / "ui_workspace.js").write_text("export {};", encoding="utf-8")
    (web_dir / "js" / "parent_dashboard.js").write_text("export {};", encoding="utf-8")
    shutil.copy2(REPO_ROOT / "web" / "index.html", web_dir / "index.html")
    shutil.copy2(REPO_ROOT / "web" / "parent.html", web_dir / "parent.html")
    shutil.copy2(REPO_ROOT / "web" / "font_audit.html", web_dir / "font_audit.html")
    shutil.copy2(REPO_ROOT / "web" / "manifest.webmanifest", web_dir / "manifest.webmanifest")
    shutil.copy2(REPO_ROOT / "web" / "sw.js", web_dir / "sw.js")


@pytest.mark.skipif(not PACK_V190.is_dir(), reason="content_packs/v1.9.0 not present")
def test_build_offline_demo_v190_cli(tmp_path: Path) -> None:
    """Build --mode demo from v1.9.0 via CLI into tmp_path and verify size, chain, and assets."""
    out_dir = tmp_path / "dist_demo"
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "tools.build_offline",
            "--pack-version",
            "v1.9.0",
            "--mode",
            "demo",
            "--out",
            str(out_dir),
        ],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"stderr: {proc.stderr}\nstdout: {proc.stdout}"

    # Size <= 30 MB
    total_bytes = _dir_size_bytes(out_dir)
    assert total_bytes <= 30 * 1024 * 1024, f"Demo build too large: {total_bytes} bytes"

    # font_audit.html excluded
    assert not (out_dir / "font_audit.html").exists()

    # HTML config & relative paths
    index_html = (out_dir / "index.html").read_text(encoding="utf-8")
    parent_html = (out_dir / "parent.html").read_text(encoding="utf-8")
    assert 'href="./manifest.webmanifest"' in index_html
    assert 'href="./manifest.webmanifest"' in parent_html
    assert 'href="./styles/base.css?v=v1.9.0"' in index_html
    assert 'src="./js/ui_workspace.js?v=v1.9.0"' in index_html
    assert 'src="./js/parent_dashboard.js?v=v1.9.0"' in parent_html
    assert "./pack-assets/bpmf_subset." in index_html

    cfg_index = _extract_offline_config(index_html)
    cfg_parent = _extract_offline_config(parent_html)
    assert cfg_index == cfg_parent
    assert cfg_index["mode"] == "demo"
    assert cfg_index["assetBase"] == "."
    assert cfg_index["packVersion"] == "v1.9.0"
    assert cfg_index["demoRelaxedQuota"] is True
    assert cfg_index["showDemoBanner"] is True
    assert cfg_index["fontSource"] == "BpmfGenSenRounded-Regular"
    assert cfg_index["ivsVerified"] is True
    assert (out_dir / "pack-assets" / cfg_index["fontFile"]).is_file()

    # Curriculum graph: 15 stages, all 4 tracks, all 9 interaction types, valid per-track chain
    cg = json.loads((out_dir / "pack-assets" / "curriculum_graph.json").read_text(encoding="utf-8"))
    stages = cg["stages"]
    assert len(stages) == 15
    assert {s.get("stage_track") or "core" for s in stages} == EXPECTED_4_TRACKS
    itypes = {sl["interaction_type"] for s in stages for sl in s["slots"]}
    assert itypes == EXPECTED_9_INTERACTION_TYPES

    # Chapters filtered to non-empty chapters only
    used_chapters = {s["chapter"] for s in stages if s.get("chapter") is not None}
    assert {c["chapter_index"] for c in cg["chapters"]} == used_chapters

    # Verify reachability & no cycles per track
    by_id = {s["stage_id"]: s for s in stages}
    roots = [s for s in stages if s["unlock_after_stage_id"] is None]
    assert {s.get("stage_track") or "core" for s in roots} == EXPECTED_4_TRACKS
    children: dict[str, list[str]] = {}
    for s in stages:
        parent = s["unlock_after_stage_id"]
        if parent is not None:
            assert parent in by_id
            children.setdefault(parent, []).append(s["stage_id"])
    visited: set[str] = set()
    q = deque(s["stage_id"] for s in roots)
    while q:
        cur = q.popleft()
        assert cur not in visited
        visited.add(cur)
        q.extend(children.get(cur, []))
    assert visited == set(by_id.keys())

    # Verify every referenced pool + English/Chinese modes + trimmed audio manifest
    eng_modes: set[str] = set()
    zh_modes: set[str] = set()
    for s in stages:
        for sl in s["slots"]:
            for key in ("pool_ref", "recharge_pool_ref"):
                pref = sl.get(key)
                if pref:
                    pool_path = out_dir / "pack-assets" / "pools" / f"{pref}.json"
                    assert pool_path.is_file(), f"Missing pool {pref}"
                    pdata = json.loads(pool_path.read_text(encoding="utf-8"))
                    for var in pdata.get("variants", []):
                        mode_val = var.get("payload", {}).get("mode")
                        if pdata.get("interaction_type") == "english_quest_v1" and mode_val:
                            eng_modes.add(mode_val)
                        if pdata.get("interaction_type") == "chinese_quest_v1" and mode_val:
                            zh_modes.add(mode_val)
    assert eng_modes == {"listen_picture", "phonics_letter", "sentence_scene"}
    assert zh_modes == {"block_build", "order_blocks", "condition_pick", "body_action"}

    am = json.loads((out_dir / "pack-assets" / "audio_manifest.json").read_text(encoding="utf-8"))
    assert 0 < len(am["files"]) < 2603
    assert 0 < len(am["zh_files"]) < 3087
    assert any(k.startswith("zh_story_") for k in am["zh_files"])
    for entry in (*am["files"].values(), *am["zh_files"].values()):
        assert (out_dir / "pack-assets" / entry["file"]).is_file()

    # World manifest normalization
    wm = json.loads((out_dir / "world-assets" / "world_manifest.json").read_text(encoding="utf-8"))
    assert wm["hq_name"] == "喵喵樹屋基地"
    assert wm["hq_name_en"] == "Cat Tree HQ"
    assert isinstance(wm.get("rewards_copy"), dict)
    assert wm["rewards_copy"]["missions"]["explore_new"]["title_en"]
    assert wm["rewards_copy"]["gift_unbox"]["heading_en"]
    assert len(wm.get("world_assets_sha8", "")) == 8
    for char in wm["characters"].values():
        assert char.get("display_name_en")
    for part in wm["avatar_parts"].values():
        assert part["unlock_source"] in {"stage", "daily_gift", "star_milestone"}
        assert part["rarity"] in {"common", "cute", "special"}

    # demo_seed.json
    seed = json.loads((out_dir / "demo_seed.json").read_text(encoding="utf-8"))
    profiles = {p["profile_id"]: p for p in seed["profiles"]}
    assert set(profiles.keys()) == {"demo_hero", "demo_rookie"}
    assert profiles["demo_hero"]["ui_language"] is None
    assert profiles["demo_hero"]["voice_locale"] is None
    assert profiles["demo_hero"]["display_name_en"] == "Demo Captain"
    assert profiles["demo_rookie"]["ui_language"] is None
    assert profiles["demo_rookie"]["voice_locale"] is None
    assert profiles["demo_rookie"]["display_name_en"] == "Rookie Explorer"
    seed_settings = {s["key"]: s["value"] for s in seed["parent_settings"]}
    assert seed_settings["ui_language"] == "zh-TW-bpmf"
    assert seed_settings["voice_locale"] == "en-US"
    assert {"pet_eagle", "pet_panda", "pet_sheep", "bg_treehouse_picnic", "prop_star_wand"} <= set(
        profiles["demo_hero"]["unlocked_parts"]
    )
    assert seed["profile_reward_meta"][0]["unclaimed_gift_dates"] == ["2027-01-01"]
    assert len(seed["profile_outfits"]) == 2
    hero_prog = [r for r in seed["stage_progress"] if r["profile_id"] == "demo_hero"]
    rookie_prog = [r for r in seed["stage_progress"] if r["profile_id"] == "demo_rookie"]
    assert len(hero_prog) == 15 and all(r["status"] == "cleared" for r in hero_prog)
    assert len([r for r in rookie_prog if r["status"] == "available"]) == 4

    # Dynamic locales/ copy & precache verification
    locales_index = out_dir / "locales" / "index.json"
    assert locales_index.is_file()
    index_obj = json.loads(locales_index.read_text(encoding="utf-8"))
    expected_locale_urls = {"./locales/index.json"}
    for lang_entry in index_obj.get("languages", []):
        for field in ("resource_file", "content_overlay_file"):
            rel = lang_entry.get(field)
            if rel:
                assert (out_dir / "locales" / rel).is_file()
                expected_locale_urls.add(f"./locales/{rel}")

    sw_text = (out_dir / "sw.js").read_text(encoding="utf-8")
    assert "./locales/index.json" in sw_text
    assert '"/locales/"' in sw_text

    # PWA manifest & precache_manifest.json
    webmanifest = json.loads((out_dir / "manifest.webmanifest").read_text(encoding="utf-8"))
    assert webmanifest["start_url"] == "./index.html"
    assert webmanifest["scope"] == "./"
    precache = json.loads((out_dir / "precache_manifest.json").read_text(encoding="utf-8"))
    assert "./demo_seed.json" in precache["app_shell"]
    assert expected_locale_urls <= set(precache["app_shell"])
    assert len(precache["groups"]) >= 2
    for grp in precache["groups"]:
        assert grp["locale"] in {"en-US", "cmn-TW"}
        assert len(grp["urls"]) > 0
        disk_sum = 0
        for u in grp["urls"]:
            f = out_dir / u.removeprefix("./")
            assert f.is_file()
            disk_sum += f.stat().st_size
        assert grp["total_bytes"] == disk_sum


def test_build_offline_full_and_base_path(tmp_path: Path) -> None:
    """Verify --mode full and custom --base-path stripping on a synthetic pack."""
    packs_dir = tmp_path / "packs"
    world_dir = tmp_path / "world"
    web_dir = tmp_path / "web"
    _create_synthetic_pack(packs_dir, world_dir, web_dir)

    out_full = tmp_path / "out_full"
    build_offline(
        pack_version="v0.0.1-test",
        mode="full",
        out_dir=out_full,
        base_path="/happy-learning/",
        packs_dir=packs_dir,
        world_dir=world_dir,
        web_dir=web_dir,
    )

    assert not (out_full / "demo_seed.json").exists()
    assert not (out_full / "font_audit.html").exists()
    index_html = (out_full / "index.html").read_text(encoding="utf-8")
    assert 'href="/happy-learning/manifest.webmanifest"' in index_html
    assert 'href="/happy-learning/styles/base.css?v=v0.0.1-test"' in index_html
    assert 'src="/happy-learning/js/ui_workspace.js?v=v0.0.1-test"' in index_html
    assert "/happy-learning/pack-assets/bpmf_subset.test.woff2" in index_html

    cfg = _extract_offline_config(index_html)
    assert cfg["mode"] == "full"
    assert cfg["assetBase"] == "/happy-learning"
    assert cfg["demoRelaxedQuota"] is False
    assert cfg["showDemoBanner"] is False

    cg_path = out_full / "pack-assets" / "curriculum_graph.json"
    cg = json.loads(cg_path.read_text(encoding="utf-8"))
    assert len(cg["stages"]) == 3
    precache = json.loads((out_full / "precache_manifest.json").read_text(encoding="utf-8"))
    assert "./demo_seed.json" not in precache["app_shell"]
    assert len(precache["groups"]) > 0

    # Also test synthetic greedy fallback in demo mode re-chains logic track root
    out_demo = tmp_path / "out_demo_syn"
    build_offline(
        pack_version="v0.0.1-test",
        mode="demo",
        out_dir=out_demo,
        packs_dir=packs_dir,
        world_dir=world_dir,
        web_dir=web_dir,
    )
    cg_demo = json.loads(
        (out_demo / "pack-assets" / "curriculum_graph.json").read_text(encoding="utf-8")
    )
    by_id = {s["stage_id"]: s for s in cg_demo["stages"]}
    assert by_id["syn_core_1"]["unlock_after_stage_id"] is None
    assert by_id["syn_logic_1"]["unlock_after_stage_id"] is None


def test_privacy_audit_gate_rejects_leaks(tmp_path: Path) -> None:
    """Privacy gate must reject forbidden paths, private local strings, and private images."""
    packs_dir = tmp_path / "packs"
    world_dir = tmp_path / "world"
    web_dir = tmp_path / "web"
    local_dir = tmp_path / "world_local"
    _create_synthetic_pack(packs_dir, world_dir, web_dir)

    local_dir.mkdir(parents=True, exist_ok=True)
    (local_dir / "names.json").write_text(
        json.dumps(
            {
                "hq_name": "秘密貓屋總部",
                "characters": {
                    "captain_milo": {"display_name": "私人貓名ABC", "zh_ivs": "私人貓名ABC"}
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    private_img = local_dir / "family_cat_photo.png"
    private_img.write_bytes(b"PRIVATE-FAMILY-CAT-IMAGE-BYTES-999")

    out_dir = tmp_path / "out_clean"
    build_offline(
        pack_version="v0.0.1-test",
        mode="demo",
        out_dir=out_dir,
        packs_dir=packs_dir,
        world_dir=world_dir,
        web_dir=web_dir,
        world_local_dir=local_dir,
    )

    # 1. Forbidden file path (.db / font_audit.html)
    (out_dir / "biometrics.db").write_bytes(b"SQLITE")
    with pytest.raises(PrivacyAuditError):
        run_privacy_audit(out_dir, world_dir=world_dir, world_local_dir=local_dir)
    (out_dir / "biometrics.db").unlink()

    (out_dir / "font_audit.html").write_text("<html></html>", encoding="utf-8")
    with pytest.raises(PrivacyAuditError):
        run_privacy_audit(out_dir, world_dir=world_dir, world_local_dir=local_dir)
    (out_dir / "font_audit.html").unlink()

    # 2. Private image bytes leaked even under an innocuous filename
    leaked_asset = out_dir / "pack-assets" / "innocuous.png"
    leaked_asset.write_bytes(private_img.read_bytes())
    with pytest.raises(PrivacyAuditError):
        run_privacy_audit(out_dir, world_dir=world_dir, world_local_dir=local_dir)
    leaked_asset.unlink()

    # 3. Private name string leaked into HTML/JSON
    orig_index = (out_dir / "index.html").read_text(encoding="utf-8")
    (out_dir / "index.html").write_text(orig_index + "<!-- 私人貓名ABC -->", encoding="utf-8")
    with pytest.raises(PrivacyAuditError):
        run_privacy_audit(out_dir, world_dir=world_dir, world_local_dir=local_dir)
    (out_dir / "index.html").write_text(orig_index, encoding="utf-8")

    # 4. Non-zero CLI exit on bad pack
    assert main(["--pack-version", "v99.99.99", "--mode", "demo", "--out", str(out_dir)]) != 0


@pytest.mark.skipif(not PACK_V190.is_dir(), reason="content_packs/v1.9.0 not present")
def test_build_offline_full_v190_passes_privacy_audit(tmp_path: Path) -> None:
    """Full v1.9.0 build must pass run_privacy_audit without false positives on pool text."""
    out_full = tmp_path / "dist_full"
    build_offline(
        pack_version="v1.9.0",
        mode="full",
        out_dir=out_full,
    )
    run_privacy_audit(out_full)

    assert not (out_full / "demo_seed.json").exists()
    assert not (out_full / "font_audit.html").exists()
    cg = json.loads(
        (out_full / "pack-assets" / "curriculum_graph.json").read_text(encoding="utf-8")
    )
    assert len(cg["stages"]) == 160


def test_build_offline_copies_locales_and_content_overlay(tmp_path: Path) -> None:
    """Verify dynamic locale copy/precache incl. non-null content_overlay_file & guard."""
    packs_dir = tmp_path / "packs"
    world_dir = tmp_path / "world"
    web_dir = tmp_path / "web"
    _create_synthetic_pack(packs_dir, world_dir, web_dir)

    locales_dir = web_dir / "locales"
    (locales_dir / "overlays").mkdir(parents=True, exist_ok=True)
    (locales_dir / "lang_a.json").write_text('{"common": {"title": "A"}}', encoding="utf-8")
    (locales_dir / "lang_b.json").write_text('{"common": {"title": "B"}}', encoding="utf-8")
    (locales_dir / "overlays" / "lang_b_overlay.json").write_text(
        '{"stages": {"syn_core_1": {"title": "Overlay Stage"}}}',
        encoding="utf-8",
    )
    (locales_dir / "index.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "default_language": "lang-a",
                "default_voice": "en-US",
                "languages": [
                    {
                        "code": "lang-a",
                        "resource_file": "lang_a.json",
                        "content_overlay_file": None,
                    },
                    {
                        "code": "lang-b",
                        "resource_file": "lang_b.json",
                        "content_overlay_file": "overlays/lang_b_overlay.json",
                    },
                ],
                "voices": [{"code": "en-US", "is_default": True}],
            }
        ),
        encoding="utf-8",
    )

    out_dir = tmp_path / "out_locales"
    build_offline(
        pack_version="v0.0.1-test",
        mode="demo",
        out_dir=out_dir,
        packs_dir=packs_dir,
        world_dir=world_dir,
        web_dir=web_dir,
    )

    assert (out_dir / "locales" / "index.json").is_file()
    assert (out_dir / "locales" / "lang_a.json").is_file()
    assert (out_dir / "locales" / "lang_b.json").is_file()
    assert (out_dir / "locales" / "overlays" / "lang_b_overlay.json").is_file()

    precache = json.loads((out_dir / "precache_manifest.json").read_text(encoding="utf-8"))
    app_shell = set(precache["app_shell"])
    assert {
        "./locales/index.json",
        "./locales/lang_a.json",
        "./locales/lang_b.json",
        "./locales/overlays/lang_b_overlay.json",
    } <= app_shell

    # Path traversal in content_overlay_file must be rejected
    (locales_dir / "index.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "languages": [
                    {
                        "code": "lang-bad",
                        "resource_file": "lang_a.json",
                        "content_overlay_file": "../secret.json",
                    }
                ],
                "voices": [],
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(OfflineBuildError):
        build_offline(
            pack_version="v0.0.1-test",
            mode="demo",
            out_dir=tmp_path / "out_bad_locale",
            packs_dir=packs_dir,
            world_dir=world_dir,
            web_dir=web_dir,
        )


def test_privacy_audit_rejects_i18n_local_overrides_and_locales_leaks(tmp_path: Path) -> None:
    """Privacy gate must reject hq_name_en/hq_name_i18n/display_name_en/i18n leaks in locales/."""
    packs_dir = tmp_path / "packs"
    world_dir = tmp_path / "world"
    web_dir = tmp_path / "web"
    local_dir = tmp_path / "world_local"
    _create_synthetic_pack(packs_dir, world_dir, web_dir)

    # Public characters.json includes generic display_name_en and role_callsign
    (world_dir / "characters.json").write_text(
        json.dumps(
            {
                "captain_milo": {
                    "character_id": "captain_milo",
                    "role_callsign": "Captain",
                    "display_name": "米樂隊長",
                    "zh_ivs": "米樂隊長",
                    "display_name_en": "Captain Milo",
                    "theme_color": "#F59E0B",
                    "asset_path": "characters/captain_milo.svg",
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    locales_dir = web_dir / "locales"
    locales_dir.mkdir(parents=True, exist_ok=True)
    (locales_dir / "clean_dict.json").write_text(
        json.dumps({"common": {"hq": "Cat Tree HQ", "hero": "Captain Milo"}}),
        encoding="utf-8",
    )
    (locales_dir / "index.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "languages": [{"code": "en-US", "resource_file": "clean_dict.json"}],
                "voices": [],
            }
        ),
        encoding="utf-8",
    )

    local_dir.mkdir(parents=True, exist_ok=True)
    (local_dir / "names.json").write_text(
        json.dumps(
            {
                "hq_name": "秘密中文總部",
                "hq_name_en": "Private Family HQ",
                "hq_name_i18n": {"ja-JP": "秘密の猫基地"},
                "characters": {
                    "captain_milo": {
                        "display_name": "私人貓咪中文",
                        "display_name_en": "PrivateCatEn",
                        "i18n": {"ja-JP": "秘密の猫"},
                    }
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    out_dir = tmp_path / "out_audit"
    build_offline(
        pack_version="v0.0.1-test",
        mode="demo",
        out_dir=out_dir,
        packs_dir=packs_dir,
        world_dir=world_dir,
        web_dir=web_dir,
        world_local_dir=local_dir,
    )
    # Generic public names pass cleanly
    run_privacy_audit(out_dir, world_dir=world_dir, world_local_dir=local_dir)

    # Leaking any *_en / i18n private override into locales/*.json must fail
    dict_path = out_dir / "locales" / "clean_dict.json"
    orig_dict = dict_path.read_text(encoding="utf-8")
    for leaked in ("Private Family HQ", "秘密の猫基地", "PrivateCatEn", "秘密の猫"):
        dict_path.write_text(
            json.dumps({"common": {"leak": leaked}}, ensure_ascii=False),
            encoding="utf-8",
        )
        with pytest.raises(PrivacyAuditError):
            run_privacy_audit(out_dir, world_dir=world_dir, world_local_dir=local_dir)
    dict_path.write_text(orig_dict, encoding="utf-8")
