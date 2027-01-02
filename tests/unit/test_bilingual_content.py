"""Black-box content & validator tests for v0.23.0 bilingual (*_en) completion."""

from __future__ import annotations

import json
import re
import shutil
from pathlib import Path
from typing import Any

import pytest

from tools.expand_and_validate import (
    FORBIDDEN_PROPER_NAMES,
    ContentValidationError,
    expand_and_validate_all,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
CONTENT_SRC = REPO_ROOT / "content_src"
WORLD_DIR = REPO_ROOT / "world_registry"
LOCALES_DIR = REPO_ROOT / "web" / "locales"

CJK_RE = re.compile(r"[\u4e00-\u9fff\u3100-\u312f]")


def _assert_clean_en_text(value: Any, context: str) -> None:
    assert isinstance(value, str) and value.strip() != "", f"Missing/empty English text: {context}"
    assert not CJK_RE.search(value), f"CJK character leaked into English field {context}: {value!r}"


def _load_forbidden_local_names() -> set[str]:
    names: set[str] = {n.lower() for n in FORBIDDEN_PROPER_NAMES}
    local_names = WORLD_DIR / "local" / "names.json"
    if local_names.is_file():
        data = json.loads(local_names.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            for key in ("hq_name", "hq_name_en"):
                val = data.get(key)
                if isinstance(val, str) and val.strip():
                    names.add(val.strip().lower())
            for char_entry in (data.get("characters") or {}).values():
                if isinstance(char_entry, dict):
                    for key in ("display_name", "display_name_en", "zh_ivs"):
                        val = char_entry.get(key)
                        if isinstance(val, str) and val.strip():
                            names.add(val.strip().lower())
    return names


def test_world_registry_bilingual_en_fields() -> None:
    # 1. avatar_parts.json (220 items): name_en
    avatar_parts = json.loads((WORLD_DIR / "avatar_parts.json").read_text(encoding="utf-8"))
    parts_iter = (
        avatar_parts.values()
        if isinstance(avatar_parts, dict)
        else avatar_parts
    )
    parts_list = list(parts_iter)
    assert len(parts_list) == 220
    for item in parts_list:
        pid = item.get("part_id", "unknown")
        _assert_clean_en_text(item.get("name_en"), f"avatar_parts[{pid}].name_en")

    # 2. biomes.json (20 items): name_en
    biomes = json.loads((WORLD_DIR / "biomes.json").read_text(encoding="utf-8"))
    biomes_list = list(biomes.values() if isinstance(biomes, dict) else biomes)
    assert len(biomes_list) == 20
    for item in biomes_list:
        bid = item.get("biome_id", "unknown")
        _assert_clean_en_text(item.get("name_en"), f"biomes[{bid}].name_en")

    # 3. bosses.json (20 items): name_en
    bosses = json.loads((WORLD_DIR / "bosses.json").read_text(encoding="utf-8"))
    bosses_list = list(bosses.values() if isinstance(bosses, dict) else bosses)
    assert len(bosses_list) == 20
    for item in bosses_list:
        bid = item.get("boss_id", "unknown")
        _assert_clean_en_text(item.get("name_en"), f"bosses[{bid}].name_en")

    # 4. characters.json (7 items): generic display_name_en, zero personal names
    characters = json.loads((WORLD_DIR / "characters.json").read_text(encoding="utf-8"))
    chars_list = list(characters.values() if isinstance(characters, dict) else characters)
    assert len(chars_list) == 7
    forbidden_names = _load_forbidden_local_names()
    for item in chars_list:
        cid = item.get("character_id", "unknown")
        dname_en = item.get("display_name_en")
        _assert_clean_en_text(dname_en, f"characters[{cid}].display_name_en")
        lowered = str(dname_en).lower()
        for bad in forbidden_names:
            if len(bad) >= 2:
                assert bad not in lowered, (
                    f"Forbidden personal/proper name {bad!r} in characters[{cid}].display_name_en"
                )

    # 5. vehicles.json (4 items): name_en
    vehicles = json.loads((WORLD_DIR / "vehicles.json").read_text(encoding="utf-8"))
    vehicles_list = list(vehicles.values() if isinstance(vehicles, dict) else vehicles)
    assert len(vehicles_list) == 4
    for item in vehicles_list:
        vid = item.get("vehicle_id", "unknown")
        _assert_clean_en_text(item.get("name_en"), f"vehicles[{vid}].name_en")

    # 6. rewards_copy.json (3 groups)
    rewards_copy = json.loads((WORLD_DIR / "rewards_copy.json").read_text(encoding="utf-8"))
    assert set(rewards_copy.keys()) >= {"missions", "unlock_hints", "gift_unbox"}
    for kind, entry in rewards_copy["missions"].items():
        _assert_clean_en_text(entry.get("title_en"), f"rewards_copy.missions[{kind}].title_en")
    for kind, entry in rewards_copy["unlock_hints"].items():
        _assert_clean_en_text(entry.get("text_en"), f"rewards_copy.unlock_hints[{kind}].text_en")
    gift_unbox = rewards_copy["gift_unbox"]
    for key in (
        "heading_en",
        "title_en",
        "subtitle_en",
        "collected_all_en",
        "equip_btn_en",
        "stash_btn_en",
        "done_btn_en",
    ):
        _assert_clean_en_text(gift_unbox.get(key), f"rewards_copy.gift_unbox.{key}")


def test_curriculum_and_templates_bilingual_en_fields() -> None:
    # 7. content_src/curriculum_v1.json (20 chapters + 160 stages): title_en
    curriculum = json.loads((CONTENT_SRC / "curriculum_v1.json").read_text(encoding="utf-8"))
    chapters = curriculum["chapters"]
    stages = curriculum["stages"]
    assert len(chapters) == 20
    assert len(stages) == 160
    for ch in chapters:
        _assert_clean_en_text(
            ch.get("title_en"), f"curriculum.chapters[{ch.get('chapter_index')}].title_en"
        )
    for stg in stages:
        _assert_clean_en_text(
            stg.get("title_en"), f"curriculum.stages[{stg.get('stage_id')}].title_en"
        )

    # 8. content_src/templates/zh_*.json (40 files / 242 variants)
    zh_files = sorted((CONTENT_SRC / "templates").glob("zh_*.json"))
    assert len(zh_files) == 40
    zh_variants_count = 0
    anchor_count = 0
    block_count = 0
    action_opt_count = 0
    for path in zh_files:
        tpl = json.loads(path.read_text(encoding="utf-8"))
        for var in tpl["variants"]:
            zh_variants_count += 1
            vid = var["variant_id"]
            payload = var["payload"]

            lines_zh = payload["story_lines_zh"]
            lines_en = payload.get("story_lines_en")
            assert isinstance(lines_en, list) and len(lines_en) == len(lines_zh), (
                f"{path.name}:{vid} story_lines_en length mismatch"
            )
            for idx, line in enumerate(lines_en):
                _assert_clean_en_text(line, f"{path.name}:{vid}.story_lines_en[{idx}]")

            for field in ("question_en", "clue_label_en", "evidence_en"):
                _assert_clean_en_text(payload.get(field), f"{path.name}:{vid}.{field}")

            for idx, anc in enumerate(payload.get("anchor_blocks", [])):
                anchor_count += 1
                _assert_clean_en_text(
                    anc.get("label_en"), f"{path.name}:{vid}.anchor_blocks[{idx}].label_en"
                )
            for idx, blk in enumerate(payload.get("blocks", [])):
                block_count += 1
                _assert_clean_en_text(
                    blk.get("label_en"), f"{path.name}:{vid}.blocks[{idx}].label_en"
                )
            for idx, opt in enumerate(payload.get("action_options", [])):
                action_opt_count += 1
                _assert_clean_en_text(
                    opt.get("label_en"), f"{path.name}:{vid}.action_options[{idx}].label_en"
                )

    assert zh_variants_count == 242
    assert anchor_count == 65
    assert block_count == 489
    assert action_opt_count == 264

    # 9. logic_*mathpath*.json (6 files / 36 variants / 72 rule_check_templates[].options[])
    mathpath_files = sorted((CONTENT_SRC / "templates").glob("logic_*mathpath*.json"))
    assert len(mathpath_files) == 6
    mp_variants = 0
    mp_options = 0
    for path in mathpath_files:
        tpl = json.loads(path.read_text(encoding="utf-8"))
        for var in tpl["variants"]:
            mp_variants += 1
            vid = var["variant_id"]
            for t_idx, chk in enumerate(var["payload"].get("rule_check_templates", [])):
                for o_idx, opt in enumerate(chk.get("options", [])):
                    mp_options += 1
                    _assert_clean_en_text(
                        opt.get("label_en"),
                        f"{path.name}:{vid}.rule_check_templates[{t_idx}].options[{o_idx}].label_en",
                    )
    assert mp_variants == 36
    assert mp_options == 72

    # 10. ethics_{quiet,safety,traffic}_01.json: payload.theme_badge_en
    for fname in ("ethics_quiet_01.json", "ethics_safety_01.json", "ethics_traffic_01.json"):
        tpl = json.loads((CONTENT_SRC / "templates" / fname).read_text(encoding="utf-8"))
        assert len(tpl["variants"]) >= 1
        for var in tpl["variants"]:
            vid = var["variant_id"]
            _assert_clean_en_text(
                var["payload"].get("theme_badge_en"),
                f"{fname}:{vid}.payload.theme_badge_en",
            )


def _copy_isolated_project(tmp_path: Path) -> tuple[Path, Path, Path]:
    tmp_content = tmp_path / "content_src"
    tmp_world = tmp_path / "world_registry"
    tmp_locales = tmp_path / "web" / "locales"
    shutil.copytree(CONTENT_SRC, tmp_content)
    shutil.copytree(
        WORLD_DIR,
        tmp_world,
        ignore=shutil.ignore_patterns("local"),
    )
    shutil.copytree(LOCALES_DIR, tmp_locales)
    return tmp_content, tmp_world, tmp_locales


def test_expand_and_validate_rejects_missing_cjk_and_locale_defects(tmp_path: Path) -> None:
    # 1. Missing *_en in world_registry/avatar_parts.json -> ContentValidationError
    c1, w1, _ = _copy_isolated_project(tmp_path / "missing_en")
    parts_path = w1 / "avatar_parts.json"
    parts = json.loads(parts_path.read_text(encoding="utf-8"))
    first_key = next(iter(parts))
    parts[first_key].pop("name_en", None)
    parts_path.write_text(json.dumps(parts, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(ContentValidationError):
        expand_and_validate_all(c1, w1)

    # 2. CJK character leaked into *_en (curriculum title_en) -> ContentValidationError
    c2, w2, _ = _copy_isolated_project(tmp_path / "cjk_leak")
    cur_path = c2 / "curriculum_v1.json"
    cur = json.loads(cur_path.read_text(encoding="utf-8"))
    cur["stages"][0]["title_en"] = "Warm-up 中文洩漏"
    cur_path.write_text(json.dumps(cur, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(ContentValidationError):
        expand_and_validate_all(c2, w2)

    # 3. fallback_language cycle in web/locales/index.json -> ContentValidationError
    c3, w3, l3 = _copy_isolated_project(tmp_path / "locale_cycle")
    idx_path = l3 / "index.json"
    idx = json.loads(idx_path.read_text(encoding="utf-8"))
    for lang in idx["languages"]:
        if lang["code"] == "zh-TW-bpmf":
            lang["fallback_language"] = "en-US"
        elif lang["code"] == "en-US":
            lang["fallback_language"] = "zh-TW-bpmf"
    idx_path.write_text(json.dumps(idx, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(ContentValidationError):
        expand_and_validate_all(c3, w3)

    # 4. Dictionary key asymmetry in web/locales/en-US.json -> ContentValidationError
    c4, w4, l4 = _copy_isolated_project(tmp_path / "locale_asym")
    en_path = l4 / "en-US.json"
    en_dict = json.loads(en_path.read_text(encoding="utf-8"))
    en_dict["common"].pop("confirm", None)
    en_path.write_text(json.dumps(en_dict, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(ContentValidationError):
        expand_and_validate_all(c4, w4)
