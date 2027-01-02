"""Daily missions, silent weak-spot selection, non-duplicate gift claims, and star milestones."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import time
from typing import TYPE_CHECKING, Any

from app.db.connection import transaction
from app.schemas import (
    AvatarPartSpec,
    DailyGiftClaimResponse,
    DailyMissionItem,
    DailyMissionsSnapshot,
    MissionReasonCode,
    OutfitSaveRequest,
    OutfitSlot,
    ParentDailyMissionItem,
    ParentDailyMissionSummary,
    SecretBasePlacedItem,
    SecretBaseState,
    SecretBaseUpdateRequest,
    StageSpec,
)
from app.services.avatar_service import normalize_characters_map
from app.services.content_loader import DEFAULT_REWARDS_COPY, load_rewards_copy_from_dir
from app.services.quota_service import (
    assert_gear_locker_window_active,
    ensure_today_ledger,
    get_local_date_and_next_midnight,
)

if TYPE_CHECKING:
    from app.services.content_loader import ContentLoader

ALLOWED_SECRET_BASE_LAYERS: frozenset[str] = frozenset(
    {"pet_companion", "hand_prop", "chest_badge"}
)


class RewardError(Exception):
    """Domain outfit or secret-base validation error mapped to HTTP status codes."""

    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail

WISHLIST_PET_PART_IDS: tuple[str, ...] = (
    "pet_eagle",
    "pet_panda",
    "pet_sheep",
    "pet_polar_bear",
    "pet_penguin",
    "pet_taiwan_black_bear",
    "pet_reindeer",
)

def load_rewards_copy(content_loader: ContentLoader) -> dict[str, Any]:
    """Load world_registry/rewards_copy.json if present, falling back to built-in defaults."""
    return load_rewards_copy_from_dir(content_loader.settings.world_registry_dir)


def _visible_avatar_parts_map(content_loader: ContentLoader) -> dict[str, AvatarPartSpec]:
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


def _ensure_reward_meta(conn: sqlite3.Connection, profile_id: str) -> dict[str, Any]:
    conn.execute(
        """
        INSERT OR IGNORE INTO profile_reward_meta (
            profile_id, reward_days_completed, last_reward_date, unclaimed_gift_dates_json
        ) VALUES (?, 0, NULL, '[]');
        """,
        (profile_id,),
    )
    row = conn.execute(
        "SELECT * FROM profile_reward_meta WHERE profile_id = ?;",
        (profile_id,),
    ).fetchone()
    assert row is not None
    return dict(row)


def _parse_json_list(raw: str | None) -> list[str]:
    if not raw:
        return []
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, list):
            return [str(x) for x in parsed]
    except (ValueError, TypeError):
        pass
    return []


def get_reward_meta_summary(conn: sqlite3.Connection, profile_id: str) -> dict[str, Any]:
    """Read profile reward meta summary (initializing lazily if needed)."""
    with transaction(conn):
        meta = _ensure_reward_meta(conn, profile_id)
    unclaimed = _parse_json_list(meta.get("unclaimed_gift_dates_json"))
    return {
        "reward_days_completed": int(meta.get("reward_days_completed", 0) or 0),
        "last_reward_date": meta.get("last_reward_date"),
        "unclaimed_gift_dates": unclaimed,
        "unclaimed_gift_count": len(unclaimed),
    }


def _select_helper_review_stage(
    conn: sqlite3.Connection,
    content_loader: ContentLoader,
    profile_id: str,
    now: int,
) -> tuple[str | None, MissionReasonCode]:
    """Run the 4-tier silent weak-spot waterfall across active-pack unlocked/cleared stages."""
    pack = content_loader.active_pack
    if pack is None or not pack.curriculum.stages:
        return None, "track_variety"

    stages_sorted = sorted(pack.curriculum.stages, key=lambda s: s.order)
    stage_by_id: dict[str, StageSpec] = {s.stage_id: s for s in stages_sorted}

    prog_rows = conn.execute(
        "SELECT * FROM stage_progress WHERE profile_id = ?;",
        (profile_id,),
    ).fetchall()
    prog_map: dict[str, dict[str, Any]] = {str(r["stage_id"]): dict(r) for r in prog_rows}

    eligible_ids: set[str] = set()
    for stg in stages_sorted:
        row = prog_map.get(stg.stage_id)
        if row is not None:
            if row["status"] in {"available", "in_progress", "cleared"}:
                eligible_ids.add(stg.stage_id)
        else:
            if stg.unlock_after_stage_id is None:
                eligible_ids.add(stg.stage_id)
            else:
                prereq = prog_map.get(stg.unlock_after_stage_id)
                if prereq is not None and prereq["status"] == "cleared":
                    eligible_ids.add(stg.stage_id)

    if not eligible_ids:
        eligible_ids.add(stages_sorted[0].stage_id)

    # Tier 1: expression_puzzled in past 14 days (uppercase PUZZLED / DISCOURAGED)
    cutoff_ms = (now - 14 * 86400) * 1000
    expr_rows = conn.execute(
        """
        SELECT stage_id, COUNT(*) AS cnt
        FROM telemetry_events
        WHERE profile_id = ?
          AND event_type = 'expression_reaction'
          AND ts_ms >= ?
          AND stage_id IS NOT NULL
          AND json_extract(payload_json, '$.label') IN ('PUZZLED', 'DISCOURAGED')
        GROUP BY stage_id;
        """,
        (profile_id, cutoff_ms),
    ).fetchall()
    tier1_candidates: list[tuple[int, float, int, int, str]] = []
    for erow in expr_rows:
        sid = str(erow["stage_id"])
        if sid not in eligible_ids:
            continue
        p = prog_map.get(sid, {})
        tier1_candidates.append(
            (
                -int(erow["cnt"]),
                float(p.get("independent_rate", 0.0)),
                int(p.get("updated_at", 0)),
                stage_by_id[sid].order,
                sid,
            )
        )
    if tier1_candidates:
        tier1_candidates.sort()
        return tier1_candidates[0][4], "expression_puzzled"

    # Tier 2: low_mastery (cleared or in_progress with independent_rate < 0.75 or stars <= 1)
    tier2_candidates: list[tuple[float, int, int, int, str]] = []
    for sid in eligible_ids:
        p = prog_map.get(sid)
        if p is None or p["status"] not in {"cleared", "in_progress"}:
            continue
        indep = float(p["independent_rate"])
        stars = int(p["stars"])
        if indep < 0.75 or stars <= 1:
            tier2_candidates.append(
                (indep, stars, int(p["updated_at"]), stage_by_id[sid].order, sid)
            )
    if tier2_candidates:
        tier2_candidates.sort()
        return tier2_candidates[0][4], "low_mastery"

    # Tier 3: spaced_review (cleared > 5 days ago)
    spaced_cutoff = now - 5 * 86400
    tier3_candidates: list[tuple[int, int, str]] = []
    for sid in eligible_ids:
        p = prog_map.get(sid)
        if p is None or p["status"] != "cleared":
            continue
        updated_at = int(p["updated_at"])
        if updated_at < spaced_cutoff:
            tier3_candidates.append((updated_at, stage_by_id[sid].order, sid))
    if tier3_candidates:
        tier3_candidates.sort()
        return tier3_candidates[0][2], "spaced_review"

    # Tier 4: track_variety (different stage_track from most recent stage, or first available)
    recent_stage_id: str | None = None
    recent_updated = -1
    for sid, p in prog_map.items():
        if sid in stage_by_id and int(p.get("updated_at", 0)) >= recent_updated:
            recent_updated = int(p.get("updated_at", 0))
            recent_stage_id = sid

    if recent_stage_id is not None:
        recent_track = stage_by_id[recent_stage_id].stage_track
        variety_candidates = [
            stage_by_id[sid]
            for sid in eligible_ids
            if stage_by_id[sid].stage_track != recent_track
        ]
        if variety_candidates:
            variety_candidates.sort(
                key=lambda s: (
                    1 if prog_map.get(s.stage_id, {}).get("status") == "cleared" else 0,
                    s.order,
                )
            )
            return variety_candidates[0].stage_id, "track_variety"

    fallback_stages = sorted((stage_by_id[sid] for sid in eligible_ids), key=lambda s: s.order)
    return (fallback_stages[0].stage_id if fallback_stages else None), "track_variety"


def _parse_missions_storage(raw_json: str) -> tuple[list[dict[str, Any]], int, int]:
    """Decode missions_json supporting both dict wrapper and legacy list shape."""
    parsed = json.loads(raw_json)
    if isinstance(parsed, dict):
        items = list(parsed.get("missions", []))
        stars_today = int(parsed.get("stars_earned_today", 0) or 0)
        clears_today = int(parsed.get("clears_today", 0) or 0)
        return items, stars_today, clears_today
    if isinstance(parsed, list):
        stars_today = 0
        clears_today = 0
        for item in parsed:
            if isinstance(item, dict) and item.get("kind") == "earn_stars":
                stars_today = int(item.get("stars_earned_today", item.get("current_count", 0)) or 0)
                clears_today = int(item.get("clears_today", 0) or 0)
        return parsed, stars_today, clears_today
    return [], 0, 0


def _resolve_mission_copy(
    kind: str,
    stored_item: dict[str, Any],
    copy_dict: dict[str, Any] | None,
) -> tuple[str, str, str | None, dict[str, Any] | None]:
    """Resolve mission titles dynamically by kind from rewards_copy with stored fallback."""
    missions_copy = (copy_dict or DEFAULT_REWARDS_COPY).get("missions", {})
    kind_copy = missions_copy.get(kind) if isinstance(missions_copy, dict) else None
    kind_dict = kind_copy if isinstance(kind_copy, dict) else {}

    title_zh = str(stored_item.get("title_zh") or kind_dict.get("title_zh") or "")
    title_ivs = str(stored_item.get("title_ivs") or kind_dict.get("title_ivs") or title_zh)
    raw_en = kind_dict.get("title_en") or stored_item.get("title_en")
    title_en = str(raw_en) if raw_en else None
    raw_i18n = kind_dict.get("i18n") or stored_item.get("i18n")
    i18n = raw_i18n if isinstance(raw_i18n, dict) else None
    return title_zh, title_ivs, title_en, i18n


def _to_child_snapshot(
    row: dict[str, Any],
    *_extra: Any,
    copy_dict: dict[str, Any] | None = None,
    content_loader: ContentLoader | None = None,
) -> DailyMissionsSnapshot:
    resolved_copy = (
        copy_dict
        if copy_dict is not None
        else (load_rewards_copy(content_loader) if content_loader is not None else None)
    )
    items, _, _ = _parse_missions_storage(str(row["missions_json"]))
    child_items: list[DailyMissionItem] = []
    for m in items:
        kind = str(m["kind"])
        title_zh, title_ivs, title_en, i18n = _resolve_mission_copy(kind, m, resolved_copy)
        child_items.append(
            DailyMissionItem(
                mission_id=str(m["mission_id"]),
                kind=m["kind"],
                title_zh=title_zh,
                title_ivs=title_ivs,
                title_en=title_en,
                target_count=int(m["target_count"]),
                current_count=int(m["current_count"]),
                completed=bool(m["completed"]),
                target_stage_id=m.get("target_stage_id"),
                i18n=i18n,
            )
        )
    return DailyMissionsSnapshot(
        local_date=str(row["local_date"]),
        missions=child_items,
        completed_count=int(row["completed_count"]),
        gift_earned=bool(int(row["gift_earned"])),
        gift_claimed=row.get("gift_claimed_at") is not None,
    )


def _ensure_daily_missions_row(
    conn: sqlite3.Connection,
    content_loader: ContentLoader,
    profile_id: str,
    now: int,
) -> dict[str, Any]:
    _, cfg = ensure_today_ledger(conn, profile_id, now)
    local_date, _ = get_local_date_and_next_midnight(cfg["timezone"], now)

    row = conn.execute(
        "SELECT * FROM daily_missions WHERE profile_id = ? AND local_date = ?;",
        (profile_id, local_date),
    ).fetchone()
    if row is not None:
        return dict(row)

    copy_dict = load_rewards_copy(content_loader)
    missions_copy = copy_dict.get("missions", {})
    m1_copy = missions_copy.get("explore_new", DEFAULT_REWARDS_COPY["missions"]["explore_new"])
    m2_copy = missions_copy.get(
        "animal_helper_review", DEFAULT_REWARDS_COPY["missions"]["animal_helper_review"]
    )
    m3_copy = missions_copy.get("earn_stars", DEFAULT_REWARDS_COPY["missions"]["earn_stars"])

    helper_stage_id, reason_code = _select_helper_review_stage(
        conn, content_loader, profile_id, now
    )

    missions_list: list[dict[str, Any]] = [
        {
            "mission_id": "explore_new",
            "kind": "explore_new",
            "title_zh": str(m1_copy.get("title_zh", "今天完成一關冒險")),
            "title_ivs": str(m1_copy.get("title_ivs", "今天完成一關冒險")),
            "target_count": 1,
            "current_count": 0,
            "completed": False,
            "target_stage_id": None,
        },
        {
            "mission_id": "animal_helper_review",
            "kind": "animal_helper_review",
            "title_zh": str(m2_copy.get("title_zh", "小動物需要你幫忙再巡邏一次")),
            "title_ivs": str(m2_copy.get("title_ivs", "小動物需要你幫忙再巡邏一次")),
            "target_count": 1,
            "current_count": 0,
            "completed": False,
            "target_stage_id": helper_stage_id,
            "reason_code": reason_code,
        },
        {
            "mission_id": "earn_stars",
            "kind": "earn_stars",
            "title_zh": str(m3_copy.get("title_zh", "收集閃亮星星或完成兩關")),
            "title_ivs": str(m3_copy.get("title_ivs", "收集閃亮星星或完成兩關")),
            "target_count": 3,
            "current_count": 0,
            "completed": False,
            "target_stage_id": None,
            "stars_earned_today": 0,
            "clears_today": 0,
        },
    ]

    storage_obj = {
        "missions": missions_list,
        "stars_earned_today": 0,
        "clears_today": 0,
    }
    conn.execute(
        """
        INSERT OR IGNORE INTO daily_missions (
            profile_id, local_date, missions_json, completed_count,
            gift_earned, gift_claimed_at, gift_part_id, created_at, updated_at
        ) VALUES (?, ?, ?, 0, 0, NULL, NULL, ?, ?);
        """,
        (profile_id, local_date, json.dumps(storage_obj, ensure_ascii=False), now, now),
    )
    _ensure_reward_meta(conn, profile_id)
    row = conn.execute(
        "SELECT * FROM daily_missions WHERE profile_id = ? AND local_date = ?;",
        (profile_id, local_date),
    ).fetchone()
    assert row is not None
    return dict(row)


def ensure_daily_missions(
    conn: sqlite3.Connection,
    content_loader: ContentLoader,
    profile_id: str,
    now_ts: int | None = None,
) -> DailyMissionsSnapshot:
    """Lazily create or load today's deterministic 3 daily missions for profile_id."""
    now = int(now_ts if now_ts is not None else time.time())
    with transaction(conn):
        row = _ensure_daily_missions_row(conn, content_loader, profile_id, now)
    return _to_child_snapshot(row, copy_dict=load_rewards_copy(content_loader))


def sync_star_milestones(
    conn: sqlite3.Connection,
    content_loader: ContentLoader,
    profile_id: str,
) -> tuple[int, list[str]]:
    """Idempotently unlock all visible star_milestone parts whose star_cost <= total_stars."""
    with transaction(conn):
        total_row = conn.execute(
            "SELECT COALESCE(SUM(stars), 0) AS total_stars "
            "FROM stage_progress WHERE profile_id = ?;",
            (profile_id,),
        ).fetchone()
        total_stars = int(total_row["total_stars"]) if total_row else 0

        prof_row = conn.execute(
            "SELECT unlocked_parts_json FROM profiles WHERE profile_id = ?;",
            (profile_id,),
        ).fetchone()
        if prof_row is None:
            return total_stars, []

        unlocked_list = _parse_json_list(prof_row["unlocked_parts_json"])
        unlocked_set = set(unlocked_list)
        visible_parts = _visible_avatar_parts_map(content_loader)

        eligible = sorted(
            (
                spec
                for spec in visible_parts.values()
                if spec.unlock_source == "star_milestone"
                and spec.star_cost is not None
                and spec.star_cost <= total_stars
            ),
            key=lambda s: (int(s.star_cost or 0), s.part_id),
        )

        newly_unlocked: list[str] = []
        for spec in eligible:
            if spec.part_id not in unlocked_set:
                unlocked_list.append(spec.part_id)
                unlocked_set.add(spec.part_id)
                newly_unlocked.append(spec.part_id)

        if newly_unlocked:
            conn.execute(
                "UPDATE profiles SET unlocked_parts_json = ? WHERE profile_id = ?;",
                (json.dumps(unlocked_list), profile_id),
            )

    return total_stars, newly_unlocked


def record_stage_clear_progress(
    conn: sqlite3.Connection,
    content_loader: ContentLoader,
    profile_id: str,
    stage_id: str,
    stars_this_clear: int,
    now_ts: int | None = None,
) -> tuple[DailyMissionsSnapshot, list[str], bool, int, int]:
    """Update daily missions, gift readiness, reward_days_completed, and star milestones."""
    now = int(now_ts if now_ts is not None else time.time())
    with transaction(conn):
        row = _ensure_daily_missions_row(conn, content_loader, profile_id, now)
        local_date = str(row["local_date"])
        items, stars_today, clears_today = _parse_missions_storage(str(row["missions_json"]))

        stars_today += max(0, int(stars_this_clear))
        clears_today += 1

        for item in items:
            kind = item.get("kind")
            if kind == "explore_new":
                item["current_count"] = 1
                item["completed"] = True
            elif kind == "animal_helper_review":
                target_sid = item.get("target_stage_id")
                if target_sid is None or str(target_sid) == stage_id:
                    item["current_count"] = 1
                    item["completed"] = True
            elif kind == "earn_stars":
                done = stars_today >= 3 or clears_today >= 2
                item["stars_earned_today"] = stars_today
                item["clears_today"] = clears_today
                item["completed"] = done
                item["current_count"] = 3 if done else min(3, stars_today)

        completed_count = sum(1 for item in items if bool(item.get("completed")))
        gift_earned = int(row["gift_earned"])

        meta = _ensure_reward_meta(conn, profile_id)
        unclaimed_dates = _parse_json_list(meta.get("unclaimed_gift_dates_json"))
        reward_days_completed = int(meta.get("reward_days_completed", 0) or 0)
        last_reward_date = meta.get("last_reward_date")

        if completed_count >= 3 and gift_earned == 0:
            gift_earned = 1
            if local_date not in unclaimed_dates:
                unclaimed_dates.append(local_date)
            if last_reward_date != local_date:
                reward_days_completed += 1
                last_reward_date = local_date
            conn.execute(
                """
                UPDATE profile_reward_meta
                SET reward_days_completed = ?,
                    last_reward_date = ?,
                    unclaimed_gift_dates_json = ?
                WHERE profile_id = ?;
                """,
                (
                    reward_days_completed,
                    last_reward_date,
                    json.dumps(unclaimed_dates),
                    profile_id,
                ),
            )

        storage_obj = {
            "missions": items,
            "stars_earned_today": stars_today,
            "clears_today": clears_today,
        }
        conn.execute(
            """
            UPDATE daily_missions
            SET missions_json = ?,
                completed_count = ?,
                gift_earned = ?,
                updated_at = ?
            WHERE profile_id = ? AND local_date = ?;
            """,
            (
                json.dumps(storage_obj, ensure_ascii=False),
                completed_count,
                gift_earned,
                now,
                profile_id,
                local_date,
            ),
        )

        _, newly_unlocked_star_parts = sync_star_milestones(conn, content_loader, profile_id)
        updated_row = conn.execute(
            "SELECT * FROM daily_missions WHERE profile_id = ? AND local_date = ?;",
            (profile_id, local_date),
        ).fetchone()
        assert updated_row is not None

    unclaimed_count = len(unclaimed_dates)
    daily_gift_ready = unclaimed_count > 0
    return (
        _to_child_snapshot(dict(updated_row), copy_dict=load_rewards_copy(content_loader)),
        newly_unlocked_star_parts,
        daily_gift_ready,
        unclaimed_count,
        reward_days_completed,
    )


def claim_daily_gift(
    conn: sqlite3.Connection,
    content_loader: ContentLoader,
    profile_id: str,
    now_ts: int | None = None,
) -> DailyGiftClaimResponse:
    """Idempotently claim the oldest unclaimed daily gift for profile_id."""
    now = int(now_ts if now_ts is not None else time.time())
    with transaction(conn):
        meta = _ensure_reward_meta(conn, profile_id)
        unclaimed_dates = _parse_json_list(meta.get("unclaimed_gift_dates_json"))
        reward_days_completed = int(meta.get("reward_days_completed", 0) or 0)

        prof_row = conn.execute(
            "SELECT unlocked_parts_json FROM profiles WHERE profile_id = ?;",
            (profile_id,),
        ).fetchone()
        unlocked_list = _parse_json_list(
            prof_row["unlocked_parts_json"] if prof_row is not None else "[]"
        )
        unlocked_set = set(unlocked_list)

        if not unclaimed_dates:
            return DailyGiftClaimResponse(
                claimed_part_id=None,
                claimed_date=None,
                already_claimed=True,
                already_collected_all=False,
                remaining_unclaimed_gifts=0,
                unlocked_parts=unlocked_list,
                reward_days_completed=reward_days_completed,
            )

        claim_date = unclaimed_dates.pop(0)
        claimed_row = conn.execute(
            "SELECT COUNT(*) AS cnt FROM daily_missions "
            "WHERE profile_id = ? AND gift_claimed_at IS NOT NULL;",
            (profile_id,),
        ).fetchone()
        claim_number = 1 + (int(claimed_row["cnt"]) if claimed_row else 0)

        visible_parts = _visible_avatar_parts_map(content_loader)
        unowned_daily = sorted(
            (
                spec
                for spec in visible_parts.values()
                if spec.unlock_source == "daily_gift" and spec.part_id not in unlocked_set
            ),
            key=lambda s: s.part_id,
        )
        unowned_wishlist = [
            spec for spec in unowned_daily if spec.part_id in WISHLIST_PET_PART_IDS
        ]
        unowned_star = sorted(
            (
                spec
                for spec in visible_parts.values()
                if spec.unlock_source == "star_milestone" and spec.part_id not in unlocked_set
            ),
            key=lambda s: s.part_id,
        )

        if claim_number % 2 == 1 and unowned_wishlist:
            pool = unowned_wishlist
        elif unowned_daily:
            pool = unowned_daily
        elif unowned_star:
            pool = unowned_star
        else:
            pool = []

        claimed_part_id: str | None = None
        already_collected_all = False
        if pool:
            digest = hashlib.sha256(f"{profile_id}:{claim_date}".encode()).digest()
            idx = int.from_bytes(digest, "big") % len(pool)
            claimed_part_id = pool[idx].part_id
            unlocked_list.append(claimed_part_id)
            conn.execute(
                "UPDATE profiles SET unlocked_parts_json = ? WHERE profile_id = ?;",
                (json.dumps(unlocked_list), profile_id),
            )
        else:
            already_collected_all = True

        conn.execute(
            "UPDATE profile_reward_meta SET unclaimed_gift_dates_json = ? WHERE profile_id = ?;",
            (json.dumps(unclaimed_dates), profile_id),
        )
        conn.execute(
            """
            UPDATE daily_missions
            SET gift_claimed_at = ?,
                gift_part_id = ?,
                updated_at = ?
            WHERE profile_id = ? AND local_date = ?;
            """,
            (now, claimed_part_id, now, profile_id, claim_date),
        )

    return DailyGiftClaimResponse(
        claimed_part_id=claimed_part_id,
        claimed_date=claim_date,
        already_claimed=False,
        already_collected_all=already_collected_all,
        remaining_unclaimed_gifts=len(unclaimed_dates),
        unlocked_parts=unlocked_list,
        reward_days_completed=reward_days_completed,
    )


def build_parent_mission_summary(
    conn: sqlite3.Connection,
    content_loader: ContentLoader,
    profile_id: str,
    now_ts: int | None = None,
) -> ParentDailyMissionSummary:
    """Build parent-only daily mission summary including Mission 2 reason_code."""
    now = int(now_ts if now_ts is not None else time.time())
    with transaction(conn):
        row = _ensure_daily_missions_row(conn, content_loader, profile_id, now)
        meta = _ensure_reward_meta(conn, profile_id)

    copy_dict = load_rewards_copy(content_loader)
    items, _, _ = _parse_missions_storage(str(row["missions_json"]))
    parent_items: list[ParentDailyMissionItem] = []
    for m in items:
        kind = str(m["kind"])
        title_zh, _, title_en, i18n = _resolve_mission_copy(kind, m, copy_dict)
        parent_items.append(
            ParentDailyMissionItem(
                mission_id=str(m["mission_id"]),
                kind=m["kind"],
                title_zh=title_zh,
                title_en=title_en,
                target_count=int(m["target_count"]),
                current_count=int(m["current_count"]),
                completed=bool(m["completed"]),
                target_stage_id=m.get("target_stage_id"),
                reason_code=m.get("reason_code"),
                i18n=i18n,
            )
        )
    unclaimed = _parse_json_list(meta.get("unclaimed_gift_dates_json"))
    return ParentDailyMissionSummary(
        local_date=str(row["local_date"]),
        missions=parent_items,
        completed_count=int(row["completed_count"]),
        gift_earned=bool(int(row["gift_earned"])),
        gift_claimed=row.get("gift_claimed_at") is not None,
        reward_days_completed=int(meta.get("reward_days_completed", 0) or 0),
        unclaimed_gift_count=len(unclaimed),
    )


def get_profile_outfits(
    conn: sqlite3.Connection,
    content_loader: ContentLoader,
    profile_id: str,
) -> list[OutfitSlot]:
    """Return saved favorite outfits (slots 1..3) for profile_id."""
    _ = content_loader
    rows = conn.execute(
        """
        SELECT slot_index, label, partner_id, equipped_parts_json, updated_at
        FROM profile_outfits
        WHERE profile_id = ?
        ORDER BY slot_index ASC;
        """,
        (profile_id,),
    ).fetchall()
    outfits: list[OutfitSlot] = []
    for row in rows:
        try:
            raw_equipped = json.loads(row["equipped_parts_json"] or "{}")
            equipped = (
                {str(k): str(v) for k, v in raw_equipped.items()}
                if isinstance(raw_equipped, dict)
                else {}
            )
        except (ValueError, TypeError):
            equipped = {}
        outfits.append(
            OutfitSlot(
                slot_index=int(row["slot_index"]),
                label=str(row["label"]),
                partner_id=str(row["partner_id"]),
                equipped_parts=equipped,
                updated_at=int(row["updated_at"]),
            )
        )
    return outfits


def save_profile_outfit(
    conn: sqlite3.Connection,
    content_loader: ContentLoader,
    *,
    session: dict[str, Any],
    target_profile_id: str,
    slot_index: int,
    req: OutfitSaveRequest,
    now_ts: int | None = None,
) -> OutfitSlot:
    """Validate IDOR, locker window, partner, ownership, and save a favorite outfit slot."""
    if str(session["profile_id"]) != target_profile_id:
        raise RewardError(403, "Forbidden: cannot modify another profile's outfits.")

    if slot_index < 1 or slot_index > 3:
        raise RewardError(400, "Outfit slot_index must be between 1 and 3.")

    if req.source == "gear_locker":
        assert_gear_locker_window_active(conn, target_profile_id, now_ts)

    prof_row = conn.execute(
        "SELECT unlocked_parts_json FROM profiles WHERE profile_id = ?;",
        (target_profile_id,),
    ).fetchone()
    if prof_row is None:
        raise RewardError(404, f"Profile '{target_profile_id}' not found.")

    valid_partner_ids = set(normalize_characters_map(content_loader.world.characters).keys())
    if req.partner_id not in valid_partner_ids:
        raise RewardError(400, f"Unknown partner_id '{req.partner_id}'.")

    unlocked = set(_parse_json_list(prof_row["unlocked_parts_json"]))
    visible_parts = _visible_avatar_parts_map(content_loader)

    validated_equipped: dict[str, str] = {}
    for layer, part_id in req.equipped_parts.items():
        if part_id not in unlocked:
            raise RewardError(
                403, f"Part '{part_id}' is not unlocked for '{target_profile_id}'."
            )
        part_spec = visible_parts.get(part_id)
        if part_spec is None:
            if part_id in content_loader.world.avatar_parts_by_id:
                raise RewardError(
                    400, f"Avatar part '{part_id}' is not available in active content pack."
                )
            raise RewardError(400, f"Unknown avatar part '{part_id}'.")
        if part_spec.layer != layer:
            raise RewardError(
                400,
                f"Part '{part_id}' belongs to layer '{part_spec.layer}', not '{layer}'.",
            )
        validated_equipped[layer] = part_id

    now = int(now_ts if now_ts is not None else time.time())
    clean_label = req.label.strip()
    if not clean_label:
        raise RewardError(400, "Outfit label must not be empty.")

    with transaction(conn):
        conn.execute(
            """
            INSERT INTO profile_outfits (
                profile_id, slot_index, label, partner_id, equipped_parts_json, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(profile_id, slot_index) DO UPDATE SET
                label = excluded.label,
                partner_id = excluded.partner_id,
                equipped_parts_json = excluded.equipped_parts_json,
                updated_at = excluded.updated_at;
            """,
            (
                target_profile_id,
                slot_index,
                clean_label,
                req.partner_id,
                json.dumps(validated_equipped),
                now,
            ),
        )

    return OutfitSlot(
        slot_index=slot_index,
        label=clean_label,
        partner_id=req.partner_id,
        equipped_parts=validated_equipped,
        updated_at=now,
    )


def get_secret_base(
    conn: sqlite3.Connection,
    content_loader: ContentLoader,
    profile_id: str,
) -> SecretBaseState:
    """Return persisted Secret Base photo scene state for profile_id."""
    _ = content_loader
    row = conn.execute(
        """
        SELECT scene_bg_part_id, placed_items_json, updated_at
        FROM profile_secret_base
        WHERE profile_id = ?;
        """,
        (profile_id,),
    ).fetchone()
    if row is None:
        return SecretBaseState(scene_bg_part_id=None, placed_items=[], updated_at=0)

    placed: list[SecretBasePlacedItem] = []
    try:
        raw_items = json.loads(row["placed_items_json"] or "[]")
        if isinstance(raw_items, list):
            for item in raw_items:
                if isinstance(item, dict):
                    placed.append(SecretBasePlacedItem.model_validate(item))
    except (ValueError, TypeError):
        placed = []

    return SecretBaseState(
        scene_bg_part_id=row["scene_bg_part_id"],
        placed_items=placed,
        updated_at=int(row["updated_at"]),
    )


def save_secret_base(
    conn: sqlite3.Connection,
    content_loader: ContentLoader,
    *,
    session: dict[str, Any],
    target_profile_id: str,
    req: SecretBaseUpdateRequest,
    now_ts: int | None = None,
) -> SecretBaseState:
    """Validate IDOR, locker window, scene_bg, slot bounds, uniqueness, and allowed layers."""
    if str(session["profile_id"]) != target_profile_id:
        raise RewardError(403, "Forbidden: cannot modify another profile's secret base.")

    assert_gear_locker_window_active(conn, target_profile_id, now_ts)

    prof_row = conn.execute(
        "SELECT unlocked_parts_json FROM profiles WHERE profile_id = ?;",
        (target_profile_id,),
    ).fetchone()
    if prof_row is None:
        raise RewardError(404, f"Profile '{target_profile_id}' not found.")

    unlocked = set(_parse_json_list(prof_row["unlocked_parts_json"]))
    visible_parts = _visible_avatar_parts_map(content_loader)

    scene_bg_id = req.scene_bg_part_id
    if scene_bg_id is not None:
        if scene_bg_id not in unlocked:
            raise RewardError(
                403, f"Part '{scene_bg_id}' is not unlocked for '{target_profile_id}'."
            )
        bg_spec = visible_parts.get(scene_bg_id)
        if bg_spec is None:
            if scene_bg_id in content_loader.world.avatar_parts_by_id:
                raise RewardError(
                    400, f"Avatar part '{scene_bg_id}' is not available in active content pack."
                )
            raise RewardError(400, f"Unknown avatar part '{scene_bg_id}'.")
        if bg_spec.layer != "scene_bg":
            raise RewardError(
                400,
                f"Part '{scene_bg_id}' belongs to layer '{bg_spec.layer}', not 'scene_bg'.",
            )

    if len(req.placed_items) > 5:
        raise RewardError(400, "Secret base supports at most 5 placed items.")

    seen_parts: set[str] = set()
    seen_slots: set[int] = set()
    validated_items: list[SecretBasePlacedItem] = []

    for item in req.placed_items:
        if item.slot_index < 0 or item.slot_index > 4:
            raise RewardError(400, f"Secret base slot_index {item.slot_index} must be in 0..4.")
        if item.part_id in seen_parts:
            raise RewardError(400, f"Duplicate part_id '{item.part_id}' in secret base.")
        if item.slot_index in seen_slots:
            raise RewardError(400, f"Duplicate slot_index {item.slot_index} in secret base.")
        seen_parts.add(item.part_id)
        seen_slots.add(item.slot_index)

        if item.part_id not in unlocked:
            raise RewardError(
                403, f"Part '{item.part_id}' is not unlocked for '{target_profile_id}'."
            )
        part_spec = visible_parts.get(item.part_id)
        if part_spec is None:
            if item.part_id in content_loader.world.avatar_parts_by_id:
                raise RewardError(
                    400,
                    f"Avatar part '{item.part_id}' is not available in active content pack.",
                )
            raise RewardError(400, f"Unknown avatar part '{item.part_id}'.")
        if part_spec.layer not in ALLOWED_SECRET_BASE_LAYERS:
            raise RewardError(
                400,
                f"Layer '{part_spec.layer}' is not allowed in secret base slots.",
            )
        validated_items.append(item)

    now = int(now_ts if now_ts is not None else time.time())
    placed_payload = [item.model_dump() for item in validated_items]

    with transaction(conn):
        conn.execute(
            """
            INSERT INTO profile_secret_base (
                profile_id, scene_bg_part_id, placed_items_json, updated_at
            ) VALUES (?, ?, ?, ?)
            ON CONFLICT(profile_id) DO UPDATE SET
                scene_bg_part_id = excluded.scene_bg_part_id,
                placed_items_json = excluded.placed_items_json,
                updated_at = excluded.updated_at;
            """,
            (
                target_profile_id,
                scene_bg_id,
                json.dumps(placed_payload),
                now,
            ),
        )

    return SecretBaseState(
        scene_bg_part_id=scene_bg_id,
        placed_items=validated_items,
        updated_at=now,
    )
