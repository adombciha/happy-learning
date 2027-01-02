"""Pure stdlib traversal helpers for content-pack cues and BpmfIVS text fields.

IMPORTANT: Pure Python standard library only (zero fonttools, brotli, or [vision] imports).
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class CueRef:
    """Reference to an audio/transcript cue inside a variant, catalog, or dispatch beat."""

    cue: dict[str, Any]
    source: str
    field_path: str
    speaker_id: str
    pool_id: str
    variant_id: str
    interaction_type: str
    context: str


@dataclass(frozen=True)
class IvsTextRef:
    """Reference to a BpmfIVS text field within a pack, chapter, stage, variant, or catalog."""

    source: str
    label: str
    plain: str
    ivs: str
    enforce_len: bool
    mode: str
    context: str


def unwrap_rule_feedback_catalog(raw_catalog: Any) -> dict[str, dict[str, Any]]:
    """Normalize rule_feedback_catalog supporting flat dicts, lists, and {"cues": ...} wrappers."""
    if not raw_catalog:
        return {}
    entries_raw: Any = raw_catalog
    if isinstance(raw_catalog, dict) and isinstance(raw_catalog.get("cues"), (dict, list)):
        entries_raw = raw_catalog["cues"]

    normalized: dict[str, dict[str, Any]] = {}
    if isinstance(entries_raw, dict):
        for key, item in entries_raw.items():
            if key == "schema_version" or not isinstance(item, dict):
                continue
            rule_id = str(item.get("rule_id") or key)
            normalized[rule_id] = item
    elif isinstance(entries_raw, list):
        for item in entries_raw:
            if isinstance(item, dict) and item.get("rule_id"):
                normalized[str(item["rule_id"])] = item
    return normalized


def _normalize_dispatch_map(raw_dispatch: Any) -> dict[str, dict[str, Any]]:
    """Normalize mission_dispatch from dict or list of beats into {beat_id: beat_dict}."""
    if isinstance(raw_dispatch, dict):
        out: dict[str, dict[str, Any]] = {}
        for key, val in raw_dispatch.items():
            if isinstance(val, dict):
                out[str(val.get("beat_id") or key)] = val
            elif hasattr(val, "model_dump"):
                dumped = val.model_dump()
                out[str(dumped.get("beat_id") or key)] = dumped
        return out
    if isinstance(raw_dispatch, list):
        out = {}
        for item in raw_dispatch:
            if isinstance(item, dict) and item.get("beat_id"):
                out[str(item["beat_id"])] = item
            elif hasattr(item, "model_dump"):
                dumped = item.model_dump()
                if dumped.get("beat_id"):
                    out[str(dumped["beat_id"])] = dumped
        return out
    return {}


def _build_pool_partner_map(
    stages: list[Any],
    dispatch_map: dict[str, dict[str, Any]],
) -> dict[str, str]:
    pool_partner_map: dict[str, str] = {}
    for stage in stages:
        beat_id = (
            stage.get("dispatch_beat_id")
            if isinstance(stage, dict)
            else getattr(stage, "dispatch_beat_id", None)
        )
        beat = dispatch_map.get(str(beat_id), {}) if beat_id else {}
        partner_id = str(beat.get("partner_id") or "narrator")
        slots = stage.get("slots", []) if isinstance(stage, dict) else getattr(stage, "slots", [])
        for slot in slots or []:
            pref = (
                slot.get("pool_ref")
                if isinstance(slot, dict)
                else getattr(slot, "pool_ref", None)
            )
            if pref:
                pool_partner_map[str(pref)] = partner_id
    return pool_partner_map


def iter_variant_cues(
    variant: dict[str, Any],
    *,
    pool_id: str = "",
    interaction_type: str = "",
    stage_partner_id: str = "narrator",
    slot_id: str = "",
    v_idx: int | None = None,
) -> Iterator[CueRef]:
    """Yield every cue reference inside a single variant across all 9 interaction types."""
    if not isinstance(variant, dict):
        return
    _ = slot_id
    vid = str(variant.get("variant_id") or "")
    itype = str(interaction_type or variant.get("interaction_type") or "")
    src_prefix = f"{pool_id}.{vid}" if pool_id else vid
    ctx_prefix = f"{pool_id}[{v_idx}]" if (pool_id and v_idx is not None) else src_prefix

    for p_idx, panel in enumerate(variant.get("story_panels") or []):
        if not isinstance(panel, dict):
            continue
        cue = panel.get("cue")
        if isinstance(cue, dict):
            yield CueRef(
                cue=cue,
                source=f"{src_prefix}.story_panels[{p_idx}]",
                field_path=f"story_panels[{p_idx}].cue",
                speaker_id=str(panel.get("partner_id") or "narrator"),
                pool_id=pool_id,
                variant_id=vid,
                interaction_type=itype,
                context=f"{ctx_prefix}.story_panels[{p_idx}]",
            )

    payload = variant.get("payload")
    if not isinstance(payload, dict):
        return

    if itype in {"", "micro_comic_v1"}:
        for p_idx, panel in enumerate(payload.get("panels") or []):
            if not isinstance(panel, dict):
                continue
            cue = panel.get("cue")
            if isinstance(cue, dict):
                yield CueRef(
                    cue=cue,
                    source=f"{src_prefix}.payload.panels[{p_idx}]",
                    field_path=f"payload.panels[{p_idx}].cue",
                    speaker_id=str(panel.get("partner_id") or "narrator"),
                    pool_id=pool_id,
                    variant_id=vid,
                    interaction_type=itype,
                    context=f"{ctx_prefix}.payload.panels[{p_idx}]",
                )
        q_cue = payload.get("question_cue")
        if isinstance(q_cue, dict):
            yield CueRef(
                cue=q_cue,
                source=f"{src_prefix}.question_cue",
                field_path="payload.question_cue",
                speaker_id="narrator",
                pool_id=pool_id,
                variant_id=vid,
                interaction_type=itype,
                context=f"{ctx_prefix}.question_cue",
            )

    if itype in {"", "english_quest_v1", "chinese_quest_v1"}:
        p_cue = payload.get("prompt_cue")
        if isinstance(p_cue, dict):
            yield CueRef(
                cue=p_cue,
                source=f"{src_prefix}.prompt_cue",
                field_path="payload.prompt_cue",
                speaker_id=stage_partner_id or "narrator",
                pool_id=pool_id,
                variant_id=vid,
                interaction_type=itype,
                context=f"{ctx_prefix}.prompt_cue",
            )

    if itype in {"", "micro_comic_v1", "english_quest_v1", "chinese_quest_v1"}:
        c_cue = payload.get("closure_cue")
        if isinstance(c_cue, dict):
            yield CueRef(
                cue=c_cue,
                source=f"{src_prefix}.closure_cue",
                field_path="payload.closure_cue",
                speaker_id="narrator",
                pool_id=pool_id,
                variant_id=vid,
                interaction_type=itype,
                context=f"{ctx_prefix}.closure_cue",
            )

    if itype in {"", "tower_hanoi_v1", "rule_grid_v1", "math_path_v1"}:
        for ob_idx, ob_cue in enumerate(payload.get("onboarding_cues") or []):
            if isinstance(ob_cue, dict):
                yield CueRef(
                    cue=ob_cue,
                    source=f"{src_prefix}.onboarding_cues[{ob_idx}]",
                    field_path=f"payload.onboarding_cues[{ob_idx}]",
                    speaker_id="captain_milo",
                    pool_id=pool_id,
                    variant_id=vid,
                    interaction_type=itype,
                    context=f"{ctx_prefix}.onboarding_cues[{ob_idx}]",
                )
        for rc_idx, rc in enumerate(payload.get("rule_check_templates") or []):
            if not isinstance(rc, dict):
                continue
            rc_cue = rc.get("prompt_cue")
            if isinstance(rc_cue, dict):
                yield CueRef(
                    cue=rc_cue,
                    source=f"{src_prefix}.rule_check_templates[{rc_idx}].prompt_cue",
                    field_path=f"payload.rule_check_templates[{rc_idx}].prompt_cue",
                    speaker_id="captain_milo",
                    pool_id=pool_id,
                    variant_id=vid,
                    interaction_type=itype,
                    context=f"{ctx_prefix}.rule_check_templates[{rc_idx}].prompt_cue",
                )


def iter_pack_cues(
    expanded_or_pack: Any,
    *,
    include_catalog: bool = True,
    include_dispatch: bool = True,
    mission_dispatch: Any = None,
    rule_catalog: Any = None,
) -> Iterator[CueRef]:
    """Yield every cue in an expanded dict or LoadedPack (pools, catalog, and dispatch)."""
    if isinstance(expanded_or_pack, dict):
        pools_raw = expanded_or_pack.get("pools") or {}
        stages = (expanded_or_pack.get("curriculum_graph") or {}).get("stages") or []
        raw_dispatch = (
            mission_dispatch
            if mission_dispatch is not None
            else (expanded_or_pack.get("mission_dispatch") or {})
        )
        raw_catalog = (
            rule_catalog
            if rule_catalog is not None
            else (expanded_or_pack.get("rule_feedback_catalog") or {})
        )
    else:
        pools_raw = getattr(expanded_or_pack, "pools_by_id", {}) or {}
        curriculum = getattr(expanded_or_pack, "curriculum", None)
        stages = getattr(curriculum, "stages", []) if curriculum is not None else []
        raw_dispatch = mission_dispatch or {}
        raw_catalog = (
            rule_catalog
            if rule_catalog is not None
            else (getattr(expanded_or_pack, "rule_feedback_catalog", {}) or {})
        )

    dispatch_map = _normalize_dispatch_map(raw_dispatch)
    pool_partner_map = _build_pool_partner_map(list(stages), dispatch_map)

    for pool_id, pool in pools_raw.items():
        pid = str(pool_id)
        if isinstance(pool, dict):
            itype = str(pool.get("interaction_type") or "")
            variants = pool.get("variants") or []
        else:
            itype = str(getattr(pool, "interaction_type", "") or "")
            variants = getattr(pool, "variants", []) or []
        stage_partner_id = pool_partner_map.get(pid, "narrator")
        for v_idx, variant in enumerate(variants):
            yield from iter_variant_cues(
                variant,
                pool_id=pid,
                interaction_type=itype,
                stage_partner_id=stage_partner_id,
                v_idx=v_idx,
            )

    if include_catalog:
        for rule_id, entry in sorted(unwrap_rule_feedback_catalog(raw_catalog).items()):
            cue = entry.get("cue")
            if isinstance(cue, dict):
                yield CueRef(
                    cue=cue,
                    source=f"rule_feedback_catalog.{rule_id}",
                    field_path="cue",
                    speaker_id="narrator",
                    pool_id="",
                    variant_id="",
                    interaction_type="",
                    context=f"rule_feedback_catalog.{rule_id}",
                )

    if include_dispatch:
        for beat_id, beat in dispatch_map.items():
            d_cue = beat.get("dispatch_cue")
            if isinstance(d_cue, dict):
                yield CueRef(
                    cue=d_cue,
                    source=f"mission_dispatch.{beat_id}.dispatch_cue",
                    field_path="dispatch_cue",
                    speaker_id="captain_milo",
                    pool_id="",
                    variant_id="",
                    interaction_type="",
                    context=f"mission_dispatch.{beat_id}.dispatch_cue",
                )
            v_cue = beat.get("victory_cue")
            if isinstance(v_cue, dict):
                yield CueRef(
                    cue=v_cue,
                    source=f"mission_dispatch.{beat_id}.victory_cue",
                    field_path="victory_cue",
                    speaker_id=str(beat.get("partner_id") or "captain_milo"),
                    pool_id="",
                    variant_id="",
                    interaction_type="",
                    context=f"mission_dispatch.{beat_id}.victory_cue",
                )


def _cue_zh_ref(
    cue: Any,
    *,
    source: str,
    label: str,
    context: str,
) -> IvsTextRef | None:
    if not isinstance(cue, dict):
        return None
    transcript = cue.get("transcript")
    if not isinstance(transcript, dict):
        return None
    zh = transcript.get("zh_tw")
    if not isinstance(zh, dict):
        return None
    return IvsTextRef(
        source=source,
        label=label,
        plain=str(zh.get("plain") or ""),
        ivs=str(zh.get("ivs") or ""),
        enforce_len=True,
        mode=str(cue.get("zh_display_mode") or "ivs_required"),
        context=context,
    )


def iter_variant_ivs_texts(
    variant: dict[str, Any],
    *,
    pool_id: str = "",
    interaction_type: str = "",
    slot_id: str = "",
) -> Iterator[IvsTextRef]:
    """Yield every BpmfIVS text reference inside a variant exactly once."""
    if not isinstance(variant, dict):
        return

    vid = str(variant.get("variant_id") or "")
    itype = str(interaction_type or variant.get("interaction_type") or "")
    slot_prefix = f"{slot_id} " if slot_id else ""
    ctx_prefix = f"{pool_id}.{vid}" if pool_id else vid

    for p_idx, panel in enumerate(variant.get("story_panels") or []):
        if not isinstance(panel, dict):
            continue
        ref = _cue_zh_ref(
            panel.get("cue"),
            source=f"{vid}:panel_{p_idx}",
            label=f"{slot_prefix}panel",
            context=f"{ctx_prefix}.story_panels[{p_idx}]",
        )
        if ref is not None:
            yield ref

    payload = variant.get("payload")
    if not isinstance(payload, dict):
        return

    if itype in {"", "micro_comic_v1"}:
        for p_idx, panel in enumerate(payload.get("panels") or []):
            if not isinstance(panel, dict):
                continue
            ref = _cue_zh_ref(
                panel.get("cue"),
                source=f"{vid}:payload_panel_{p_idx}",
                label=f"{slot_prefix}comic_panel",
                context=f"{ctx_prefix}.payload.panels[{p_idx}]",
            )
            if ref is not None:
                yield ref

    for cue_key, src_suffix, lbl_suffix in (
        ("prompt_cue", "prompt_cue", "prompt"),
        ("question_cue", "question_cue", "question"),
        ("closure_cue", "closure_cue", "closure"),
    ):
        ref = _cue_zh_ref(
            payload.get(cue_key),
            source=f"{vid}:{src_suffix}",
            label=f"{slot_prefix}{lbl_suffix}",
            context=f"{ctx_prefix}.{cue_key}",
        )
        if ref is not None:
            yield ref

    sl_zh_list = payload.get("story_lines_zh") or []
    for sl_idx, sl_ivs in enumerate(payload.get("story_lines_ivs") or []):
        plain = str(sl_zh_list[sl_idx]) if sl_idx < len(sl_zh_list) else ""
        yield IvsTextRef(
            source=f"{vid}:story_{sl_idx}",
            label=f"{slot_prefix}story",
            plain=plain,
            ivs=str(sl_ivs or ""),
            enforce_len=True,
            mode="ivs_required",
            context=f"{ctx_prefix}.story_lines[{sl_idx}]",
        )

    if payload.get("question_ivs"):
        yield IvsTextRef(
            source=f"{vid}:question_ivs",
            label=f"{slot_prefix}question",
            plain=str(payload.get("question_zh") or ""),
            ivs=str(payload.get("question_ivs") or ""),
            enforce_len=True,
            mode="ivs_required",
            context=f"{ctx_prefix}.question_ivs",
        )

    if payload.get("evidence_ivs"):
        yield IvsTextRef(
            source=f"{vid}:evidence_ivs",
            label=f"{slot_prefix}evidence",
            plain=str(payload.get("evidence_zh") or ""),
            ivs=str(payload.get("evidence_ivs") or ""),
            enforce_len=False,
            mode="ivs_required",
            context=f"{ctx_prefix}.evidence_ivs",
        )

    for b_idx, blk in enumerate(payload.get("blocks") or []):
        if isinstance(blk, dict) and blk.get("label_ivs"):
            yield IvsTextRef(
                source=f"{vid}:blk_{b_idx}",
                label=f"{slot_prefix}block",
                plain=str(blk.get("label_zh") or ""),
                ivs=str(blk.get("label_ivs") or ""),
                enforce_len=False,
                mode="ivs_required",
                context=f"{ctx_prefix}.blocks[{b_idx}]",
            )

    for ab_idx, ablk in enumerate(payload.get("anchor_blocks") or []):
        if isinstance(ablk, dict) and ablk.get("label_ivs"):
            yield IvsTextRef(
                source=f"{vid}:ablk_{ab_idx}",
                label=f"{slot_prefix}anchor",
                plain=str(ablk.get("label_zh") or ""),
                ivs=str(ablk.get("label_ivs") or ""),
                enforce_len=False,
                mode="ivs_required",
                context=f"{ctx_prefix}.anchor_blocks[{ab_idx}]",
            )

    for a_idx, aopt in enumerate(payload.get("action_options") or []):
        if isinstance(aopt, dict) and aopt.get("label_ivs"):
            yield IvsTextRef(
                source=f"{vid}:act_{a_idx}",
                label=f"{slot_prefix}action",
                plain=str(aopt.get("label_zh") or ""),
                ivs=str(aopt.get("label_ivs") or ""),
                enforce_len=False,
                mode="ivs_required",
                context=f"{ctx_prefix}.action_options[{a_idx}]",
            )

    # Visit payload.options[] exactly once (supporting both label_ivs and zh_ivs)
    for o_idx, opt in enumerate(payload.get("options") or []):
        if not isinstance(opt, dict):
            continue
        opt_ivs = opt.get("label_ivs") or opt.get("zh_ivs")
        if opt_ivs or itype == "micro_comic_v1":
            yield IvsTextRef(
                source=f"{vid}:opt_{o_idx}",
                label=f"{slot_prefix}option",
                plain=str(
                    opt.get("label_zh") or opt.get("zh_tw") or opt.get("label") or ""
                ),
                ivs=str(opt_ivs or ""),
                enforce_len=True,
                mode="ivs_required",
                context=f"{ctx_prefix}.options[{o_idx}]",
            )

    for ob_idx, ob_cue in enumerate(payload.get("onboarding_cues") or []):
        ref = _cue_zh_ref(
            ob_cue,
            source=f"{vid}:onboarding_{ob_idx}",
            label=f"{slot_prefix}onboarding",
            context=f"{ctx_prefix}.onboarding_cues[{ob_idx}]",
        )
        if ref is not None:
            yield ref

    for rc_idx, rc in enumerate(payload.get("rule_check_templates") or []):
        if not isinstance(rc, dict):
            continue
        rc_ref = _cue_zh_ref(
            rc.get("prompt_cue"),
            source=f"{vid}:rule_check_{rc_idx}",
            label=f"{slot_prefix}rule_check",
            context=f"{ctx_prefix}.rule_check_templates[{rc_idx}].prompt_cue",
        )
        if rc_ref is not None:
            yield rc_ref
        for o_idx, opt in enumerate(rc.get("options") or []):
            if not isinstance(opt, dict):
                continue
            opt_ivs = opt.get("label_ivs") or opt.get("zh_ivs")
            if opt_ivs:
                yield IvsTextRef(
                    source=f"{vid}:rule_check_{rc_idx}_opt_{o_idx}",
                    label=f"{slot_prefix}rule_check_opt",
                    plain=str(
                        opt.get("label_zh") or opt.get("zh_tw") or opt.get("label") or ""
                    ),
                    ivs=str(opt_ivs),
                    enforce_len=True,
                    mode="ivs_required",
                    context=f"{ctx_prefix}.rule_check_templates[{rc_idx}].options[{o_idx}]",
                )


def iter_pack_ivs_texts(
    expanded_or_pack: Any,
    *,
    include_chapters: bool = True,
    include_stages: bool = True,
    include_catalog: bool = True,
    include_dispatch: bool = False,
    by_stage_slots: bool = False,
    rule_catalog: Any = None,
    mission_dispatch: Any = None,
) -> Iterator[IvsTextRef]:
    """Yield BpmfIVS text references across chapters, stages, pools, catalog, and dispatch."""
    if isinstance(expanded_or_pack, dict):
        cg = expanded_or_pack.get("curriculum_graph") or {}
        chapters = cg.get("chapters") or []
        stages = cg.get("stages") or []
        pools_raw = expanded_or_pack.get("pools") or {}
        raw_catalog = (
            rule_catalog
            if rule_catalog is not None
            else (expanded_or_pack.get("rule_feedback_catalog") or {})
        )
        raw_dispatch = (
            mission_dispatch
            if mission_dispatch is not None
            else (expanded_or_pack.get("mission_dispatch") or {})
        )
    else:
        curriculum = getattr(expanded_or_pack, "curriculum", None)
        chapters = getattr(curriculum, "chapters", []) if curriculum is not None else []
        stages = getattr(curriculum, "stages", []) if curriculum is not None else []
        pools_raw = getattr(expanded_or_pack, "pools_by_id", {}) or {}
        raw_catalog = (
            rule_catalog
            if rule_catalog is not None
            else (getattr(expanded_or_pack, "rule_feedback_catalog", {}) or {})
        )
        raw_dispatch = mission_dispatch or {}

    if include_chapters:
        sorted_chapters = sorted(
            chapters,
            key=lambda c: int(
                c["chapter_index"] if isinstance(c, dict) else getattr(c, "chapter_index", 0)
            ),
        )
        for ch in sorted_chapters:
            if isinstance(ch, dict):
                ch_idx = ch["chapter_index"]
                title_zh = str(ch.get("title_zh") or "")
                title_ivs = str(ch.get("title_ivs") or "")
            else:
                ch_idx = ch.chapter_index
                title_zh = str(ch.title_zh)
                title_ivs = str(ch.title_ivs)
            yield IvsTextRef(
                source=f"chapter:{ch_idx}",
                label=f"Ch{ch_idx} Title",
                plain=title_zh,
                ivs=title_ivs,
                enforce_len=False,
                mode="ivs_required",
                context=f"curriculum.chapter_{ch_idx}.title_ivs",
            )

    sorted_stages = sorted(
        stages,
        key=lambda s: int(s["order"] if isinstance(s, dict) else getattr(s, "order", 0)),
    )

    if include_stages:
        for stage in sorted_stages:
            if isinstance(stage, dict):
                sid = str(stage["stage_id"])
                order = stage["order"]
                title_zh = str(stage.get("title_zh") or "")
                title_ivs = str(stage.get("title_ivs") or "")
            else:
                sid = str(stage.stage_id)
                order = stage.order
                title_zh = str(stage.title_zh)
                title_ivs = str(stage.title_ivs)
            yield IvsTextRef(
                source=f"stage:{sid}",
                label=f"S{order} Title",
                plain=title_zh,
                ivs=title_ivs,
                enforce_len=True,
                mode="ivs_required",
                context=f"curriculum.{sid}.title_ivs",
            )

    if by_stage_slots:
        for stage in sorted_stages:
            slots = (
                stage.get("slots", []) if isinstance(stage, dict) else getattr(stage, "slots", [])
            )
            for slot in slots or []:
                slot_id = str(
                    slot.get("slot_id") if isinstance(slot, dict) else getattr(slot, "slot_id", "")
                )
                pool_ref = str(
                    slot.get("pool_ref")
                    if isinstance(slot, dict)
                    else getattr(slot, "pool_ref", "")
                )
                pool = pools_raw.get(pool_ref)
                if pool is None:
                    continue
                if isinstance(pool, dict):
                    itype = str(pool.get("interaction_type") or "")
                    variants = pool.get("variants") or []
                else:
                    itype = str(getattr(pool, "interaction_type", "") or "")
                    variants = getattr(pool, "variants", []) or []
                for variant in variants:
                    yield from iter_variant_ivs_texts(
                        variant,
                        pool_id=pool_ref,
                        interaction_type=itype,
                        slot_id=slot_id,
                    )
    else:
        for pool_id, pool in pools_raw.items():
            pid = str(pool_id)
            if isinstance(pool, dict):
                itype = str(pool.get("interaction_type") or "")
                variants = pool.get("variants") or []
            else:
                itype = str(getattr(pool, "interaction_type", "") or "")
                variants = getattr(pool, "variants", []) or []
            for variant in variants:
                yield from iter_variant_ivs_texts(
                    variant,
                    pool_id=pid,
                    interaction_type=itype,
                )

    if include_catalog:
        for rule_id, entry in sorted(unwrap_rule_feedback_catalog(raw_catalog).items()):
            ref = _cue_zh_ref(
                entry.get("cue"),
                source=f"rule_catalog:{rule_id}",
                label=f"Rule {rule_id}",
                context=f"rule_feedback_catalog.{rule_id}",
            )
            if ref is not None:
                yield ref

    if include_dispatch:
        dispatch_map = _normalize_dispatch_map(raw_dispatch)
        for beat_id, beat in dispatch_map.items():
            for cue_key in ("dispatch_cue", "victory_cue"):
                ref = _cue_zh_ref(
                    beat.get(cue_key),
                    source=f"mission_dispatch:{beat_id}:{cue_key}",
                    label=f"Dispatch {beat_id} {cue_key}",
                    context=f"mission_dispatch.{beat_id}.{cue_key}",
                )
                if ref is not None:
                    yield ref


def _extract_cue_asset_id(cue: Any, asset_ids: set[str]) -> None:
    if not isinstance(cue, dict):
        return
    audio = cue.get("audio")
    if isinstance(audio, dict):
        aid = audio.get("asset_id")
        if isinstance(aid, str) and aid:
            asset_ids.add(aid)


def collect_cue_asset_and_variant_ids(
    obj: Any,
    asset_ids: set[str],
    variant_ids: set[str],
) -> None:
    """Collect cue audio asset_ids and variant_ids across pools, catalogs, and dispatch entries."""
    if isinstance(obj, list):
        for item in obj:
            collect_cue_asset_and_variant_ids(item, asset_ids, variant_ids)
        return

    if not isinstance(obj, dict):
        return

    # Pool dict: {"pool_id": ..., "interaction_type": ..., "variants": [...]}
    if isinstance(obj.get("variants"), list):
        pid = str(obj.get("pool_id") or "")
        itype = str(obj.get("interaction_type") or "")
        for variant in obj["variants"]:
            if not isinstance(variant, dict):
                continue
            vid = variant.get("variant_id")
            if isinstance(vid, str) and vid:
                variant_ids.add(vid)
            for cref in iter_variant_cues(variant, pool_id=pid, interaction_type=itype):
                _extract_cue_asset_id(cref.cue, asset_ids)
        return

    # Single variant dict
    if "variant_id" in obj or "story_panels" in obj or "payload" in obj:
        vid = obj.get("variant_id")
        if isinstance(vid, str) and vid:
            variant_ids.add(vid)
        for cref in iter_variant_cues(obj):
            _extract_cue_asset_id(cref.cue, asset_ids)
        return

    # Single mission_dispatch beat dict
    if "dispatch_cue" in obj or "victory_cue" in obj:
        _extract_cue_asset_id(obj.get("dispatch_cue"), asset_ids)
        _extract_cue_asset_id(obj.get("victory_cue"), asset_ids)
        return

    # rule_feedback_catalog (flat or {"schema_version", "cues"} wrapper)
    if isinstance(obj.get("cues"), (dict, list)) or any(
        isinstance(v, dict) and "cue" in v for v in obj.values()
    ):
        for entry in unwrap_rule_feedback_catalog(obj).values():
            _extract_cue_asset_id(entry.get("cue"), asset_ids)
        return

    # Dict of mission_dispatch beats or pools
    for val in obj.values():
        if isinstance(val, (dict, list)):
            collect_cue_asset_and_variant_ids(val, asset_ids, variant_ids)
