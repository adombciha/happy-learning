"""Unit tests for M1-B cute assets, world registry, dictionary, and validation tools."""

from __future__ import annotations

import base64
import copy
import io
import json
import re
import shutil
import wave
from pathlib import Path

import pytest
from PIL import Image

from tools.compile_bpmf_font import (
    BpmfValidationError,
    collect_and_validate_pack_texts,
    is_hanzi,
    is_ivs_selector,
    load_bpmfvs_map,
    load_polyphone_watchlist,
    validate_pure_hanzi_ivs,
)
from tools.expand_and_validate import (
    ContentValidationError,
    expand_and_validate_all,
    validate_world_asset_references,
)
from tools.generate_placeholder_assets import generate_all_placeholders

REPO_ROOT = Path(__file__).resolve().parents[2]
CONTENT_SRC = REPO_ROOT / "content_src"
WORLD_DIR = REPO_ROOT / "world_registry"
FONT_TTF = CONTENT_SRC / "fonts" / "BpmfGenSenRounded-Regular.ttf"

WISHLIST_PETS = (
    "pet_eagle",
    "pet_panda",
    "pet_sheep",
    "pet_polar_bear",
    "pet_penguin",
    "pet_taiwan_black_bear",
    "pet_reindeer",
)

EXPECTED_LAYERS = {
    "scene_bg",
    "vehicle_frame",
    "cape_back",
    "uniform_body",
    "eyewear",
    "headgear",
    "chest_badge",
    "hand_prop",
    "pet_companion",
}


def test_avatar_parts_include_new_layers_and_wishlist_animals() -> None:
    parts = json.loads((WORLD_DIR / "avatar_parts.json").read_text(encoding="utf-8"))
    assert len(parts) >= 218

    seen_layers = {spec["layer"] for spec in parts.values()}
    assert seen_layers == EXPECTED_LAYERS

    # All 7 wish-list pets exist as daily_gift pet_companion items with WebP-in-SVG alpha cutouts
    for pet_id in WISHLIST_PETS:
        spec = parts[pet_id]
        assert spec["layer"] == "pet_companion"
        assert spec["unlock_source"] == "daily_gift"
        assert spec["unlock_stage_id"] is None

        svg_path = WORLD_DIR / "assets" / spec["asset_path"]
        assert svg_path.is_file(), svg_path
        svg_text = svg_path.read_text(encoding="utf-8")
        match = re.search(r"data:image/webp;base64,([^\"']+)", svg_text)
        assert match is not None, f"{pet_id} must embed WebP-in-SVG"
        img = Image.open(io.BytesIO(base64.b64decode(match.group(1)))).convert("RGBA")
        assert img.size == (512, 512)
        assert img.getpixel((0, 0))[3] == 0
        assert img.getpixel((256, 256))[3] >= 250

    # Curated red_panda character portrait preserves circular clipPath WebP-in-SVG format
    rp_svg = (WORLD_DIR / "assets" / "characters" / "red_panda.svg").read_text(encoding="utf-8")
    assert 'id="clip-red_panda"' in rp_svg
    assert "data:image/webp;base64," in rp_svg

    # Every part validates its unlock_source invariants and SVG presence
    for part_id, spec in parts.items():
        source = spec.get("unlock_source", "stage")
        if source == "stage":
            assert spec.get("unlock_stage_id"), part_id
        elif source == "star_milestone":
            assert spec.get("unlock_stage_id") is None, part_id
            assert isinstance(spec.get("star_cost"), int) and spec["star_cost"] >= 1, part_id
        elif source == "daily_gift":
            assert spec.get("unlock_stage_id") is None, part_id
        else:
            pytest.fail(f"Unexpected unlock_source {source!r} on {part_id}")

        part_svg_path = WORLD_DIR / "assets" / spec["asset_path"]
        assert part_svg_path.is_file(), part_id
        if "data:image/webp;base64," not in part_svg_path.read_text(encoding="utf-8"):
            assert "#334155" not in part_svg_path.read_text(encoding="utf-8"), part_id


def test_placeholder_generator_preserves_curated_webp_assets(tmp_path: Path) -> None:
    tmp_world = tmp_path / "world_registry"
    shutil.copytree(WORLD_DIR, tmp_world)

    before_rp = (tmp_world / "assets" / "characters" / "red_panda.svg").read_text(encoding="utf-8")
    before_pets = {
        pet_id: (tmp_world / "assets" / "parts" / f"{pet_id}.svg").read_text(encoding="utf-8")
        for pet_id in WISHLIST_PETS
    }

    written = generate_all_placeholders(tmp_world)
    assert len(written) >= 300

    assert (tmp_world / "assets" / "characters" / "red_panda.svg").read_text(
        encoding="utf-8"
    ) == before_rp
    for pet_id, expected_svg in before_pets.items():
        assert (tmp_world / "assets" / "parts" / f"{pet_id}.svg").read_text(
            encoding="utf-8"
        ) == expected_svg

    assert (tmp_world / "assets" / "parts" / "prop_bubble_wand.svg").is_file()
    assert (tmp_world / "assets" / "parts" / "bg_aurora_night.svg").is_file()


def test_sfx_registry_includes_equip_pop_and_gift_open() -> None:
    sfx_data = json.loads((WORLD_DIR / "sfx.json").read_text(encoding="utf-8"))
    for sfx_id in ("sfx_equip_pop", "sfx_gift_open"):
        assert sfx_id in sfx_data
        wav_path = WORLD_DIR / "assets" / sfx_data[sfx_id]["asset_path"]
        assert wav_path.is_file()
        assert wav_path.stat().st_size > 100
        with wave.open(str(wav_path), "rb") as wf:
            assert wf.getnchannels() == 1
            assert wf.getsampwidth() == 2
            assert wf.getnframes() > 500


def test_rewards_copy_and_parts_ivs_strict_and_cmap(tmp_path: Path) -> None:
    dict_dir = CONTENT_SRC / "dict"
    bpmfvs_map = load_bpmfvs_map(dict_dir)
    watchlist = load_polyphone_watchlist(dict_dir)
    charset = set((dict_dir / "base_charset_tw_g2.txt").read_text(encoding="utf-8").strip())

    parts = json.loads((WORLD_DIR / "avatar_parts.json").read_text(encoding="utf-8"))
    rewards_copy = json.loads((WORLD_DIR / "rewards_copy.json").read_text(encoding="utf-8"))

    # Required copy sections and keys
    assert {"explore_new", "animal_helper_review", "earn_stars"}.issubset(
        rewards_copy["missions"].keys()
    )
    assert {"daily_gift", "star_milestone", "stage"}.issubset(
        rewards_copy["unlock_hints"].keys()
    )
    assert {
        "heading_zh",
        "heading_ivs",
        "title_zh",
        "title_ivs",
        "subtitle_zh",
        "subtitle_ivs",
        "collected_all_zh",
        "collected_all_ivs",
        "equip_btn_zh",
        "equip_btn_ivs",
        "stash_btn_zh",
        "stash_btn_ivs",
        "done_btn_zh",
        "done_btn_ivs",
    }.issubset(rewards_copy["gift_unbox"].keys())

    # Child-safe anti-goal check: no clinical/negative labels anywhere in parts or copy
    raw_dump = json.dumps(parts, ensure_ascii=False) + json.dumps(rewards_copy, ensure_ascii=False)
    for forbidden in ("錯題", "弱項", "補救", "表情分析", "困惑"):
        assert forbidden not in raw_dump

    # Strict pure-Hanzi IVS check across every avatar_part and rewards_copy *_ivs field
    collected_hanzi: set[str] = set()
    for part_id, spec in parts.items():
        validate_pure_hanzi_ivs(
            spec["name_ivs"],
            context=f"avatar_parts.{part_id}.name_ivs",
            bpmfvs_map=bpmfvs_map,
            watchlist=watchlist,
        )
        for ch in spec["name_ivs"]:
            if not is_ivs_selector(ch):
                assert is_hanzi(ch)
                collected_hanzi.add(ch)

    def _check_copy_ivs(node: object, path: str) -> None:
        if isinstance(node, dict):
            for k, v in node.items():
                if str(k).endswith("_ivs"):
                    assert isinstance(v, str), f"{path}.{k}"
                    validate_pure_hanzi_ivs(
                        v,
                        context=f"{path}.{k}",
                        bpmfvs_map=bpmfvs_map,
                        watchlist=watchlist,
                    )
                    for ch in v:
                        if not is_ivs_selector(ch):
                            collected_hanzi.add(ch)
                else:
                    _check_copy_ivs(v, f"{path}.{k}")
        elif isinstance(node, list):
            for idx, item in enumerate(node):
                _check_copy_ivs(item, f"{path}[{idx}]")

    _check_copy_ivs(rewards_copy, "rewards_copy")

    # Every Hanzi is registered in base_charset_tw_g2.txt and present in the TTF cmap
    assert collected_hanzi.issubset(charset)
    if FONT_TTF.is_file():
        from fontTools.ttLib import TTFont

        ttf = TTFont(str(FONT_TTF))
        try:
            ttf_cps: set[int] = set()
            for sub in ttf["cmap"].tables:
                if sub.format in (4, 12) and hasattr(sub, "cmap"):
                    ttf_cps.update(sub.cmap.keys())
            missing_in_ttf = [ch for ch in sorted(collected_hanzi) if ord(ch) not in ttf_cps]
            assert not missing_in_ttf, f"Missing from TTF cmap: {missing_in_ttf}"
        finally:
            ttf.close()

    # Negative checks for validate_pure_hanzi_ivs
    for bad_text in ("貓A", "貓1", "小 貓", "小貓！", "{stars}顆星", "小ㄇㄠ", "小貓\U000e01e0"):
        with pytest.raises(BpmfValidationError):
            validate_pure_hanzi_ivs(
                bad_text,
                context="neg_pure_hanzi",
                bpmfvs_map=bpmfvs_map,
                watchlist=watchlist,
            )

    # Full pack text validation + world asset validation
    collect_and_validate_pack_texts(content_src_dir=CONTENT_SRC, world_dir=WORLD_DIR)
    expanded = expand_and_validate_all(CONTENT_SRC, WORLD_DIR)
    validate_world_asset_references(expanded["curriculum_graph"], expanded["pools"], WORLD_DIR)

    # Negative checks on validate_world_asset_references
    tmp_world = tmp_path / "world_neg"
    shutil.copytree(WORLD_DIR, tmp_world)
    bad_parts = copy.deepcopy(parts)
    bad_parts["prop_star_wand"]["star_cost"] = 0
    (tmp_world / "avatar_parts.json").write_text(
        json.dumps(bad_parts, ensure_ascii=False), encoding="utf-8"
    )
    with pytest.raises(ContentValidationError, match="star_cost"):
        validate_world_asset_references(expanded["curriculum_graph"], expanded["pools"], tmp_world)

    bad_parts2 = copy.deepcopy(parts)
    (tmp_world / "avatar_parts.json").write_text(
        json.dumps(bad_parts2, ensure_ascii=False), encoding="utf-8"
    )
    (tmp_world / "assets" / "parts" / "prop_star_wand.svg").unlink()
    with pytest.raises(ContentValidationError, match="missing SVG asset"):
        validate_world_asset_references(expanded["curriculum_graph"], expanded["pools"], tmp_world)
