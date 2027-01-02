"""Encounter state machine: Shuffle-Bag, Two-Lock math, L0/L2/Recharge, and equipment checks."""

from __future__ import annotations

import copy
import hashlib
import json
import logging
import random
import sqlite3
import time
import uuid
from pathlib import Path
from typing import Any

from app.config import CLOSURE_DEMO_DURATION_MS
from app.db.connection import transaction
from app.schemas import (
    STATEFUL_PUZZLE_INTERACTION_TYPES,
    AvatarPartSpec,
    ClosureSpec,
    DailyMissionsSnapshot,
    EncounterAttemptRequest,
    EncounterAttemptResponse,
    EncounterStartResponse,
    EquipmentUpdateRequest,
    EquipmentUpdateResponse,
    LayerName,
    LedgerStatus,
    StageSpec,
    UIStatus,
)
from app.services import puzzle_engine, reward_service
from app.services.content_loader import ContentLoader, LoadedPack
from app.services.quota_service import (
    _maybe_backup_when_all_locked,
    assert_gear_locker_window_active,
    compute_rest_remaining_sec,
    ensure_today_ledger,
    settle_grace_or_cap,
)

logger = logging.getLogger(__name__)

TWO_LOCK_INTERACTION_TYPES = ("two_lock_math_v1", "clock_face_v1", "fraction_v1")


class EncounterError(Exception):
    """Domain encounter or equipment error mapped to HTTP status codes."""

    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def _seeded_rng(seed_str: str) -> random.Random:
    digest = hashlib.sha256(seed_str.encode("utf-8")).digest()
    return random.Random(int.from_bytes(digest, "big"))


def _get_stages_progress_map(
    conn: sqlite3.Connection,
    profile_id: str,
) -> dict[str, dict[str, Any]]:
    rows = conn.execute(
        "SELECT * FROM stage_progress WHERE profile_id = ?;",
        (profile_id,),
    ).fetchall()
    return {str(r["stage_id"]): dict(r) for r in rows}


def build_stage_manifest(
    conn: sqlite3.Connection,
    pack: LoadedPack,
    profile_id: str,
) -> dict[str, Any]:
    """Build stage_manifest with resolved unlock/cleared progress for profile_id."""
    progress_map = _get_stages_progress_map(conn, profile_id)
    stages_out: list[dict[str, Any]] = []
    sorted_stages = sorted(pack.curriculum.stages, key=lambda s: s.order)

    for stage in sorted_stages:
        row = progress_map.get(stage.stage_id)
        if row is not None:
            prog = {
                "status": row["status"],
                "stars": int(row["stars"]),
                "independent_rate": float(row["independent_rate"]),
            }
        else:
            if stage.unlock_after_stage_id is None:
                status = "available"
            else:
                prereq = progress_map.get(stage.unlock_after_stage_id)
                status = "available" if (prereq and prereq["status"] == "cleared") else "locked"
            prog = {"status": status, "stars": 0, "independent_rate": 0.0}

        stage_dict = stage.model_dump()
        stage_dict["progress"] = prog
        stages_out.append(stage_dict)

    return {
        "pack_version": pack.pack_version,
        "chapters": [c.model_dump() for c in pack.curriculum.chapters],
        "stages": stages_out,
        "audio_manifest": pack.audio_manifest,
        "rule_feedback_catalog": pack.rule_feedback_catalog,
    }


def visible_avatar_parts(content_loader: ContentLoader) -> dict[str, AvatarPartSpec]:
    """Return avatar parts visible in the active content pack or always-visible rewards."""
    if hasattr(content_loader, "get_visible_avatar_parts"):
        return content_loader.get_visible_avatar_parts()
    all_parts = content_loader.world.avatar_parts_by_id
    active_pack = content_loader.active_pack
    if active_pack is None:
        return dict(all_parts)
    valid_stage_ids = {s.stage_id for s in active_pack.curriculum.stages}
    return {
        part_id: spec
        for part_id, spec in all_parts.items()
        if spec.unlock_source in {"daily_gift", "star_milestone"}
        or (spec.unlock_stage_id is not None and spec.unlock_stage_id in valid_stage_ids)
    }


def _is_first_stage_entry_today(
    conn: sqlite3.Connection,
    profile_id: str,
    stage_id: str,
    now: int,
) -> bool:
    """Return True if this stage has not yet been completed/played today."""
    ledger, cfg = ensure_today_ledger(conn, profile_id, now)
    _ = ledger
    from datetime import datetime

    from app.services.quota_service import _get_zoneinfo, get_local_date_and_next_midnight

    local_date, _ = get_local_date_and_next_midnight(cfg["timezone"], now)
    tz = _get_zoneinfo(cfg["timezone"])
    start_of_day = int(datetime.strptime(local_date, "%Y-%m-%d").replace(tzinfo=tz).timestamp())
    row = conn.execute(
        """
        SELECT 1 FROM telemetry_events
        WHERE profile_id = ? AND stage_id = ? AND ts_ms >= ?
        LIMIT 1;
        """,
        (profile_id, stage_id, start_of_day * 1000),
    ).fetchone()
    return row is None


def _draw_variant_from_pool(
    conn: sqlite3.Connection,
    pack: LoadedPack,
    *,
    profile_id: str,
    stage_id: str,
    slot_id: str,
    pool_id: str,
    exclude_variant_id: str | None = None,
    shuffle_seed_extra: str = "",
) -> dict[str, Any]:
    """Select the next variant deterministically using Shuffle-Bag & sibling collision swap.

    Caller must ensure an active transaction or call within one; writes variant_exposure.
    """
    pool = pack.pools_by_id.get(pool_id)
    if pool is None:
        raise EncounterError(500, f"Variant pool '{pool_id}' missing from pack.")

    active_variants = [copy.deepcopy(v) for v in pool.variants if v.get("active", True)]
    if not active_variants:
        raise EncounterError(500, f"Variant pool '{pool_id}' has no active variants.")

    exposure_rows = conn.execute(
        """
        SELECT variant_id, seen_count, pool_cycle, last_seen_seq, last_outcome
        FROM variant_exposure
        WHERE profile_id = ? AND pool_id = ?;
        """,
        (profile_id, pool_id),
    ).fetchall()
    exp_by_vid: dict[str, dict[str, Any]] = {str(r["variant_id"]): dict(r) for r in exposure_rows}

    max_seq = max((int(r["last_seen_seq"]) for r in exposure_rows), default=0)
    seen_counts = [
        int(exp_by_vid[v["variant_id"]]["seen_count"]) if v["variant_id"] in exp_by_vid else 0
        for v in active_variants
    ]
    current_cycle = min(seen_counts)

    def _shuffled_for_cycle(cycle: int) -> list[dict[str, Any]]:
        ordered = sorted(active_variants, key=lambda item: str(item["variant_id"]))
        rng = _seeded_rng(f"{profile_id}|{stage_id}|{slot_id}|{cycle}")
        rng.shuffle(ordered)

        # At pool_cycle == 0, if sibling started first and index-0 matches, swap index 0 & 1
        if cycle == 0 and len(ordered) >= 2 and all(c == 0 for c in seen_counts):
            sib_first = conn.execute(
                """
                SELECT variant_id FROM variant_exposure
                WHERE profile_id != ? AND pool_id = ? AND seen_count > 0
                ORDER BY last_seen_seq ASC
                LIMIT 1;
                """,
                (profile_id, pool_id),
            ).fetchone()
            if sib_first is not None and ordered[0]["variant_id"] == sib_first["variant_id"]:
                ordered[0], ordered[1] = ordered[1], ordered[0]
        return ordered

    ordered = _shuffled_for_cycle(current_cycle)
    candidates = [
        v
        for v in ordered
        if int(exp_by_vid.get(v["variant_id"], {}).get("seen_count", 0)) == current_cycle
        and v["variant_id"] != exclude_variant_id
    ]

    if not candidates:
        # Advance to next cycle and exclude last served/failed variant when possible
        next_cycle = current_cycle + 1
        ordered_next = _shuffled_for_cycle(next_cycle)
        candidates = [v for v in ordered_next if v["variant_id"] != exclude_variant_id]
        if not candidates:
            candidates = ordered_next
        current_cycle = next_cycle

    chosen = copy.deepcopy(candidates[0])
    chosen_vid = str(chosen["variant_id"])
    next_seq = max_seq + 1

    conn.execute(
        """
        INSERT INTO variant_exposure (
            profile_id, pool_id, variant_id, seen_count, pool_cycle, last_seen_seq, last_outcome
        ) VALUES (?, ?, ?, 1, ?, ?, 'served')
        ON CONFLICT(profile_id, pool_id, variant_id) DO UPDATE SET
            seen_count = variant_exposure.seen_count + 1,
            pool_cycle = excluded.pool_cycle,
            last_seen_seq = excluded.last_seen_seq,
            last_outcome = 'served';
        """,
        (profile_id, pool_id, chosen_vid, current_cycle, next_seq),
    )

    # Shuffle lock2_options (or english_quest_v1 options) deterministically per draw/attempt seed
    payload = chosen.get("payload")
    if isinstance(payload, dict) and isinstance(payload.get("lock2_options"), list):
        opt_rng = _seeded_rng(f"{profile_id}|{chosen_vid}|{next_seq}|{shuffle_seed_extra}")
        opts = list(payload["lock2_options"])
        opt_rng.shuffle(opts)
        payload["lock2_options"] = opts
    elif (
        pool.interaction_type == "english_quest_v1"
        and isinstance(payload, dict)
        and isinstance(payload.get("options"), list)
    ):
        opt_rng = _seeded_rng(f"{profile_id}|{chosen_vid}|{next_seq}|{shuffle_seed_extra}")
        opts = list(payload["options"])
        opt_rng.shuffle(opts)
        payload["options"] = opts
    elif pool.interaction_type == "chinese_quest_v1" and isinstance(payload, dict):
        opt_rng = _seeded_rng(f"{profile_id}|{chosen_vid}|{next_seq}|{shuffle_seed_extra}")
        if isinstance(payload.get("blocks"), list) and len(payload["blocks"]) > 1:
            blks = list(payload["blocks"])
            opt_rng.shuffle(blks)
            payload["blocks"] = blks
        if isinstance(payload.get("action_options"), list) and len(payload["action_options"]) > 1:
            aopts = list(payload["action_options"])
            opt_rng.shuffle(aopts)
            payload["action_options"] = aopts

    return chosen


def _find_variant_in_pool(pack: LoadedPack, pool_id: str, variant_id: str) -> dict[str, Any] | None:
    pool = pack.pools_by_id.get(pool_id)
    if pool is None:
        return None
    for v in pool.variants:
        if v.get("variant_id") == variant_id and v.get("active", True):
            return copy.deepcopy(v)
    return None


def _format_variant_response(
    raw_variant: dict[str, Any],
    *,
    slot_id: str,
    slot_kind: str,
    interaction_type: str,
    scaffold_level: str,
    current_lock_step: int | None,
    lock1_passed: bool,
    is_first_stage_entry_today: bool = False,
) -> dict[str, Any]:
    cleaned = puzzle_engine.sanitize_variant_for_client(raw_variant)
    return {
        "variant_id": cleaned["variant_id"],
        "pool_id": cleaned["pool_id"],
        "slot_id": slot_id,
        "slot_kind": slot_kind,
        "interaction_type": interaction_type,
        "layout_frame": cleaned.get("layout_frame"),
        "scaffold_level": scaffold_level,
        "current_lock_step": current_lock_step,
        "lock1_passed": lock1_passed,
        "story_panels": cleaned.get("story_panels", []),
        "payload": cleaned.get("payload", {}),
        "is_first_stage_entry_today": is_first_stage_entry_today,
    }


def _find_slot(stage: StageSpec, slot_id: str) -> dict[str, Any]:
    for slot in stage.slots:
        if slot.slot_id == slot_id:
            return slot.model_dump()
    raise EncounterError(404, f"Slot '{slot_id}' not found in stage '{stage.stage_id}'.")


def _delete_orphan_checkpoint(
    conn: sqlite3.Connection,
    profile_id: str,
    stage_id: str,
    cp_pack_version: str,
    active_pack_version: str | None,
) -> None:
    with transaction(conn):
        conn.execute(
            "DELETE FROM active_encounter_checkpoint WHERE profile_id = ?;",
            (profile_id,),
        )
    logger.warning(
        "orphan_checkpoint_deleted profile_id=%s stage_id=%s cp_pack=%s active_pack=%s",
        profile_id,
        stage_id,
        cp_pack_version,
        active_pack_version,
    )


def load_checkpoint_with_fallback(
    conn: sqlite3.Connection,
    content_loader: ContentLoader,
    profile_id: str,
    now_ts: int | None = None,
) -> dict[str, Any] | None:
    """Load active_encounter_checkpoint and perform Missing-ID fallback if variant vanished."""
    now = int(now_ts if now_ts is not None else time.time())
    row = conn.execute(
        "SELECT * FROM active_encounter_checkpoint WHERE profile_id = ?;",
        (profile_id,),
    ).fetchone()
    if row is None:
        return None

    cp = dict(row)
    cp_stage_id = str(cp["stage_id"])
    pack_version = str(cp["content_pack_version"])
    active_pack = content_loader.active_pack
    if active_pack is None or active_pack.get_stage(cp_stage_id) is None:
        _delete_orphan_checkpoint(
            conn,
            profile_id,
            cp_stage_id,
            pack_version,
            active_pack.pack_version if active_pack else None,
        )
        return None

    try:
        pack = content_loader.get_pack(pack_version)
    except Exception:
        pack = active_pack
        pack_version = pack.pack_version
        cp["content_pack_version"] = pack_version

    stage = pack.get_stage(cp_stage_id)
    if stage is None:
        _delete_orphan_checkpoint(
            conn,
            profile_id,
            cp_stage_id,
            pack_version,
            active_pack.pack_version,
        )
        return None

    boss_frame: dict[str, Any] = json.loads(cp["boss_frame_json"])
    recharge_frame: dict[str, Any] | None = (
        json.loads(cp["recharge_frame_json"]) if cp["recharge_frame_json"] else None
    )
    is_recharge = cp["phase"] == "recharge_subround" and recharge_frame is not None
    active_frame: dict[str, Any] = (
        recharge_frame if is_recharge and recharge_frame is not None else boss_frame
    )
    slot = _find_slot(stage, str(boss_frame["slot_id"]))

    pool_id = str(
        recharge_frame["pool_id"]
        if is_recharge and recharge_frame is not None
        else slot["pool_ref"]
    )
    active_vid = str(active_frame.get("active_variant_id", ""))
    found_variant = _find_variant_in_pool(pack, pool_id, active_vid)

    if found_variant is None:
        # Missing-ID Fallback: preserve HP/stage, redraw valid variant, reset Lock 1 / puzzle_state
        with transaction(conn):
            found_variant = _draw_variant_from_pool(
                conn,
                pack,
                profile_id=profile_id,
                stage_id=stage.stage_id,
                slot_id=str(slot["slot_id"]),
                pool_id=pool_id,
                exclude_variant_id=None,
            )
            active_frame["active_variant_id"] = found_variant["variant_id"]
            active_frame["last_served_variant_id"] = found_variant["variant_id"]
            active_frame["lock1_passed"] = False
            active_frame["current_lock_step"] = (
                1
                if slot["interaction_type"] in TWO_LOCK_INTERACTION_TYPES or is_recharge
                else None
            )
            is_puzzle_slot = str(slot["interaction_type"]) in STATEFUL_PUZZLE_INTERACTION_TYPES
            if not is_recharge and is_puzzle_slot:
                boss_frame["scaffold_level"] = "L0"
                boss_frame["puzzle_state"] = puzzle_engine.initial_puzzle_state(
                    {**found_variant, "interaction_type": str(slot["interaction_type"])}
                )
            conn.execute(
                """
                UPDATE active_encounter_checkpoint
                SET content_pack_version = ?,
                    boss_frame_json = ?,
                    recharge_frame_json = ?,
                    updated_at = ?
                WHERE profile_id = ?;
                """,
                (
                    pack_version,
                    json.dumps(boss_frame),
                    json.dumps(recharge_frame) if recharge_frame else None,
                    now,
                    profile_id,
                ),
            )

    interaction_type = "two_lock_math_v1" if is_recharge else str(slot["interaction_type"])
    slot_kind = "diagnostic_recharge" if is_recharge else str(slot["slot_kind"])
    formatted_variant = _format_variant_response(
        found_variant,
        slot_id=str(slot["slot_id"]),
        slot_kind=slot_kind,
        interaction_type=interaction_type,
        scaffold_level=str(active_frame.get("scaffold_level", "L0")),
        current_lock_step=active_frame.get("current_lock_step"),
        lock1_passed=bool(active_frame.get("lock1_passed", False)),
        is_first_stage_entry_today=False,
    )

    return {
        "profile_id": profile_id,
        "checkpoint_schema_version": int(cp["checkpoint_schema_version"]),
        "content_pack_version": pack_version,
        "stage_id": str(cp["stage_id"]),
        "phase": str(cp["phase"]),
        "boss_hp_current": int(cp["boss_hp_current"]),
        "boss_hp_max": int(cp["boss_hp_max"]),
        "recharge_charges": int(cp["recharge_charges"]),
        "boss_frame": boss_frame,
        "recharge_frame": recharge_frame,
        "last_turn_seq": int(cp["last_turn_seq"]),
        "active_variant": formatted_variant,
    }


def start_stage(
    conn: sqlite3.Connection,
    content_loader: ContentLoader,
    *,
    profile_id: str,
    stage_id: str,
    pack_version: str,
    resume: bool = True,
    now_ts: int | None = None,
) -> EncounterStartResponse:
    """Validate quota & unlock rules, initialize or resume checkpoint, and serve variant."""
    now = int(now_ts if now_ts is not None else time.time())
    ledger, _ = ensure_today_ledger(conn, profile_id, now)
    if ledger["status"] in {"turn_cooldown", "single_rest", "daily_locked"}:
        raise EncounterError(
            409,
            f"Cannot start new stage while quota status is '{ledger['status']}'.",
        )

    existing_cp: dict[str, Any] | None = None
    if ledger["status"] in {"twilight", "grace"}:
        existing_cp = load_checkpoint_with_fallback(conn, content_loader, profile_id, now_ts=now)
        if resume and existing_cp is not None and str(existing_cp["stage_id"]) == stage_id:
            variant_out = dict(existing_cp["active_variant"])
            checkpoint_out = {k: v for k, v in existing_cp.items() if k != "active_variant"}
            return EncounterStartResponse(
                checkpoint=checkpoint_out,
                variant=variant_out,
                ui_phase="ENCOUNTER",
            )
        raise EncounterError(
            409,
            f"Cannot start new stage while quota status is '{ledger['status']}'.",
        )

    pack = content_loader.get_pack(pack_version)
    stage = pack.get_stage(stage_id)
    if stage is None:
        raise EncounterError(404, f"Stage '{stage_id}' not found in pack '{pack_version}'.")
    if not stage.slots:
        raise EncounterError(500, f"Stage '{stage_id}' has no slots.")

    is_stateful_stage = any(
        s.interaction_type in STATEFUL_PUZZLE_INTERACTION_TYPES for s in stage.slots
    )
    if resume and is_stateful_stage:
        existing_cp = load_checkpoint_with_fallback(conn, content_loader, profile_id, now_ts=now)
        if existing_cp is not None and str(existing_cp["stage_id"]) == stage_id:
            variant_out = dict(existing_cp["active_variant"])
            checkpoint_out = {k: v for k, v in existing_cp.items() if k != "active_variant"}
            return EncounterStartResponse(
                checkpoint=checkpoint_out,
                variant=variant_out,
                ui_phase="ENCOUNTER",
            )

    progress_map = _get_stages_progress_map(conn, profile_id)
    existing_prog = progress_map.get(stage_id)
    if stage.unlock_after_stage_id and existing_prog is None:
        prereq = progress_map.get(stage.unlock_after_stage_id)
        if prereq is None or prereq["status"] != "cleared":
            raise EncounterError(
                409,
                f"Stage '{stage_id}' requires clearing '{stage.unlock_after_stage_id}' first.",
            )
    if existing_prog and existing_prog["status"] == "locked":
        raise EncounterError(409, f"Stage '{stage_id}' is currently locked.")

    first_slot = stage.slots[0]
    is_stateful_first = first_slot.interaction_type in STATEFUL_PUZZLE_INTERACTION_TYPES
    schema_version = 2 if is_stateful_first else 1
    boss_hp_max = sum(s.boss_damage_weight for s in stage.slots if s.slot_kind == "boss_armor")
    boss_hp_current = boss_hp_max
    first_entry_today = _is_first_stage_entry_today(conn, profile_id, stage_id, now)

    with transaction(conn):
        drawn = _draw_variant_from_pool(
            conn,
            pack,
            profile_id=profile_id,
            stage_id=stage_id,
            slot_id=first_slot.slot_id,
            pool_id=first_slot.pool_ref,
        )
        lock_step = 1 if first_slot.interaction_type in TWO_LOCK_INTERACTION_TYPES else None
        boss_frame: dict[str, Any] = {
            "slot_id": first_slot.slot_id,
            "slot_index": 0,
            "completed_slot_ids": [],
            "independent_slot_ids": [],
            "assisted_slot_ids": [],
            "active_variant_id": drawn["variant_id"],
            "current_lock_step": lock_step,
            "lock1_passed": False,
            "last_served_variant_id": drawn["variant_id"],
            "last_failed_variant_id": None,
            "consecutive_misses": 0,
            "scaffold_level": "L0",
        }
        if is_stateful_first:
            boss_frame["slot_scores"] = {}
            boss_frame["puzzle_state"] = puzzle_engine.initial_puzzle_state(
                {**drawn, "interaction_type": first_slot.interaction_type}
            )

        conn.execute(
            """
            INSERT INTO active_encounter_checkpoint (
                profile_id, checkpoint_schema_version, content_pack_version,
                stage_id, phase, boss_hp_current, boss_hp_max, recharge_charges,
                boss_frame_json, recharge_frame_json, last_turn_seq, updated_at
            ) VALUES (?, ?, ?, ?, 'boss_frame', ?, ?, 0, ?, NULL, 0, ?)
            ON CONFLICT(profile_id) DO UPDATE SET
                checkpoint_schema_version = excluded.checkpoint_schema_version,
                content_pack_version = excluded.content_pack_version,
                stage_id = excluded.stage_id,
                phase = 'boss_frame',
                boss_hp_current = excluded.boss_hp_current,
                boss_hp_max = excluded.boss_hp_max,
                recharge_charges = 0,
                boss_frame_json = excluded.boss_frame_json,
                recharge_frame_json = NULL,
                last_turn_seq = 0,
                updated_at = excluded.updated_at;
            """,
            (
                profile_id,
                schema_version,
                pack_version,
                stage_id,
                boss_hp_current,
                boss_hp_max,
                json.dumps(boss_frame),
                now,
            ),
        )

        # Mark stage in_progress unless already cleared
        if existing_prog is None:
            conn.execute(
                """
                INSERT INTO stage_progress (
                    profile_id, stage_id, status, stars, independent_rate, cleared_at, updated_at
                ) VALUES (?, ?, 'in_progress', 0, 0.0, NULL, ?);
                """,
                (profile_id, stage_id, now),
            )
        elif existing_prog["status"] == "available":
            conn.execute(
                """
                UPDATE stage_progress
                SET status = 'in_progress', updated_at = ?
                WHERE profile_id = ? AND stage_id = ?;
                """,
                (now, profile_id, stage_id),
            )

    variant_out = _format_variant_response(
        drawn,
        slot_id=first_slot.slot_id,
        slot_kind=first_slot.slot_kind,
        interaction_type=first_slot.interaction_type,
        scaffold_level="L0",
        current_lock_step=lock_step,
        lock1_passed=False,
        is_first_stage_entry_today=first_entry_today,
    )
    checkpoint_out = {
        "profile_id": profile_id,
        "checkpoint_schema_version": schema_version,
        "content_pack_version": pack_version,
        "stage_id": stage_id,
        "phase": "boss_frame",
        "boss_hp_current": boss_hp_current,
        "boss_hp_max": boss_hp_max,
        "recharge_charges": 0,
        "boss_frame": boss_frame,
        "recharge_frame": None,
        "last_turn_seq": 0,
    }
    return EncounterStartResponse(
        checkpoint=checkpoint_out,
        variant=variant_out,
        ui_phase="ENCOUNTER",
    )


def _extract_answer_value(
    answer_payload: dict[str, Any] | str | int,
    interaction_type: str,
    lock_step: int | None,
) -> Any:
    if isinstance(answer_payload, dict):
        if interaction_type == "two_lock_math_v1":
            if lock_step == 1:
                for key in ("op", "value"):
                    if key in answer_payload and answer_payload[key] is not None:
                        return answer_payload[key]
                return None
            for key in ("answer", "value"):
                if key in answer_payload and answer_payload[key] is not None:
                    return answer_payload[key]
            return None
        if interaction_type == "clock_face_v1":
            if lock_step == 1:
                for key in ("hour", "answer", "value"):
                    if key in answer_payload and answer_payload[key] is not None:
                        return answer_payload[key]
                return None
            for key in ("minute", "time", "answer", "value"):
                if key in answer_payload and answer_payload[key] is not None:
                    return answer_payload[key]
            return None
        if interaction_type == "fraction_v1":
            for key in ("fraction", "answer", "value"):
                if key in answer_payload and answer_payload[key] is not None:
                    return answer_payload[key]
            return None
        return answer_payload.get("option_id", answer_payload.get("value"))
    return answer_payload


def _build_closure_spec(variant: dict[str, Any], interaction_type: str) -> ClosureSpec:
    payload = variant.get("payload", {})
    layout_frame = str(variant.get("layout_frame", ""))
    if interaction_type == "two_lock_math_v1":
        if layout_frame == "coin_purse_v1":
            mode = "coin_demo"
        elif layout_frame == "ruler_measure_v1":
            mode = "ruler_demo"
        else:
            op = str(payload.get("op", "add"))
            mode_map = {
                "add": "merge_demo",
                "sub": "take_demo",
                "cmp_diff": "compare_demo",
                "mul": "group_demo",
                "missing_mul": "group_demo",
                "mul_add": "group_demo",
                "mul_sub": "group_demo",
                "div": "share_demo",
                "div_rem": "share_demo",
            }
            mode = mode_map.get(op, "merge_demo")
        groups = [int(x) for x in payload.get("visual_groups", [])]
        return ClosureSpec(
            mode=mode,  # type: ignore[arg-type]
            highlight_groups=groups,
            duration_ms=CLOSURE_DEMO_DURATION_MS,
        )
    if interaction_type == "clock_face_v1":
        groups = [int(x) for x in payload.get("visual_groups", [])]
        return ClosureSpec(
            mode="clock_demo",
            highlight_groups=groups,
            duration_ms=CLOSURE_DEMO_DURATION_MS,
        )
    if interaction_type == "fraction_v1":
        groups = [int(x) for x in payload.get("visual_groups", [])]
        return ClosureSpec(
            mode="fraction_demo",
            highlight_groups=groups,
            duration_ms=CLOSURE_DEMO_DURATION_MS,
        )
    if interaction_type == "english_quest_v1":
        return ClosureSpec(
            mode="english_demo",
            highlight_groups=[],
            duration_ms=CLOSURE_DEMO_DURATION_MS,
        )
    if interaction_type == "chinese_quest_v1":
        return ClosureSpec(
            mode="chinese_demo",
            highlight_groups=[],
            duration_ms=CLOSURE_DEMO_DURATION_MS,
        )
    return ClosureSpec(
        mode="compare_demo",
        highlight_groups=[],
        duration_ms=CLOSURE_DEMO_DURATION_MS,
    )


def _evaluate_chinese_quest_answer(
    payload: dict[str, Any],
    answer_payload: dict[str, Any] | str | int,
) -> bool:
    """Strictly verify block_build, order_blocks, condition_pick, and body_action answers."""
    mode = str(payload.get("mode", ""))
    if mode == "block_build":
        if not isinstance(answer_payload, dict):
            return False
        placements = answer_payload.get("placements")
        expected = payload.get("expected_placements")
        if not isinstance(placements, dict) or not isinstance(expected, dict) or not expected:
            return False
        if len(placements) != len(expected):
            return False
        for bid, exp_pos in expected.items():
            got = placements.get(bid)
            if not isinstance(got, (list, tuple)) or len(got) != 2:
                return False
            try:
                if int(got[0]) != int(exp_pos[0]) or int(got[1]) != int(exp_pos[1]):
                    return False
            except (ValueError, TypeError):
                return False
        return True
    if mode == "order_blocks":
        if not isinstance(answer_payload, dict):
            return False
        got_order = answer_payload.get("order")
        exp_order = payload.get("expected_order")
        if not isinstance(got_order, list) or not isinstance(exp_order, list) or not exp_order:
            return False
        return [str(x) for x in got_order] == [str(x) for x in exp_order]
    if mode == "condition_pick":
        if not isinstance(answer_payload, dict):
            return False
        got_ids = answer_payload.get("selected_ids")
        exp_ids = payload.get("expected_ids")
        if not isinstance(got_ids, list) or not isinstance(exp_ids, list) or not exp_ids:
            return False
        got_strs = [str(x) for x in got_ids]
        exp_strs = [str(x) for x in exp_ids]
        return len(got_strs) == len(exp_strs) and set(got_strs) == set(exp_strs)
    if mode == "body_action":
        exp_act = str(payload.get("expected_action") or "")
        if not exp_act:
            return False
        if isinstance(answer_payload, dict):
            got_act = answer_payload.get("action")
        else:
            got_act = answer_payload
        return got_act is not None and str(got_act) == exp_act
    return False


def submit_attempt(
    conn: sqlite3.Connection,
    content_loader: ContentLoader,
    *,
    session: dict[str, Any],
    req: EncounterAttemptRequest,
    now_ts: int | None = None,
    backup_dir: Path | None = None,
) -> EncounterAttemptResponse:
    """Process one encounter attempt with idempotency, Two-Lock gate, L0/L2 & Recharge rules."""
    now = int(now_ts if now_ts is not None else time.time())
    profile_id = str(session["profile_id"])
    session_id = str(session["session_id"])

    backup_local_date: str | None = None
    with transaction(conn):
        # 1. Idempotency check via attempt_receipts
        existing_receipt = conn.execute(
            "SELECT response_json FROM attempt_receipts WHERE attempt_id = ? AND profile_id = ?;",
            (req.attempt_id, profile_id),
        ).fetchone()
        if existing_receipt is not None:
            return EncounterAttemptResponse.model_validate(
                json.loads(existing_receipt["response_json"])
            )

        # 2. Load active checkpoint
        cp_row = conn.execute(
            "SELECT * FROM active_encounter_checkpoint WHERE profile_id = ?;",
            (profile_id,),
        ).fetchone()
        if cp_row is None:
            raise EncounterError(404, "No active encounter checkpoint found.")

        cp = dict(cp_row)
        if str(cp["stage_id"]) != req.stage_id:
            raise EncounterError(
                409, f"Active encounter is for stage '{cp['stage_id']}', not '{req.stage_id}'."
            )

        pack_version = str(cp["content_pack_version"])
        pack = content_loader.get_pack(pack_version)
        stage = pack.get_stage(req.stage_id)
        if stage is None:
            raise EncounterError(404, f"Stage '{req.stage_id}' not found.")

        boss_frame: dict[str, Any] = json.loads(cp["boss_frame_json"])
        recharge_frame: dict[str, Any] | None = (
            json.loads(cp["recharge_frame_json"]) if cp["recharge_frame_json"] else None
        )
        phase = str(cp["phase"])
        is_recharge = phase == "recharge_subround" and recharge_frame is not None
        active_frame = recharge_frame if is_recharge and recharge_frame is not None else boss_frame

        slot = _find_slot(stage, str(boss_frame["slot_id"]))
        if str(boss_frame["slot_id"]) != req.slot_id:
            raise EncounterError(
                409, f"Expected slot_id '{boss_frame['slot_id']}', got '{req.slot_id}'."
            )
        if str(active_frame["active_variant_id"]) != req.variant_id:
            expected_vid = active_frame["active_variant_id"]
            raise EncounterError(
                409,
                f"Expected active_variant_id '{expected_vid}', got '{req.variant_id}'.",
            )

        interaction_type = "two_lock_math_v1" if is_recharge else str(slot["interaction_type"])
        pool_id = str(
            recharge_frame["pool_id"]
            if is_recharge and recharge_frame is not None
            else slot["pool_ref"]
        )
        current_variant = _find_variant_in_pool(pack, pool_id, req.variant_id)
        if current_variant is None:
            raise EncounterError(409, f"Variant '{req.variant_id}' missing from active pack.")

        boss_hp_current = int(cp["boss_hp_current"])
        boss_hp_max = int(cp["boss_hp_max"])
        recharge_charges = int(cp["recharge_charges"])

        closure_spec: ClosureSpec | None = None
        next_variant_out: dict[str, Any] | None = None
        stage_cleared = False
        newly_unlocked_parts: list[str] = []
        stars = 0
        ui_phase: UIStatus = "ENCOUNTER"
        response_scaffold = str(active_frame.get("scaffold_level", "L0"))
        daily_missions_out: DailyMissionsSnapshot | None = None
        newly_unlocked_star_parts_out: list[str] = []
        daily_gift_ready_out = False
        unclaimed_gift_count_out = 0
        reward_days_completed_out = 0

        step_status_out: str | None = None
        board_state_out: dict[str, Any] | None = None
        board_step_seq_out: int | None = None
        violated_rule_id_out: str | None = None
        conflict_targets_out: list[dict[str, Any]] = []
        rule_explanation_cue_out: dict[str, Any] | None = None
        rule_check_prompt_out: dict[str, Any] | None = None
        hint_spec_out: dict[str, Any] | None = None
        board_solvable_out: bool | None = None

        def _advance_or_clear_boss_slot(*, independent: bool) -> bool:
            """Mark current boss slot complete, advance to next slot, or clear stage."""
            sid = str(boss_frame["slot_id"])
            if sid not in boss_frame["completed_slot_ids"]:
                boss_frame["completed_slot_ids"].append(sid)
            if independent:
                if sid not in boss_frame["independent_slot_ids"]:
                    boss_frame["independent_slot_ids"].append(sid)
            else:
                if sid not in boss_frame["assisted_slot_ids"]:
                    boss_frame["assisted_slot_ids"].append(sid)

            next_idx = int(boss_frame["slot_index"]) + 1
            if boss_hp_max > 0 and boss_hp_current <= 0:
                return True
            if next_idx >= len(stage.slots):
                if boss_hp_max > 0 and boss_hp_current > 0:
                    # Stay on last armor slot if HP remains
                    next_slot = stage.slots[-1]
                    boss_frame["slot_index"] = len(stage.slots) - 1
                    boss_frame["slot_id"] = next_slot.slot_id
                else:
                    return True
            else:
                next_slot = stage.slots[next_idx]
                boss_frame["slot_index"] = next_idx
                boss_frame["slot_id"] = next_slot.slot_id

            target_slot = stage.slots[int(boss_frame["slot_index"])]
            drawn = _draw_variant_from_pool(
                conn,
                pack,
                profile_id=profile_id,
                stage_id=stage.stage_id,
                slot_id=target_slot.slot_id,
                pool_id=target_slot.pool_ref,
                exclude_variant_id=boss_frame.get("last_served_variant_id"),
                shuffle_seed_extra=req.attempt_id,
            )
            boss_frame["active_variant_id"] = drawn["variant_id"]
            boss_frame["last_served_variant_id"] = drawn["variant_id"]
            boss_frame["last_failed_variant_id"] = None
            boss_frame["consecutive_misses"] = 0
            boss_frame["scaffold_level"] = "L0"
            boss_frame["lock1_passed"] = False
            boss_frame["current_lock_step"] = (
                1 if target_slot.interaction_type in TWO_LOCK_INTERACTION_TYPES else None
            )
            if target_slot.interaction_type in STATEFUL_PUZZLE_INTERACTION_TYPES:
                boss_frame["puzzle_state"] = puzzle_engine.initial_puzzle_state(
                    {**drawn, "interaction_type": target_slot.interaction_type}
                )
            nonlocal next_variant_out
            next_variant_out = _format_variant_response(
                drawn,
                slot_id=target_slot.slot_id,
                slot_kind=target_slot.slot_kind,
                interaction_type=target_slot.interaction_type,
                scaffold_level="L0",
                current_lock_step=boss_frame["current_lock_step"],
                lock1_passed=False,
            )
            return False

        # 3. Validate lock_step & evaluate answer / stateful puzzle step
        if interaction_type in STATEFUL_PUZZLE_INTERACTION_TYPES:
            if req.lock_step is not None:
                raise EncounterError(400, f"{interaction_type} requires lock_step=null.")
            if req.expected_step_seq is None:
                raise EncounterError(
                    400, "expected_step_seq is required for stateful puzzle attempts."
                )

            variant_for_engine = {**current_variant, "interaction_type": interaction_type}
            puzzle_state = boss_frame.get("puzzle_state")
            if not isinstance(puzzle_state, dict):
                puzzle_state = puzzle_engine.initial_puzzle_state(variant_for_engine)
                boss_frame["puzzle_state"] = puzzle_state

            server_step_seq = int(puzzle_state.get("board_step_seq", 0))
            if req.expected_step_seq != server_step_seq:
                logger.warning(
                    "stale_seq_sync profile_id=%s stage_id=%s expected=%s actual=%s",
                    profile_id,
                    req.stage_id,
                    req.expected_step_seq,
                    server_step_seq,
                )
                ledger, _ = ensure_today_ledger(conn, profile_id, now)
                return EncounterAttemptResponse(
                    is_correct=False,
                    boss_hp_current=boss_hp_current,
                    boss_hp_max=boss_hp_max,
                    recharge_charges=recharge_charges,
                    scaffold_level=str(puzzle_state.get("max_scaffold_used", "L0")),  # type: ignore[arg-type]
                    ui_phase="ENCOUNTER",
                    ledger_status=ledger["status"],
                    rest_remaining_sec=compute_rest_remaining_sec(ledger, now),
                    step_status="stale_seq_sync",
                    board_state=copy.deepcopy(puzzle_state.get("board_state")),
                    board_step_seq=server_step_seq,
                    client_sync_needed=True,
                )

            if not isinstance(req.answer_payload, dict):
                raise EncounterError(
                    400, "Stateful puzzle attempts require a JSON object answer_payload."
                )
            try:
                step_res = puzzle_engine.apply_action(
                    variant_for_engine,
                    puzzle_state,
                    req.answer_payload,
                    pack.rule_feedback_catalog,
                )
            except ValueError as exc:
                raise EncounterError(400, str(exc)) from exc

            is_correct = step_res.is_correct
            boss_frame["puzzle_state"] = step_res.puzzle_state
            boss_frame["scaffold_level"] = step_res.scaffold_level
            response_scaffold = step_res.scaffold_level
            step_status_out = step_res.step_status
            board_state_out = step_res.board_state
            board_step_seq_out = step_res.board_step_seq
            violated_rule_id_out = step_res.violated_rule_id
            conflict_targets_out = step_res.conflict_targets
            rule_explanation_cue_out = step_res.rule_explanation_cue
            rule_check_prompt_out = step_res.rule_check_prompt
            hint_spec_out = step_res.hint_spec
            board_solvable_out = step_res.board_solvable

            # Emit dedicated reasoning telemetry events (never attempt_lock1/attempt_lock2)
            action_name = str(req.answer_payload.get("action", "")).strip()
            device_id = str(session.get("device_id") or "")
            if device_id:
                tel_ts_ms = int(now * 1000)

                def _emit_puzzle_tel(event_type: str, tel_payload: dict[str, Any]) -> None:
                    conn.execute(
                        """
                        INSERT INTO telemetry_events (
                            event_uuid, ts_ms, profile_id, device_id, session_id,
                            content_version, stage_id, slot_id, variant_id,
                            event_type, payload_json
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                        """,
                        (
                            str(uuid.uuid4()),
                            tel_ts_ms,
                            profile_id,
                            device_id,
                            session_id,
                            pack_version,
                            req.stage_id,
                            req.slot_id,
                            req.variant_id,
                            event_type,
                            json.dumps(tel_payload),
                        ),
                    )

                if step_res.step_status in {"illegal_reverted", "rule_check_required"}:
                    _emit_puzzle_tel(
                        "puzzle_step_violation",
                        {
                            "rule_id": step_res.violated_rule_id or "UNKNOWN",
                            "step_status": step_res.step_status,
                            "interaction_type": interaction_type,
                        },
                    )
                if action_name == "rule_check_answer":
                    _emit_puzzle_tel(
                        "puzzle_rule_check",
                        {
                            "is_correct": bool(step_res.is_correct),
                            "rule_id": step_res.violated_rule_id or "",
                            "interaction_type": interaction_type,
                        },
                    )
                if (
                    action_name == "move"
                    and step_res.step_status == "applied"
                    and step_res.hint_spec is not None
                ):
                    _emit_puzzle_tel(
                        "puzzle_loop_rescue",
                        {
                            "kind": "loop_rescue",
                            "scaffold_level": step_res.scaffold_level,
                            "interaction_type": interaction_type,
                        },
                    )
                elif (
                    action_name in {"place", "choose_node"}
                    and step_res.board_solvable is False
                ):
                    _emit_puzzle_tel(
                        "puzzle_loop_rescue",
                        {
                            "kind": "dead_end",
                            "interaction_type": interaction_type,
                        },
                    )

            if step_res.step_status in {"solved", "illegal_reverted"}:
                outcome_label = "correct" if step_res.step_status == "solved" else "wrong"
                conn.execute(
                    """
                    UPDATE variant_exposure
                    SET last_outcome = ?
                    WHERE profile_id = ? AND pool_id = ? AND variant_id = ?;
                    """,
                    (outcome_label, profile_id, pool_id, req.variant_id),
                )

            if step_res.step_status == "solved":
                slot_scores = boss_frame.setdefault("slot_scores", {})
                slot_scores[str(slot["slot_id"])] = float(
                    step_res.slot_score
                    if step_res.slot_score is not None
                    else puzzle_engine.compute_logic_slot_score(step_res.puzzle_state)
                )
                is_indep = str(step_res.puzzle_state.get("max_scaffold_used", "L0")) == "L0"
                stage_cleared = _advance_or_clear_boss_slot(independent=is_indep)
        else:
            if interaction_type in TWO_LOCK_INTERACTION_TYPES:
                if req.lock_step not in (1, 2):
                    raise EncounterError(
                        400, f"{interaction_type} requires lock_step=1 or lock_step=2."
                    )
                if req.lock_step == 2 and not bool(active_frame.get("lock1_passed", False)):
                    raise EncounterError(409, "Lock 1 must be passed before submitting Lock 2.")
                if req.lock_step == 1 and bool(active_frame.get("lock1_passed", False)):
                    raise EncounterError(409, "Lock 1 is already passed for this variant.")
                val = _extract_answer_value(req.answer_payload, interaction_type, req.lock_step)
                payload = current_variant["payload"]
                if req.lock_step == 1:
                    expected_l1 = payload["lock1_answer"]
                    if isinstance(expected_l1, int) and not isinstance(expected_l1, bool):
                        if val is None or isinstance(val, bool):
                            is_correct = False
                        else:
                            try:
                                is_correct = int(val) == int(expected_l1)
                            except (ValueError, TypeError):
                                is_correct = False
                    else:
                        is_correct = val is not None and str(val) == str(expected_l1)
                else:
                    expected_l2 = payload["lock2_answer"]
                    if isinstance(expected_l2, int) and not isinstance(expected_l2, bool):
                        if val is None or isinstance(val, bool):
                            is_correct = False
                        else:
                            try:
                                is_correct = int(val) == int(expected_l2)
                            except (ValueError, TypeError):
                                is_correct = False
                    else:
                        is_correct = (
                            val is not None and str(val).strip() == str(expected_l2).strip()
                        )
            else:
                if req.lock_step is not None:
                    raise EncounterError(400, f"{interaction_type} requires lock_step=null.")
                payload = current_variant["payload"]
                if interaction_type == "chinese_quest_v1":
                    is_correct = _evaluate_chinese_quest_answer(payload, req.answer_payload)
                else:
                    val = _extract_answer_value(req.answer_payload, interaction_type, None)
                    is_correct = str(val) == str(payload["correct_option_id"])

            # Update variant_exposure outcome
            is_two_lock_l1 = (
                is_correct
                and interaction_type in TWO_LOCK_INTERACTION_TYPES
                and req.lock_step == 1
            )
            outcome_label = (
                "lock1_ok" if is_two_lock_l1 else ("correct" if is_correct else "wrong")
            )
            conn.execute(
                """
                UPDATE variant_exposure
                SET last_outcome = ?
                WHERE profile_id = ? AND pool_id = ? AND variant_id = ?;
                """,
                (outcome_label, profile_id, pool_id, req.variant_id),
            )

            if is_correct:
                if interaction_type in TWO_LOCK_INTERACTION_TYPES and req.lock_step == 1:
                    active_frame["lock1_passed"] = True
                    active_frame["current_lock_step"] = 2
                    l2_variant = copy.deepcopy(current_variant)
                    l2_payload = l2_variant.get("payload")
                    if isinstance(l2_payload, dict) and isinstance(
                        l2_payload.get("lock2_options"), list
                    ):
                        opt_rng = _seeded_rng(
                            f"{profile_id}|{req.variant_id}|{req.turn_seq}|{req.attempt_id}"
                        )
                        opts = list(l2_payload["lock2_options"])
                        opt_rng.shuffle(opts)
                        l2_payload["lock2_options"] = opts
                    next_variant_out = _format_variant_response(
                        l2_variant,
                        slot_id=str(slot["slot_id"]),
                        slot_kind=(
                            "diagnostic_recharge" if is_recharge else str(slot["slot_kind"])
                        ),
                        interaction_type=interaction_type,
                        scaffold_level=str(active_frame.get("scaffold_level", "L0")),
                        current_lock_step=2,
                        lock1_passed=True,
                    )
                elif is_recharge and recharge_frame is not None:
                    recharge_frame["questions_completed"] = (
                        int(recharge_frame.get("questions_completed", 0)) + 1
                    )
                    if recharge_frame["questions_completed"] < int(
                        recharge_frame.get("questions_target", 1)
                    ):
                        drawn = _draw_variant_from_pool(
                            conn,
                            pack,
                            profile_id=profile_id,
                            stage_id=stage.stage_id,
                            slot_id=str(slot["slot_id"]),
                            pool_id=str(recharge_frame["pool_id"]),
                            exclude_variant_id=recharge_frame.get("last_served_variant_id"),
                            shuffle_seed_extra=req.attempt_id,
                        )
                        recharge_frame["active_variant_id"] = drawn["variant_id"]
                        recharge_frame["last_served_variant_id"] = drawn["variant_id"]
                        recharge_frame["lock1_passed"] = False
                        recharge_frame["current_lock_step"] = 1
                        recharge_frame["consecutive_misses"] = 0
                        recharge_frame["scaffold_level"] = "L0"
                        next_variant_out = _format_variant_response(
                            drawn,
                            slot_id=str(slot["slot_id"]),
                            slot_kind="diagnostic_recharge",
                            interaction_type="two_lock_math_v1",
                            scaffold_level="L0",
                            current_lock_step=1,
                            lock1_passed=False,
                        )
                    else:
                        # Recharge subround complete: +1 recharge_charges, return to boss_frame
                        recharge_charges += 1
                        phase = "boss_frame"
                        recharge_frame = None
                        if recharge_charges >= 2:
                            boss_hp_current = max(
                                0, boss_hp_current - int(slot["boss_damage_weight"])
                            )
                            recharge_charges = 0
                            boss_frame["consecutive_misses"] = 0
                            boss_frame["scaffold_level"] = "L0"
                            stage_cleared = _advance_or_clear_boss_slot(independent=False)
                        else:
                            # Resume outer boss_frame (already queued with L2 scaffold)
                            resumed = _find_variant_in_pool(
                                pack, str(slot["pool_ref"]), str(boss_frame["active_variant_id"])
                            )
                            if resumed is None:
                                resumed = _draw_variant_from_pool(
                                    conn,
                                    pack,
                                    profile_id=profile_id,
                                    stage_id=stage.stage_id,
                                    slot_id=str(slot["slot_id"]),
                                    pool_id=str(slot["pool_ref"]),
                                    shuffle_seed_extra=req.attempt_id,
                                )
                                boss_frame["active_variant_id"] = resumed["variant_id"]
                                boss_frame["last_served_variant_id"] = resumed["variant_id"]
                            next_variant_out = _format_variant_response(
                                resumed,
                                slot_id=str(slot["slot_id"]),
                                slot_kind=str(slot["slot_kind"]),
                                interaction_type=str(slot["interaction_type"]),
                                scaffold_level=str(boss_frame["scaffold_level"]),
                                current_lock_step=boss_frame.get("current_lock_step"),
                                lock1_passed=bool(boss_frame.get("lock1_passed", False)),
                            )
                else:
                    # Outer boss_frame / drill / story_beat solved!
                    scaffold_used = str(boss_frame.get("scaffold_level", "L0"))
                    if slot["slot_kind"] == "boss_armor":
                        if scaffold_used == "L0":
                            boss_hp_current = max(
                                0, boss_hp_current - int(slot["boss_damage_weight"])
                            )
                            stage_cleared = _advance_or_clear_boss_slot(independent=True)
                        else:
                            # L2 / guided_completion on boss_frame awards +1 recharge_charges
                            recharge_charges += 1
                            if recharge_charges >= 2:
                                boss_hp_current = max(
                                    0, boss_hp_current - int(slot["boss_damage_weight"])
                                )
                                recharge_charges = 0
                                stage_cleared = _advance_or_clear_boss_slot(independent=False)
                            else:
                                # Draw another L2 question on current armor slot to earn 2nd charge
                                drawn = _draw_variant_from_pool(
                                    conn,
                                    pack,
                                    profile_id=profile_id,
                                    stage_id=stage.stage_id,
                                    slot_id=str(slot["slot_id"]),
                                    pool_id=str(slot["pool_ref"]),
                                    exclude_variant_id=req.variant_id,
                                    shuffle_seed_extra=req.attempt_id,
                                )
                                boss_frame["active_variant_id"] = drawn["variant_id"]
                                boss_frame["last_served_variant_id"] = drawn["variant_id"]
                                boss_frame["lock1_passed"] = False
                                boss_frame["current_lock_step"] = 1
                                boss_frame["consecutive_misses"] = 0
                                next_variant_out = _format_variant_response(
                                    drawn,
                                    slot_id=str(slot["slot_id"]),
                                    slot_kind=str(slot["slot_kind"]),
                                    interaction_type=str(slot["interaction_type"]),
                                    scaffold_level=scaffold_used,
                                    current_lock_step=1,
                                    lock1_passed=False,
                                )
                    else:
                        # S1-S4 drill / story_beat
                        is_indep = scaffold_used == "L0"
                        stage_cleared = _advance_or_clear_boss_slot(independent=is_indep)
            else:
                # Incorrect answer -> closure_spec + consecutive_misses + swap variant / recharge
                closure_spec = _build_closure_spec(current_variant, interaction_type)
                active_frame["consecutive_misses"] = (
                    int(active_frame.get("consecutive_misses", 0)) + 1
                )
                active_frame["last_failed_variant_id"] = req.variant_id
                misses = int(active_frame["consecutive_misses"])

                if is_recharge and recharge_frame is not None:
                    if misses >= 2:
                        recharge_frame["scaffold_level"] = "L2"
                    response_scaffold = str(recharge_frame["scaffold_level"])
                    drawn = _draw_variant_from_pool(
                        conn,
                        pack,
                        profile_id=profile_id,
                        stage_id=stage.stage_id,
                        slot_id=str(slot["slot_id"]),
                        pool_id=str(recharge_frame["pool_id"]),
                        exclude_variant_id=req.variant_id,
                        shuffle_seed_extra=req.attempt_id,
                    )
                    recharge_frame["active_variant_id"] = drawn["variant_id"]
                    recharge_frame["last_served_variant_id"] = drawn["variant_id"]
                    recharge_frame["lock1_passed"] = False
                    recharge_frame["current_lock_step"] = 1
                    next_variant_out = _format_variant_response(
                        drawn,
                        slot_id=str(slot["slot_id"]),
                        slot_kind="diagnostic_recharge",
                        interaction_type="two_lock_math_v1",
                        scaffold_level=response_scaffold,
                        current_lock_step=1,
                        lock1_passed=False,
                    )
                elif (
                    slot["slot_kind"] == "boss_armor"
                    and misses == 2
                    and slot.get("recharge_pool_ref")
                ):
                    # Enter RECHARGE_SUBROUND; preserve outer boss_frame with L2 queued
                    boss_frame["scaffold_level"] = "L2"
                    boss_frame["lock1_passed"] = False
                    boss_frame["current_lock_step"] = 1
                    outer_next = _draw_variant_from_pool(
                        conn,
                        pack,
                        profile_id=profile_id,
                        stage_id=stage.stage_id,
                        slot_id=str(slot["slot_id"]),
                        pool_id=str(slot["pool_ref"]),
                        exclude_variant_id=req.variant_id,
                        shuffle_seed_extra=f"{req.attempt_id}_outer",
                    )
                    boss_frame["active_variant_id"] = outer_next["variant_id"]
                    boss_frame["last_served_variant_id"] = outer_next["variant_id"]

                    recharge_pool_id = str(slot["recharge_pool_ref"])
                    r_drawn = _draw_variant_from_pool(
                        conn,
                        pack,
                        profile_id=profile_id,
                        stage_id=stage.stage_id,
                        slot_id=str(slot["slot_id"]),
                        pool_id=recharge_pool_id,
                        shuffle_seed_extra=req.attempt_id,
                    )
                    phase = "recharge_subround"
                    recharge_frame = {
                        "pool_id": recharge_pool_id,
                        "active_variant_id": r_drawn["variant_id"],
                        "current_lock_step": 1,
                        "lock1_passed": False,
                        "last_served_variant_id": r_drawn["variant_id"],
                        "last_failed_variant_id": None,
                        "consecutive_misses": 0,
                        "scaffold_level": "L0",
                        "questions_completed": 0,
                        "questions_target": 1,
                    }
                    response_scaffold = "L0"
                    next_variant_out = _format_variant_response(
                        r_drawn,
                        slot_id=str(slot["slot_id"]),
                        slot_kind="diagnostic_recharge",
                        interaction_type="two_lock_math_v1",
                        scaffold_level="L0",
                        current_lock_step=1,
                        lock1_passed=False,
                    )
                else:
                    if misses >= 5:
                        boss_frame["scaffold_level"] = "guided_completion"
                    elif misses >= 2:
                        boss_frame["scaffold_level"] = "L2"
                    response_scaffold = str(boss_frame["scaffold_level"])

                    drawn = _draw_variant_from_pool(
                        conn,
                        pack,
                        profile_id=profile_id,
                        stage_id=stage.stage_id,
                        slot_id=str(slot["slot_id"]),
                        pool_id=str(slot["pool_ref"]),
                        exclude_variant_id=req.variant_id,
                        shuffle_seed_extra=req.attempt_id,
                    )
                    boss_frame["active_variant_id"] = drawn["variant_id"]
                    boss_frame["last_served_variant_id"] = drawn["variant_id"]
                    boss_frame["lock1_passed"] = False
                    boss_frame["current_lock_step"] = (
                        1 if slot["interaction_type"] in TWO_LOCK_INTERACTION_TYPES else None
                    )
                    next_variant_out = _format_variant_response(
                        drawn,
                        slot_id=str(slot["slot_id"]),
                        slot_kind=str(slot["slot_kind"]),
                        interaction_type=str(slot["interaction_type"]),
                        scaffold_level=response_scaffold,
                        current_lock_step=boss_frame["current_lock_step"],
                        lock1_passed=False,
                    )

        if stage_cleared:
            total_slots = max(1, len(stage.slots))
            if stage.stage_track == "logic_challenge":
                slot_scores_map = boss_frame.get("slot_scores", {})
                indep_rate = max(
                    0.0,
                    min(1.0, sum(float(v) for v in slot_scores_map.values()) / total_slots),
                )
                stars = 3 if indep_rate >= 0.85 else (2 if indep_rate >= 0.50 else 1)
            elif stage.stage_track in {"english_quest", "chinese_quest"}:
                indep_count = len(boss_frame["independent_slot_ids"])
                indep_rate = max(0.0, min(1.0, indep_count / total_slots))
                stars = 3 if indep_rate >= 0.85 else (2 if indep_rate >= 0.50 else 1)
            else:
                indep_count = len(boss_frame["independent_slot_ids"])
                indep_rate = max(0.0, min(1.0, indep_count / total_slots))
                stars = 3 if indep_rate >= 0.90 else (2 if indep_rate >= 0.75 else 1)

            prev = conn.execute(
                "SELECT stars, independent_rate FROM stage_progress "
                "WHERE profile_id = ? AND stage_id = ?;",
                (profile_id, stage.stage_id),
            ).fetchone()
            best_stars = max(stars, int(prev["stars"])) if prev else stars
            best_rate = max(indep_rate, float(prev["independent_rate"])) if prev else indep_rate

            conn.execute(
                """
                INSERT INTO stage_progress (
                    profile_id, stage_id, status, stars, independent_rate, cleared_at, updated_at
                ) VALUES (?, ?, 'cleared', ?, ?, ?, ?)
                ON CONFLICT(profile_id, stage_id) DO UPDATE SET
                    status = 'cleared',
                    stars = ?,
                    independent_rate = ?,
                    cleared_at = COALESCE(stage_progress.cleared_at, excluded.cleared_at),
                    updated_at = excluded.updated_at;
                """,
                (
                    profile_id,
                    stage.stage_id,
                    best_stars,
                    best_rate,
                    now,
                    now,
                    best_stars,
                    best_rate,
                ),
            )

            # Unlock downstream stages whose prerequisite is this stage
            for candidate_stage in pack.curriculum.stages:
                if candidate_stage.unlock_after_stage_id == stage.stage_id:
                    conn.execute(
                        """
                        INSERT OR IGNORE INTO stage_progress (
                            profile_id, stage_id, status, stars,
                            independent_rate, cleared_at, updated_at
                        ) VALUES (?, ?, 'available', 0, 0.0, NULL, ?);
                        """,
                        (profile_id, candidate_stage.stage_id, now),
                    )
                    conn.execute(
                        """
                        UPDATE stage_progress
                        SET status = 'available', updated_at = ?
                        WHERE profile_id = ? AND stage_id = ? AND status = 'locked';
                        """,
                        (now, profile_id, candidate_stage.stage_id),
                    )

            # Unlock reward parts idempotently
            prof_row = conn.execute(
                "SELECT unlocked_parts_json FROM profiles WHERE profile_id = ?;",
                (profile_id,),
            ).fetchone()
            unlocked_list: list[str] = (
                json.loads(prof_row["unlocked_parts_json"]) if prof_row else []
            )
            for part_id in stage.reward_part_ids:
                if part_id not in unlocked_list:
                    unlocked_list.append(part_id)
                    newly_unlocked_parts.append(part_id)
            conn.execute(
                "UPDATE profiles SET unlocked_parts_json = ? WHERE profile_id = ?;",
                (json.dumps(unlocked_list), profile_id),
            )

            # Clear encounter checkpoint
            conn.execute(
                "DELETE FROM active_encounter_checkpoint WHERE profile_id = ?;",
                (profile_id,),
            )

            # Record daily mission progress, gift availability, and cumulative star milestones
            (
                daily_missions_out,
                newly_unlocked_star_parts_out,
                daily_gift_ready_out,
                unclaimed_gift_count_out,
                reward_days_completed_out,
            ) = reward_service.record_stage_clear_progress(
                conn,
                content_loader,
                profile_id,
                stage.stage_id,
                stars,
                now_ts=now,
            )
            for star_part_id in newly_unlocked_star_parts_out:
                if star_part_id not in newly_unlocked_parts:
                    newly_unlocked_parts.append(star_part_id)

            ui_phase = "REWARD_EQUIP"
            next_variant_out = None
        else:
            next_slot_type = stage.slots[int(boss_frame["slot_index"])].interaction_type
            next_schema_ver = (
                2 if next_slot_type in STATEFUL_PUZZLE_INTERACTION_TYPES else 1
            )
            conn.execute(
                """
                UPDATE active_encounter_checkpoint
                SET checkpoint_schema_version = ?,
                    phase = ?,
                    boss_hp_current = ?,
                    recharge_charges = ?,
                    boss_frame_json = ?,
                    recharge_frame_json = ?,
                    last_turn_seq = ?,
                    updated_at = ?
                WHERE profile_id = ?;
                """,
                (
                    next_schema_ver,
                    phase,
                    boss_hp_current,
                    recharge_charges,
                    json.dumps(boss_frame),
                    json.dumps(recharge_frame) if recharge_frame else None,
                    req.turn_seq,
                    now,
                    profile_id,
                ),
            )

        # Settle grace ONLY when current question/item completes (Lock 2, micro_comic, clear,
        # or stateful puzzle solved / milestone_reached).
        if interaction_type in STATEFUL_PUZZLE_INTERACTION_TYPES:
            question_finished = step_status_out in {"solved", "milestone_reached"}
        else:
            question_finished = is_correct and (
                interaction_type not in TWO_LOCK_INTERACTION_TYPES or req.lock_step == 2
            )
        ledger, _ = ensure_today_ledger(conn, profile_id, now)
        ledger_status_out: LedgerStatus | None = ledger["status"]
        rest_remaining_out = compute_rest_remaining_sec(ledger, now)

        if question_finished and ledger["status"] == "grace":
            settled_ledger, _ = settle_grace_or_cap(
                conn, profile_id, now_ts=now, backup_dir=None
            )
            ledger_status_out = settled_ledger["status"]
            rest_remaining_out = compute_rest_remaining_sec(settled_ledger, now)
            if settled_ledger["status"] in {"turn_cooldown", "single_rest", "daily_locked"}:
                ui_phase = "LOCKED"
                if settled_ledger["status"] == "daily_locked":
                    backup_local_date = str(settled_ledger["local_date"])

        response_obj = EncounterAttemptResponse(
            is_correct=is_correct,
            boss_hp_current=boss_hp_current,
            boss_hp_max=boss_hp_max,
            recharge_charges=recharge_charges,
            scaffold_level=response_scaffold,  # type: ignore[arg-type]
            closure_spec=closure_spec,
            next_variant=next_variant_out,
            stage_cleared=stage_cleared,
            newly_unlocked_parts=newly_unlocked_parts,
            ui_phase=ui_phase,
            stars=stars,
            ledger_status=ledger_status_out,
            rest_remaining_sec=rest_remaining_out,
            step_status=step_status_out,  # type: ignore[arg-type]
            board_state=board_state_out,
            board_step_seq=board_step_seq_out,
            client_sync_needed=False,
            violated_rule_id=violated_rule_id_out,
            conflict_targets=conflict_targets_out,
            rule_explanation_cue=rule_explanation_cue_out,
            rule_check_prompt=rule_check_prompt_out,
            hint_spec=hint_spec_out,
            board_solvable=board_solvable_out,
            daily_missions=daily_missions_out,
            newly_unlocked_star_parts=newly_unlocked_star_parts_out,
            daily_gift_ready=daily_gift_ready_out,
            unclaimed_gift_count=unclaimed_gift_count_out,
            reward_days_completed=reward_days_completed_out,
        )

        conn.execute(
            """
            INSERT OR IGNORE INTO attempt_receipts (
                attempt_id, session_id, profile_id, turn_seq, response_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?);
            """,
            (
                req.attempt_id,
                session_id,
                profile_id,
                req.turn_seq,
                response_obj.model_dump_json(),
                now,
            ),
        )

    if backup_local_date is not None:
        _maybe_backup_when_all_locked(conn, backup_local_date, backup_dir, now)

    return response_obj


def update_equipment(
    conn: sqlite3.Connection,
    content_loader: ContentLoader,
    *,
    session: dict[str, Any],
    target_profile_id: str,
    req: EquipmentUpdateRequest,
    now_ts: int | None = None,
) -> EquipmentUpdateResponse:
    """Validate IDOR, unlocked ownership, layer slot matching, and gear locker 60s window."""
    if str(session["profile_id"]) != target_profile_id:
        raise EncounterError(403, "Forbidden: cannot modify another profile's equipment.")

    if req.source == "gear_locker":
        assert_gear_locker_window_active(conn, target_profile_id, now_ts)

    row = conn.execute(
        "SELECT unlocked_parts_json, equipped_parts_json FROM profiles WHERE profile_id = ?;",
        (target_profile_id,),
    ).fetchone()
    if row is None:
        raise EncounterError(404, f"Profile '{target_profile_id}' not found.")

    unlocked = set(json.loads(row["unlocked_parts_json"]))
    existing_equipped: dict[str, str] = json.loads(row["equipped_parts_json"] or "{}")
    visible_parts = visible_avatar_parts(content_loader)

    validated: dict[LayerName, str] = {}
    for layer, part_id in req.equipped_parts.items():
        if part_id not in unlocked:
            raise EncounterError(
                403, f"Part '{part_id}' is not unlocked for '{target_profile_id}'."
            )
        part_spec = visible_parts.get(part_id)
        if part_spec is None:
            if part_id in content_loader.world.avatar_parts_by_id:
                raise EncounterError(
                    400, f"Avatar part '{part_id}' is not available in active content pack."
                )
            raise EncounterError(400, f"Unknown avatar part '{part_id}'.")
        if part_spec.layer != layer:
            raise EncounterError(
                400,
                f"Part '{part_id}' belongs to layer '{part_spec.layer}', not '{layer}'.",
            )
        validated[layer] = part_id

    persisted: dict[str, str] = dict(validated)
    for layer_key, existing_part_id in existing_equipped.items():
        if layer_key not in persisted and existing_part_id not in visible_parts:
            persisted[layer_key] = existing_part_id

    with transaction(conn):
        conn.execute(
            "UPDATE profiles SET equipped_parts_json = ? WHERE profile_id = ?;",
            (json.dumps(persisted), target_profile_id),
        )

    return EquipmentUpdateResponse(
        profile_id=target_profile_id,
        equipped_parts=validated,
    )
