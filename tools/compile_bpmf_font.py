"""Validate BpmfIVS text invariants and compile/verify subsetted WOFF2 fonts."""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

DEFAULT_CONTENT_SRC = Path("content_src")
DEFAULT_WORLD_DIR = Path("world_registry")
DEFAULT_FONT_TTF = DEFAULT_CONTENT_SRC / "fonts" / "BpmfGenSenRounded-Regular.ttf"

IVS_START = 0xE0100
IVS_END = 0xE01EF
IVS_HIDE_ONLY = 0xE01E0
ALLOWED_READING_IVS = frozenset({"E01E1", "E01E2", "E01E3", "E01E4", "E01E5"})


class BpmfValidationError(ValueError):
    """Raised when BpmfIVS, polyphone, visible-length, or cmap Format 14 checks fail."""


def is_hanzi(ch: str) -> bool:
    """Return True for CJK Unified Ideographs (including Extensions A and Compatibility)."""
    cp = ord(ch)
    return 0x4E00 <= cp <= 0x9FFF or 0x3400 <= cp <= 0x4DBF or 0xF900 <= cp <= 0xFAFF


def is_ivs_selector(ch: str) -> bool:
    """Return True for Unicode Ideographic Variation Selectors (U+E0100..U+E01EF)."""
    cp = ord(ch)
    return IVS_START <= cp <= IVS_END


def count_visible_chars(text: str) -> int:
    """Count only Hanzi and ASCII/fullwidth digits; exclude IVS, punctuation, and whitespace."""
    count = 0
    for ch in text:
        if is_ivs_selector(ch):
            continue
        if is_hanzi(ch) or ("0" <= ch <= "9") or ("０" <= ch <= "９"):
            count += 1
    return count


def parse_ivs_units(text: str) -> list[tuple[str, int | None, int]]:
    """Parse text into (char, ivs_cp_or_none, plain_index) units."""
    units: list[tuple[str, int | None, int]] = []
    plain_idx = 0
    for ch in text:
        if is_ivs_selector(ch):
            if not units:
                raise BpmfValidationError(
                    f"Orphan IVS selector U+{ord(ch):05X} at start of {text!r}"
                )
            prev_char, prev_ivs, prev_idx = units[-1]
            if prev_ivs is not None:
                raise BpmfValidationError(
                    f"Consecutive IVS selectors after {prev_char!r} in {text!r}"
                )
            units[-1] = (prev_char, ord(ch), prev_idx)
        else:
            units.append((ch, None, plain_idx))
            plain_idx += 1
    return units


def strip_ivs(text: str) -> str:
    """Return plain string with all IVS codepoints removed."""
    return "".join(ch for ch in text if not is_ivs_selector(ch))


def load_bpmfvs_map(dict_dir: Path) -> dict[str, dict[str, str | None]]:
    """Load and validate bpmfvs_map.json, ensuring U+E01E0 is never mapped as a reading."""
    map_path = dict_dir / "bpmfvs_map.json"
    data: dict[str, dict[str, str | None]] = json.loads(map_path.read_text(encoding="utf-8"))
    for ch, readings in data.items():
        if not isinstance(readings, dict) or not readings:
            raise BpmfValidationError(f"Invalid bpmfvs_map entry for {ch!r}")
        for idx, (bopomofo, ivs_hex) in enumerate(readings.items()):
            if ivs_hex is None:
                continue
            normalized = str(ivs_hex).upper()
            if normalized == "E01E0":
                raise BpmfValidationError(
                    "U+E01E0 hide-only selector must not be mapped to "
                    f"reading {bopomofo!r} of {ch!r}"
                )
            if normalized not in ALLOWED_READING_IVS:
                raise BpmfValidationError(
                    f"Unsupported IVS {normalized!r} in bpmfvs_map for {ch!r}"
                )
            if idx == 0 and ivs_hex is not None:
                # Reading 1 in ordered dict is expected to be null unless another reading is default
                pass
        if None not in readings.values():
            raise BpmfValidationError(
                f"Character {ch!r} in bpmfvs_map.json must have a default reading mapped to null"
            )
    return data


def load_polyphone_watchlist(dict_dir: Path) -> dict[str, dict[str, Any]]:
    """Load Grade 2 polyphone watchlist."""
    wl_path = dict_dir / "polyphone_watchlist.json"
    data = json.loads(wl_path.read_text(encoding="utf-8"))
    watchlist = data.get("watchlist", {})
    if not isinstance(watchlist, dict):
        raise BpmfValidationError("Invalid polyphone_watchlist.json structure")
    return watchlist


def _is_covered_by_safe_word(
    plain_text: str,
    plain_idx: int,
    safe_words: list[str],
) -> bool:
    """Check if character at plain_idx falls inside any approved default-reading word."""
    for word in safe_words:
        start = 0
        while True:
            pos = plain_text.find(word, start)
            if pos == -1:
                break
            if pos <= plain_idx < pos + len(word):
                return True
            start = pos + 1
    return False


def validate_ivs_text(
    text: str,
    *,
    context: str,
    bpmfvs_map: dict[str, dict[str, str | None]],
    watchlist: dict[str, dict[str, Any]],
    enforce_visible_len: bool = True,
    zh_display_mode: str = "ivs_required",
) -> tuple[set[int], set[tuple[int, int]]]:
    """Validate BpmfIVS rules, U+E01E0 hide-only guard, watchlist polyphones, and visible length."""
    if enforce_visible_len:
        vis_len = count_visible_chars(text)
        if not (6 <= vis_len <= 10):
            raise BpmfValidationError(
                f"Visible char count {vis_len} outside [6, 10] in {context}: {text!r}"
            )

    units = parse_ivs_units(text)
    plain_text = strip_ivs(text)
    base_cps: set[int] = set()
    ivs_pairs: set[tuple[int, int]] = set()

    for ch, ivs_cp, plain_idx in units:
        if is_hanzi(ch) or ("0" <= ch <= "9"):
            base_cps.add(ord(ch))

        if ivs_cp is not None:
            if ivs_cp == IVS_HIDE_ONLY:
                if zh_display_mode == "ivs_required" or ch in watchlist:
                    raise BpmfValidationError(
                        f"U+E01E0 hide-only selector misuse on {ch!r} in {context}: {text!r}"
                    )
                continue

            ivs_hex = f"{ivs_cp:05X}"
            if ch not in bpmfvs_map:
                raise BpmfValidationError(
                    f"Character {ch!r} missing from bpmfvs_map.json (used in {context})"
                )
            allowed_hexes = {str(v).upper() for v in bpmfvs_map[ch].values() if v is not None}
            if ivs_hex not in allowed_hexes:
                raise BpmfValidationError(
                    f"Invalid IVS {ivs_hex} for {ch!r} in {context}; "
                    f"allowed={sorted(allowed_hexes)}"
                )
            ivs_pairs.add((ord(ch), ivs_cp))
            continue

        # No IVS selector attached
        if is_hanzi(ch):
            if ch not in bpmfvs_map:
                raise BpmfValidationError(
                    f"Character {ch!r} missing from bpmfvs_map.json (used in {context})"
                )
            if ch in watchlist:
                safe_words = list(watchlist[ch].get("default_safe_words", []))
                if not _is_covered_by_safe_word(plain_text, plain_idx, safe_words):
                    raise BpmfValidationError(
                        f"Unmarked watchlist polyphone {ch!r} in {context}: {text!r}"
                    )

    return base_cps, ivs_pairs


def validate_pure_hanzi_ivs(
    text: str,
    *,
    context: str,
    bpmfvs_map: dict[str, dict[str, str | None]],
    watchlist: dict[str, dict[str, Any]],
) -> tuple[set[int], set[tuple[int, int]]]:
    """Validate pure Hanzi (+ optional reading IVS), rejecting ASCII/digits/spaces/Bopomofo."""
    if not isinstance(text, str) or not text:
        raise BpmfValidationError(f"Empty or non-string IVS text in {context}: {text!r}")

    units = parse_ivs_units(text)
    if not units:
        raise BpmfValidationError(f"No characters found in {context}: {text!r}")

    for ch, _ivs_cp, _idx in units:
        if not is_hanzi(ch):
            raise BpmfValidationError(
                f"Non-Hanzi character {ch!r} (U+{ord(ch):04X}) disallowed in pure-Hanzi IVS "
                f"field {context}: {text!r}"
            )

    return validate_ivs_text(
        text,
        context=context,
        bpmfvs_map=bpmfvs_map,
        watchlist=watchlist,
        enforce_visible_len=False,
        zh_display_mode="ivs_required",
    )


def collect_and_validate_pack_texts(
    *,
    content_src_dir: Path = DEFAULT_CONTENT_SRC,
    world_dir: Path = DEFAULT_WORLD_DIR,
    expanded: dict[str, Any] | None = None,
) -> tuple[list[int], list[tuple[int, int]]]:
    """Validate all Zhuyin IVS strings across curriculum, templates, and world_registry."""
    dict_dir = content_src_dir / "dict"
    bpmfvs_map = load_bpmfvs_map(dict_dir)
    watchlist = load_polyphone_watchlist(dict_dir)

    if expanded is None:
        from tools.expand_and_validate import expand_and_validate_all

        expanded = expand_and_validate_all(content_src_dir, world_dir)

    base_cps: set[int] = set()
    ivs_pairs: set[tuple[int, int]] = set()

    # Include base_charset_tw_g2.txt codepoints
    charset_path = dict_dir / "base_charset_tw_g2.txt"
    for ch in charset_path.read_text(encoding="utf-8"):
        if ch.strip():
            base_cps.add(ord(ch))

    def _check(text: str, ctx: str, *, enforce_len: bool, mode: str = "ivs_required") -> None:
        c_cps, c_pairs = validate_ivs_text(
            text,
            context=ctx,
            bpmfvs_map=bpmfvs_map,
            watchlist=watchlist,
            enforce_visible_len=enforce_len,
            zh_display_mode=mode,
        )
        base_cps.update(c_cps)
        ivs_pairs.update(c_pairs)

    # 1. Curriculum chapter & stage titles
    for chapter in expanded["curriculum_graph"].get("chapters", []):
        _check(
            str(chapter["title_ivs"]),
            f"curriculum.chapter_{chapter['chapter_index']}.title_ivs",
            enforce_len=False,
        )

    for stage in expanded["curriculum_graph"]["stages"]:
        _check(
            str(stage["title_ivs"]), f"curriculum.{stage['stage_id']}.title_ivs", enforce_len=True
        )

    # 2. Expanded pools
    for pool_id, pool in expanded["pools"].items():
        for variant in pool["variants"]:
            vid = str(variant["variant_id"])
            for p_idx, panel in enumerate(variant.get("story_panels", [])):
                cue = panel["cue"]
                _check(
                    str(cue["transcript"]["zh_tw"]["ivs"]),
                    f"{pool_id}.{vid}.story_panels[{p_idx}]",
                    enforce_len=True,
                    mode=str(cue.get("zh_display_mode", "ivs_required")),
                )
            if pool["interaction_type"] == "micro_comic_v1":
                payload = variant["payload"]
                for p_idx, panel in enumerate(payload.get("panels", [])):
                    p_cue = panel["cue"]
                    _check(
                        str(p_cue["transcript"]["zh_tw"]["ivs"]),
                        f"{pool_id}.{vid}.payload.panels[{p_idx}]",
                        enforce_len=True,
                        mode=str(p_cue.get("zh_display_mode", "ivs_required")),
                    )
                q_cue = payload["question_cue"]
                _check(
                    str(q_cue["transcript"]["zh_tw"]["ivs"]),
                    f"{pool_id}.{vid}.question_cue",
                    enforce_len=True,
                    mode=str(q_cue.get("zh_display_mode", "ivs_required")),
                )
                c_cue = payload["closure_cue"]
                _check(
                    str(c_cue["transcript"]["zh_tw"]["ivs"]),
                    f"{pool_id}.{vid}.closure_cue",
                    enforce_len=True,
                    mode=str(c_cue.get("zh_display_mode", "ivs_required")),
                )
                for o_idx, opt in enumerate(payload.get("options", [])):
                    _check(
                        str(opt["label_ivs"]),
                        f"{pool_id}.{vid}.options[{o_idx}]",
                        enforce_len=True,
                    )
            elif pool["interaction_type"] in {"tower_hanoi_v1", "rule_grid_v1", "math_path_v1"}:
                payload = variant["payload"]
                for ob_idx, ob_cue in enumerate(payload.get("onboarding_cues", [])):
                    _check(
                        str(ob_cue["transcript"]["zh_tw"]["ivs"]),
                        f"{pool_id}.{vid}.onboarding_cues[{ob_idx}]",
                        enforce_len=True,
                        mode=str(ob_cue.get("zh_display_mode", "ivs_required")),
                    )
                for rc_idx, rc in enumerate(payload.get("rule_check_templates", [])):
                    p_cue = rc["prompt_cue"]
                    _check(
                        str(p_cue["transcript"]["zh_tw"]["ivs"]),
                        f"{pool_id}.{vid}.rule_check_templates[{rc_idx}].prompt_cue",
                        enforce_len=True,
                        mode=str(p_cue.get("zh_display_mode", "ivs_required")),
                    )
                    for o_idx, opt in enumerate(rc.get("options", [])):
                        opt_ivs = opt.get("label_ivs") or opt.get("zh_ivs")
                        if opt_ivs:
                            _check(
                                str(opt_ivs),
                                f"{pool_id}.{vid}.rule_check_templates[{rc_idx}].options[{o_idx}]",
                                enforce_len=True,
                            )
            elif pool["interaction_type"] == "english_quest_v1":
                payload = variant["payload"]
                p_cue = payload["prompt_cue"]
                _check(
                    str(p_cue["transcript"]["zh_tw"]["ivs"]),
                    f"{pool_id}.{vid}.prompt_cue",
                    enforce_len=True,
                    mode=str(p_cue.get("zh_display_mode", "ivs_required")),
                )
                c_cue = payload["closure_cue"]
                _check(
                    str(c_cue["transcript"]["zh_tw"]["ivs"]),
                    f"{pool_id}.{vid}.closure_cue",
                    enforce_len=True,
                    mode=str(c_cue.get("zh_display_mode", "ivs_required")),
                )
                for o_idx, opt in enumerate(payload.get("options", [])):
                    opt_ivs = opt.get("label_ivs")
                    if opt_ivs:
                        _check(
                            str(opt_ivs),
                            f"{pool_id}.{vid}.options[{o_idx}]",
                            enforce_len=True,
                        )
            elif pool["interaction_type"] == "chinese_quest_v1":
                payload = variant["payload"]
                for s_idx, s_ivs in enumerate(payload.get("story_lines_ivs", [])):
                    _check(
                        str(s_ivs),
                        f"{pool_id}.{vid}.story_lines[{s_idx}]",
                        enforce_len=True,
                    )
                if payload.get("question_ivs"):
                    _check(
                        str(payload["question_ivs"]),
                        f"{pool_id}.{vid}.question_ivs",
                        enforce_len=True,
                    )
                if payload.get("evidence_ivs"):
                    _check(
                        str(payload["evidence_ivs"]),
                        f"{pool_id}.{vid}.evidence_ivs",
                        enforce_len=False,
                    )
                p_cue = payload["prompt_cue"]
                _check(
                    str(p_cue["transcript"]["zh_tw"]["ivs"]),
                    f"{pool_id}.{vid}.prompt_cue",
                    enforce_len=True,
                    mode=str(p_cue.get("zh_display_mode", "ivs_required")),
                )
                c_cue = payload["closure_cue"]
                _check(
                    str(c_cue["transcript"]["zh_tw"]["ivs"]),
                    f"{pool_id}.{vid}.closure_cue",
                    enforce_len=True,
                    mode=str(c_cue.get("zh_display_mode", "ivs_required")),
                )
                for b_idx, blk in enumerate(payload.get("blocks", [])):
                    if blk.get("label_ivs"):
                        _check(
                            str(blk["label_ivs"]),
                            f"{pool_id}.{vid}.blocks[{b_idx}]",
                            enforce_len=False,
                        )
                for ab_idx, ablk in enumerate(payload.get("anchor_blocks", [])):
                    if ablk.get("label_ivs"):
                        _check(
                            str(ablk["label_ivs"]),
                            f"{pool_id}.{vid}.anchor_blocks[{ab_idx}]",
                            enforce_len=False,
                        )
                for a_idx, aopt in enumerate(payload.get("action_options", [])):
                    if aopt.get("label_ivs"):
                        _check(
                            str(aopt["label_ivs"]),
                            f"{pool_id}.{vid}.action_options[{a_idx}]",
                            enforce_len=False,
                        )

    # 2b. Rule feedback catalog
    rule_catalog = expanded.get("rule_feedback_catalog", {})
    if not rule_catalog:
        cat_path = content_src_dir / "rule_feedback_catalog.json"
        if cat_path.is_file():
            rule_catalog = json.loads(cat_path.read_text(encoding="utf-8"))
    for rule_id, entry in rule_catalog.items():
        if isinstance(entry, dict) and "cue" in entry:
            cue = entry["cue"]
            _check(
                str(cue["transcript"]["zh_tw"]["ivs"]),
                f"rule_feedback_catalog.{rule_id}",
                enforce_len=True,
                mode=str(cue.get("zh_display_mode", "ivs_required")),
            )

    # 3. world_registry/mission_dispatch.json
    dispatch_data = json.loads((world_dir / "mission_dispatch.json").read_text(encoding="utf-8"))
    for beat_id, beat in dispatch_data.items():
        for cue_key in ("dispatch_cue", "victory_cue"):
            cue = beat[cue_key]
            _check(
                str(cue["transcript"]["zh_tw"]["ivs"]),
                f"mission_dispatch.{beat_id}.{cue_key}",
                enforce_len=True,
                mode=str(cue.get("zh_display_mode", "ivs_required")),
            )

    # 4. world_registry/characters.json
    chars_data = json.loads((world_dir / "characters.json").read_text(encoding="utf-8"))
    for char_id, char_obj in chars_data.items():
        _check(
            str(char_obj["zh_ivs"]),
            f"characters.{char_id}.zh_ivs",
            enforce_len=False,
        )

    # 5. world_registry/avatar_parts.json
    parts_data = json.loads((world_dir / "avatar_parts.json").read_text(encoding="utf-8"))
    for part_id, part_obj in parts_data.items():
        c_cps, c_pairs = validate_pure_hanzi_ivs(
            str(part_obj["name_ivs"]),
            context=f"avatar_parts.{part_id}.name_ivs",
            bpmfvs_map=bpmfvs_map,
            watchlist=watchlist,
        )
        base_cps.update(c_cps)
        ivs_pairs.update(c_pairs)

    # 5b. world_registry/rewards_copy.json (optional on synthetic test worlds)
    rewards_copy_path = world_dir / "rewards_copy.json"
    if rewards_copy_path.is_file():
        rewards_copy_data = json.loads(rewards_copy_path.read_text(encoding="utf-8"))

        def _walk_rewards_copy(node: Any, prefix: str) -> None:
            if isinstance(node, dict):
                for key, val in node.items():
                    sub_ctx = f"{prefix}.{key}"
                    if str(key).endswith("_ivs"):
                        c_cps, c_pairs = validate_pure_hanzi_ivs(
                            val if isinstance(val, str) else "",
                            context=sub_ctx,
                            bpmfvs_map=bpmfvs_map,
                            watchlist=watchlist,
                        )
                        base_cps.update(c_cps)
                        ivs_pairs.update(c_pairs)
                    else:
                        _walk_rewards_copy(val, sub_ctx)
            elif isinstance(node, list):
                for idx, item in enumerate(node):
                    _walk_rewards_copy(item, f"{prefix}[{idx}]")

        _walk_rewards_copy(rewards_copy_data, "rewards_copy")

    # 6. world_registry/biomes.json
    biomes_path = world_dir / "biomes.json"
    if biomes_path.is_file():
        biomes_data = json.loads(biomes_path.read_text(encoding="utf-8"))
        for biome_id, biome_obj in biomes_data.items():
            name_ivs = biome_obj.get("name_ivs") or biome_obj.get("name_zh")
            if name_ivs:
                _check(
                    str(name_ivs),
                    f"biomes.{biome_id}.name_ivs",
                    enforce_len=False,
                )

    # 7. world_registry/bosses.json
    bosses_path = world_dir / "bosses.json"
    if bosses_path.is_file():
        bosses_data = json.loads(bosses_path.read_text(encoding="utf-8"))
        for boss_id, boss_obj in bosses_data.items():
            name_ivs = boss_obj.get("name_ivs") or boss_obj.get("name_zh")
            if name_ivs:
                _check(
                    str(name_ivs),
                    f"bosses.{boss_id}.name_ivs",
                    enforce_len=False,
                )

    # 8. Optional local display name overrides (world_registry/local/names.json, gitignored)
    local_names_path = world_dir / "local" / "names.json"
    if local_names_path.is_file():
        local_data = json.loads(local_names_path.read_text(encoding="utf-8"))
        local_texts: list[str] = []
        if isinstance(local_data.get("hq_name"), str):
            local_texts.append(local_data["hq_name"])
        local_chars = local_data.get("characters", {})
        if isinstance(local_chars, dict):
            for entry in local_chars.values():
                if not isinstance(entry, dict):
                    continue
                if isinstance(entry.get("display_name"), str):
                    local_texts.append(entry["display_name"])
                if isinstance(entry.get("zh_ivs"), str):
                    local_texts.append(entry["zh_ivs"])
        for txt in local_texts:
            for ch, ivs_cp, _idx in parse_ivs_units(txt):
                if is_hanzi(ch) or ("0" <= ch <= "9"):
                    base_cps.add(ord(ch))
                if ivs_cp is not None and ivs_cp != IVS_HIDE_ONLY:
                    ivs_pairs.add((ord(ch), ivs_cp))

    # Also ensure every IVS pair declared in bpmfvs_map.json is included in compiled subset
    for ch, readings in bpmfvs_map.items():
        base_cps.add(ord(ch))
        for ivs_hex in readings.values():
            if ivs_hex is not None:
                ivs_pairs.add((ord(ch), int(str(ivs_hex), 16)))

    return sorted(base_cps), sorted(ivs_pairs)


def verify_woff2_cmap(
    woff2_path: Path,
    required_base_codepoints: list[int],
    required_ivs_pairs: list[tuple[int, int]],
) -> None:
    """Verify Format 4/12 base codepoints and Format 14 uvsDict IVS pairs inside a .woff2 font."""
    from fontTools.ttLib import TTFont

    font = TTFont(str(woff2_path))
    try:
        if "glyf" in font and len(font.getTableData("glyf")) == 0:
            raise BpmfValidationError(
                f"Font {woff2_path} has zero-length 'glyf' table (rejected by OTS)"
            )
        if "cmap" not in font:
            raise BpmfValidationError(f"Font {woff2_path} missing 'cmap' table")
        cmap_table = font["cmap"]

        covered_base: set[int] = set()
        uvs_tables = []
        for subtable in cmap_table.tables:
            if subtable.format in (4, 12) and hasattr(subtable, "cmap"):
                covered_base.update(subtable.cmap.keys())
            elif subtable.format == 14 and hasattr(subtable, "uvsDict"):
                uvs_tables.append(subtable.uvsDict)

        missing_base = [cp for cp in required_base_codepoints if cp not in covered_base]
        if missing_base:
            sample = [f"U+{cp:04X}" for cp in missing_base[:10]]
            raise BpmfValidationError(
                f"WOFF2 cmap Format 4/12 missing {len(missing_base)} base codepoints: {sample}"
            )

        if not uvs_tables:
            raise BpmfValidationError(f"WOFF2 {woff2_path} missing cmap Format 14 uvsDict subtable")

        merged_uvs: dict[int, set[int]] = {}
        for uvs_dict in uvs_tables:
            for ivs_cp, pairs in uvs_dict.items():
                target_set = merged_uvs.setdefault(int(ivs_cp), set())
                for base_cp, _glyph_name in pairs:
                    target_set.add(int(base_cp))

        missing_pairs = [
            (base_cp, ivs_cp)
            for base_cp, ivs_cp in required_ivs_pairs
            if base_cp not in merged_uvs.get(ivs_cp, set())
        ]
        if missing_pairs:
            sample_pairs = [f"(U+{b:04X}, U+{i:05X})" for b, i in missing_pairs[:10]]
            raise BpmfValidationError(
                f"WOFF2 cmap Format 14 missing {len(missing_pairs)} IVS pairs: {sample_pairs}"
            )
    finally:
        font.close()


def _build_fallback_stub_woff2(
    out_path: Path,
    base_codepoints: list[int],
    ivs_pairs: list[tuple[int, int]],
) -> None:
    """Build a deterministic minimal valid WOFF2 font with Format 4/12 and Format 14 subtables."""
    from fontTools.fontBuilder import FontBuilder
    from fontTools.pens.ttGlyphPen import TTGlyphPen
    from fontTools.ttLib.tables._c_m_a_p import cmap_format_14
    from fontTools.ttLib.tables._g_l_y_f import Glyph

    glyph_order: list[str] = [".notdef"]
    cmap_dict: dict[int, str] = {}
    for cp in sorted(set(base_codepoints)):
        gname = f"uni{cp:04X}"
        glyph_order.append(gname)
        cmap_dict[cp] = gname

    uvs_dict: dict[int, list[tuple[int, str | None]]] = {}
    for base_cp, ivs_cp in sorted(set(ivs_pairs)):
        gname = f"uni{base_cp:04X}_{ivs_cp:05X}"
        if gname not in glyph_order:
            glyph_order.append(gname)
        uvs_dict.setdefault(ivs_cp, []).append((base_cp, gname))

    # Draw a minimal non-empty 4-point contour for .notdef so Chromium OTS accepts the glyf table
    pen = TTGlyphPen(None)
    pen.moveTo((100, 0))
    pen.lineTo((100, 700))
    pen.lineTo((900, 700))
    pen.lineTo((900, 0))
    pen.closePath()
    notdef_glyph = pen.glyph()

    fb = FontBuilder(1000, isTTF=True)
    fb.setupGlyphOrder(glyph_order)
    fb.setupCharacterMap(cmap_dict)
    glyf_map = {g: Glyph() for g in glyph_order}
    glyf_map[".notdef"] = notdef_glyph
    fb.setupGlyf(glyf_map)
    fb.setupHorizontalMetrics({g: (1000, 0) for g in glyph_order})
    fb.setupHorizontalHeader(ascent=880, descent=-120)
    fb.setupNameTable({"familyName": "BpmfSubset", "styleName": "Regular"})
    fb.setupOS2(sTypoAscender=880, sTypoDescender=-120, usWinAscent=880, usWinDescent=120)
    fb.setupPost()
    font = fb.font

    # Append cmap Format 14 Unicode Variation Sequences subtable
    fmt14 = cmap_format_14(14)
    fmt14.platformID = 0
    fmt14.platEncID = 5
    fmt14.language = 0xFF
    fmt14.cmap = {}
    fmt14.uvsDict = uvs_dict
    font["cmap"].tables.append(fmt14)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    font.flavor = "woff2"
    font.save(str(out_path))
    font.close()


def _subset_real_woff2(
    ttf_path: Path,
    out_path: Path,
    base_codepoints: list[int],
) -> None:
    """Subset BpmfGenSenRounded-Regular.ttf to WOFF2 via pyftsubset subprocess list."""
    unicodes_arg = ",".join(f"U+{cp:04X}" for cp in sorted(set(base_codepoints)))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        sys.executable,
        "-m",
        "fontTools.subset",
        str(ttf_path),
        f"--unicodes={unicodes_arg}",
        "--retain-all-variation-sequences",
        "--layout-features=*",
        "--flavor=woff2",
        f"--output-file={out_path}",
    ]
    subprocess.run(cmd, check=True, capture_output=True, text=True)


def compile_bpmf_font(
    *,
    output_dir: Path,
    content_src_dir: Path = DEFAULT_CONTENT_SRC,
    world_dir: Path = DEFAULT_WORLD_DIR,
    font_ttf_path: Path = DEFAULT_FONT_TTF,
    strict: bool = False,
    expanded: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Validate all BpmfIVS text and emit a verified hashed .woff2 subset or fallback stub."""
    base_codepoints, ivs_pairs = collect_and_validate_pack_texts(
        content_src_dir=content_src_dir,
        world_dir=world_dir,
        expanded=expanded,
    )

    output_dir.mkdir(parents=True, exist_ok=True)
    tmp_woff2 = output_dir / ".bpmf_subset.tmp.woff2"
    if tmp_woff2.exists():
        tmp_woff2.unlink()

    if font_ttf_path.is_file():
        _subset_real_woff2(font_ttf_path, tmp_woff2, base_codepoints)
        font_source = "BpmfGenSenRounded-Regular"
        ivs_verified = True
    else:
        if strict:
            raise FileNotFoundError(
                f"Missing {font_ttf_path}; run 'python -m scripts.fetch_assets' "
                "before --strict build."
            )
        _build_fallback_stub_woff2(tmp_woff2, base_codepoints, ivs_pairs)
        font_source = "fallback_stub"
        ivs_verified = False

    verify_woff2_cmap(tmp_woff2, base_codepoints, ivs_pairs)

    font_sha256 = hashlib.sha256(tmp_woff2.read_bytes()).hexdigest()
    final_name = f"bpmf_subset.{font_sha256[:8]}.woff2"
    final_path = output_dir / final_name
    tmp_woff2.replace(final_path)

    return {
        "font_file": final_name,
        "font_sha256": font_sha256,
        "font_source": font_source,
        "ivs_verified": ivs_verified,
        "base_codepoints": base_codepoints,
        "ivs_pairs": [list(pair) for pair in ivs_pairs],
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m tools.compile_bpmf_font",
        description="Validate BpmfIVS text and compile subsetted WOFF2 font.",
    )
    parser.add_argument("--content-src", type=Path, default=DEFAULT_CONTENT_SRC)
    parser.add_argument("--world-dir", type=Path, default=DEFAULT_WORLD_DIR)
    parser.add_argument("--output-dir", type=Path, default=Path("build_cache/font"))
    parser.add_argument("--font-ttf", type=Path, default=DEFAULT_FONT_TTF)
    parser.add_argument("--strict", action="store_true")
    parser.add_argument("--validate-only", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.validate_only:
        base_cps, ivs_pairs = collect_and_validate_pack_texts(
            content_src_dir=args.content_src,
            world_dir=args.world_dir,
        )
        print(
            json.dumps(
                {
                    "status": "ok",
                    "base_codepoints_count": len(base_cps),
                    "ivs_pairs_count": len(ivs_pairs),
                }
            )
        )
        return 0

    result = compile_bpmf_font(
        output_dir=args.output_dir,
        content_src_dir=args.content_src,
        world_dir=args.world_dir,
        font_ttf_path=args.font_ttf,
        strict=args.strict,
    )
    print(json.dumps({"status": "ok", **result}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
