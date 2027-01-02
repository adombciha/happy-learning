"""Build standalone zero-server PWA offline distributions (demo or full mode).

Reads content packs and public world_registry assets strictly read-only,
synthesizes world_manifest.json without world_registry/local/, trims stages
and audio in --mode demo, generates precache_manifest.json, and enforces a
hard privacy audit gate before exiting.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import shutil
import sys
from pathlib import Path
from typing import Any

DEFAULT_PACKS_DIR = Path("content_packs")
DEFAULT_WORLD_DIR = Path("world_registry")
DEFAULT_WEB_DIR = Path("web")
DEFAULT_HQ_NAME = "喵喵樹屋基地"
DEFAULT_HQ_NAME_EN = "Cat Tree HQ"

# Verified 15-stage demo selection covering all 4 tracks, all 9 interaction types,
# all 3 English modes, and all 4 Chinese modes while staying well under 30 MB.
DEMO_STAGE_IDS: tuple[str, ...] = (
    # Core track (6 stages)
    "stg_math_addsub10_001",
    "stg_math_add20_002",
    "stg_math_cmp_eco_004",
    "stg_clock_hour_half_016",
    "stg_math_boss_final_020",
    "stg_frac_half_unit_046",
    # Logic Challenge track (3 stages)
    "stg_logic_hanoi2_01",
    "stg_logic_grid3_easy_02",
    "stg_logic_mathpath_11",
    # English Quest track (3 stages)
    "stg_eng_01",
    "stg_eng_02",
    "stg_eng_05",
    # Chinese Quest track (3 stages)
    "stg_zh_01",
    "stg_zh_02",
    "stg_zh_04",
)

DEMO_WISHLIST_PETS: tuple[str, ...] = ("pet_eagle", "pet_panda", "pet_sheep")
DEMO_SCENE_BGS: tuple[str, ...] = ("bg_treehouse_picnic", "bg_rainbow_clouds")
DEMO_PROPS: tuple[str, ...] = ("prop_star_wand",)
DEMO_SEED_DATE = "2027-01-01"
DEMO_SEED_TS = 1798761600

DEFAULT_REWARDS_COPY: dict[str, Any] = {
    "missions": {
        "explore_new": {
            "title_zh": "今天完成一關冒險",
            "title_ivs": "今天完成一關冒險",
            "title_en": "Complete 1 adventure stage today",
        },
        "animal_helper_review": {
            "title_zh": "小動物需要你幫忙再巡邏一次",
            "title_ivs": "小動物需要你幫忙再巡邏一次",
            "title_en": "An animal friend needs your patrol help again",
        },
        "earn_stars": {
            "title_zh": "收集閃亮星星或完成兩關",
            "title_ivs": "收集閃亮星星或完成兩關",
            "title_en": "Collect 3 bright stars or clear 2 stages",
        },
    },
    "unlock_hints": {
        "daily_gift": {
            "text_zh": "完成今日禮盒解鎖",
            "text_ivs": "完成今日禮盒解鎖",
            "text_en": "Unlock with today's gift box",
        },
        "star_milestone": {
            "text_zh": "累積星星解鎖",
            "text_ivs": "累積星星解鎖",
            "text_en": "Unlock by collecting stars",
        },
        "stage": {
            "text_zh": "過關解鎖",
            "text_ivs": "過關解鎖",
            "text_en": "Clear stage to unlock",
        },
    },
    "gift_unbox": {
        "heading_zh": "打開今日可愛禮盒",
        "heading_ivs": "打開今日可愛禮盒",
        "heading_en": "Open Today's Cute Gift Box",
        "title_zh": "今日驚喜禮盒",
        "title_ivs": "今日驚喜禮盒",
        "title_en": "Today's Surprise Gift Box",
        "subtitle_zh": "可愛的新夥伴來找你玩囉",
        "subtitle_ivs": "可愛的新夥伴來找你玩囉",
        "subtitle_en": "A cute new friend is here to play!",
        "collected_all_zh": "全部可愛夥伴都收集齊全了",
        "collected_all_ivs": "全部可愛夥伴都收集齊全了",
        "collected_all_en": "You have collected all the cute partners!",
        "equip_btn_zh": "馬上帶在身邊",
        "equip_btn_ivs": "馬上帶在身邊",
        "equip_btn_en": "Equip Right Now",
        "stash_btn_zh": "收進裝備櫃",
        "stash_btn_ivs": "收進裝備櫃",
        "stash_btn_en": "Put in Gear Locker",
        "done_btn_zh": "完成",
        "done_btn_ivs": "完成",
        "done_btn_en": "Done",
    },
}

FORBIDDEN_PATH_TOKENS: tuple[str, ...] = (
    "world_registry/local",
    "biometrics",
    "font_audit.html",
)
FORBIDDEN_DIR_NAMES: frozenset[str] = frozenset(
    {"local", "biometrics", "certs", "models", "data", "backups", "build_cache"}
)
TEXT_AUDIT_SUFFIXES: frozenset[str] = frozenset({".html", ".json", ".js", ".css", ".webmanifest"})


def _is_prebuilt_curriculum_text(rel_posix: str) -> bool:
    """Return True for prebuilt pack story/audio manifests exempt from name-substring scans."""
    return rel_posix == "pack-assets/audio_manifest.json" or (
        rel_posix.startswith("pack-assets/pools/") and rel_posix.endswith(".json")
    )


class OfflineBuildError(RuntimeError):
    """Raised when offline bundle inputs or outputs fail validation."""


class PrivacyAuditError(OfflineBuildError):
    """Raised when any private asset, path, or personal string leaks into --out."""


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _write_json(path: Path, payload: Any, *, compact: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if compact:
        text = json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n"
    else:
        text = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
    path.write_text(text, encoding="utf-8")


def normalize_base_path(raw_base: str | None) -> str:
    """Normalize --base-path by stripping trailing slashes while preserving '.'."""
    if raw_base is None:
        return "."
    trimmed = raw_base.strip()
    if trimmed in {"", ".", "./"}:
        return "."
    if trimmed == "/":
        return ""
    return trimmed.rstrip("/")


def _join_base_url(base_path: str, rel_path: str) -> str:
    clean_rel = rel_path.lstrip("/")
    if not base_path:
        return f"/{clean_rel}"
    return f"{base_path}/{clean_rel}"


def _extract_audio_and_variant_ids(obj: Any, asset_ids: set[str], variant_ids: set[str]) -> None:
    """Recursively collect audio asset_id and variant_id references from JSON objects."""
    if isinstance(obj, dict):
        aid = obj.get("asset_id")
        if isinstance(aid, str) and aid:
            asset_ids.add(aid)
        vid = obj.get("variant_id")
        if isinstance(vid, str) and vid:
            variant_ids.add(vid)
        for val in obj.values():
            _extract_audio_and_variant_ids(val, asset_ids, variant_ids)
    elif isinstance(obj, list):
        for item in obj:
            _extract_audio_and_variant_ids(item, asset_ids, variant_ids)


def _compute_public_world_sha8(world_dir: Path) -> str:
    """Compute deterministic 8-char SHA-256 over public world_registry files only."""
    digest = hashlib.sha256()
    entries: list[tuple[str, Path]] = []
    for path in sorted(world_dir.rglob("*")):
        if not path.is_file() or path.name.startswith("."):
            continue
        rel = path.relative_to(world_dir)
        # Never touch world_registry/local/
        if rel.parts and rel.parts[0] == "local":
            continue
        entries.append((f"base:{rel.as_posix()}", path))
    for key, file_path in sorted(entries, key=lambda item: item[0]):
        digest.update(key.encode("utf-8"))
        digest.update(b"\x00")
        digest.update(file_path.read_bytes())
        digest.update(b"\x00")
    return digest.hexdigest()[:8]


def _normalize_avatar_parts(raw: Any) -> Any:
    """Normalize omitted unlock_source ('stage') and rarity ('common') defaults."""
    def _normalize_entry(part_id: str | None, item: dict[str, Any]) -> dict[str, Any]:
        out = dict(item)
        if part_id is not None and not out.get("part_id"):
            out["part_id"] = part_id
        if not out.get("unlock_source"):
            out["unlock_source"] = "stage"
        if not out.get("rarity"):
            out["rarity"] = "common"
        return out

    if isinstance(raw, list):
        return [_normalize_entry(None, item) for item in raw if isinstance(item, dict)]
    if isinstance(raw, dict):
        if "parts" in raw and isinstance(raw["parts"], list):
            return [_normalize_entry(None, item) for item in raw["parts"] if isinstance(item, dict)]
        return {
            key: _normalize_entry(key, val)
            for key, val in raw.items()
            if isinstance(val, dict)
        }
    return {}


def _load_public_rewards_copy(world_dir: Path) -> dict[str, Any]:
    copy_path = world_dir / "rewards_copy.json"
    if not copy_path.is_file():
        return copy.deepcopy(DEFAULT_REWARDS_COPY)
    loaded = _read_json(copy_path)
    if not isinstance(loaded, dict):
        return copy.deepcopy(DEFAULT_REWARDS_COPY)
    merged = copy.deepcopy(DEFAULT_REWARDS_COPY)
    for section in ("missions", "unlock_hints"):
        raw_sec = loaded.get(section)
        if not isinstance(raw_sec, dict):
            continue
        for k, v in raw_sec.items():
            if isinstance(v, dict) and isinstance(merged[section].get(k), dict):
                merged[section][k] = {**merged[section][k], **v}
            else:
                merged[section][k] = v
    if isinstance(loaded.get("gift_unbox"), dict):
        merged["gift_unbox"] = {**merged["gift_unbox"], **loaded["gift_unbox"]}
    return merged


def _normalize_public_characters(raw_chars: Any) -> Any:
    """Ensure public character entries include a generic display_name_en fallback."""
    def _norm_entry(item: dict[str, Any]) -> dict[str, Any]:
        out = dict(item)
        if not str(out.get("display_name_en") or "").strip():
            callsign = str(out.get("role_callsign") or "").strip()
            if callsign:
                out["display_name_en"] = callsign
        return out

    if isinstance(raw_chars, dict):
        return {
            key: (_norm_entry(val) if isinstance(val, dict) else val)
            for key, val in raw_chars.items()
        }
    if isinstance(raw_chars, list):
        return [_norm_entry(item) if isinstance(item, dict) else item for item in raw_chars]
    return raw_chars


def _build_public_world_manifest(world_dir: Path) -> dict[str, Any]:
    """Synthesize world_manifest.json strictly from public world_registry/*.json."""
    def _load_public(name: str, default: Any) -> Any:
        path = world_dir / name
        return _read_json(path) if path.is_file() else default

    characters = _normalize_public_characters(_load_public("characters.json", {}))
    vehicles = _load_public("vehicles.json", {})
    bosses = _load_public("bosses.json", {})
    biomes = _load_public("biomes.json", {})
    sfx = _load_public("sfx.json", {})
    mission_dispatch = _load_public("mission_dispatch.json", {})
    avatar_parts = _normalize_avatar_parts(_load_public("avatar_parts.json", {}))
    rewards_copy = _load_public_rewards_copy(world_dir)
    world_assets_sha8 = _compute_public_world_sha8(world_dir)

    return {
        "world_assets_sha8": world_assets_sha8,
        "hq_name": DEFAULT_HQ_NAME,
        "hq_name_en": DEFAULT_HQ_NAME_EN,
        "characters": characters,
        "vehicles": vehicles,
        "bosses": bosses,
        "biomes": biomes,
        "sfx": sfx,
        "mission_dispatch": mission_dispatch,
        "avatar_parts": avatar_parts,
        "rewards_copy": rewards_copy,
    }


def _copy_public_world_assets(world_dir: Path, out_world_dir: Path) -> None:
    assets_src = world_dir / "assets"
    out_world_dir.mkdir(parents=True, exist_ok=True)
    if not assets_src.is_dir():
        return
    for src_path in sorted(assets_src.rglob("*")):
        if not src_path.is_file() or src_path.name.startswith("."):
            continue
        rel = src_path.relative_to(assets_src)
        dest_path = out_world_dir / rel
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src_path, dest_path)


def _select_demo_stages(
    all_stages: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Select the 15 verified demo stages or greedily cover synthetic test packs."""
    by_id = {str(s["stage_id"]): s for s in all_stages}
    if all(sid in by_id for sid in DEMO_STAGE_IDS):
        selected = [copy.deepcopy(by_id[sid]) for sid in DEMO_STAGE_IDS]
    else:
        # Greedy fallback for synthetic test packs
        sorted_stages = sorted(all_stages, key=lambda s: int(s.get("order", 0)))
        all_tracks = {str(s.get("stage_track") or "core") for s in sorted_stages}
        all_types = {
            str(slot.get("interaction_type"))
            for s in sorted_stages
            for slot in s.get("slots", [])
            if slot.get("interaction_type")
        }
        covered_tracks: set[str] = set()
        covered_types: set[str] = set()
        chosen_ids: set[str] = set()
        selected = []

        # Prioritize stages covering new (track, interaction_type) pairs
        while covered_tracks != all_tracks or covered_types != all_types:
            best_stage: dict[str, Any] | None = None
            best_gain = 0
            for stg in sorted_stages:
                sid = str(stg["stage_id"])
                if sid in chosen_ids:
                    continue
                trk = str(stg.get("stage_track") or "core")
                stypes = {
                    str(sl.get("interaction_type"))
                    for sl in stg.get("slots", [])
                    if sl.get("interaction_type")
                }
                gain = (2 if trk not in covered_tracks else 0) + len(stypes - covered_types)
                if gain > best_gain:
                    best_gain = gain
                    best_stage = stg
            if best_stage is None or best_gain == 0:
                break
            chosen_ids.add(str(best_stage["stage_id"]))
            selected.append(copy.deepcopy(best_stage))
            covered_tracks.add(str(best_stage.get("stage_track") or "core"))
            for sl in best_stage.get("slots", []):
                if sl.get("interaction_type"):
                    covered_types.add(str(sl["interaction_type"]))

        if not selected and sorted_stages:
            selected.append(copy.deepcopy(sorted_stages[0]))

    # Re-chain unlock_after_stage_id linearly per track so every stage is reachable
    by_track: dict[str, list[dict[str, Any]]] = {}
    for stg in selected:
        trk = str(stg.get("stage_track") or "core")
        by_track.setdefault(trk, []).append(stg)

    for trk_stages in by_track.values():
        trk_stages.sort(key=lambda s: int(s.get("order", 0)))
        for idx, stg in enumerate(trk_stages):
            stg["unlock_after_stage_id"] = (
                None if idx == 0 else str(trk_stages[idx - 1]["stage_id"])
            )

    selected.sort(key=lambda s: int(s.get("order", 0)))
    return selected


def _rewrite_html_shell(
    raw_html: str,
    *,
    base_path: str,
    pack_version: str,
    font_file: str,
    offline_config: dict[str, Any],
) -> str:
    """Rewrite template HTML placeholders & root paths for offline subpath safety."""
    font_href = _join_base_url(base_path, f"pack-assets/{font_file}")
    manifest_href = _join_base_url(base_path, "manifest.webmanifest")
    styles_prefix = _join_base_url(base_path, "styles/")
    js_prefix = _join_base_url(base_path, "js/")

    rendered = (
        raw_html.replace("{{BPMF_FONT_HREF}}", font_href)
        .replace("{{APP_VERSION}}", pack_version)
        .replace('href="/styles/', f'href="{styles_prefix}')
        .replace('src="/js/', f'src="{js_prefix}')
    )

    manifest_tag = f'  <link rel="manifest" href="{manifest_href}" />\n'
    if "</head>" in rendered:
        rendered = rendered.replace("</head>", f"{manifest_tag}</head>", 1)

    safe_json = json.dumps(offline_config, ensure_ascii=False).replace("</", "<\\/")
    config_tag = (
        f'  <script id="mq-offline-config" type="application/json">{safe_json}</script>\n'
    )
    if '<script type="module"' in rendered:
        rendered = rendered.replace(
            '<script type="module"',
            f'{config_tag}  <script type="module"',
            1,
        )
    elif "</body>" in rendered:
        rendered = rendered.replace("</body>", f"{config_tag}</body>", 1)

    return rendered


def _collect_dispatch_entries_for_stages(
    mission_dispatch: Any,
    selected_stages: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    beat_ids = {
        str(s.get("dispatch_beat_id"))
        for s in selected_stages
        if s.get("dispatch_beat_id")
    }
    stage_ids = {str(s["stage_id"]) for s in selected_stages}
    entries: list[dict[str, Any]] = []
    if isinstance(mission_dispatch, dict):
        items = mission_dispatch.values()
    elif isinstance(mission_dispatch, list):
        items = mission_dispatch
    else:
        items = []

    for item in items:
        if not isinstance(item, dict):
            continue
        beat_match = str(item.get("beat_id") or "") in beat_ids
        stage_match = str(item.get("stage_id") or "") in stage_ids
        if beat_match or stage_match:
            entries.append(item)
    return entries


def _build_demo_seed(
    selected_stages: list[dict[str, Any]],
    world_manifest: dict[str, Any],
) -> dict[str, Any]:
    """Build deterministic demo_seed.json for demo_hero and demo_rookie."""
    raw_parts = world_manifest.get("avatar_parts", {})
    if isinstance(raw_parts, dict):
        part_ids_available = set(raw_parts.keys())
    elif isinstance(raw_parts, list):
        part_ids_available = {
            str(p["part_id"]) for p in raw_parts if isinstance(p, dict) and p.get("part_id")
        }
    else:
        part_ids_available = set()

    hero_unlocked: list[str] = []
    seen_parts: set[str] = set()

    def _add_part(pid: str) -> None:
        if pid not in seen_parts and (not part_ids_available or pid in part_ids_available):
            seen_parts.add(pid)
            hero_unlocked.append(pid)

    for stg in selected_stages:
        for pid in stg.get("reward_part_ids", []):
            _add_part(str(pid))
    for pid in (*DEMO_WISHLIST_PETS, *DEMO_SCENE_BGS, *DEMO_PROPS):
        _add_part(pid)

    desired_equipped = {
        "scene_bg": "bg_treehouse_picnic",
        "headgear": "hat_patrol_blue",
        "uniform_body": "vest_eco_green",
        "hand_prop": "prop_star_wand",
        "pet_companion": "pet_panda",
    }
    hero_equipped = {
        layer: pid for layer, pid in desired_equipped.items() if pid in seen_parts
    }

    stage_progress: list[dict[str, Any]] = []
    for stg in selected_stages:
        sid = str(stg["stage_id"])
        stage_progress.append(
            {
                "profile_id": "demo_hero",
                "stage_id": sid,
                "status": "cleared",
                "stars": 3,
                "independent_rate": 1.0,
                "cleared_at": DEMO_SEED_TS,
                "updated_at": DEMO_SEED_TS,
            }
        )
        is_root = stg.get("unlock_after_stage_id") is None
        stage_progress.append(
            {
                "profile_id": "demo_rookie",
                "stage_id": sid,
                "status": "available" if is_root else "locked",
                "stars": 0,
                "independent_rate": 0.0,
                "cleared_at": None,
                "updated_at": DEMO_SEED_TS,
            }
        )

    outfits: list[dict[str, Any]] = [
        {
            "profile_id": "demo_hero",
            "slot_index": 1,
            "label": "樹屋探險裝",
            "partner_id": "captain_milo",
            "equipped_parts": dict(hero_equipped),
            "updated_at": DEMO_SEED_TS,
        }
    ]
    slot2_candidates = {
        "scene_bg": "bg_rainbow_clouds",
        "headgear": "hat_ultimate_hero",
        "cape_back": "cape_eco_green",
        "pet_companion": "pet_eagle",
    }
    slot2_equipped = {
        layer: pid for layer, pid in slot2_candidates.items() if pid in seen_parts
    }
    outfits.append(
        {
            "profile_id": "demo_hero",
            "slot_index": 2,
            "label": "彩虹英雄裝",
            "partner_id": "captain_milo",
            "equipped_parts": slot2_equipped,
            "updated_at": DEMO_SEED_TS,
        }
    )

    secret_bg = "bg_treehouse_picnic" if "bg_treehouse_picnic" in seen_parts else None
    placed_items: list[dict[str, Any]] = []
    if "pet_panda" in seen_parts:
        placed_items.append({"part_id": "pet_panda", "slot_index": 0})
    if "prop_star_wand" in seen_parts:
        placed_items.append({"part_id": "prop_star_wand", "slot_index": 2})

    first_stage_id = str(selected_stages[0]["stage_id"]) if selected_stages else None
    missions_copy = world_manifest.get("rewards_copy", {}).get("missions", {})
    m1_copy = missions_copy.get("explore_new", DEFAULT_REWARDS_COPY["missions"]["explore_new"])
    m2_copy = missions_copy.get(
        "animal_helper_review", DEFAULT_REWARDS_COPY["missions"]["animal_helper_review"]
    )
    m3_copy = missions_copy.get("earn_stars", DEFAULT_REWARDS_COPY["missions"]["earn_stars"])

    return {
        "schema_version": "mq_demo_seed_v1",
        "profiles": [
            {
                "profile_id": "demo_hero",
                "display_name": "示範小隊長",
                "display_name_en": "Demo Captain",
                "partner_id": "captain_milo",
                "theme_color": "#FF8C42",
                "avatar_style": "default_partner",
                "avatar_url": None,
                "avatar_anchor": None,
                "is_active": 1,
                "sort_order": 0,
                "show_zhuyin": None,
                "zh_speech_mode": None,
                "ui_language": None,
                "voice_locale": None,
                "unlocked_parts": hero_unlocked,
                "equipped_parts": hero_equipped,
                "created_at": DEMO_SEED_TS,
            },
            {
                "profile_id": "demo_rookie",
                "display_name": "新手探險家",
                "display_name_en": "Rookie Explorer",
                "partner_id": "patrol_blue",
                "theme_color": "#4A90E2",
                "avatar_style": "default_partner",
                "avatar_url": None,
                "avatar_anchor": None,
                "is_active": 1,
                "sort_order": 1,
                "show_zhuyin": None,
                "zh_speech_mode": None,
                "ui_language": None,
                "voice_locale": None,
                "unlocked_parts": [],
                "equipped_parts": {},
                "created_at": DEMO_SEED_TS + 1,
            },
        ],
        "stage_progress": stage_progress,
        "profile_reward_meta": [
            {
                "profile_id": "demo_hero",
                "reward_days_completed": 3,
                "last_reward_date": DEMO_SEED_DATE,
                "unclaimed_gift_dates": [DEMO_SEED_DATE],
            },
            {
                "profile_id": "demo_rookie",
                "reward_days_completed": 0,
                "last_reward_date": None,
                "unclaimed_gift_dates": [],
            },
        ],
        "daily_missions": [
            {
                "profile_id": "demo_hero",
                "local_date": DEMO_SEED_DATE,
                "missions": [
                    {
                        "mission_id": "explore_new",
                        "kind": "explore_new",
                        "title_zh": m1_copy.get("title_zh", "今天完成一關冒險"),
                        "title_ivs": m1_copy.get("title_ivs", "今天完成一關冒險"),
                        "title_en": m1_copy.get(
                            "title_en", "Complete 1 adventure stage today"
                        ),
                        "target_count": 1,
                        "current_count": 1,
                        "completed": True,
                        "target_stage_id": None,
                    },
                    {
                        "mission_id": "animal_helper_review",
                        "kind": "animal_helper_review",
                        "title_zh": m2_copy.get("title_zh", "小動物需要你幫忙再巡邏一次"),
                        "title_ivs": m2_copy.get("title_ivs", "小動物需要你幫忙再巡邏一次"),
                        "title_en": m2_copy.get(
                            "title_en", "An animal friend needs your patrol help again"
                        ),
                        "target_count": 1,
                        "current_count": 1,
                        "completed": True,
                        "target_stage_id": first_stage_id,
                        "reason_code": "track_variety",
                    },
                    {
                        "mission_id": "earn_stars",
                        "kind": "earn_stars",
                        "title_zh": m3_copy.get("title_zh", "收集閃亮星星或完成兩關"),
                        "title_ivs": m3_copy.get("title_ivs", "收集閃亮星星或完成兩關"),
                        "title_en": m3_copy.get(
                            "title_en", "Collect 3 bright stars or clear 2 stages"
                        ),
                        "target_count": 3,
                        "current_count": 3,
                        "completed": True,
                        "target_stage_id": None,
                    },
                ],
                "stars_earned_today": 3,
                "clears_today": 2,
                "completed_count": 3,
                "gift_earned": True,
                "gift_claimed_at": None,
                "gift_part_id": None,
                "created_at": DEMO_SEED_TS,
                "updated_at": DEMO_SEED_TS,
            }
        ],
        "profile_outfits": outfits,
        "profile_secret_base": [
            {
                "profile_id": "demo_hero",
                "scene_bg_part_id": secret_bg,
                "placed_items": placed_items,
                "updated_at": DEMO_SEED_TS,
            },
            {
                "profile_id": "demo_rookie",
                "scene_bg_part_id": None,
                "placed_items": [],
                "updated_at": DEMO_SEED_TS,
            },
        ],
        "parent_settings": [
            {"key": "sfx_enabled", "value": True},
            {"key": "show_zhuyin", "value": True},
            {"key": "zh_speech_mode", "value": "off"},
            {"key": "ui_language", "value": "zh-TW-bpmf"},
            {"key": "voice_locale", "value": "en-US"},
            {"key": "demo_relaxed_quota", "value": True},
            {"key": "timezone", "value": "Asia/Taipei"},
            {"key": "turn_soft_cap_seconds", "value": 600},
            {"key": "turn_cooldown_seconds", "value": 600},
            {"key": "single_child_rest_seconds", "value": 180},
            {"key": "daily_active_quota_seconds", "value": 1800},
            {"key": "daily_wall_cap_seconds", "value": 2700},
        ],
    }


def _build_precache_manifest(
    *,
    out_dir: Path,
    mode: str,
    font_file: str,
    curriculum: dict[str, Any],
    audio_manifest: dict[str, Any],
    world_manifest: dict[str, Any],
    rule_catalog: dict[str, Any],
) -> dict[str, Any]:
    """Generate precache_manifest.json with app_shell and chapter/locale audio groups."""
    app_shell: list[str] = [
        "./",
        "./index.html",
        "./parent.html",
        "./manifest.webmanifest",
    ]

    for subdir in ("styles", "js"):
        root = out_dir / subdir
        if root.is_dir():
            for path in sorted(root.rglob("*")):
                if path.is_file() and not path.name.startswith("."):
                    app_shell.append(f"./{path.relative_to(out_dir).as_posix()}")

    locales_dir = out_dir / "locales"
    if locales_dir.is_dir():
        for path in sorted(locales_dir.rglob("*")):
            if path.is_file() and not path.name.startswith("."):
                app_shell.append(f"./{path.relative_to(out_dir).as_posix()}")

    app_shell.extend(
        [
            "./world-assets/world_manifest.json",
            "./pack-assets/curriculum_graph.json",
            "./pack-assets/audio_manifest.json",
            "./pack-assets/rule_feedback_catalog.json",
            f"./pack-assets/{font_file}",
        ]
    )

    world_dir = out_dir / "world-assets"
    if world_dir.is_dir():
        for path in sorted(world_dir.rglob("*")):
            if (
                path.is_file()
                and not path.name.startswith(".")
                and path.name != "world_manifest.json"
            ):
                app_shell.append(f"./{path.relative_to(out_dir).as_posix()}")

    if mode == "demo":
        app_shell.append("./demo_seed.json")

    # Build selective chapter + locale precache groups
    chapters_by_idx: dict[int, dict[str, Any]] = {
        int(c["chapter_index"]): c
        for c in curriculum.get("chapters", [])
        if isinstance(c, dict) and c.get("chapter_index") is not None
    }
    stages_by_ch: dict[int, list[dict[str, Any]]] = {}
    for stg in curriculum.get("stages", []):
        ch_idx = int(stg.get("chapter") or 1)
        stages_by_ch.setdefault(ch_idx, []).append(stg)

    files_map = audio_manifest.get("files", {})
    zh_files_map = audio_manifest.get("zh_files", {})
    mission_dispatch = world_manifest.get("mission_dispatch", {})

    shared_asset_ids: set[str] = set()
    _extract_audio_and_variant_ids(rule_catalog, shared_asset_ids, set())

    groups: list[dict[str, Any]] = []
    for ch_idx in sorted(stages_by_ch.keys()):
        ch_stages = stages_by_ch[ch_idx]
        ch_info = chapters_by_idx.get(ch_idx, {})
        ch_title = str(ch_info.get("title_zh") or f"第 {ch_idx} 章")

        ch_asset_ids = set(shared_asset_ids)
        ch_variant_ids: set[str] = set()
        pools_seen: set[str] = set()
        for stg in ch_stages:
            for sl in stg.get("slots", []):
                for key in ("pool_ref", "recharge_pool_ref"):
                    pref = sl.get(key)
                    if pref and pref not in pools_seen:
                        pools_seen.add(pref)
                        pool_path = out_dir / "pack-assets" / "pools" / f"{pref}.json"
                        if pool_path.is_file():
                            _extract_audio_and_variant_ids(
                                _read_json(pool_path), ch_asset_ids, ch_variant_ids
                            )

        for entry in _collect_dispatch_entries_for_stages(mission_dispatch, ch_stages):
            _extract_audio_and_variant_ids(entry, ch_asset_ids, ch_variant_ids)

        en_urls: list[str] = []
        en_bytes = 0
        seen_en_urls: set[str] = set()
        for aid in sorted(ch_asset_ids):
            entry = files_map.get(aid)
            if isinstance(entry, dict) and entry.get("file"):
                rel = str(entry["file"]).lstrip("/")
                url = f"./pack-assets/{rel}"
                if url not in seen_en_urls:
                    disk_file = out_dir / "pack-assets" / rel
                    if disk_file.is_file():
                        seen_en_urls.add(url)
                        en_urls.append(url)
                        en_bytes += disk_file.stat().st_size

        if en_urls:
            groups.append(
                {
                    "group_id": f"ch{ch_idx:02d}_en-US",
                    "label_zh": f"{ch_title}（英文語音）",
                    "chapter_index": ch_idx,
                    "locale": "en-US",
                    "urls": en_urls,
                    "total_bytes": en_bytes,
                }
            )

        zh_keys: set[str] = set()
        for aid in ch_asset_ids:
            if aid in zh_files_map:
                zh_keys.add(aid)
        for vid in ch_variant_ids:
            for prefix in ("zh_story_", "zh_evidence_"):
                zkey = f"{prefix}{vid}"
                if zkey in zh_files_map:
                    zh_keys.add(zkey)

        zh_urls: list[str] = []
        zh_bytes = 0
        seen_zh_urls: set[str] = set()
        for zkey in sorted(zh_keys):
            entry = zh_files_map.get(zkey)
            if isinstance(entry, dict) and entry.get("file"):
                rel = str(entry["file"]).lstrip("/")
                url = f"./pack-assets/{rel}"
                if url not in seen_zh_urls:
                    disk_file = out_dir / "pack-assets" / rel
                    if disk_file.is_file():
                        seen_zh_urls.add(url)
                        zh_urls.append(url)
                        zh_bytes += disk_file.stat().st_size

        if zh_urls:
            groups.append(
                {
                    "group_id": f"ch{ch_idx:02d}_cmn-TW",
                    "label_zh": f"{ch_title}（中文語音）",
                    "chapter_index": ch_idx,
                    "locale": "cmn-TW",
                    "urls": zh_urls,
                    "total_bytes": zh_bytes,
                }
            )

    return {
        "schema_version": "mq_precache_manifest_v1",
        "mode": mode,
        "app_shell": app_shell,
        "groups": groups,
    }


def _collect_public_character_strings(world_dir: Path) -> set[str]:
    strings: set[str] = {DEFAULT_HQ_NAME, DEFAULT_HQ_NAME_EN}
    chars_path = world_dir / "characters.json"
    if chars_path.is_file():
        chars_raw = _read_json(chars_path)
        items = chars_raw.values() if isinstance(chars_raw, dict) else (
            chars_raw if isinstance(chars_raw, list) else []
        )
        for item in items:
            if isinstance(item, dict):
                for key in ("display_name", "zh_ivs", "display_name_en", "role_callsign"):
                    val = item.get(key)
                    if isinstance(val, str) and val.strip():
                        strings.add(val.strip())
    return strings


def _collect_nested_strings(
    val: Any, public_strings: set[str], out: set[str]
) -> None:
    if isinstance(val, str):
        s = val.strip()
        if s and s not in public_strings:
            out.add(s)
    elif isinstance(val, dict):
        for sub in val.values():
            _collect_nested_strings(sub, public_strings, out)
    elif isinstance(val, list):
        for sub in val:
            _collect_nested_strings(sub, public_strings, out)


def _copy_locales(web_dir: Path, out_dir: Path) -> None:
    """Dynamically copy web/locales/index.json and all referenced resource/overlay files."""
    locales_src = web_dir / "locales"
    index_path = locales_src / "index.json"
    if not index_path.is_file():
        return

    index_data = _read_json(index_path)
    if not isinstance(index_data, dict) or not isinstance(index_data.get("languages"), list):
        raise OfflineBuildError(f"Invalid locale manifest: {index_path}")

    locales_out = out_dir / "locales"
    locales_out.mkdir(parents=True, exist_ok=True)
    shutil.copy2(index_path, locales_out / "index.json")

    resolved_src_root = locales_src.resolve()
    copied_rels: set[str] = set()
    for entry in index_data.get("languages", []):
        if not isinstance(entry, dict):
            continue
        for field in ("resource_file", "content_overlay_file"):
            rel_raw = entry.get(field)
            if not isinstance(rel_raw, str) or not rel_raw.strip():
                continue
            rel_clean = rel_raw.strip().lstrip("/")
            if rel_clean in copied_rels:
                continue
            candidate = (resolved_src_root / rel_clean).resolve()
            if candidate != resolved_src_root and resolved_src_root not in candidate.parents:
                raise OfflineBuildError(
                    f"Path traversal in locale {field}: {rel_raw!r}"
                )
            if not candidate.is_file():
                raise OfflineBuildError(
                    f"Missing locale {field} referenced by index.json: {candidate}"
                )
            rel_posix = candidate.relative_to(resolved_src_root)
            dest_file = locales_out / rel_posix
            dest_file.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(candidate, dest_file)
            copied_rels.add(rel_clean)


def run_privacy_audit(
    out_dir: Path,
    *,
    world_dir: Path = DEFAULT_WORLD_DIR,
    world_local_dir: Path | None = None,
) -> None:
    """Enforce the hard privacy audit gate against --out before returning 0."""
    local_dir = world_local_dir if world_local_dir is not None else (world_dir / "local")
    public_assets_dir = world_dir / "assets"

    # 1. Check forbidden paths and filenames in --out
    for path in sorted(out_dir.rglob("*")):
        rel_posix = path.relative_to(out_dir).as_posix()
        rel_parts = set(path.relative_to(out_dir).parts)
        for token in FORBIDDEN_PATH_TOKENS:
            if token in rel_posix:
                raise PrivacyAuditError(
                    f"Forbidden path token {token!r} found in output: {rel_posix}"
                )
        if rel_parts & FORBIDDEN_DIR_NAMES:
            bad = sorted(rel_parts & FORBIDDEN_DIR_NAMES)
            raise PrivacyAuditError(f"Forbidden directory {bad} found in output: {rel_posix}")
        if path.is_file() and (path.suffix == ".db" or path.name.startswith(".env")):
            raise PrivacyAuditError(f"Forbidden sensitive file found in output: {rel_posix}")

    # 2. Verify world-assets/ strictly matches public world_registry/assets/ and public manifest
    out_world_dir = out_dir / "world-assets"
    if not out_world_dir.is_dir():
        raise PrivacyAuditError("Missing world-assets/ directory in output.")

    manifest_path = out_world_dir / "world_manifest.json"
    if not manifest_path.is_file():
        raise PrivacyAuditError("Missing world-assets/world_manifest.json in output.")
    out_manifest = _read_json(manifest_path)
    if out_manifest.get("hq_name") != DEFAULT_HQ_NAME:
        raise PrivacyAuditError(
            f"world_manifest.json hq_name mismatch: {out_manifest.get('hq_name')!r}"
        )
    if out_manifest.get("hq_name_en") != DEFAULT_HQ_NAME_EN:
        raise PrivacyAuditError(
            f"world_manifest.json hq_name_en mismatch: {out_manifest.get('hq_name_en')!r}"
        )
    public_chars_path = world_dir / "characters.json"
    if public_chars_path.is_file():
        expected_chars = _normalize_public_characters(_read_json(public_chars_path))
        if out_manifest.get("characters") != expected_chars:
            raise PrivacyAuditError(
                "world_manifest.json characters do not match public characters.json."
            )

    public_digests: set[str] = set()
    public_filenames: set[str] = set()
    if public_assets_dir.is_dir():
        for pub_file in public_assets_dir.rglob("*"):
            if pub_file.is_file() and not pub_file.name.startswith("."):
                public_digests.add(_sha256_file(pub_file))
                public_filenames.add(pub_file.name)

    for out_asset in sorted(out_world_dir.rglob("*")):
        if not out_asset.is_file() or out_asset == manifest_path:
            continue
        rel = out_asset.relative_to(out_world_dir)
        expected_public = public_assets_dir / rel
        if not expected_public.is_file():
            raise PrivacyAuditError(
                f"Non-public asset present in world-assets/: {rel.as_posix()}"
            )
        if _sha256_file(out_asset) != _sha256_file(expected_public):
            raise PrivacyAuditError(
                f"world-assets/ file differs from public asset: {rel.as_posix()}"
            )

    # 3. Dynamically inspect world_registry/local/ if present on disk
    if not local_dir.is_dir():
        return

    forbidden_digests: set[str] = set()
    forbidden_filenames: set[str] = set()
    forbidden_strings: set[str] = set()
    public_strings = _collect_public_character_strings(world_dir)

    for local_file in sorted(local_dir.rglob("*")):
        if not local_file.is_file() or local_file.name.startswith("."):
            continue
        if local_file.name == "names.json":
            try:
                names_raw = _read_json(local_file)
            except Exception as exc:
                raise PrivacyAuditError(
                    f"Unable to parse {local_file} during audit: {exc}"
                ) from exc
            if isinstance(names_raw, dict):
                for hq_key in ("hq_name", "hq_name_en"):
                    hq_val = names_raw.get(hq_key)
                    if (
                        isinstance(hq_val, str)
                        and hq_val.strip()
                        and hq_val.strip() not in public_strings
                    ):
                        forbidden_strings.add(hq_val.strip())
                _collect_nested_strings(
                    names_raw.get("hq_name_i18n"), public_strings, forbidden_strings
                )
                chars_val = names_raw.get("characters")
                if isinstance(chars_val, dict):
                    for override in chars_val.values():
                        if isinstance(override, dict):
                            for key in ("display_name", "zh_ivs", "display_name_en"):
                                sval = override.get(key)
                                if (
                                    isinstance(sval, str)
                                    and sval.strip()
                                    and sval.strip() not in public_strings
                                ):
                                    forbidden_strings.add(sval.strip())
                            _collect_nested_strings(
                                override.get("i18n"), public_strings, forbidden_strings
                            )
            continue

        digest = _sha256_file(local_file)
        if digest not in public_digests:
            forbidden_digests.add(digest)
        if local_file.name not in public_filenames:
            forbidden_filenames.add(local_file.name)

    for out_file in sorted(out_dir.rglob("*")):
        if not out_file.is_file():
            continue
        rel_posix = out_file.relative_to(out_dir).as_posix()
        if out_file.name in forbidden_filenames:
            raise PrivacyAuditError(f"Local asset filename leaked in output: {rel_posix}")
        if forbidden_digests and _sha256_file(out_file) in forbidden_digests:
            raise PrivacyAuditError(f"Local asset binary digest leaked in output: {rel_posix}")
        if out_file.suffix.lower() in TEXT_AUDIT_SUFFIXES and (
            forbidden_strings or forbidden_filenames
        ):
            text = out_file.read_text(encoding="utf-8", errors="ignore")
            if not _is_prebuilt_curriculum_text(rel_posix):
                for priv in forbidden_strings:
                    if priv in text:
                        raise PrivacyAuditError(
                            f"Private local string leaked into {rel_posix}"
                        )
            for fname in forbidden_filenames:
                if fname in text:
                    raise PrivacyAuditError(
                        f"Private local filename {fname!r} leaked into {rel_posix}"
                    )


def build_offline(
    *,
    pack_version: str,
    mode: str,
    out_dir: Path,
    base_path: str = ".",
    packs_dir: Path = DEFAULT_PACKS_DIR,
    world_dir: Path = DEFAULT_WORLD_DIR,
    web_dir: Path = DEFAULT_WEB_DIR,
    world_local_dir: Path | None = None,
) -> Path:
    """Build a standalone static offline distribution in out_dir."""
    if mode not in {"demo", "full"}:
        raise OfflineBuildError(f"Unsupported build mode: {mode!r}")

    pack_dir = packs_dir / pack_version
    manifest_path = pack_dir / "manifest.json"
    if not manifest_path.is_file():
        raise OfflineBuildError(f"Content pack manifest not found: {manifest_path}")

    manifest = _read_json(manifest_path)
    font_file = str(manifest["font_file"])
    font_source = str(manifest["font_source"])
    ivs_verified = bool(manifest.get("ivs_verified", False))
    font_src_path = pack_dir / font_file
    if not font_src_path.is_file():
        raise OfflineBuildError(f"Pack font file missing: {font_src_path}")

    curriculum = _read_json(pack_dir / "curriculum_graph.json")
    audio_manifest = _read_json(pack_dir / "audio_manifest.json")
    rule_catalog_path = pack_dir / "rule_feedback_catalog.json"
    rule_catalog = _read_json(rule_catalog_path) if rule_catalog_path.is_file() else {}

    norm_base = normalize_base_path(base_path)

    # Guard against accidentally wiping repo root
    resolved_out = out_dir.resolve()
    if resolved_out in {Path("/"), Path.cwd().resolve()}:
        raise OfflineBuildError(f"Refusing to overwrite protected directory: {resolved_out}")
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    # 1. Copy web static assets (explicitly omitting font_audit.html)
    for subdir in ("styles", "js"):
        src_sub = web_dir / subdir
        if src_sub.is_dir():
            for src_file in sorted(src_sub.rglob("*")):
                if not src_file.is_file() or src_file.name.startswith("."):
                    continue
                if "__pycache__" in src_file.parts:
                    continue
                rel = src_file.relative_to(web_dir)
                dest = out_dir / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src_file, dest)

    for static_name in ("manifest.webmanifest", "sw.js"):
        src_static = web_dir / static_name
        if not src_static.is_file():
            raise OfflineBuildError(f"Missing required PWA file: {src_static}")
        shutil.copy2(src_static, out_dir / static_name)

    _copy_locales(web_dir, out_dir)

    offline_config = {
        "mode": mode,
        "assetBase": norm_base,
        "packVersion": pack_version,
        "demoRelaxedQuota": mode == "demo",
        "showDemoBanner": mode == "demo",
        "fontFile": font_file,
        "fontSource": font_source,
        "ivsVerified": ivs_verified,
    }

    for html_name in ("index.html", "parent.html"):
        src_html = web_dir / html_name
        if not src_html.is_file():
            raise OfflineBuildError(f"Missing HTML template: {src_html}")
        rewritten = _rewrite_html_shell(
            src_html.read_text(encoding="utf-8"),
            base_path=norm_base,
            pack_version=pack_version,
            font_file=font_file,
            offline_config=offline_config,
        )
        (out_dir / html_name).write_text(rewritten, encoding="utf-8")

    # 2. Synthesize public world-assets/world_manifest.json and copy public assets
    world_manifest = _build_public_world_manifest(world_dir)
    out_world_dir = out_dir / "world-assets"
    _copy_public_world_assets(world_dir, out_world_dir)
    _write_json(out_world_dir / "world_manifest.json", world_manifest)

    # 3. Copy pack-assets/ (trimmed in demo, complete in full)
    out_pack_dir = out_dir / "pack-assets"
    out_pack_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(font_src_path, out_pack_dir / font_file)
    _write_json(out_pack_dir / "rule_feedback_catalog.json", rule_catalog)

    all_stages = list(curriculum.get("stages", []))
    if mode == "demo":
        selected_stages = _select_demo_stages(all_stages)
        used_chapters = {
            int(s["chapter"]) for s in selected_stages if s.get("chapter") is not None
        }
        filtered_chapters = [
            copy.deepcopy(ch)
            for ch in curriculum.get("chapters", [])
            if ch.get("chapter_index") in used_chapters
        ]
        out_curriculum = {
            "schema_version": curriculum.get("schema_version", "1.0"),
            "chapters": filtered_chapters,
            "stages": selected_stages,
        }
    else:
        selected_stages = all_stages
        out_curriculum = copy.deepcopy(curriculum)

    _write_json(out_pack_dir / "curriculum_graph.json", out_curriculum)

    # Copy pools (only referenced pools in demo; all pools in full)
    out_pools_dir = out_pack_dir / "pools"
    out_pools_dir.mkdir(parents=True, exist_ok=True)
    referenced_pool_ids: set[str] = set()
    for stg in selected_stages:
        for slot in stg.get("slots", []):
            if slot.get("pool_ref"):
                referenced_pool_ids.add(str(slot["pool_ref"]))
            if slot.get("recharge_pool_ref"):
                referenced_pool_ids.add(str(slot["recharge_pool_ref"]))

    collected_asset_ids: set[str] = set()
    collected_variant_ids: set[str] = set()
    _extract_audio_and_variant_ids(rule_catalog, collected_asset_ids, collected_variant_ids)

    if mode == "demo":
        for pid in sorted(referenced_pool_ids):
            src_pool = pack_dir / "pools" / f"{pid}.json"
            if not src_pool.is_file():
                raise OfflineBuildError(f"Referenced demo pool missing: {src_pool}")
            pool_obj = _read_json(src_pool)
            _extract_audio_and_variant_ids(pool_obj, collected_asset_ids, collected_variant_ids)
            shutil.copy2(src_pool, out_pools_dir / f"{pid}.json")

        for dispatch_entry in _collect_dispatch_entries_for_stages(
            world_manifest.get("mission_dispatch", {}), selected_stages
        ):
            _extract_audio_and_variant_ids(
                dispatch_entry, collected_asset_ids, collected_variant_ids
            )
    else:
        src_pools_dir = pack_dir / "pools"
        if src_pools_dir.is_dir():
            for src_pool in sorted(src_pools_dir.glob("*.json")):
                shutil.copy2(src_pool, out_pools_dir / src_pool.name)

    # Copy audio files & emit trimmed (demo) or full audio_manifest.json
    en_files = audio_manifest.get("files", {})
    zh_files = audio_manifest.get("zh_files", {})
    if mode == "demo":
        trimmed_en = {
            aid: entry
            for aid, entry in en_files.items()
            if aid in collected_asset_ids
        }
        trimmed_zh: dict[str, Any] = {}
        for aid in collected_asset_ids:
            if aid in zh_files:
                trimmed_zh[aid] = zh_files[aid]
        for vid in collected_variant_ids:
            for prefix in ("zh_story_", "zh_evidence_"):
                zkey = f"{prefix}{vid}"
                if zkey in zh_files:
                    trimmed_zh[zkey] = zh_files[zkey]

        out_audio_manifest = {
            k: v
            for k, v in audio_manifest.items()
            if k not in {"files", "zh_files", "zh_audio_count"}
        }
        out_audio_manifest["files"] = trimmed_en
        out_audio_manifest["zh_files"] = trimmed_zh
        out_audio_manifest["zh_audio_count"] = len(trimmed_zh)
    else:
        trimmed_en = en_files
        trimmed_zh = zh_files
        out_audio_manifest = copy.deepcopy(audio_manifest)

    _write_json(out_pack_dir / "audio_manifest.json", out_audio_manifest)

    copied_audio_rel: set[str] = set()
    for entry in (*trimmed_en.values(), *trimmed_zh.values()):
        if not isinstance(entry, dict) or not entry.get("file"):
            continue
        rel = str(entry["file"]).lstrip("/")
        if rel in copied_audio_rel:
            continue
        src_audio = pack_dir / rel
        if not src_audio.is_file():
            raise OfflineBuildError(f"Referenced audio file missing: {src_audio}")
        dest_audio = out_pack_dir / rel
        dest_audio.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src_audio, dest_audio)
        copied_audio_rel.add(rel)

    # 4. Generate demo_seed.json (--mode demo only)
    if mode == "demo":
        demo_seed = _build_demo_seed(selected_stages, world_manifest)
        _write_json(out_dir / "demo_seed.json", demo_seed)

    # 5. Generate precache_manifest.json
    precache_manifest = _build_precache_manifest(
        out_dir=out_dir,
        mode=mode,
        font_file=font_file,
        curriculum=out_curriculum,
        audio_manifest=out_audio_manifest,
        world_manifest=world_manifest,
        rule_catalog=rule_catalog,
    )
    _write_json(out_dir / "precache_manifest.json", precache_manifest)

    # 6. Hard Privacy Audit Gate
    run_privacy_audit(out_dir, world_dir=world_dir, world_local_dir=world_local_dir)
    return out_dir


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Build standalone offline PWA bundle for Meow Quest."
    )
    parser.add_argument(
        "--pack-version",
        required=True,
        help="Content pack version directory under content_packs/ (e.g. v1.9.0)",
    )
    parser.add_argument(
        "--mode",
        required=True,
        choices=["demo", "full"],
        help="Build mode: trimmed 'demo' (<=30 MB) or complete 'full' pack.",
    )
    parser.add_argument(
        "--out",
        required=True,
        type=Path,
        help="Target output directory (e.g. dist/offline).",
    )
    parser.add_argument(
        "--base-path",
        default=".",
        help="Base URL path for offline assets (default: '.').",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    try:
        out = build_offline(
            pack_version=args.pack_version,
            mode=args.mode,
            out_dir=args.out,
            base_path=args.base_path,
        )
    except (OfflineBuildError, OSError, ValueError) as exc:
        print(f"[build_offline] ERROR: {exc}", file=sys.stderr)
        return 1
    print(f"[build_offline] Built {args.mode} bundle at {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
