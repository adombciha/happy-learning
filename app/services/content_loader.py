"""Read-only content pack loader and world registry merger.

IMPORTANT: Pure stdlib + pydantic only (zero fonttools/brotli/[vision] imports).
"""

from __future__ import annotations

import copy
import hashlib
import json
import logging
import stat
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.config import Settings
from app.schemas import (
    AvatarPartSpec,
    ContentPackManifest,
    CurriculumGraph,
    LocalNameOverrides,
    MissionDispatchBeat,
    RuleFeedbackCue,
    StageSpec,
    VariantPool,
)

logger = logging.getLogger(__name__)

DEFAULT_HQ_NAME = "喵喵樹屋基地"
DEFAULT_HQ_NAME_EN = "Cat Tree HQ"

DEFAULT_CHAPTER_TITLES: dict[int, str] = {
    1: "第 1 章・20以內加減",
    2: "第 2 章・100以內加減",
    3: "第 3 章・九九乘法",
    4: "第 4 章・時鐘與平分",
    5: "第 5 章・千以內加減",
    6: "第 6 章・錢幣與找零",
    7: "第 7 章・長度與公分",
    8: "第 8 章・乘法兩步驟",
    9: "第 9 章・跨整點餘數",
    10: "第 10 章・分數與總挑戰",
}

DEFAULT_CHAPTER_TITLES_EN: dict[int, str] = {
    1: "Chapter 1: Add & Subtract Within 20",
    2: "Chapter 2: Add & Subtract Within 100",
    3: "Chapter 3: Times Tables (1-9)",
    4: "Chapter 4: Clocks & Equal Sharing",
    5: "Chapter 5: Add & Subtract Within 1,000",
    6: "Chapter 6: Coins & Making Change",
    7: "Chapter 7: Length & Centimeters",
    8: "Chapter 8: Two-Step Multiplication",
    9: "Chapter 9: Cross-Hour & Remainders",
    10: "Chapter 10: Fractions & Grand Quest",
}

# Built-in pure-Hanzi + English fallback copy when world_registry/rewards_copy.json is absent
# (e.g., synthetic test workspaces). All *_ivs strings contain strictly pure Hanzi.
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


def load_rewards_copy_from_dir(world_dir: Path) -> dict[str, Any]:
    """Load world_registry/rewards_copy.json if present, deeply merging onto defaults."""
    copy_path = world_dir / "rewards_copy.json"
    if not copy_path.is_file():
        return copy.deepcopy(DEFAULT_REWARDS_COPY)
    try:
        loaded = json.loads(copy_path.read_text(encoding="utf-8"))
        if isinstance(loaded, dict):
            merged = copy.deepcopy(DEFAULT_REWARDS_COPY)
            for section in ("missions", "unlock_hints", "gift_unbox"):
                raw_sec = loaded.get(section)
                if not isinstance(raw_sec, dict):
                    continue
                if section in ("missions", "unlock_hints"):
                    for k, v in raw_sec.items():
                        if isinstance(v, dict) and isinstance(merged[section].get(k), dict):
                            merged[section][k] = {**merged[section][k], **v}
                        else:
                            merged[section][k] = v
                else:
                    merged[section] = {**merged[section], **raw_sec}
            return merged
    except (OSError, ValueError, TypeError):
        pass
    return copy.deepcopy(DEFAULT_REWARDS_COPY)


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _resolve_within_dir(base_dir: Path, rel_path: str) -> Path:
    resolved_base = base_dir.resolve()
    candidate = (resolved_base / rel_path).resolve()
    if candidate != resolved_base and resolved_base not in candidate.parents:
        raise ValueError(f"Path traversal detected outside {resolved_base}: {rel_path}")
    return candidate


def validate_ivs_text_against_manifest(
    text: str,
    base_codepoints: set[int],
    ivs_pairs: set[tuple[int, int]],
) -> list[str]:
    """Validate every character and IVS sequence in pure stdlib against manifest sets.

    Returns a list of human-readable missing glyph descriptions (empty if valid).
    """
    missing: list[str] = []
    idx = 0
    length = len(text)
    while idx < length:
        ch = text[idx]
        cp = ord(ch)
        if ch.isspace():
            idx += 1
            continue
        if 0xE0100 <= cp <= 0xE01EF or 0xFE00 <= cp <= 0xFE0F:
            missing.append(f"dangling_vs:U+{cp:04X}")
            idx += 1
            continue
        if cp not in base_codepoints:
            missing.append(f"{ch}(U+{cp:04X})")
        if idx + 1 < length:
            next_cp = ord(text[idx + 1])
            if 0xE0100 <= next_cp <= 0xE01EF:
                if (cp, next_cp) not in ivs_pairs:
                    missing.append(f"{ch}(U+{cp:04X}+U+{next_cp:04X})")
                idx += 2
                continue
        idx += 1
    return missing


@dataclass
class LoadedPack:
    """Verified, immutable in-memory snapshot of one content pack version."""

    pack_version: str
    pack_dir: Path
    manifest: ContentPackManifest
    curriculum: CurriculumGraph
    slots_by_id: dict[str, dict[str, Any]]
    pools_by_id: dict[str, VariantPool]
    audio_manifest: dict[str, Any]
    rule_feedback_catalog: dict[str, Any] = field(default_factory=dict)

    @property
    def font_href(self) -> str:
        return f"/assets/{self.pack_version}/{self.manifest.font_file}"

    def get_stage(self, stage_id: str) -> StageSpec | None:
        for stage in self.curriculum.stages:
            if stage.stage_id == stage_id:
                return stage
        return None


@dataclass
class LoadedWorldRegistry:
    """Merged world_registry + world_registry/local overrides with cache-busting hash."""

    world_assets_sha8: str
    hq_name: str
    characters: list[dict[str, Any]] | dict[str, Any]
    vehicles: list[dict[str, Any]] | dict[str, Any]
    bosses: list[dict[str, Any]] | dict[str, Any]
    biomes: list[dict[str, Any]] | dict[str, Any]
    sfx: list[dict[str, Any]] | dict[str, Any]
    mission_dispatch: list[MissionDispatchBeat] | dict[str, MissionDispatchBeat]
    avatar_parts: list[AvatarPartSpec] | dict[str, AvatarPartSpec]
    avatar_parts_by_id: dict[str, AvatarPartSpec] = field(default_factory=dict)
    names_overrides: LocalNameOverrides = field(default_factory=LocalNameOverrides)
    fallback_warnings: list[str] = field(default_factory=list)
    hq_name_en: str = DEFAULT_HQ_NAME_EN
    hq_name_i18n: dict[str, str] = field(default_factory=dict)
    rewards_copy: dict[str, Any] = field(
        default_factory=lambda: copy.deepcopy(DEFAULT_REWARDS_COPY)
    )

    def to_manifest_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "world_assets_sha8": self.world_assets_sha8,
            "hq_name": self.hq_name,
            "hq_name_en": self.hq_name_en,
            "characters": self.characters,
            "vehicles": self.vehicles,
            "bosses": self.bosses,
            "biomes": self.biomes,
            "sfx": self.sfx,
            "mission_dispatch": (
                [b.model_dump() for b in self.mission_dispatch]
                if isinstance(self.mission_dispatch, list)
                else {k: v.model_dump() for k, v in self.mission_dispatch.items()}
            ),
            "avatar_parts": (
                [p.model_dump() for p in self.avatar_parts]
                if isinstance(self.avatar_parts, list)
                else {k: v.model_dump() for k, v in self.avatar_parts.items()}
            ),
            "rewards_copy": self.rewards_copy,
        }
        if self.hq_name_i18n:
            out["hq_name_i18n"] = self.hq_name_i18n
        return out


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def load_pack_version(pack_dir: Path) -> LoadedPack:
    """Load and SHA-256 verify a single content pack directory."""
    manifest_path = pack_dir / "manifest.json"
    if not manifest_path.is_file():
        raise FileNotFoundError(f"Pack manifest not found: {manifest_path}")

    manifest = ContentPackManifest.model_validate(_read_json(manifest_path))

    # Verify font file checksum
    font_path = _resolve_within_dir(pack_dir, manifest.font_file)
    if not font_path.is_file():
        raise FileNotFoundError(f"Pack font file missing: {font_path}")
    actual_font_sha = _sha256_file(font_path)
    if actual_font_sha != manifest.font_sha256:
        raise ValueError(
            f"Font SHA-256 mismatch for {manifest.font_file}: "
            f"expected {manifest.font_sha256}, got {actual_font_sha}"
        )

    # Verify every tracked file checksum
    for rel_path, expected_sha in manifest.files_sha256.items():
        target = _resolve_within_dir(pack_dir, rel_path)
        if not target.is_file():
            raise FileNotFoundError(f"Pack file missing: {rel_path}")
        actual_sha = _sha256_file(target)
        if actual_sha != expected_sha:
            raise ValueError(
                f"Checksum mismatch for {rel_path}: expected {expected_sha}, got {actual_sha}"
            )

    curriculum_path = pack_dir / "curriculum_graph.json"
    curriculum = CurriculumGraph.model_validate(_read_json(curriculum_path))

    slots_by_id: dict[str, dict[str, Any]] = {}
    slots_dir = pack_dir / "slots"
    if slots_dir.is_dir():
        for slot_file in sorted(slots_dir.glob("*.json")):
            data = _read_json(slot_file)
            if isinstance(data, dict):
                sid = str(data.get("slot_id") or slot_file.stem)
                slots_by_id[sid] = data
            elif isinstance(data, list):
                for item in data:
                    if isinstance(item, dict) and item.get("slot_id"):
                        slots_by_id[str(item["slot_id"])] = item
    for stage in curriculum.stages:
        for slot in stage.slots:
            slots_by_id.setdefault(slot.slot_id, slot.model_dump())

    pools_by_id: dict[str, VariantPool] = {}
    pools_dir = pack_dir / "pools"
    if pools_dir.is_dir():
        for pool_file in sorted(pools_dir.glob("*.json")):
            raw = _read_json(pool_file)
            if isinstance(raw, list):
                for item in raw:
                    pool = VariantPool.model_validate(item)
                    pools_by_id[pool.pool_id] = pool
            elif isinstance(raw, dict):
                if "pool_id" in raw:
                    pool = VariantPool.model_validate(raw)
                    pools_by_id[pool.pool_id] = pool
                else:
                    for key, item in raw.items():
                        if isinstance(item, dict):
                            item_with_id = {"pool_id": key, **item}
                            pool = VariantPool.model_validate(item_with_id)
                            pools_by_id[pool.pool_id] = pool

    audio_manifest_path = pack_dir / "audio_manifest.json"
    audio_manifest: dict[str, Any] = {}
    if audio_manifest_path.is_file():
        loaded_audio = _read_json(audio_manifest_path)
        if isinstance(loaded_audio, dict):
            audio_manifest = loaded_audio

    catalog_path = pack_dir / "rule_feedback_catalog.json"
    rule_feedback_catalog: dict[str, Any] = {}
    if catalog_path.is_file():
        raw_catalog = _read_json(catalog_path)
        entries_raw: Any = raw_catalog
        if isinstance(raw_catalog, dict) and "cues" in raw_catalog and isinstance(
            raw_catalog["cues"], (dict, list)
        ):
            entries_raw = raw_catalog["cues"]

        if isinstance(entries_raw, dict):
            for key, item in entries_raw.items():
                if key == "schema_version" or not isinstance(item, dict):
                    continue
                normalized = {"rule_id": key, **item} if "rule_id" not in item else item
                cue_obj = RuleFeedbackCue.model_validate(normalized)
                rule_feedback_catalog[cue_obj.rule_id] = cue_obj.model_dump()
        elif isinstance(entries_raw, list):
            for item in entries_raw:
                if isinstance(item, dict):
                    cue_obj = RuleFeedbackCue.model_validate(item)
                    rule_feedback_catalog[cue_obj.rule_id] = cue_obj.model_dump()

    return LoadedPack(
        pack_version=manifest.pack_version,
        pack_dir=pack_dir,
        manifest=manifest,
        curriculum=curriculum,
        slots_by_id=slots_by_id,
        pools_by_id=pools_by_id,
        audio_manifest=audio_manifest,
        rule_feedback_catalog=rule_feedback_catalog,
    )


def compute_world_assets_sha8(
    world_dir: Path,
    local_dir: Path | None = None,
    *,
    include_local: bool = True,
) -> str:
    """Compute deterministic 8-char SHA-256 over world_registry (skipping local/ when excluded)."""
    digest = hashlib.sha256()
    entries: list[tuple[str, Path]] = []
    if world_dir.is_dir():
        for p in sorted(world_dir.rglob("*")):
            if not p.is_file() or p.name.startswith("."):
                continue
            rel = p.relative_to(world_dir)
            if not include_local and rel.parts and rel.parts[0] == "local":
                continue
            entries.append((f"base:{rel.as_posix()}", p))
    if include_local and local_dir is not None and local_dir.is_dir():
        for p in sorted(local_dir.rglob("*")):
            if p.is_file() and not p.name.startswith("."):
                rel = p.relative_to(local_dir)
                entries.append((f"local:{rel.as_posix()}", p))
    for key, file_path in sorted(entries, key=lambda item: item[0]):
        digest.update(key.encode("utf-8"))
        digest.update(b"\x00")
        digest.update(file_path.read_bytes())
        digest.update(b"\x00")
    return digest.hexdigest()[:8]


def _compute_world_assets_sha8(world_dir: Path, local_dir: Path) -> str:
    return compute_world_assets_sha8(world_dir, local_dir, include_local=True)


def normalize_public_characters(raw_chars: Any) -> Any:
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


def normalize_avatar_parts_raw(raw: Any) -> Any:
    """Normalize omitted unlock_source ('stage') and rarity ('common') defaults on raw JSON."""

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


def build_public_world_manifest(world_dir: Path) -> dict[str, Any]:
    """Synthesize world_manifest.json strictly from public world_registry/*.json."""

    def _load_public(name: str, default: Any) -> Any:
        path = world_dir / name
        return _read_json(path) if path.is_file() else default

    characters = normalize_public_characters(_load_public("characters.json", {}))
    vehicles = _load_public("vehicles.json", {})
    bosses = _load_public("bosses.json", {})
    biomes = _load_public("biomes.json", {})
    sfx = _load_public("sfx.json", {})
    mission_dispatch = _load_public("mission_dispatch.json", {})
    avatar_parts = normalize_avatar_parts_raw(_load_public("avatar_parts.json", {}))
    rewards_copy = load_rewards_copy_from_dir(world_dir)
    world_assets_sha8 = compute_world_assets_sha8(world_dir, include_local=False)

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


def _normalize_avatar_parts(raw: Any) -> tuple[Any, dict[str, AvatarPartSpec]]:
    if isinstance(raw, list):
        parsed_list = [AvatarPartSpec.model_validate(item) for item in raw]
        return parsed_list, {p.part_id: p for p in parsed_list}
    if isinstance(raw, dict):
        if "parts" in raw and isinstance(raw["parts"], list):
            parsed_list = [AvatarPartSpec.model_validate(item) for item in raw["parts"]]
            return parsed_list, {p.part_id: p for p in parsed_list}
        parsed_dict = {
            k: AvatarPartSpec.model_validate({"part_id": k, **v} if "part_id" not in v else v)
            for k, v in raw.items()
            if isinstance(v, dict)
        }
        return parsed_dict, parsed_dict
    return [], {}


def _normalize_mission_dispatch(raw: Any) -> Any:
    if isinstance(raw, list):
        return [MissionDispatchBeat.model_validate(item) for item in raw]
    if isinstance(raw, dict):
        if "beats" in raw and isinstance(raw["beats"], list):
            return [MissionDispatchBeat.model_validate(item) for item in raw["beats"]]
        return {
            k: MissionDispatchBeat.model_validate({"beat_id": k, **v} if "beat_id" not in v else v)
            for k, v in raw.items()
            if isinstance(v, dict)
        }
    return []


def _apply_character_override(
    characters: list[dict[str, Any]] | dict[str, Any],
    char_id: str,
    display_name: str,
    zh_ivs: str | None,
    display_name_en: str | None = None,
    i18n: dict[str, Any] | None = None,
) -> None:
    def _merge_entry(entry: dict[str, Any]) -> None:
        entry["display_name"] = display_name
        if zh_ivs is not None:
            entry["zh_ivs"] = zh_ivs
        if display_name_en is not None and display_name_en.strip():
            entry["display_name_en"] = display_name_en.strip()
        if isinstance(i18n, dict) and i18n:
            existing_i18n = entry.get("i18n")
            merged_i18n = dict(existing_i18n) if isinstance(existing_i18n, dict) else {}
            merged_i18n.update(i18n)
            entry["i18n"] = merged_i18n

    if isinstance(characters, dict):
        entry = characters.get(char_id)
        if isinstance(entry, dict):
            _merge_entry(entry)
    elif isinstance(characters, list):
        for entry in characters:
            if not isinstance(entry, dict):
                continue
            eid = entry.get("character_id") or entry.get("partner_id") or entry.get("id")
            if eid == char_id:
                _merge_entry(entry)


def load_world_registry(
    settings: Settings,
    manifest: ContentPackManifest | None = None,
) -> LoadedWorldRegistry:
    """Load world_registry JSON files and merge world_registry/local/names.json."""
    world_dir = settings.world_registry_dir
    local_dir = settings.world_registry_local_dir

    def _load_optional(name: str, default: Any) -> Any:
        path = world_dir / name
        if not path.is_file():
            return default
        return _read_json(path)

    characters = _load_optional("characters.json", [])
    vehicles = _load_optional("vehicles.json", [])
    bosses = _load_optional("bosses.json", [])
    biomes = _load_optional("biomes.json", [])
    sfx = _load_optional("sfx.json", [])
    mission_dispatch = _normalize_mission_dispatch(_load_optional("mission_dispatch.json", []))
    avatar_parts, avatar_parts_by_id = _normalize_avatar_parts(
        _load_optional("avatar_parts.json", [])
    )
    rewards_copy = load_rewards_copy_from_dir(world_dir)

    hq_name = DEFAULT_HQ_NAME
    hq_name_en = DEFAULT_HQ_NAME_EN
    hq_name_i18n: dict[str, str] = {}
    overrides = LocalNameOverrides()
    warnings: list[str] = []

    names_path = local_dir / "names.json"
    if names_path.is_file():
        try:
            overrides = LocalNameOverrides.model_validate(_read_json(names_path))
        except Exception as exc:
            msg = f"Invalid local names.json; falling back to default names: {exc}"
            logger.warning(msg)
            warnings.append(msg)
            overrides = LocalNameOverrides()

    base_cp = set(manifest.base_codepoints) if manifest else set()
    ivs_pairs = set(manifest.ivs_pairs) if manifest else set()

    if overrides.hq_name:
        if manifest is not None:
            missing_hq = validate_ivs_text_against_manifest(overrides.hq_name, base_cp, ivs_pairs)
            if missing_hq:
                msg = (
                    f"Local override hq_name '{overrides.hq_name}' contains missing glyphs "
                    f"{missing_hq}; falling back to '{DEFAULT_HQ_NAME}'."
                )
                logger.warning(msg)
                warnings.append(msg)
            else:
                hq_name = overrides.hq_name
        else:
            hq_name = overrides.hq_name

    if overrides.hq_name_en and overrides.hq_name_en.strip():
        hq_name_en = overrides.hq_name_en.strip()
    if isinstance(overrides.hq_name_i18n, dict) and overrides.hq_name_i18n:
        hq_name_i18n = dict(overrides.hq_name_i18n)

    for char_id, char_override in overrides.characters.items():
        texts_to_check = [char_override.display_name]
        if char_override.zh_ivs:
            texts_to_check.append(char_override.zh_ivs)
        if manifest is not None:
            missing_chars: list[str] = []
            for txt in texts_to_check:
                missing_chars.extend(validate_ivs_text_against_manifest(txt, base_cp, ivs_pairs))
            if missing_chars:
                msg = (
                    f"Local override for character '{char_id}' contains missing glyphs "
                    f"{missing_chars}; falling back to default character name."
                )
                logger.warning(msg)
                warnings.append(msg)
                continue
        _apply_character_override(
            characters,
            char_id,
            char_override.display_name,
            char_override.zh_ivs,
            display_name_en=char_override.display_name_en,
            i18n=char_override.i18n,
        )

    sha8 = _compute_world_assets_sha8(world_dir, local_dir)
    return LoadedWorldRegistry(
        world_assets_sha8=sha8,
        hq_name=hq_name,
        hq_name_en=hq_name_en,
        hq_name_i18n=hq_name_i18n,
        characters=characters,
        vehicles=vehicles,
        bosses=bosses,
        biomes=biomes,
        sfx=sfx,
        mission_dispatch=mission_dispatch,
        avatar_parts=avatar_parts,
        avatar_parts_by_id=avatar_parts_by_id,
        names_overrides=overrides,
        fallback_warnings=warnings,
        rewards_copy=rewards_copy,
    )


def _rewards_copy_stat_key(path: Path) -> tuple[bool, int, int]:
    try:
        st = path.stat()
        if not stat.S_ISREG(st.st_mode):
            return (False, 0, 0)
        return (True, st.st_mtime_ns, st.st_size)
    except OSError:
        return (False, 0, 0)


class ContentLoader:
    """Manages active content pack caching by version and world registry loading."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._packs_by_version: dict[str, LoadedPack] = {}
        self.active_pack: LoadedPack | None = None
        self.world: LoadedWorldRegistry = LoadedWorldRegistry(
            world_assets_sha8="00000000",
            hq_name=DEFAULT_HQ_NAME,
            hq_name_en=DEFAULT_HQ_NAME_EN,
            characters=[],
            vehicles=[],
            bosses=[],
            biomes=[],
            sfx=[],
            mission_dispatch=[],
            avatar_parts=[],
            rewards_copy=copy.deepcopy(DEFAULT_REWARDS_COPY),
        )
        self._rewards_copy_cache_key: tuple[Path, tuple[bool, int, int]] | None = None
        self._rewards_copy_cache_val: dict[str, Any] | None = None
        self._visible_avatar_parts_cache_key: tuple[int, int] | None = None
        self._visible_avatar_parts_cache_val: dict[str, AvatarPartSpec] | None = None

    def reload(self) -> None:
        """Load active pack pointer (if present) and world registry."""
        pack_dir_root = self.settings.active_pack_path.parent
        active_path = self.settings.active_pack_path
        if active_path.is_file():
            pointer = _read_json(active_path)
            version = str(
                pointer.get("pack_version")
                or pointer.get("active_version")
                or pointer.get("version")
                or ""
            ).strip()
            if not version:
                raise ValueError(f"active_pack.json missing pack_version: {active_path}")
            expected_manifest_sha = str(pointer.get("manifest_sha256") or "").strip()
            pack = self.get_pack(version)
            if expected_manifest_sha:
                actual_manifest_sha = _sha256_file(pack.pack_dir / "manifest.json")
                if actual_manifest_sha != expected_manifest_sha:
                    raise ValueError(
                        f"manifest.json SHA-256 mismatch for {version}: "
                        f"expected {expected_manifest_sha}, got {actual_manifest_sha}"
                    )
            self.active_pack = pack
        else:
            self.active_pack = None
            logger.info("Active pack pointer not found at %s; running without pack.", active_path)

        manifest = self.active_pack.manifest if self.active_pack is not None else None
        self.world = load_world_registry(self.settings, manifest=manifest)
        self._rewards_copy_cache_key = None
        self._rewards_copy_cache_val = None
        self._visible_avatar_parts_cache_key = None
        self._visible_avatar_parts_cache_val = None
        # Keep pack_dir_root referenced only for clarity
        _ = pack_dir_root

    def get_rewards_copy(self) -> dict[str, Any]:
        """Return merged rewards_copy.json cached by (exists, mtime_ns, size)."""
        world_dir = self.settings.world_registry_dir
        copy_path = world_dir / "rewards_copy.json"
        stat_key = (copy_path, _rewards_copy_stat_key(copy_path))
        if self._rewards_copy_cache_key != stat_key or self._rewards_copy_cache_val is None:
            self._rewards_copy_cache_val = load_rewards_copy_from_dir(world_dir)
            self._rewards_copy_cache_key = stat_key
        return copy.deepcopy(self._rewards_copy_cache_val)

    def get_visible_avatar_parts(self) -> dict[str, AvatarPartSpec]:
        """Return avatar parts visible in the active pack or always-visible rewards."""
        cache_key = (id(self.active_pack), id(self.world))
        if (
            self._visible_avatar_parts_cache_key == cache_key
            and self._visible_avatar_parts_cache_val is not None
        ):
            return dict(self._visible_avatar_parts_cache_val)
        all_parts = self.world.avatar_parts_by_id
        if self.active_pack is None:
            visible = dict(all_parts)
        else:
            valid_stage_ids = {s.stage_id for s in self.active_pack.curriculum.stages}
            visible = {
                part_id: spec
                for part_id, spec in all_parts.items()
                if spec.unlock_source in {"daily_gift", "star_milestone"}
                or (
                    spec.unlock_stage_id is not None
                    and spec.unlock_stage_id in valid_stage_ids
                )
            }
        self._visible_avatar_parts_cache_key = cache_key
        self._visible_avatar_parts_cache_val = visible
        return dict(visible)

    def get_pack(self, pack_version: str) -> LoadedPack:
        """Return a verified LoadedPack for pack_version, loading on demand."""
        cached = self._packs_by_version.get(pack_version)
        if cached is not None:
            return cached
        pack_dir = self.settings.active_pack_path.parent / pack_version
        loaded = load_pack_version(pack_dir)
        self._packs_by_version[pack_version] = loaded
        return loaded
