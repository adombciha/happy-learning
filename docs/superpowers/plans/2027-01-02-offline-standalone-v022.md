# Meow Quest `v0.22.0` Offline Standalone & Demo Build Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use teamwork (already approved by user) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a zero-server, subpath-safe static PWA offline engine (`OfflineApiClient` + `IndexedDB`) and `tools/build_offline.py` bundler producing standalone `demo` (~15–25 MB) and `full` (~150 MB) artifacts without touching FastAPI Server mode behavior.

**Architecture:** All 20+ existing UI components stay untouched in business logic by introducing `web/js/asset_urls.js` (relative `./` vs root `/` URL resolution) and `createApiClient()` in `web/js/api_client.js`, which lazily loads `web/js/offline/offline_api_client.js` when `<script id="mq-offline-config">` or `?mode=offline` is present. Pure-JS modules under `web/js/offline/` port the exact puzzle, encounter, reward, and quota contracts verified against Python `app/services/` via a Node.js parity suite, while `tools/build_offline.py` packages `demo` (trimmed 12–16 stages with re-chained `unlock_after_stage_id` + 2 demo profiles) and `full` (160 stages + chapter/locale precache manifest) behind a hard privacy audit gate.

**Tech Stack:** Native ES Modules (zero build, zero npm deps), IndexedDB (`meow_quest_offline_v1`), Web Crypto API (SHA-256 PIN + recovery code hash), Service Worker (`web/sw.js`), Python 3.12 stdlib bundler (`tools/build_offline.py`), pytest + Node.js parity tests + Playwright E2E over stdlib HTTP server.

**Spec:** [`docs/superpowers/specs/2027-01-02-offline-standalone-v022-design.md`](file:///home/oss-gp/happy-learning/docs/superpowers/specs/2027-01-02-offline-standalone-v022-design.md)

## Global Constraints

- Zero new npm or Python dependencies; keep zero-build native ES Modules (no Vite/Webpack).
- Use `.venv/bin/python`, `.venv/bin/pytest`, `.venv/bin/ruff`, and `node --check`.
- Emit zero `/api/v1/*` network requests in offline mode; preserve FastAPI Server mode 100%.
- Hard privacy gate: `dist/offline/` must NEVER contain `world_registry/local/`, `data/`, `models/`, `certs/`, `.env`, or any personal family cat names or photos.
- All relative asset/font/JS/CSS references in offline builds must work under root `/` AND subpath `/happy-learning/` with zero 404s.
- Follow `DESIGN.md` accessibility rules (`>= 64×64px` pure-tap targets, `>= 16px` gaps, zero clinical grays, `overflow: visible` on `.zh-vertical`, `prefers-reduced-motion`).
- Write code comments in English; Traditional Chinese UI strings; update `README.md`, `README.zh-TW.md`, and `CHANGELOG.md` under `v0.22.0`.
- Do NOT run `git commit`, `git push`, `tools.build_pack`, or mutate `data/`, `world_registry/local/`, or `content_packs/active_pack.json`.

## Review Focus

1. **Subpath deployment (`/happy-learning/`) 404s**: Hardcoded `/world-assets/`, `/assets/`, `/styles/`, `/js/`, or `history.pushState("/parent/...")` breaks on GitHub Pages subpaths → pinned by Task 1 unit test + Task 6 subpath Playwright E2E.
2. **`data:` avatar URI corrupted by `?t=<timestamp>`**: Appending `?t=...` to an IndexedDB WebP `data:` URL breaks `<img>` rendering in `parent_dashboard.js` → pinned by Task 1 `resolveAvatarUrl()` unit test + Task 4 parent avatar test.
3. **Broken `unlock_after_stage_id` chain in trimmed `--mode demo` packs**: `curriculum_graph.json` only has 3 root stages; trimming to 12–16 stages without re-chaining leaves `demo_rookie` deadlocked → pinned by Task 5 `test_build_offline.py` reachability test.
4. **No-camera soft-lock on `chinese_quest_v1` `body_action` stages**: Without backend MediaPipe vision, `body_action` prompts would block completion → pinned by Task 3 encounter test + Task 4/6 pure-tap Playwright E2E.
5. **Non-HTTPS `navigator.serviceWorker` crash & forgotten `--mode full` PIN lockout**: Opening `full` build on plain HTTP LAN must gracefully skip SW registration without throwing, and setting a custom PIN in `--mode full` must generate a one-time recovery code hash for local reset → pinned by Task 2/4 unit tests + Task 6 Playwright E2E.

---

### Task 1: Subpath-Safe Asset URL Resolver & `createApiClient()` Factory

**Files:**
- Create: `web/js/asset_urls.js`
- Modify: `web/js/api_client.js` (append `createApiClient()`)
- Modify: `web/js/ui_workspace.js:1908`
- Modify: `web/js/parent_dashboard.js:154,1395,1704`
- Modify: `web/js/media_controller.js:220,468`
- Modify: `web/js/components/secret_base.js:38,698`
- Modify: `web/js/components/paper_doll_svg.js:43`
- Modify: `web/js/components/rule_puzzle.js:57`
- Modify: `web/js/components/grid_board_svg.js:22`
- Modify: `web/js/components/story_panels.js:15`
- Modify: `web/js/components/gear_locker.js:273,325`
- Modify: `web/js/components/english_quest.js:22`
- Modify: `web/js/components/mission_dispatch.js:19`
- Modify: `web/js/components/eco_comic.js:17`
- Modify: `web/js/components/boss_arena.js:37`
- Modify: `web/js/components/chinese_quest.js:23`
- Test: `tests/unit/test_offline_asset_urls.py`

**Interfaces:**
- Produces in `web/js/asset_urls.js`:
  - `getOfflineConfig() -> { mode: "demo"|"full", assetBase: string, packVersion: string, demoRelaxedQuota: boolean, showDemoBanner: boolean } | null`
  - `isOfflineMode() -> boolean`
  - `worldAssetUrl(relPath: string, sha8?: string) -> string`
  - `packAssetUrl(packVersion: string, relPath: string) -> string`
  - `poolJsonUrl(packVersion: string, poolId: string) -> string`
  - `resolveAvatarUrl(avatarUrl: string | null, cacheBust?: string | number) -> string | null`
  - `parentPageUrl() -> string` (`"./parent.html"` offline, `"/parent"` server)
  - `childPageUrl() -> string` (`"./index.html"` offline, `"/"` server)
- Produces in `web/js/api_client.js`:
  - `async createApiClient() -> ApiClient | OfflineApiClient`

- [ ] **Step 1: Write failing unit test `tests/unit/test_offline_asset_urls.py`**
  - Invoke Node.js ESM runner asserting:
    - Without `#mq-offline-config` / `?mode=offline`: `isOfflineMode() === false`, `worldAssetUrl("parts/badge_rookie.svg", "abcd1234") === "/world-assets/parts/badge_rookie.svg?v=abcd1234"`, `packAssetUrl("v1.9.0", "audio/a.m4a") === "/assets/v1.9.0/audio/a.m4a"`, `resolveAvatarUrl("/api/v1/profiles/x/avatar", 123) === "/api/v1/profiles/x/avatar?t=123"`.
    - With `#mq-offline-config` `{ mode: "demo", assetBase: ".", packVersion: "v1.9.0" }`: `isOfflineMode() === true`, `worldAssetUrl("parts/badge_rookie.svg", "abcd1234") === "./world-assets/parts/badge_rookie.svg?v=abcd1234"`, `packAssetUrl("v1.9.0", "audio/a.m4a") === "./pack-assets/audio/a.m4a"`, `poolJsonUrl("v1.9.0", "pool_s10_01") === "./pack-assets/pools/pool_s10_01.json"`, `resolveAvatarUrl("data:image/webp;base64,AAA", 123) === "data:image/webp;base64,AAA"` (never appends `?t=`).
    - Static grep check across `web/js/` confirms zero remaining hardcoded `"/world-assets/` or `"/assets/` outside `web/js/asset_urls.js`.
- [ ] **Step 2: Run test to verify failure**
  - Run: `.venv/bin/pytest tests/unit/test_offline_asset_urls.py -v` → Expected: FAIL (module missing).
- [ ] **Step 3: Implement `web/js/asset_urls.js`, add `createApiClient()` to `web/js/api_client.js`, and replace hardcoded URLs in all 14 JS files listed above.**
  - Note: keep `parent_dashboard.js:1588` calibration-frame URL server-only (hidden in offline mode in Task 4); replace `parent_dashboard.js:154,1704` with `resolveAvatarUrl()`.
  - Note: strip leading `world-assets/` or `assets/<ver>/` prefixes defensively inside `worldAssetUrl()` / `packAssetUrl()`.
- [ ] **Step 4: Run verification**
  - Run: `.venv/bin/pytest tests/unit/test_offline_asset_urls.py -v` and `node --check web/js/asset_urls.js web/js/api_client.js` → Expected: PASS.

---

### Task 2: IndexedDB Storage, Pack Store & Quota Engine

**Files:**
- Create: `web/js/offline/storage_idb.js`
- Create: `web/js/offline/pack_store.js`
- Create: `web/js/offline/quota_engine.js`
- Test: `tests/unit/test_offline_storage_and_quota.py`

**Interfaces:**
- Produces in `web/js/offline/storage_idb.js`:
  - `DB_NAME = "meow_quest_offline_v1"`
  - Stores: `profiles`, `stage_progress`, `variant_exposure`, `active_encounter_checkpoint`, `daily_missions`, `profile_reward_meta`, `profile_outfits`, `profile_secret_base`, `telemetry_events`, `parent_settings`, `avatars`
  - `class OfflineStorage` (supports browser IndexedDB and `{ inMemory: true }` adapter for Node tests): `open()`, `get(store, key)`, `put(store, value, key?)`, `delete(store, key)`, `getAll(store)`, `clear(store)`, `seedIfEmpty(seedData)`, `resetDemoData(seedData)`, `exportBackupJson()` (includes `profiles`, `stage_progress`, `variant_exposure`, `daily_missions`, `profile_reward_meta`, `profile_outfits`, `profile_secret_base`, `parent_settings`, `avatars` WebP data URLs; omits raw `telemetry_events`), `importBackupJson(payload)`, `hashSecret(text, salt)`, `verifySecret(text, record)`, `createRecoveryCode()`
- Produces in `web/js/offline/pack_store.js`:
  - `class PackStore({ config, fetchFn })`: `loadBootstrap()` (loads `curriculum_graph.json`, `audio_manifest.json`, `rule_feedback_catalog.json`, `world-assets/world_manifest.json`), `getPool(poolId)` (lazy-load + `Map` cache), `getStageSpec(stageId)`, `getCurriculumGraph()`, `getWorldManifest()`, `getAudioManifest()`, `getRuleFeedbackCatalog()`
- Produces in `web/js/offline/quota_engine.js`:
  - `computeProfileQuotaStatus(profile, telemetryAndSettings, nowTs, { demoRelaxedQuota })`
  - `evaluateHeartbeat(session, lastTouchAgeSec, nowTs, settings)`
  - `startLockerWindow(session, nowTs, settings)` / `isLockerWindowActive(session, nowTs)`

- [ ] **Step 1: Write failing unit test `tests/unit/test_offline_storage_and_quota.py`**
  - Verify all 11 stores work in-memory; `exportBackupJson()` includes `avatars` data URLs and excludes `telemetry_events`; `importBackupJson()` restores cleanly after overwrite; `hashSecret`/`verifySecret` + single-use recovery code reset works; `quota_engine.js` enforces standard turn cooldown/daily lock when `demoRelaxedQuota=false` and bypasses mandatory rest lock when `demoRelaxedQuota=true`.
- [ ] **Step 2: Run test to verify failure**
  - Run: `.venv/bin/pytest tests/unit/test_offline_storage_and_quota.py -v` → Expected: FAIL.
- [ ] **Step 3: Implement `storage_idb.js`, `pack_store.js`, and `quota_engine.js`.**
  - Align `quota_engine.js` defaults (`single_turn_minutes`, `turn_cooldown_minutes`, `daily_cap_minutes`, `locker_window_sec = 60`) with `app/services/quota_service.py`.
- [ ] **Step 4: Run verification**
  - Run: `.venv/bin/pytest tests/unit/test_offline_storage_and_quota.py -v` and `node --check web/js/offline/*.js` → Expected: PASS.

---

### Task 3: Pure-JS Puzzle, Encounter & Reward Engines + Cross-Language Parity Suite

**Files:**
- Create: `web/js/offline/puzzle_engine.js`
- Create: `web/js/offline/encounter_engine.js`
- Create: `web/js/offline/reward_engine.js`
- Test: `tests/unit/test_offline_parity.py`

**Interfaces:**
- Consumes: `OfflineStorage`, `PackStore`
- Produces in `web/js/offline/puzzle_engine.js`:
  - `initPuzzleState(variant)`, `applyPuzzleMove(variant, state, move)` (supports `tower_hanoi_v1`, `rule_grid_v1`, `math_path_v1`: move validation, undo, reset, BFS / naked-single hint, loop rescue, rule-check evaluation)
- Produces in `web/js/offline/encounter_engine.js`:
  - `startEncounter(storage, packStore, profile, stageId, { resume, nowTs })`
  - `submitAttempt(storage, packStore, profile, attemptPayload, { nowTs })` (handles all 9 interaction types: `two_lock_math_v1`, `micro_comic_v1`, `clock_face_v1`, `fraction_v1`, `tower_hanoi_v1`, `rule_grid_v1`, `math_path_v1`, `english_quest_v1`, `chinese_quest_v1`; converts `body_action` confirmation tap cleanly without camera)
- Produces in `web/js/offline/reward_engine.js`:
  - `getDailyMissions(storage, packStore, profileId, localDate, nowTs)`
  - `recordStageClearForRewards(storage, packStore, profileId, stageId, starsEarned, localDate, nowTs)`
  - `syncStarMilestones(storage, packStore, profileId, nowTs)` (idempotent retroactive unlock)
  - `claimDailyGift(storage, packStore, profileId, localDate, nowTs)` (non-duplicate, odd-claim wish-list animal priority, exhausted-pool graceful response, grace lock persistence)
  - `validateAndSaveOutfit(storage, packStore, profileId, slotIndex, payload, lockerActive, nowTs)`
  - `validateAndSaveSecretBase(storage, packStore, profileId, payload, lockerActive, nowTs)` (`0..4` unique slots, max 5 items, layer allowlist `pet_companion`, `hand_prop`, `chest_badge`)

- [ ] **Step 1: Write failing parity test `tests/unit/test_offline_parity.py`**
  - Run deterministic input fixtures against BOTH Python (`app/services/puzzle_engine.py`, `app/services/encounter_service.py`, `app/services/reward_service.py`) and Node.js (`web/js/offline/*.js`), asserting identical:
    - `tower_hanoi_v1`, `rule_grid_v1`, `math_path_v1` legal/illegal moves, hints, and completion.
    - All 9 encounter types' correct/incorrect grading, scaffold escalation (`L0 → L1 → L2 → guided_completion`), and stars earned.
    - `chinese_quest_v1` `body_action` pure-tap completion when offline.
    - Daily 3 missions completion, weak-spot waterfall ordering (`low_mastery → spaced_review → track_variety`), cumulative star milestone retroactive sync, odd-claim wish-list animal gift selection, and Secret Base allowlist/duplicate rejection.
- [ ] **Step 2: Run test to verify failure**
  - Run: `.venv/bin/pytest tests/unit/test_offline_parity.py -v` → Expected: FAIL.
- [ ] **Step 3: Implement `puzzle_engine.js`, `encounter_engine.js`, and `reward_engine.js`.**
  - Keep functions pure/deterministic (injectable `nowTs` / `rng`) so parity tests run cleanly without flaky timing.
- [ ] **Step 4: Run verification**
  - Run: `.venv/bin/pytest tests/unit/test_offline_parity.py -v` and `node --check web/js/offline/*.js` → Expected: PASS.

---

### Task 4: `OfflineApiClient` & Offline-Compatible Child/Parent UI

**Files:**
- Create: `web/js/offline/offline_api_client.js`
- Modify: `web/js/ui_workspace.js` (use `createApiClient()`, skip pairing/camera in offline mode, add Demo banner + `重置體驗` + `家長後台` button in `demo`, compact `家長後台` link in `full`, safe HTTPS/localhost-only SW registration)
- Modify: `web/js/components/login_scanner.js` (empty-DB welcome card for offline `full` mode linking to `./parent.html` + one-tap default starter profile creation)
- Modify: `web/js/components/chinese_quest.js` (pure-tap `>= 64px` action choice cards for `body_action` when offline/no-camera)
- Modify: `web/js/parent_dashboard.js` (use `createApiClient()`, hash routing instead of `history.pushState("/parent/...")` offline, hide camera/biometrics/calibration/`/dev/font-audit`, add Backup/Restore JSON UI, Demo PIN `1234` hint vs `full` first-run PIN + one-time recovery code UI, chapter/locale selective precache UI, Blob JSON/CSV download exports, `<canvas>` WebP avatar crop into IDB `avatars`)
- Test: `tests/unit/test_offline_api_client.py`

**Interfaces:**
- Consumes: `OfflineStorage`, `PackStore`, `quota_engine.js`, `encounter_engine.js`, `reward_engine.js`, `asset_urls.js`
- Produces:
  - `export class OfflineApiClient` implementing every method signature of `ApiClient` in `web/js/api_client.js`, plus `exportBackup()`, `importBackup(jsonObj)`, `resetDemo()`, `isPinConfigured()`, `setupInitialPin(pin)`, `resetPinWithRecoveryCode(code, newPin)`, `getPrecacheGroups()`.
  - `sendVisionFrame` / `faceScan` / `sendVisionAction` return `{ ml_available: false }` safely without network requests.

- [ ] **Step 1: Write failing unit test `tests/unit/test_offline_api_client.py`**
  - Verify `OfflineApiClient` method-name parity against `ApiClient.prototype`, zero `fetch("/api/v1/...")` calls across a full demo flow (`getProfiles`, `startSession`, `startEncounter`, `submitAttempt`, `enterLocker`, `updateEquipment`, `saveOutfit`, `saveSecretBase`, `claimDailyGift`, `parentLogin`, `createParentProfile`, `updateParentProfile`, `archiveParentProfile`, `updateParentSettings`, `getParentOverview`, `exportBackup`, `importBackup`, `resetDemo`), Demo PIN `1234` behavior, and `full` mode initial PIN setup + one-time recovery code reset (and reuse rejection).
- [ ] **Step 2: Run test to verify failure**
  - Run: `.venv/bin/pytest tests/unit/test_offline_api_client.py -v` → Expected: FAIL.
- [ ] **Step 3: Implement `offline_api_client.js` and update `ui_workspace.js`, `login_scanner.js`, `chinese_quest.js`, and `parent_dashboard.js`.**
  - Ensure SW registration checks `window.isSecureContext && "serviceWorker" in navigator` and registers `./sw.js` with relative scope `./` inside a safe `try/catch`.
  - Ensure `parent_dashboard.js` uses `resolveAvatarUrl()` everywhere and never calls `history.pushState` with root `/parent/...` when `isOfflineMode()`.
  - Ensure `chinese_quest.js` renders clear `>= 64px` pure-tap action cards for `body_action` when `!visionEnabled || isOfflineMode()`.
- [ ] **Step 4: Run verification**
  - Run: `.venv/bin/pytest tests/unit/test_offline_api_client.py -v` and `node --check web/js/offline/offline_api_client.js web/js/ui_workspace.js web/js/parent_dashboard.js web/js/components/login_scanner.js web/js/components/chinese_quest.js` → Expected: PASS.

---

### Task 5: Static Bundler (`tools/build_offline.py`), PWA Assets & Privacy Gate

**Files:**
- Create: `web/manifest.webmanifest`
- Create: `web/sw.js`
- Create: `tools/build_offline.py`
- Test: `tests/unit/test_build_offline.py`

**Interfaces:**
- Produces CLI:
  ```bash
  .venv/bin/python -m tools.build_offline --pack-version <ver> --mode demo|full --out dist/offline [--base-path .]
  ```
- Output layout inside `--out`:
  - `index.html`, `parent.html` (with injected `<script id="mq-offline-config" type="application/json">`, relative `./` CSS/JS/`@font-face`, manifest link; NO `font_audit.html`)
  - `styles/`, `js/` (incl. `js/offline/`)
  - `manifest.webmanifest`, `sw.js`, `precache_manifest.json` (grouped by chapter + audio locale `en-US` / `cmn-TW` for iOS Safari selective precache)
  - `world-assets/` (copied from public `world_registry/assets/` only) + synthesized `world-assets/world_manifest.json` (incl. `rewards_copy`, `world_assets_sha8`, public `characters`, `vehicles`, `bosses`, `biomes`, `sfx`, `mission_dispatch`, `avatar_parts`)
  - `pack-assets/` (`curriculum_graph.json`, `audio_manifest.json`, `rule_feedback_catalog.json`, `pools/*.json`, `audio/*.m4a`, `BpmfSubset.woff2`)
  - `demo_seed.json` (only in `--mode demo`: `demo_hero` with all demo stages unlocked, cute outfits, wish-list pets, 1 immediately claimable gift, decorated secret base; `demo_rookie` starting from each track's root stage)

- [ ] **Step 1: Write failing unit test `tests/unit/test_build_offline.py`**
  - Test `--mode demo` against active pack `content_packs/v1.9.0` (or synthetic fixture if absent):
    - Output covers all 4 tracks & all 9 interaction types across 12–16 stages; total size `<= 30 MB` (target 15–25 MB).
    - Every `unlock_after_stage_id` in trimmed `curriculum_graph.json` is either `null` (at least 1 root per track) or points to an included stage with no cycles (reachable from roots).
    - Every referenced pool JSON & audio `.m4a` file exists inside `pack-assets/`.
    - `font_audit.html` is absent; `#mq-offline-config` JSON is injected cleanly in `index.html` and `parent.html`.
    - Privacy gate rejects (exit non-zero) any injected forbidden file/name from `world_registry/local/`, `data/`, `models/`, or personal cat names.
  - Test `--mode full` structure: `showDemoBanner: false`, `demoRelaxedQuota: false`, no `demo_seed.json`, `precache_manifest.json` includes chapter + locale groups.
- [ ] **Step 2: Run test to verify failure**
  - Run: `.venv/bin/pytest tests/unit/test_build_offline.py -v` → Expected: FAIL.
- [ ] **Step 3: Implement `web/manifest.webmanifest`, `web/sw.js`, and `tools/build_offline.py`.**
  - `sw.js`: relative `./` App Shell + font + SVG + SFX precache on install, `stale-while-revalidate` for `./pack-assets/audio/*.m4a`, message listener `{ type: "PRECACHE_GROUP", urls: [...] }` with graceful quota-exceeded reporting.
  - `build_offline.py`: read active pack strictly read-only; never touch `content_packs/active_pack.json`, `world_registry/local/`, `data/`, or `models/`; hard privacy audit before returning 0.
- [ ] **Step 4: Run verification**
  - Run: `.venv/bin/pytest tests/unit/test_build_offline.py -v` and `.venv/bin/ruff check tools/build_offline.py tests/unit/test_build_offline.py` → Expected: PASS.

---

### Task 6: Zero-Server Subpath Playwright E2E, Regression & `v0.22.0` Docs

**Files:**
- Create: `tests/e2e/test_offline_standalone_playwright.py`
- Modify: `README.md`
- Modify: `README.zh-TW.md`
- Modify: `CHANGELOG.md`

**Interfaces:**
- Verifies the complete `dist/offline` artifact served by Python `http.server` mounted at `/happy-learning/` (NO FastAPI process running).

- [ ] **Step 1: Write `tests/e2e/test_offline_standalone_playwright.py`**
  - Test 1 (`--mode demo` under `/happy-learning/`):
    - Intercept network requests; assert **0 requests to `/api/v1/*`** and **0 HTTP >= 400 / console / page errors**.
    - Verify Demo banner + `重置體驗` + `家長後台` button; skip pairing/camera straight to avatar grid (`demo_hero`, `demo_rookie`).
    - Enter `demo_hero`: open claimable daily gift box, open Gear Locker & Secret Base (single 60s timer), play a stage including `chinese_quest_v1` `body_action` pure-tap completion.
    - Open `./parent.html` with PIN `1234`: verify camera/biometrics/calibration/`font_audit` hidden, toggle SFX/Zhuyin, create child profile, export backup JSON, reset demo and verify restoration.
    - Verify `>= 64px` pure-tap target size and `prefers-reduced-motion` safety.
  - Test 2 (`--mode full` empty-DB welcome card under `/happy-learning/`):
    - Verify friendly empty-DB welcome card navigates to `./parent.html`, allows setting initial custom PIN + shows one-time recovery code, creates starter profile, and survives reload via IndexedDB.
- [ ] **Step 2: Run E2E and full verification suite**
  - Run:
    - `.venv/bin/pytest tests/e2e/test_offline_standalone_playwright.py -v`
    - `.venv/bin/pytest tests/unit/ -v` (with isolated env vars `TLS_CERT_FILE="" TLS_KEY_FILE="" APP_HOST="127.0.0.1"` if needed for legacy `.env` tests)
    - `.venv/bin/pytest tests/e2e/test_m1_gameplay_playwright.py tests/e2e/test_cute_rewards_playwright.py tests/e2e/test_secret_base_playwright.py -v`
    - `.venv/bin/ruff check app/ tools/ tests/unit/`
    - `node --check` on all new/modified JS files
- [ ] **Step 3: Update `README.md`, `README.zh-TW.md`, and `CHANGELOG.md` under `v0.22.0`**
  - Document `tools.build_offline` CLI (`--mode demo` / `--mode full`), GitHub Pages subpath deployment, Demo PIN `1234`, full-mode first-run PIN + one-time recovery code, backup/restore JSON, and privacy audit guarantee.
- [ ] **Step 4: Final hygiene check**
  - Confirm `git status` shows zero modifications to `data/`, `world_registry/local/`, `content_packs/active_pack.json`, zero commits/pushes, and zero personal cat names in tracked files.
