# Cute Paper-Doll Overhaul, Daily Surprise Rewards & SFX (Milestone 1 — V2.0.0) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Transform Meow Quest's paper doll into an adorable 10-layer storybook Q-version character with plush wish-list animal companions, redesigned cohesive gear SVGs, tabbed silhouette collection album, independent Web Audio SFX, cumulative star milestones (with login retroactive sync), and a daily 3-mission board that silently wraps gentle review stages into non-duplicate surprise gift boxes.

**Architecture:** Additive SQLite WAL migration (`005_learning_cute_rewards.sql`) backs a focused `app/services/reward_service.py` module invoked atomically from `encounter_service.py` (stage clear) and `sessions.py` (session start & gift claim). Assets use a hybrid architecture: plush watercolor-storybook WebP-in-SVG for `red_panda` and the 7 wish-list `pet_companion` sprites, plus upgraded warm-brown `#4A3528`/`#5C4033` storybook SVG archetypes across all 182+ wearable gear layers and 2 new stdlib-synthesized WAV SFX cues played on an independent Web Audio `GainNode`. Frontend ES Modules (`paper_doll_svg.js`, `gear_locker.js`, `ui_workspace.js`, `media_controller.js`, `parent_dashboard.js`) match Stitch screens `0d1196900fc047938ef640794e5f07b8` and `d1a860bddc0a493db5b3c5b3febae1a7` while preserving the 60s ADHD locker cap.

**Tech Stack:** Python 3.12 (`.venv`), FastAPI, Pydantic v2, SQLite WAL, Pillow (already in `.venv`), pure stdlib (`wave`/`math`/`struct`), zero-build ES Modules, inline SVG/CSS, Web Audio API, pytest, Playwright.

**Spec:** `docs/superpowers/specs/2027-01-02-cute-paper-doll-rewards-design.md`

## Global Constraints

- 100% local/offline runtime; zero external APIs or runtime AI image generation; zero new dependencies without owner approval.
- Pure zero-build native ES Modules (`web/js/`) and inline SVG/CSS (`web/styles/`); honor `@media (prefers-reduced-motion: reduce)`.
- Preserve `DESIGN.md` ("The Sunny Treehouse Picture Book") tokens, zero clinical gray, minimum `64×64px` pure-tap targets with `>= 16px` gaps.
- SQLite WAL additive schema migration (`005_learning_cute_rewards.sql`); works across dynamic multi-child profiles (`V1.7.0`, zero hardcoded `twin_a`/`twin_b`).
- All new Chinese display strings (`avatar_parts.json` `name_ivs` and `world_registry/rewards_copy.json`) must contain pure Hanzi in `*_ivs` fields (no ASCII/symbols/Bopomofo), support `body[data-zhuyin="off"]`, and pass `tools/compile_bpmf_font.py` strict checks.
- Strict IDOR check (`session.profile_id == target_profile_id`) on every mutation endpoint.
- SFX playback MUST use an independent Web Audio `AudioBufferSourceNode -> GainNode -> destination` and NEVER interrupt `MediaController._activeSource` (English or `cmn-TW` voice cues).
- Never expose negative/clinical labels (`錯題`, `弱項`, `補救`, `表情分析`, `困惑`) in child UI; never add sibling rankings or missed-day streak penalties.
- Never mutate `data/`, `world_registry/local/`, or `content_packs/active_pack.json` during implementation or tests; hand off the exact `tools.build_pack --version v2.0.0` command at the end.
- **Privacy & Git Rules:** Zero personal family cat names or photos in any git-tracked file. Do NOT run `git commit`, `git push`, or history rewrites without explicit user instruction in the current message. Use `.venv/bin/python` and `.venv/bin/pytest`.

## Review Focus

1. **Mission 3 stars on replay:** Replaying a previously 3-starred stage for Mission 2 (`animal_helper_review`) must still increment `stars_earned_today` by the clear's `stars` for Mission 3 (never compute `best_stars - prev_stars == 0`). Pinned in Task 3 `test_replay_3star_stage_counts_toward_mission3`.
2. **Gift earned during `grace` handoff:** Completing Mission 3 on a `grace` final question triggers immediate `LOCKED` transition; the earned gift date must persist in `profile_reward_meta.unclaimed_gift_dates_json` and remain claimable on a later session/day. Pinned in Task 3 `test_gift_persists_across_grace_lock_and_next_day`.
3. **Retroactive star milestones on login:** Existing profiles upgrading with high cumulative `stage_progress.stars` must retroactively unlock eligible `star_milestone` parts idempotently on `POST /api/v1/sessions/start` without duplicates or re-triggering on next login. Pinned in Task 3 `test_sync_star_milestones_retroactive_idempotent` and Task 4 `test_session_start_retroactive_star_unlocks`.
4. **Exhausted gift pool & idempotency:** Claiming a daily gift box when ALL `daily_gift` (and `star_milestone`) parts are already owned must return `already_collected_all=True` with HTTP 200 (never 500 or `IndexError`), and duplicate claims for the same date must be idempotent. Pinned in Task 3 `test_claim_daily_gift_exhausted_pool_and_idempotent`.
5. **Non-interrupting SFX & IVS purity:** Calling `playSfx()` during an active English or `cmn-TW` voice cue must NEVER call `stopCurrentCue()` or touch `_activeSource`, and every new `*_ivs` string in `avatar_parts.json` and `rewards_copy.json` must pass strict Hanzi-only checks in `compile_bpmf_font.py`. Pinned in Task 2 `test_rewards_copy_and_parts_ivs_strict` and Task 5 `test_sfx_does_not_interrupt_voice` (plus Playwright verification in Task 7).

## File Structure

| File | Responsibility |
|---|---|
| `app/db/migrations/005_learning_cute_rewards.sql` | Additive tables: `daily_missions`, `profile_reward_meta`, `profile_outfits`, `profile_secret_base` |
| `app/schemas.py` | Extend `LayerName`, `AvatarPartSpec`, `EquipmentUpdateRequest`, `SessionStartResponse`, `EncounterAttemptResponse`; add reward/mission/gift models |
| `app/services/reward_service.py` | New focused service: daily missions, silent weak-spot waterfall, star milestones, non-duplicate gift claim, parent summary |
| `app/services/encounter_service.py` | Update `visible_avatar_parts()`, stage-clear reward hook, and `update_equipment()` accepting `source="daily_gift"` |
| `app/routes/sessions.py` | Filter `world_manifest.avatar_parts` via `visible_avatar_parts()`, call `sync_star_milestones()`, add `POST /{session_id}/daily-gift/claim` |
| `app/routes/parent.py` | Add `sfx_enabled` setting (`parent_settings`) and attach parent-only daily mission summary + `reason_code` in `/api/v1/parent/overview` |
| `app/services/telemetry_service.py` | Extend `TwinDiagnostics` with optional `daily_missions_summary` |
| `world_registry/avatar_parts.json` | Add ~38 new cute reward items across `pet_companion`, `headgear`, `hand_prop`, `scene_bg`, `chest_badge`, `cape_back` |
| `world_registry/rewards_copy.json` | Pure-Hanzi + IVS copy registry for daily missions, gift unbox, and unlock hints |
| `world_registry/sfx.json` | Register `sfx_equip_pop` and `sfx_gift_open` |
| `tools/generate_placeholder_assets.py` | Upgrade 182 existing gear parts to 8–10 storybook archetypes per layer; generate new layer SVGs & 2 stdlib WAV chimes |
| `tools/expand_and_validate.py` | Support `unlock_source` / `star_cost` validation and verify every part SVG exists on disk |
| `tools/compile_bpmf_font.py` | Scan `world_registry/rewards_copy.json` alongside `avatar_parts.json` |
| `web/js/api_client.js` | Add `claimDailyGift(sessionId)` and support `source: "daily_gift"` |
| `web/js/media_controller.js` | Preload `worldManifest.sfx` into `_sfxBuffers` and add independent `playSfx(sfxId, { enabled })` |
| `web/js/components/paper_doll_svg.js` | 10-layer chibi plush SVG rig, idle motion, equip bounce/sparkle, Option A1 face compatibility |
| `web/js/components/gear_locker.js` | Layer filter tabs, dense 3-col sticker grid, pastel locked silhouettes + unlock hints |
| `web/js/ui_workspace.js` | `STAGE_MAP` daily 3-mission bar, timer-free `DAILY_GIFT_UNBOX` modal, SFX hooks |
| `web/js/parent_dashboard.js` | `sfx_enabled` toggle & parent-only daily mission `reason_code` card |
| `web/styles/workspace.css` | Storybook V2 styles, animations honoring `prefers-reduced-motion: reduce`, silhouette cards, gift modal |

---

### Task 1: Database Migration, Schemas & `visible_avatar_parts` Filtering

**Files:**
- Create: `app/db/migrations/005_learning_cute_rewards.sql`
- Modify: `app/schemas.py:92-115`, `app/schemas.py:515-560`, `app/schemas.py:695-740` (and `SessionStartResponse` / `TwinDiagnostics`)
- Modify: `app/services/encounter_service.py:111-125`
- Modify: `app/routes/sessions.py:135-158`
- Test: `tests/unit/test_cute_rewards_schema.py`

**Interfaces:**
- Produces:
  - Tables: `daily_missions`, `profile_reward_meta`, `profile_outfits`, `profile_secret_base` (schema matches spec §6.4 verbatim).
  - `LayerName = Literal["scene_bg", "vehicle_frame", "cape_back", "uniform_body", "eyewear", "headgear", "chest_badge", "hand_prop", "pet_companion"]`
  - `UnlockSource = Literal["stage", "daily_gift", "star_milestone"]`
  - `PartRarity = Literal["common", "cute", "special"]`
  - `AvatarPartSpec` fields: `part_id`, `layer`, `name_zh`, `name_ivs`, `asset_path`, `unlock_stage_id: str | None = None`, `unlock_source: UnlockSource = "stage"`, `star_cost: int | None = None`, `rarity: PartRarity = "common"`.
  - `DailyMissionItem`, `DailyMissionsSnapshot`, `DailyGiftClaimResponse`, `ParentDailyMissionSummary` Pydantic models.
  - `EquipmentUpdateRequest.source: Literal["reward_equip", "gear_locker", "daily_gift"]`
  - `visible_avatar_parts(content_loader: ContentLoader) -> dict[str, AvatarPartSpec]`

- [ ] **Step 1: Write failing tests in `tests/unit/test_cute_rewards_schema.py`**

```python
def test_migration_005_creates_reward_tables(tmp_path):
    # Initialize fresh learning.db via run_migrations / get_connection
    # Assert daily_missions, profile_reward_meta, profile_outfits, profile_secret_base exist
    # Assert CHECK(slot_index BETWEEN 1 AND 3) rejects slot_index=0 and slot_index=4

def test_avatar_part_spec_backward_compatible_and_new_layers():
    # Legacy dict without unlock_source/star_cost/rarity defaults to stage/None/common
    # New dict with layer="pet_companion", unlock_source="daily_gift", unlock_stage_id=None validates
    # New dict with layer="scene_bg", unlock_source="star_milestone", star_cost=15 validates

def test_visible_avatar_parts_always_includes_daily_gift_and_star_milestone():
    # With active pack containing only stg_a:
    # - stage part for stg_a -> visible
    # - stage part for stg_missing -> hidden
    # - daily_gift part with unlock_stage_id=None -> visible
    # - star_milestone part with unlock_stage_id=None, star_cost=10 -> visible
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/pytest tests/unit/test_cute_rewards_schema.py -v`
Expected: FAIL (missing migration tables, invalid Literal values, old `visible_avatar_parts`).

- [ ] **Step 3: Create `app/db/migrations/005_learning_cute_rewards.sql`**

Create the 4 tables (`daily_missions`, `profile_reward_meta`, `profile_outfits`, `profile_secret_base`) exactly matching spec §6.4.

- [ ] **Step 4: Update `app/schemas.py`, `app/services/encounter_service.py`, and `app/routes/sessions.py`**

- Update `LayerName`, `AvatarPartSpec`, `EquipmentUpdateRequest.source` in `app/schemas.py`.
- Add `UnlockSource`, `PartRarity`, `MissionReasonCode`, `DailyMissionItem` (child-safe — excludes `reason_code`), `DailyMissionsSnapshot`, `DailyGiftClaimResponse`, `ParentDailyMissionItem` (includes `reason_code`), `ParentDailyMissionSummary`.
- Extend `SessionStartResponse` with `daily_missions: DailyMissionsSnapshot | None = None`, `unclaimed_gift_count: int = 0`, `total_stars: int = 0`, `retroactive_star_unlocks: list[str] = Field(default_factory=list)`, `reward_days_completed: int = 0`, `sfx_enabled: bool = True`.
- Extend `EncounterAttemptResponse` with `daily_missions: DailyMissionsSnapshot | None = None`, `newly_unlocked_star_parts: list[str] = Field(default_factory=list)`, `daily_gift_ready: bool = False`.
- Update `visible_avatar_parts()` in `app/services/encounter_service.py`: include `spec` when `spec.unlock_source in {"daily_gift", "star_milestone"}` OR `spec.unlock_stage_id in valid_stage_ids`.
- Update `app/routes/sessions.py:start_session` so `world_manifest["avatar_parts"]` contains only entries returned by `visible_avatar_parts(content_loader)`.

- [ ] **Step 5: Run tests to verify pass**

Run: `.venv/bin/pytest tests/unit/test_cute_rewards_schema.py -v`
Expected: PASS (3/3).

---

### Task 2: Cute Storybook Asset Pipeline, New Reward Items, SFX & IVS Registry

**Files:**
- Create: `world_registry/rewards_copy.json`
- Modify: `world_registry/avatar_parts.json`
- Modify: `world_registry/sfx.json`
- Modify: `tools/generate_placeholder_assets.py`
- Modify: `tools/expand_and_validate.py:1465-1535`
- Modify: `tools/compile_bpmf_font.py:430-460`
- Test: `tests/unit/test_cute_assets_and_validation.py`

**Interfaces:**
- Produces:
  - ~38 new parts in `world_registry/avatar_parts.json`:
    - `pet_companion` (9 items: all 7 wish-list animals `pet_eagle`, `pet_panda`, `pet_sheep`, `pet_polar_bear`, `pet_penguin`, `pet_taiwan_black_bear`, `pet_reindeer` marked `unlock_source="daily_gift"` or `"star_milestone"` so odd gift claims deliver wish-list animals first, plus 2 bonus storybook pets).
    - `headgear` (7 cute matching animal-hood hats).
    - `hand_prop` (~10 cute props aligned to right waving paw `(340, 360)`).
    - `scene_bg` (~8 dreamy pastel rounded backdrops: bamboo forest, snowfield, aurora night, treehouse picnic, rainbow clouds, cherry garden, beach sunset, starry meadow).
    - `chest_badge` / `cape_back` (~4 special cumulative-star milestone items).
  - Plush illustrated WebP-in-SVG assets under `world_registry/assets/parts/pet_*.svg` (clean white-background alpha cutout from approved session preview images using Pillow floodfill border threshold + resize to 512×512 WebP quality=86) and `world_registry/assets/characters/red_panda.svg` (512×512 WebP-in-SVG matching the 6 rescue cats' circular clip wrapper).
  - Upgraded `_part_svg()` in `tools/generate_placeholder_assets.py` providing 8–10 rich cohesive storybook SVG archetypes per layer (`#4A3528`/`#5C4033` warm outlines, pastel gradients, rounded shapes — zero rigid hash-only fallback).
  - Two new stdlib-synthesized WAV files in `world_registry/assets/sfx/`: `sfx_equip_pop.wav` and `sfx_gift_open.wav`, registered in `world_registry/sfx.json`.
  - `world_registry/rewards_copy.json` holding pure-Hanzi `*_zh` + `*_ivs` strings for daily missions, gift unbox modal, and unlock hints.

- [ ] **Step 1: Write failing tests in `tests/unit/test_cute_assets_and_validation.py`**

```python
def test_avatar_parts_include_new_layers_and_wishlist_animals():
    # Load world_registry/avatar_parts.json
    # Assert all 9 LayerName values appear
    # Assert all 7 wish-list pet_companion IDs exist and have SVG files on disk
    # Assert every star_milestone part has star_cost >= 1
    # Assert every stage part has non-empty unlock_stage_id

def test_sfx_registry_includes_equip_pop_and_gift_open():
    # Load world_registry/sfx.json
    # Assert sfx_equip_pop and sfx_gift_open exist and WAV files are valid (> 100 bytes)

def test_rewards_copy_and_parts_ivs_strict():
    # Import font audit helper from tools/compile_bpmf_font.py (or validate_rewards_copy)
    # Assert every name_ivs in avatar_parts.json and *_ivs in rewards_copy.json contains zero ASCII/digits/Bopomofo/arrows
    # Verify validate_world_asset_references() passes on current curriculum + pools + world_registry
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/pytest tests/unit/test_cute_assets_and_validation.py -v`
Expected: FAIL (new parts, `rewards_copy.json`, and new WAV SFX missing).

- [ ] **Step 3: Add `world_registry/rewards_copy.json`, update `world_registry/sfx.json`, and extend `world_registry/avatar_parts.json`**

- Create `world_registry/rewards_copy.json` with pure-Hanzi `text_zh` and `text_ivs` entries for Mission 1 (`explore_new`), Mission 2 (`animal_helper_review`), Mission 3 (`earn_stars`), unlock hint templates (`unlock_hint_daily_gift`, `unlock_hint_star_milestone`, `unlock_hint_stage`), and gift-unbox headings (no clinical/negative wording).
- Add `sfx_equip_pop` and `sfx_gift_open` entries to `world_registry/sfx.json`.
- Append ~38 new cute reward items to `world_registry/avatar_parts.json` (preserving all 182 existing `part_id`s intact).

- [ ] **Step 4: Upgrade `tools/generate_placeholder_assets.py` & convert approved plush animal portraits to WebP-in-SVG**

- Replace the single-template SHA-256 fallback in `_part_svg()` (L970–1035) with 8–10 rich storybook SVG archetype builders per layer (`headgear`, `eyewear`, `uniform_body`, `cape_back`, `vehicle_frame`, `chest_badge`, `hand_prop`, `scene_bg`, `pet_companion`) using warm `#4A3528` / `#5C4033` outlines and pastel shading.
- Add `_write_equip_pop_wav()` and `_write_gift_open_wav()` pure-stdlib synthesizers and invoke them in `generate_all_placeholders()`.
- Convert the approved plush illustrations into `world_registry/assets/characters/red_panda.svg` and `world_registry/assets/parts/pet_{eagle,panda,sheep,polar_bear,penguin,taiwan_black_bear,reindeer}.svg` with crisp white-background border floodfill alpha transparency (WebP quality=86 in SVG) — never overwriting `world_registry/local/`.
- Run `.venv/bin/python -m tools.generate_placeholder_assets` and verify all existing + new SVGs/WAVs regenerate cleanly (preserving the WebP-in-SVG pet/red_panda assets via explicit skip-if-curated flag or dedicated embedded asset helper).

- [ ] **Step 5: Update `tools/expand_and_validate.py` and `tools/compile_bpmf_font.py`**

- In `tools/expand_and_validate.py:validate_world_asset_references()`, validate `unlock_source`:
  - `"stage"` (default): verify `unlock_stage_id` exists in curriculum stage IDs.
  - `"star_milestone"`: verify `star_cost` is an int `>= 1`.
  - `"daily_gift"`: allow `unlock_stage_id is None`.
  - Always verify `(world_dir / "assets" / part["asset_path"]).is_file()`.
- In `tools/compile_bpmf_font.py`, scan `world_registry/rewards_copy.json` `*_ivs` strings alongside `avatar_parts.json`.

- [ ] **Step 6: Run tests and validation script**

Run: `.venv/bin/pytest tests/unit/test_cute_assets_and_validation.py -v`
Expected: PASS (3/3).

---

### Task 3: Daily Missions, Silent Weak-Spot Waterfall, Gift Claim & Star Milestones (`app/services/reward_service.py`)

**Files:**
- Create: `app/services/reward_service.py`
- Test: `tests/unit/test_reward_service.py`

**Interfaces:**
- Consumes: `quota_service.get_local_date_and_next_midnight`, `quota_service._get_zoneinfo`, `encounter_service.visible_avatar_parts`, `app/db/connection.transaction`, `app/schemas.*`.
- Produces:
  - `WISHLIST_PET_PART_IDS: tuple[str, ...]`
  - `ensure_daily_missions(conn: sqlite3.Connection, content_loader: ContentLoader, profile_id: str, now_ts: int | None = None) -> DailyMissionsSnapshot`
  - `record_stage_clear_progress(conn: sqlite3.Connection, content_loader: ContentLoader, profile_id: str, stage_id: str, stars_this_clear: int, now_ts: int | None = None) -> tuple[DailyMissionsSnapshot, list[str], bool]`
    (returns `(updated_missions_snapshot, newly_unlocked_star_parts, daily_gift_ready)`)
  - `sync_star_milestones(conn: sqlite3.Connection, content_loader: ContentLoader, profile_id: str) -> tuple[int, list[str]]`
    (returns `(total_stars, newly_unlocked_star_parts)`)
  - `claim_daily_gift(conn: sqlite3.Connection, content_loader: ContentLoader, profile_id: str, now_ts: int | None = None) -> DailyGiftClaimResponse`
  - `get_reward_meta_summary(conn: sqlite3.Connection, profile_id: str) -> dict[str, Any]`
  - `build_parent_mission_summary(conn: sqlite3.Connection, content_loader: ContentLoader, profile_id: str, now_ts: int | None = None) -> ParentDailyMissionSummary | None`

- [ ] **Step 1: Write failing tests in `tests/unit/test_reward_service.py`**

Include tests pinning Review Focus #1–#4:
- `test_weak_spot_waterfall_prefers_expression_puzzled_uppercase`: seeds `telemetry_events` with `event_type='expression_reaction'`, `payload_json='{"label":"PUZZLED"}'` (and `'DISCOURAGED'`) within 14 days; asserts Mission 2 picks that stage with `reason_code='expression_puzzled'`, and verifies child-facing `DailyMissionsSnapshot` has no `reason_code` field.
- `test_weak_spot_waterfall_fallbacks`: tests `low_mastery` (`independent_rate < 0.75` or `stars <= 1`), `spaced_review` (`updated_at > 5 days ago`), and `track_variety` (brand-new profile / different track).
- `test_replay_3star_stage_counts_toward_mission3` (**Review Focus #1**): seeds stage as cleared with `stars=3`; clears it again with `stars_this_clear=3`; asserts `stars_earned_today == 3` and Mission 3 is complete.
- `test_gift_persists_across_grace_lock_and_next_day` (**Review Focus #2**): completes all 3 missions on day 1; asserts `local_date` added to `unclaimed_gift_dates_json` and `reward_days_completed == 1`; advances `now_ts` to day 2; claims gift; asserts day 1 gift claimed and `reward_days_completed` stays `1` (monotonic, never resets).
- `test_sync_star_milestones_retroactive_idempotent` (**Review Focus #3**): seeds 30 cumulative stars in `stage_progress`; first `sync_star_milestones()` unlocks all eligible parts; second call returns `[]` and preserves unique `unlocked_parts_json`.
- `test_claim_daily_gift_odd_claims_prioritize_wishlist_pets`: verifies odd claim numbers pick unowned `WISHLIST_PET_PART_IDS` first.
- `test_claim_daily_gift_exhausted_pool_and_idempotent` (**Review Focus #4**): pre-populates all `daily_gift` and `star_milestone` parts as unlocked; asserts `claim_daily_gift()` returns `already_collected_all=True`, `claimed_part_id=None`, `remaining_unclaimed_gifts=0`, and calling again with no unclaimed dates returns `already_claimed=True`.

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/pytest tests/unit/test_reward_service.py -v`
Expected: FAIL (`ModuleNotFoundError: No module named 'app.services.reward_service'`).

- [ ] **Step 3: Implement `app/services/reward_service.py`**

Follow spec §6.5–§6.7 cleanly:
- Query `telemetry_events` for `event_type = 'expression_reaction'` and `json_extract(payload_json, '$.label') IN ('PUZZLED', 'DISCOURAGED')` (uppercase) within last `14 * 86400` seconds.
- Use `transaction(conn)` for all mutations (note `transaction()` is re-entrant when called from `encounter_service.py`!).
- Deterministic selection using SHA-256 hash of `f"{profile_id}:{claim_date}"` so repeated calls/tests are reproducible.
- `reward_days_completed` increments at most once per `local_date` (`if last_reward_date != local_date`).

- [ ] **Step 4: Run tests to verify pass**

Run: `.venv/bin/pytest tests/unit/test_reward_service.py -v`
Expected: PASS (7/7).

---

### Task 4: REST API Integration, Parent SFX Setting & Client API Methods

**Files:**
- Modify: `app/routes/sessions.py:125-160`, `app/routes/sessions.py:215-235`
- Modify: `app/services/encounter_service.py:1550-1735`
- Modify: `app/routes/parent.py:85-115`, `app/routes/parent.py:170-260`, `app/routes/parent.py:340-410`
- Modify: `app/services/telemetry_service.py:485-530`
- Modify: `web/js/api_client.js:185-225`
- Test: `tests/unit/test_rewards_api.py`

**Interfaces:**
- Consumes: `reward_service.*` from Task 3.
- Produces:
  - `POST /api/v1/sessions/{session_id}/daily-gift/claim` → `DailyGiftClaimResponse`
  - Extended `POST /api/v1/sessions/start` response with `daily_missions`, `unclaimed_gift_count`, `total_stars`, `retroactive_star_unlocks`, `reward_days_completed`, `sfx_enabled`
  - Extended `POST /api/v1/encounters/attempt` response with `daily_missions`, `newly_unlocked_star_parts`, `daily_gift_ready`
  - `PUT /api/v1/profiles/{profile_id}/equipment` accepting `source="daily_gift"` without locker timer/visit restriction (still enforcing IDOR + unlocked ownership + layer match!)
  - `parent_settings["sfx_enabled"]` (default `True`), exposed in `/api/v1/parent/settings` and `/api/v1/parent/overview`
  - `ApiClient.prototype.claimDailyGift(sessionId)`

- [ ] **Step 1: Write failing tests in `tests/unit/test_rewards_api.py`**

- `test_session_start_retroactive_star_unlocks` (**Review Focus #3**): seed profile with 20 stars; call `POST /api/v1/sessions/start`; verify `retroactive_star_unlocks` non-empty, `total_stars == 20`, `sfx_enabled is True`, and `world_manifest["avatar_parts"]` excludes stage parts for stages absent from pack while including `daily_gift`/`star_milestone`.
- `test_daily_gift_claim_idor_and_equip_without_locker`: start session for profile A; call `POST /api/v1/sessions/{sess_a}/daily-gift/claim`; verify HTTP 200; call `PUT /api/v1/profiles/{profile_a}/equipment` with `source="daily_gift"` without entering locker and verify HTTP 200; call same endpoint for profile B and verify HTTP 403.
- `test_parent_settings_sfx_toggle_and_overview_reason_code`: toggle `sfx_enabled=False` via `PUT /api/v1/parent/settings`; verify `POST /api/v1/sessions/start` reflects `sfx_enabled=False` and `/api/v1/parent/overview` includes `daily_missions_summary` with `reason_code` (while child `SessionStartResponse` does not).

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/pytest tests/unit/test_rewards_api.py -v`
Expected: FAIL (missing route, fields, and `sfx_enabled`).

- [ ] **Step 3: Implement route, service, and `api_client.js` integrations**

- In `app/services/encounter_service.py`:
  - Call `reward_service.record_stage_clear_progress(...)` inside the `if stage_cleared:` transaction, append `newly_unlocked_star_parts` into `newly_unlocked_parts`, and populate `daily_missions`, `newly_unlocked_star_parts`, `daily_gift_ready` on `EncounterAttemptResponse`.
  - In `update_equipment()`, leave the `assert_gear_locker_window_active` check strictly on `if req.source == "gear_locker":` so `"daily_gift"` and `"reward_equip"` both work timer-free while still enforcing IDOR + ownership + layer validation.
- In `app/routes/sessions.py`:
  - In `start_session()`, call `sync_star_milestones()`, `ensure_daily_missions()`, `get_reward_meta_summary()`, read `sfx_enabled` from `parent_settings` (default `True`), and populate `SessionStartResponse`.
  - Add `POST /{session_id}/daily-gift/claim`.
- In `app/routes/parent.py` and `app/services/telemetry_service.py`:
  - Allow reading/writing `sfx_enabled` (boolean) in `parent_settings` and include `daily_missions_summary` in `TwinDiagnostics` returned by `/api/v1/parent/overview`.
- In `web/js/api_client.js`: add `claimDailyGift(sessionId)`.

- [ ] **Step 4: Run tests to verify pass**

Run: `.venv/bin/pytest tests/unit/test_rewards_api.py tests/unit/test_reward_service.py -v`
Expected: PASS.

---

### Task 5: 10-Layer Cute Chibi Paper-Doll SVG Rig & Independent Web Audio SFX

**Files:**
- Modify: `web/js/components/paper_doll_svg.js`
- Modify: `web/js/media_controller.js`
- Modify: `web/styles/workspace.css`
- Test: `tests/unit/test_media_sfx_node.mjs` (or run via `.venv/bin/python` Playwright snippet / Node test)

**Interfaces:**
- Produces:
  - `PAPER_DOLL_LAYERS = Object.freeze(["scene_bg", "vehicle_frame", "cape_back", "uniform_body", "face_portrait", "eyewear", "headgear", "chest_badge", "hand_prop", "pet_companion"])` (10 layers, bottom-to-top Z-order).
  - `renderPaperDollSvg(containerEl, { ..., animateEquipLayer = null, showIdle = true })` — renders plush chibi body/cream belly/waving paws/cute shoes/species tail underneath equipped `uniform_body` SVG, keeps Option A1 feathered face fusion intact at `(256, 226)`, adds CSS breathing/sway/pet-bob/equip-bounce & sparkle classes (all disabled under `@media (prefers-reduced-motion: reduce)`).
  - `MediaController.prototype.preloadSfx(worldManifest)` and `MediaController.prototype.playSfx(sfxId, { enabled = true } = {})` using dedicated `_sfxBuffers` Map and independent `AudioBufferSourceNode -> GainNode -> audioCtx.destination`.

- [ ] **Step 1: Write failing verification test for independent SFX channel (Review Focus #5)**

Create a focused unit script `tests/unit/test_media_sfx.py` (using Node subprocess or Playwright evaluate against `media_controller.js` with stubbed `AudioContext`) verifying:
- `preloadSfx` loads all entries from `worldManifest.sfx` into `_sfxBuffers`.
- While `_activeSource` is playing an English/Mandarin cue, calling `playSfx("sfx_equip_pop", { enabled: true })` does NOT invoke `stop()` on `_activeSource`, creates a new `GainNode` with `sfx.json` volume, and starts a separate buffer source.
- Calling `playSfx("sfx_equip_pop", { enabled: false })` creates zero sources.

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/pytest tests/unit/test_media_sfx.py -v`
Expected: FAIL (`preloadSfx` / `playSfx` not defined).

- [ ] **Step 3: Implement 10-layer cute chibi rig in `web/js/components/paper_doll_svg.js` and CSS animations in `web/styles/workspace.css`**

- Expand `PAPER_DOLL_LAYERS` to the exact 10 layers in spec §6.1.
- Inside `uniform_body`, replace the bare translucent ellipse with a plush warm-outlined (`#4A3528`) Q-version torso, cream tummy oval, cute waving paws (left/right), rounded shoes, and species tail (enhanced red panda striped tail, cute cat tail).
- Render `scene_bg` (rounded pastel backdrop clipped cleanly to a 24px-radius card frame), `hand_prop` (positioned cleanly at right waving paw), and `pet_companion` (lower-right foreground beside feet with gentle bob animation).
- Trigger `.mq-doll-bounce` + soft SVG sparkle when `animateEquipLayer` is set; wrap all keyframe animations with `@media (prefers-reduced-motion: reduce) { animation: none !important; }`.

- [ ] **Step 4: Implement `preloadSfx` & `playSfx` in `web/js/media_controller.js`**

- Add `this._sfxBuffers = new Map();` and `this._sfxVolumes = new Map();`.
- `preloadSfx(worldManifest)` fetches & decodes each `/world-assets/<asset_path>` into `_sfxBuffers` (non-fatal on failure; logs via `_reportIssue`).
- `playSfx(sfxId, { enabled = true } = {})` returns early if `!enabled`, `!this.audioCtx`, or buffer missing; otherwise resumes suspended ctx without touching `_activeSource` and routes `source -> gain -> destination`.

- [ ] **Step 5: Run SFX test to verify pass**

Run: `.venv/bin/pytest tests/unit/test_media_sfx.py -v`
Expected: PASS.

---

### Task 6: Cute Gear Locker V2, Daily 3-Mission Board, Gift Unbox Modal & Parent Controls

**Files:**
- Modify: `web/js/components/gear_locker.js`
- Modify: `web/js/ui_workspace.js`
- Modify: `web/js/parent_dashboard.js`
- Modify: `web/styles/workspace.css`

**Reference Stitch Screens:**
- Gear Locker V2: `0d1196900fc047938ef640794e5f07b8`
- Stage Map + Daily 3 Missions + Gift Unbox Modal: `d1a860bddc0a493db5b3c5b3febae1a7`

- [ ] **Step 1: Upgrade `web/js/components/gear_locker.js`**

- Keep both `GEAR_LOCKER` (1 visit/turn, 60s calm wood pill countdown) and `REWARD_EQUIP` (timer-free instant equip).
- Add horizontal scrollable **Layer Filter Tabs** (`全部`, `小動物夥伴`, `夢幻背景`, `帽飾`, `眼鏡`, `隊服`, `披風翅膀`, `手持小物`, `徽章`, `載具`), `>= 64px` height, `data-testid="layer-tab-<layer>"`.
- Render **dense 3-column sticker card grid** showing BOTH unlocked items (large 72px artwork, golden glow + `穿戴中` pill when equipped, blossom-pink `新獲得` badge when newly unlocked) AND **locked items as soft pastel mystery silhouettes** (`filter: brightness(0.95) saturate(0.25) opacity(0.55)` or dashed warm-tan card with unlock hint from `unlock_source` / `star_cost`, e.g., `累積 15 顆星解鎖` / `完成今日禮盒解鎖` / `過關解鎖`).
- Pass `animateEquipLayer` on tap and trigger `onPlaySfx?.("sfx_equip_pop")`.

- [ ] **Step 2: Add Daily 3-Mission Board, Gift Unbox Modal & SFX wiring to `web/js/ui_workspace.js`**

- On session start: store `dailyMissions`, `unclaimedGiftCount`, `totalStars`, `rewardDaysCompleted`, `sfxEnabled`; call `this.media.preloadSfx(this.worldManifest)`.
- On `STAGE_MAP`: render calm **「今日 3 任務」** warm parchment bar (`data-testid="daily-missions-bar"`) with 3 cheerful chips (Mission 2 shows gentle helper prompt + 1-tap `去幫忙！` button directly launching the target stage; zero clinical/negative words). When `unclaimedGiftCount > 0`, show sparkling **`打開今日可愛禮盒！`** button (`data-testid="btn-open-daily-gift"`).
- If `retroactive_star_unlocks.length > 0` on login, display a gentle celebratory toast/badge with `sfx_gift_open`.
- Implement timer-free **`DAILY_GIFT_UNBOX`** modal (`data-testid="daily-gift-unbox-modal"`): calls `api.claimDailyGift(sessionId)`, plays `sfx_gift_open` + pastel confetti (respecting `prefers-reduced-motion`), shows revealed part artwork + name, and offers 1-tap **`馬上帶在身邊！`** (`PUT /equipment` with `source="daily_gift"`) or **`收進裝備櫃`**.
- Wire `this.media.playSfx(...)` into button taps (`sfx_click`), correct answers (`sfx_correct`), soft wrong feedback (`sfx_wrong_soft`), boss hit (`sfx_boss_hit`), stage clear (`sfx_stage_clear`), equip (`sfx_equip_pop`), and gift open (`sfx_gift_open`) honoring `this.sfxEnabled`.

- [ ] **Step 3: Add `sfx_enabled` toggle & parent-only daily mission card to `web/js/parent_dashboard.js`**

- Add `sfx_enabled` checkbox/toggle in `/parent/settings` section (`data-testid="toggle-sfx-enabled"`).
- In each child diagnostic card on `/parent/status`, display today's 3-mission progress and Mission 2's `reason_code` mapped to friendly parent-facing Traditional Chinese explanation (e.g., `expression_puzzled` → `近期偵測困惑／挫折反應優先複習`).

- [ ] **Step 4: Style additions in `web/styles/workspace.css`**

- Style `.mq-mission-bar`, `.mq-layer-tabs`, `.mq-sticker-grid`, `.mq-part-locked`, `.mq-gift-modal`, `.mq-confetti-piece`, `.mq-doll-idle`, `.mq-doll-bounce`, `.mq-pet-bob` strictly using `DESIGN.md` warm tokens (zero clinical gray, `>= 64px` targets, `@media (prefers-reduced-motion: reduce)`).

- [ ] **Step 5: Smoke-check JS syntax and Python lint**

Run: `node --check web/js/components/paper_doll_svg.js web/js/components/gear_locker.js web/js/media_controller.js web/js/ui_workspace.js web/js/parent_dashboard.js web/js/api_client.js && .venv/bin/ruff check app/ tools/ tests/unit/`
Expected: Exit 0, zero syntax/lint errors.

---

### Task 7: E2E Tests, Impeccable Verification, Regression Suite, Docs & Pack Command Handoff

**Files:**
- Modify: `tests/e2e/test_m1_gameplay_playwright.py:440-455` (update 7→10 paper-doll layer order assertion)
- Create: `tests/e2e/test_cute_rewards_playwright.py`
- Modify: `README.md`, `README.zh-TW.md`, `CHANGELOG.md`

- [ ] **Step 1: Update `tests/e2e/test_m1_gameplay_playwright.py` and write `tests/e2e/test_cute_rewards_playwright.py`**

`test_cute_rewards_playwright.py` covers:
- Full 10-layer SVG order on login/locker.
- Gear Locker V2 layer tabs + locked pastel silhouette with unlock hint visible + 60s countdown present + equipping unlocked `pet_companion` updates SVG and triggers zero console errors.
- Daily 3-mission bar visible on `STAGE_MAP` with zero negative words (`錯題`/`弱項`/`補救`/`困惑`/`表情分析`).
- Claiming an earned daily gift opens the unbox modal, unlocks a new item, and 1-tap `source="daily_gift"` equips it without consuming the locker visit.
- Parent dashboard `sfx_enabled` toggle persists across reload and displays parent-only `reason_code`.
- `prefers-reduced-motion: reduce` disables animation durations cleanly.

- [ ] **Step 2: Run full unit + Playwright E2E suite**

Run: `.venv/bin/pytest tests/unit/ -v && .venv/bin/pytest tests/e2e/test_m1_gameplay_playwright.py tests/e2e/test_cute_rewards_playwright.py -v`
Expected: ALL PASS with zero skipped regressions.

- [ ] **Step 3: Capture & inspect rendered UI (`impeccable detect` + screenshots)**

Run `/home/oss-gp/.gemini/config/skills/impeccable/scripts/impeccable detect --json` on modified `web/` files and capture desktop/tablet screenshots of Gear Locker V2, Stage Map with Daily 3 Missions, and Gift Unbox Modal to confirm zero clinical grays, zero clipping, `>= 64px` targets, and crisp Stitch alignment. Fix any material findings in one batch.

- [ ] **Step 4: Update `README.md`, `README.zh-TW.md`, and `CHANGELOG.md`**

Document V2.0.0 features (10-layer cute paper doll, 7 wish-list animal companions, silhouette album, daily 3 missions, non-duplicate gift box, cumulative star milestones, independent SFX channel, parent `sfx_enabled` toggle & `rewards_copy.json` font scan).

- [ ] **Step 5: Hand off exact `v2.0.0` content pack build command (DO NOT run automatically per User Rule #2)**

Provide the user this exact command to rebuild and verify the Zhuyin font subset + pack when ready:
```bash
.venv/bin/python -m tools.build_pack --version v2.0.0 --strict --with-zh-audio --tts-engine gcp-tts --tts-voice-map-file world_registry/local/voice_map.json
```
