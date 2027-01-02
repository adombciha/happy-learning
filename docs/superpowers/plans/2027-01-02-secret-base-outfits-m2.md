# 3 Favorite Outfits & My Secret Base Photo Scene (Milestone 2 — V2.1.0) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add 3 one-tap saved favorite outfits and a cozy 5-slot "My Secret Base" photo scene (with live dressed paper doll, monotonic day-visit decorations, read-only Stage Map thumbnail preview, and offline Canvas PNG photo-card download), strictly sharing the existing 1-visit-per-turn 60s `GEAR_LOCKER` ADHD limit.

**Architecture:** Builds directly on Milestone 1 (`V2.0.0`) tables (`profile_outfits`, `profile_secret_base`, `profile_reward_meta`) created in `005_learning_cute_rewards.sql`. Backend validation lives in `app/services/reward_service.py` with endpoints under `app/routes/profiles.py`. Frontend adds `web/js/components/secret_base.js` as a second tab inside `gear_locker.js` (sharing the single 60s timer) and a lightweight read-only mini preview on `STAGE_MAP`, visually aligned with Stitch screen `1a63823c02af44edb67b09f16543c223`.

**Tech Stack:** Python 3.12 (`.venv`), FastAPI, Pydantic v2, SQLite WAL, zero-build ES Modules, inline SVG/CSS, HTML5 `<canvas>` (offline PNG export), pytest, Playwright.

**Spec:** `docs/superpowers/specs/2027-01-02-cute-paper-doll-rewards-design.md`

**Prerequisite:** Milestone 1 (`V2.0.0`) plan (`docs/superpowers/plans/2027-01-02-cute-paper-doll-rewards-m1.md`) complete and green.

## Global Constraints

- 100% local/offline runtime; zero external APIs or cloud photo uploads; zero new dependencies.
- Pure zero-build native ES Modules (`web/js/`) and inline SVG/CSS (`web/styles/`); honor `@media (prefers-reduced-motion: reduce)`.
- Preserve `DESIGN.md` ("The Sunny Treehouse Picture Book") tokens, zero clinical gray, minimum `64×64px` pure-tap targets (`Tap-Source -> Tap-Target`, never drag-only).
- Strict IDOR check (`session.profile_id == target_profile_id`) and active 60s `GEAR_LOCKER` guard on outfit & secret-base writes.
- Zero sibling rankings, zero broken-streak penalties (`reward_days_completed` is strictly monotonic — decorations never wilt or disappear).
- **Privacy & Git Rules:** Zero personal family cat names or photos in any git-tracked file. Do NOT run `git commit` or `git push` without explicit user instruction. Use `.venv/bin/python` and `.venv/bin/pytest`.

## Review Focus

1. **Disallowed layers in Secret Base slots:** Submitting a `vehicle_frame`, `headgear`, or `uniform_body` item in `PUT /api/v1/profiles/{profile_id}/secret-base` `placed_items` must return HTTP 400 (strictly allow only `pet_companion`, `hand_prop`, `chest_badge`). Pinned in Task 1 `test_secret_base_rejects_disallowed_layers`.
2. **Slot bounds & duplicate items:** Submitting duplicate `part_id`, duplicate `slot_index`, `slot_index` outside `0..4`, or `> 5` items must return HTTP 400/422. Pinned in Task 1 `test_secret_base_rejects_duplicates_and_bad_slots`.
3. **Shared 60s ADHD guard across tabs:** Switching between `換裝穿搭` and `我的秘密基地` inside `GEAR_LOCKER` must preserve the single countdown timer without resetting or calling `locker/enter` a second time; expired 60s window returns HTTP 409 on both outfit & secret-base writes. Pinned in Task 1 `test_outfits_and_base_require_active_locker_window` and Task 3 `test_secret_base_shares_single_60s_timer`.
4. **Outfit IDOR & hidden/locked part safety:** Saving an outfit for another profile returns HTTP 403; saving an unowned part returns HTTP 403; applying an outfit containing a part no longer visible/unlocked fails safely without corrupting `equipped_parts_json`. Pinned in Task 1 `test_outfit_idor_and_ownership_guards`.
5. **Same-origin Canvas PNG export with custom photo:** Exporting the Secret Base PNG photo card when the child has an uploaded custom face photo (`/api/v1/profiles/{pid}/avatar`) must inline the image via same-origin fetch/data-URI without tainting `<canvas>`, and fall back cleanly to the default partner portrait if photo fetch fails. Pinned in Task 2 code contract & Task 3 `test_secret_base_photo_card_export`.

## File Structure

| File | Responsibility |
|---|---|
| `app/schemas.py` | Add `OutfitSlot`, `OutfitSaveRequest`, `SecretBasePlacedItem`, `SecretBaseUpdateRequest`, `SecretBaseState`; attach `outfits` & `secret_base` to `SessionStartResponse` |
| `app/services/reward_service.py` | Add `get_profile_outfits`, `save_profile_outfit`, `get_secret_base`, `save_secret_base` |
| `app/routes/profiles.py` | Add `PUT /{profile_id}/outfits/{slot_index}` and `PUT /{profile_id}/secret-base` |
| `app/routes/sessions.py` | Include `outfits` and `secret_base` in `SessionStartResponse` |
| `web/js/api_client.js` | Add `saveOutfit(profileId, slotIndex, payload)` and `saveSecretBase(profileId, payload)` |
| `web/js/components/secret_base.js` | New component: 5-slot pure-tap Secret Base stage, live paper doll center, monotonic day-visit flourishes, read-only mini preview, offline Canvas PNG Photo Card exporter |
| `web/js/components/gear_locker.js` | Dual mode tabs (`換裝穿搭` / `我的秘密基地`) sharing single timer + 3-slot Favorites preset bar |
| `web/js/ui_workspace.js` | Wire outfits/secret base state, Stage Map read-only mini preview, save handlers |
| `web/styles/workspace.css` | Secret Base stage, snap-spot circles, favorites bar, mini preview styles |
| `tests/unit/test_secret_base_outfits.py` | Unit & API tests for Review Focus #1–#4 |
| `tests/e2e/test_secret_base_playwright.py` | E2E tests for tabs, 60s timer sharing, 5-slot pure-tap placement, outfits, and PNG export |

---

### Task 1: Outfits & Secret Base Backend Service, Schemas & API Routes

**Files:**
- Modify: `app/schemas.py`
- Modify: `app/services/reward_service.py`
- Modify: `app/routes/profiles.py`
- Modify: `app/routes/sessions.py`
- Modify: `web/js/api_client.js`
- Test: `tests/unit/test_secret_base_outfits.py`

**Interfaces:**
- Produces:
  - `ALLOWED_SECRET_BASE_LAYERS = frozenset({"pet_companion", "hand_prop", "chest_badge"})`
  - `OutfitSlot`, `OutfitSaveRequest`, `SecretBasePlacedItem`, `SecretBaseUpdateRequest`, `SecretBaseState`
  - `get_profile_outfits(conn, content_loader, profile_id) -> list[OutfitSlot]`
  - `save_profile_outfit(conn, content_loader, *, session, target_profile_id, slot_index, req, now_ts=None) -> OutfitSlot`
  - `get_secret_base(conn, content_loader, profile_id) -> SecretBaseState`
  - `save_secret_base(conn, content_loader, *, session, target_profile_id, req, now_ts=None) -> SecretBaseState`
  - `PUT /api/v1/profiles/{profile_id}/outfits/{slot_index}` (`slot_index` 1–3)
  - `PUT /api/v1/profiles/{profile_id}/secret-base`
  - `ApiClient.prototype.saveOutfit(profileId, slotIndex, payload)` and `ApiClient.prototype.saveSecretBase(profileId, payload)`

- [ ] **Step 1: Write failing tests in `tests/unit/test_secret_base_outfits.py`**

Cover Review Focus #1–#4:
- `test_secret_base_rejects_disallowed_layers` (HTTP 400 for `vehicle_frame`, `headgear`, `uniform_body`).
- `test_secret_base_rejects_duplicates_and_bad_slots` (HTTP 400/422 for duplicate `part_id`, duplicate `slot_index`, `slot_index=5`, or 6 items).
- `test_outfits_and_base_require_active_locker_window` (HTTP 403 when locker never opened; HTTP 409 when 60s window expired).
- `test_outfit_idor_and_ownership_guards` (HTTP 403 cross-profile, HTTP 403 unowned part, HTTP 400 layer mismatch).
- `test_valid_outfit_and_secret_base_persist_across_session_start` (round-trip save & reload in `POST /api/v1/sessions/start`).

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/pytest tests/unit/test_secret_base_outfits.py -v`
Expected: FAIL (missing endpoints & schemas).

- [ ] **Step 3: Implement schemas, service helpers, routes, and `api_client.js` methods**

- Enforce `assert_gear_locker_window_active(conn, target_profile_id, now_ts)` on `save_secret_base` and on `save_profile_outfit` when `source == "gear_locker"`.
- Validate `scene_bg_part_id` (if non-null) is unlocked, visible, and `layer == "scene_bg"`.
- Validate `placed_items` contains at most 5 items, unique `part_id`, unique `slot_index` in `0..4`, unlocked, visible, and `layer in ALLOWED_SECRET_BASE_LAYERS`.
- Expose `outfits` and `secret_base` in `SessionStartResponse`.

- [ ] **Step 4: Run tests to verify pass**

Run: `.venv/bin/pytest tests/unit/test_secret_base_outfits.py -v`
Expected: PASS (5/5).

---

### Task 2: 3 Favorite Outfits Bar, My Secret Base 5-Slot Scene & Offline PNG Photo Card

**Files:**
- Create: `web/js/components/secret_base.js`
- Modify: `web/js/components/gear_locker.js`
- Modify: `web/js/ui_workspace.js`
- Modify: `web/styles/workspace.css`

**Reference Stitch Screen:** `1a63823c02af44edb67b09f16543c223`

**Interfaces:**
- Produces:
  - `renderSecretBase(containerEl, { profile, worldManifest, secretBase, rewardDaysCompleted, lockerRemainingSec, onSecretBaseChange, onDone, onPlaySfx })`
  - `renderSecretBaseMiniPreview(containerEl, { profile, worldManifest, secretBase, rewardDaysCompleted })` (read-only Stage Map thumbnail)
  - `exportSecretBasePhotoCard({ svgRootEl, filename }) -> Promise<boolean>` (offline Canvas PNG synthesis with same-origin image inlining & graceful avatar fallback)

- [ ] **Step 1: Build `web/js/components/secret_base.js`**

- Render rounded 16:10 storybook stage with chosen `scene_bg` (or default pastel treehouse meadow).
- Render monotonic day-visit flourishes driven purely by `rewardDaysCompleted` (`>= 1` welcome bunting, `>= 3` flower patch, `>= 5` floating pastel balloons, `>= 7` twinkling fireflies — zero streak reset wording).
- Center the child's live equipped 10-layer Paper Doll SVG (`renderPaperDollSvg`).
- Surround with 5 pure-tap wooden circular snap-spots (`data-slot-index="0..4"`): tap a slot then tap an unlocked item from the bottom dock (`pet_companion`, `hand_prop`, `chest_badge`), or tap a filled slot's clear control to remove it. No drag-and-drop required.
- Add **`拍張合照卡`** button calling `exportSecretBasePhotoCard`: fetches same-origin SVG/WebP assets (converting `/api/v1/profiles/{pid}/avatar` to data URI, falling back to default partner portrait on error), draws onto an offscreen `<canvas>` (1280×800), and triggers local PNG download.

- [ ] **Step 2: Add Dual Tabs & 3-Slot Favorite Outfits Bar to `web/js/components/gear_locker.js` and wire in `web/js/ui_workspace.js`**

- When `mode === "GEAR_LOCKER"`, show top tabs **`換裝穿搭`** and **`我的秘密基地`** sharing the exact same `this._lockerRemainingSec` interval (switching tabs never calls `enterLocker()` again and never resets the countdown).
- Inside **`換裝穿搭`**, render the compact **`我的最愛穿搭`** bar directly under the paper-doll showcase stage: 3 tactile preset pills (`穿搭 1`, `穿搭 2`, `穿搭 3`) + golden **`存成最愛`** button.
- On `STAGE_MAP`, render a compact read-only **`我的秘密基地`** mini-window preview showing the dressed paper doll and placed friends.

- [ ] **Step 3: Style Secret Base & Favorites Bar in `web/styles/workspace.css`**

Follow `DESIGN.md` warm tokens, `>= 64px` pure-tap targets, Stitch `1a63823c...` layout, and `@media (prefers-reduced-motion: reduce)`.

- [ ] **Step 4: Syntax-check JS modules**

Run: `node --check web/js/components/secret_base.js web/js/components/gear_locker.js web/js/ui_workspace.js web/js/api_client.js`
Expected: Exit 0.

---

### Task 3: E2E Tests, Impeccable Check, Full Regression Suite & Docs

**Files:**
- Create: `tests/e2e/test_secret_base_playwright.py`
- Modify: `README.md`, `README.zh-TW.md`, `CHANGELOG.md`

- [ ] **Step 1: Write `tests/e2e/test_secret_base_playwright.py`**

Verify:
- `test_secret_base_shares_single_60s_timer` (**Review Focus #3**): enter locker, wait 2s, switch to `我的秘密基地`, verify countdown keeps decreasing and only 1 `locker/enter` request was sent.
- Saving and re-applying a favorite outfit persists across page reload.
- Pure-tap placement of an unlocked `pet_companion` into slot 0 persists in both Secret Base and `STAGE_MAP` read-only mini preview.
- `test_secret_base_photo_card_export` (**Review Focus #5**): clicking `拍張合照卡` triggers a valid `download` event producing a non-empty `.png` with zero console/taint errors.

- [ ] **Step 2: Run full unit + Playwright E2E suite**

Run: `.venv/bin/pytest tests/unit/ -v && .venv/bin/pytest tests/e2e/test_secret_base_playwright.py tests/e2e/test_cute_rewards_playwright.py -v`
Expected: ALL PASS.

- [ ] **Step 3: Run Impeccable check & inspect Secret Base desktop/tablet capture**

Run `/home/oss-gp/.gemini/config/skills/impeccable/scripts/impeccable detect --json` on modified `web/` files and inspect captured screenshots for clipping, spacing, and Stitch alignment.

- [ ] **Step 4: Update `README.md`, `README.zh-TW.md`, and `CHANGELOG.md`**

Document V2.1.0 (3 favorite outfits, My Secret Base 5-slot photo scene, monotonic day-visit decorations, Stage Map mini preview, offline PNG photo card).
