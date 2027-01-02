# Changelog

All notable changes to **Meow Quest: Cat Rescue Squad (Happy Learning)** will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Changed

- **Dual-Axis Locale Unification (`app/services/locale_service.py`, `web/js/locale_prefs.js`)**:
  - Consolidated `ui_language` × `voice_locale` manifest loading (`load_locales_manifest(strict=...)`), registry lookups, preference precedence (`resolve_global_locale_prefs()`, `resolve_effective_display_prefs()`), legacy projections (`language_from_legacy_zhuyin()`, `voice_from_legacy_speech()`, `legacy_zhuyin_from_language()`, `legacy_speech_from_voice()`), and bidirectional 4-way write mirroring (`mirror_global_locale_updates()`, `mirror_profile_locale_overrides()`) into `app/services/locale_service.py`, delegated from `app/services/profile_service.py`, `app/routes/health.py`, and `app/routes/parent.py`.
  - Added Node-safe pure ESM `web/js/locale_prefs.js` owning the single JS `BUILTIN_FALLBACK_MANIFEST`, precedence/mirroring helpers (`resolveGlobalDisplayPrefs()`, `resolveWorkspaceDisplayPrefs()`, `mirrorGlobalLocaleSettings()`, `mirrorProfileLocaleOverrides()`), and `localStorage` wrappers (`DEMO_LANGUAGE_STORAGE_KEY`, `DEMO_VOICE_STORAGE_KEY`, `PARENT_LANGUAGE_STORAGE_KEY`); removed hardcoded locale codes in `web/js/ui_workspace.js` and redundant `zhSpeechMode` prop threading across `ui_workspace.js`, `mission_dispatch.js`, `story_panels.js`, `eco_comic.js`, `english_quest.js`, and `chinese_quest.js`.
- **Backend Settings/Parent Deepening, `VisionPort` Seam Closure & `ContentLoader` Caching (`app/services/settings_service.py`, `parent_service.py`, `vision_port.py`, `content_loader.py`)**:
  - Created `app/services/settings_service.py` to own all `parent_settings` SQL reads/writes (consolidating all 12 raw SQL sites across `app/routes/`, `app/services/`, `app/cli.py`, and `app/db/`) and canonical redaction (`REDACTED_SETTING_KEYS`, `read_all_safe_settings()`, `export_redacted_settings()`).
  - Extracted parent dashboard business logic into `app/services/parent_service.py`, keeping `app/routes/parent.py` as thin HTTP adapters.
  - Promoted `get_session_summary()`, `clear_session()`, and `pop_expression_to_persist()` onto `VisionPort` (`NullVisionPort` and `VisionManager`), eliminating `.engine` bypasses in `parent.py`, `sessions.py`, and `vision.py`, and routed `vision.py` expression telemetry persistence through `telemetry_service.record_expression_reaction()`.
  - Moved cached `get_rewards_copy()` and `get_visible_avatar_parts()` onto `ContentLoader`, removing duplicate disk reads and part filtering in `reward_service.py` and `encounter_service.py`.
- **Centralized Content-Pack Traversal & World-Registry Deduplication (`app/services/pack_walker.py`, `content_loader.py`, `web/js/chapter_defaults.js`)**:
  - Added pure-stdlib `app/services/pack_walker.py` (`CueRef`, `IvsTextRef`, `iter_variant_cues()`, `iter_pack_cues()`, `iter_variant_ivs_texts()`, `iter_pack_ivs_texts()`, `collect_cue_asset_and_variant_ids()`, `unwrap_rule_feedback_catalog()`), replacing 7 parallel payload walkers across `tools/build_audio_gemini.py`, `tools/compile_bpmf_font.py`, `tools/expand_and_validate.py`, `tools/build_offline.py`, and `parent_service.get_font_audit_data()`.
  - Deduplicated `DEFAULT_REWARDS_COPY`, `DEFAULT_CHAPTER_TITLES`, `DEFAULT_CHAPTER_TITLES_EN`, `load_rewards_copy_from_dir()`, `compute_world_assets_sha8()`, and `build_public_world_manifest()` in `app/services/content_loader.py` (reused by `tools/build_offline.py` and `telemetry_service.py`), added `web/js/chapter_defaults.js` shared across JS views/dashboards/offline telemetry, and kept stage cue extraction solely in `web/js/media_controller.js` (`extractCuesFromStageData()`).
- **Headless Child-Workspace Coordinator & Stateless Views (`web/js/workspace_coordinator.js`, `web/js/views/*.js`)**:
  - Extracted `WorkspaceCoordinator` in `web/js/workspace_coordinator.js` (folding `TwoLayerStateMachine` internally behind injected `api`, `media`, `captureFrame`, `timers`, `localePrefs`, `onSnapshot`, and `onBeforeUnloadGuard` adapters, emitting plain snapshots with `changeKind: "chrome" | "full"` and zero DOM/auto-boot side effects on import).
  - Extracted stateless DOM view modules `web/js/views/stage_map_view.js`, `daily_missions_view.js`, and `gift_modal_view.js`, keeping `web/js/ui_workspace.js` as a thin browser DOM shell; replaced the source-rewriting temp `.mjs` hack in `tests/unit/test_ui_stage_clear_state_persistence.py` with direct Node ESM seam tests importing `WorkspaceCoordinator` and `views/*.js`.
- **Capability-Driven Transport Seam & Modular Offline Parity (`web/js/api_client.js`, `telemetry_queue.js`, `web/js/offline/offline_{auth,profiles,telemetry}.js`)**:
  - Added uniform `getCapabilities()`, `getTransportCapabilities()`, `downloadReport()`, `isPinConfigured()`, and `getPrecacheGroups()` parity across `ApiClient` and `OfflineApiClient`, removing direct `this.offline` / `isOfflineMode()` / `getOfflineConfig()` branching from `parent_dashboard.js`, `ui_workspace.js`, `workspace_coordinator.js`, and `chinese_quest.js`.
  - Extracted shared `TelemetryQueue` (`web/js/telemetry_queue.js`) and split `web/js/offline/offline_api_client.js` into `offline_auth.js` (`OfflineParentAuthManager`), `offline_profiles.js`, and `offline_telemetry.js`.
- **Media Playback Collapse & Shared Bounded-JPEG Capture (`web/js/media_controller.js`, `web/js/capture_jpeg.js`)**:
  - Merged duplicate playback paths into `_playBuffer()` and removed dead `playCueWithOptionalZh()` and the legacy positional `preloadStageAudio()` overload in `web/js/media_controller.js` (updating `web/js/components/rule_puzzle.js` and `tests/unit/test_media_preload_abort_regression.py`).
  - Extracted shared 480px bounded-JPEG capture module `web/js/capture_jpeg.js` (`captureElementToJpegBlob()`, `createFrameCapturer()`, `readFileAsImage()`) consumed by both `web/js/ui_workspace.js` and `web/js/parent_dashboard.js`.

### Fixed

- Fixed `web/js/parent_dashboard.js` invalid legacy fallback voice code (`"zh-TW+en-US"`) by routing through `locale_prefs.voiceFromLegacySpeech()`.
- Fixed `app/routes/health.py` vs. `app/services/profile_service.py` legacy `zh_speech_mode == "off"` mapping drift by unifying legacy voice projection in `app/services/locale_service.py`.
- Fixed `app/services/telemetry_service.py` redacted report export (`export_redacted_report()`) so `pin_failed_attempts` and `pin_locked_until_ts` are redacted alongside `pin_hash_scrypt` via `settings_service.REDACTED_SETTING_KEYS`.
- Fixed `get_font_audit_data()` (in `app/services/parent_service.py` via `pack_walker.iter_pack_ivs_texts()`) to include `micro_comic_v1` `payload.panels[].cue` and avoid double-iterating `payload.options`.
- Fixed `MediaController._ensureAudioContext()` (`web/js/media_controller.js`) to unlock `AudioContext.resume()` across desktop and WebKit browsers during `initMedia()` (preserving strict `getUserMedia` -> `AudioContext.resume` -> `audioSession` order) while keeping background preloads non-unlocking.
- Fixed Stage Map short-viewport layout (`1280x800` and `1024x768`) in `web/styles/workspace.css`, `web/js/ui_workspace.js`, and `web/js/views/stage_map_view.js` to stay within zero vertical scroll while preserving `>= 64px` touch targets and the `6px` row/column gap on `.mq-chapter-tabs` (`>= 5.5px`).
- Updated `tests/e2e/test_english_quest_playwright.py` paper-doll layer order assertion to match the canonical 10-layer `PAPER_DOLL_LAYERS` Z-order shipped in `v0.21.0`.

## [0.23.0] - 2027-01-02

### Added

- **Independent Dual-Axis i18n (`ui_language` × `voice_locale`) & 5-Layer Extensibility Architecture**:
  - **Capability-Driven Registry & Zero-Dependency `i18n.js` (`web/locales/index.json`, `zh-TW.json`, `en-US.json`, `web/js/i18n.js`, `app/routes/assets.py`, `app/routes/health.py`)**: Added single-source `web/locales/index.json` declaring `languages[]` (`zh-TW-bpmf` with Zhuyin, `zh-TW` without Zhuyin, `en-US` English; `show_en_subtitle: false` on both `zh-TW-bpmf` and `zh-TW` for pure-Chinese display) and `voices[]` (`en-US`, `cmn-TW`, `en-US+cmn-TW-tap`, `en-US+cmn-TW-auto`, `off`), unauthenticated `GET /api/v1/locales` + path-contained `GET /locales/{file_path:path}`, native `Intl.PluralRules` / `Intl.NumberFormat` / `Intl.DateTimeFormat`, and 3-tier `pickLocalized()` (optional `content_overlay_file` -> inline `obj.i18n` -> co-located suffixes -> cycle-guarded `fallback_language`).
  - **Database Migration `006_learning_ui_locale.sql` & Backend Parity (`app/services/profile_service.py`, `content_loader.py`, `reward_service.py`, `telemetry_service.py`, `vision_port.py`, `attention_engine.py`, `manager.py`)**: Added nullable `ui_language` / `voice_locale` columns with one-time backfill for explicit legacy overrides (no hardcoded SQL `CHECK`), bidirectional legacy API write mirroring (`show_zhuyin` / `zh_speech_mode`), optional `LocalNameOverrides` English/`i18n` fields preserving generic `display_name_en`/`role_callsign`, `rewards_copy` export in `to_manifest_dict()` and `ParentOverviewResponse`, dynamic `daily_missions` title resolution by `kind`, `title_en` on diagnostics/progress/hotspots/exports, and additive `VisionActionResponse.feedback_code` mapped to `vision_feedback.*` dictionary keys.
  - **Full Bilingual Content Completion & Validator (`world_registry/`, `content_src/`, `tools/expand_and_validate.py`)**: Added Grade-2-appropriate `*_en` translations across 220 `avatar_parts`, 20 `biomes`, 20 `bosses`, 7 `characters`, 4 `vehicles`, `rewards_copy`, 20 chapters / 160 stages, 40 `zh_*.json` pools / 242 variants (including 65 `anchor_blocks[].label_en`), 72 `math_path_v1` rule-check options, and 3 `micro_comic_v1` `theme_badge_en` fields; extended `expand_and_validate.py` to enforce bilingual completeness, alignment, dictionary symmetry, `fallback_language` cycle safety, zero Chinese leaks in `*_en`, and zero personal names.
  - **Attribute-Driven CSS, Multi-Locale Audio Routing & Frontend UI (`web/styles/base.css`, `web/js/media_controller.js`, `ui_workspace.js`, `parent_dashboard.js`, `web/js/components/*.js`)**: Switched `.zh-vertical` to horizontal via `body[data-writing-mode="horizontal"]` with CSS logical properties; implemented `resolveAudioFile()` and `resolveCuePlaybackPlan()` locking `english_quest_v1` target audio to `en-US` and blocking `zh_story_*`/`zh_evidence_*` when `allow_zh_story_audio === false`; added non-spoiling L0 `english_quest_v1` prompts hiding `hint_zh` under `en-US`; hid English subtitles on pure-Chinese modes; replaced split Zhuyin/speech toggles in `parent.html` with independent `select-global-ui-language` and `select-global-voice-locale` controls (plus per-child overrides); and added quick switchers strictly on pre-login, `parent.html`, and Demo headers.
  - **Offline Standalone Parity (`web/js/offline/`, `tools/build_offline.py`, `web/sw.js`)**: Dynamically copies and precaches `web/locales/index.json`, every `resource_file`, and non-null `content_overlay_file`; mirrors dual-axis resolution and `feedback_code` in `OfflineApiClient`; zero new TTS spend (keep `--with-zh-audio` when running `tools.build_pack` to retain all 3,087 existing `cmn-TW` `.m4a` clips).
  - **Tests**: Added `tests/unit/test_bilingual_locales.py`, `tests/unit/test_bilingual_content.py`, `tests/unit/test_profile_ui_locale.py`, `tests/unit/test_media_audio_routing.py`, and `tests/e2e/test_bilingual_locale_playwright.py`; aligned `test_zhuyin_and_zh_audio_playwright.py` and `test_offline_standalone_playwright.py` selectors to the new dual-axis controls.

### Fixed

- Awaited async `setLanguage()` calls across `web/js/ui_workspace.js` and `web/js/parent_dashboard.js` so locale dictionaries load before re-render, cleared stale `PARENT_LANGUAGE_STORAGE_KEY` on global parent language updates, and fixed the legacy fallback voice code mapping from invalid `"zh-TW+en-US"` to `"en-US+cmn-TW-tap"` / `"en-US+cmn-TW-auto"`.

## [0.22.0] - 2027-01-02

### Added

- **Zero-Server Offline Standalone PWA & Demo Build (`--mode demo` / `--mode full`)**:
  - **Subpath-Safe Asset Resolution & Client Factory (`web/js/asset_urls.js`, `web/js/api_client.js`)**: Added Node-safe `getOfflineConfig()`, `isOfflineMode()`, `getAssetBase()`, `worldAssetUrl()`, `packAssetUrl()`, `poolJsonUrl()`, `resolveAvatarUrl()` (preserving `data:`/`blob:` URIs verbatim without `?t=`), `parentPageUrl()`, and `childPageUrl()`, plus `createApiClient()` factory switching seamlessly between `ApiClient` (FastAPI server) and `OfflineApiClient` (`#mq-offline-config` or `?mode=offline`) across all 14 frontend JS modules without breaking root `/` or subpath `/happy-learning/` deployments.
  - **IndexedDB Persistence, Pack Store & Quota Engine (`web/js/offline/storage_idb.js`, `pack_store.js`, `quota_engine.js`)**: Implemented browser IndexedDB (`meow_quest_offline_v1`) + Node `{ inMemory: true }` parity storage across 11 object stores (`profiles`, `stage_progress`, `variant_exposure`, `active_encounter_checkpoint`, `daily_missions`, `profile_reward_meta`, `profile_outfits`, `profile_secret_base`, `telemetry_events`, `parent_settings`, `avatars`), Web Crypto SHA-256 PIN & single-use `XXXX-XXXX` recovery code helpers, `mq_offline_backup_v1` export/import, `PackStore` lazy pool loader, and `demoRelaxedQuota` vs. standard ADHD cooldown/daily quota enforcement.
  - **Pure-JS Gameplay Parity Engines (`web/js/offline/puzzle_engine.js`, `encounter_engine.js`, `reward_engine.js`)**: Ported deterministic `tower_hanoi_v1`, `rule_grid_v1`, and `math_path_v1` rule engines, all 9 encounter interaction types (including pure-tap `chinese_quest_v1` `body_action`), SHA-256 deterministic shuffle-bag draws, boss recharge & stage clear star scoring, reasoning telemetry emission, and Daily 3 Missions / surprise gift box / star milestones / outfits / Secret Base validation.
  - **Zero-Network `OfflineApiClient` & Offline UI Integration (`web/js/offline/offline_api_client.js`, `ui_workspace.js`, `parent_dashboard.js`, `login_scanner.js`, `chinese_quest.js`)**: Delivered full `ApiClient` method parity with zero `/api/v1/*` requests, `demo_hero` & `demo_rookie` auto-seeding + `重置體驗` Demo banner + default PIN `1234` in `--mode demo`, empty-DB starter welcome card (`前往家長後台建立角色` / `一鍵建立預設新手角色`) + first-run custom PIN setup + single-use recovery code in `--mode full`, hash routing (`#/status`, `#/enroll`), `<canvas>` 512×512 EXIF-stripped WebP avatar cropping, JSON backup export/restore, `Blob` CSV/JSON report downloads, and selective chapter/locale (`en-US` / `cmn-TW`) PWA precache controls (`離線語音預先快取`).
  - **PWA Manifest, Service Worker & Static Bundler (`web/manifest.webmanifest`, `web/sw.js`, `tools/build_offline.py`)**: Added relative `./` PWA manifest, `cache-first` shell + `stale-while-revalidate` `.m4a` Service Worker with `PRECACHE_GROUP` quota handling, and `tools.build_offline` CLI (`--pack-version`, `--mode demo|full`, `--out`, `--base-path`) building trimmed ~15–25 MB 15-stage demo bundles or complete 160-stage / 330-pool full bundles with a hard privacy audit gate excluding `world_registry/local/`, `data/`, `models/`, `certs/`, `.env`, `backups/`, `build_cache/`, and `font_audit.html`.
  - **Tests**: Added `tests/unit/test_offline_asset_urls.py`, `tests/unit/test_offline_storage_and_quota.py`, `tests/unit/test_offline_parity.py`, `tests/unit/test_offline_api_client.py`, `tests/unit/test_build_offline.py`, and subpath Playwright E2E suite `tests/e2e/test_offline_standalone_playwright.py` (mounted at `/happy-learning/` with zero FastAPI server).

## [0.21.0] - 2027-01-02

### Added

- **Milestone 1 — Cute 10-Layer Q-Version Paper Doll, Daily 3 Missions, Surprise Gift Box, Star Milestones & Non-Interrupting SFX**:
  - Added database migration `app/db/migrations/005_learning_cute_rewards.sql` (`learning.db` -> `PRAGMA user_version = 5`) creating `daily_missions`, `profile_reward_meta`, `profile_outfits`, and `profile_secret_base` tables compatible with dynamic multi-child profiles.
  - Extended `app/schemas.py` with 10-layer `LayerName` (`scene_bg`, `vehicle_frame`, `cape_back`, `uniform_body`, `face_portrait`, `eyewear`, `headgear`, `chest_badge`, `hand_prop`, `pet_companion`), `UnlockSource` (`stage`, `daily_gift`, `star_milestone`), `PartRarity` (`common`, `cute`, `special`), `MissionReasonCode`, daily mission/gift schemas, `ParentSettingsUpdate.sfx_enabled`, and `TwinDiagnostics.daily_missions_summary`.
  - Added `app/services/reward_service.py` implementing:
    - **Daily 3 Missions** (`explore_new`, `animal_helper_review`, `earn_stars` supporting both new stars and stage replays) with a silent 4-tier weak-spot waterfall (`expression_puzzled` over 14 days -> `low_mastery` -> `spaced_review` >= 5 days -> `track_variety`) wrapped strictly as positive animal helper requests in child UI.
    - **Non-Duplicate Surprise Gift Box** (`POST /api/v1/sessions/{session_id}/daily-gift/claim`): persists earned gift dates across `grace`/lockout days in `unclaimed_gift_dates_json`, prioritizes unowned `WISHLIST_PET_PART_IDS` on odd claims (`1, 3, 5, ...`), falls back to remaining `daily_gift` and `star_milestone` pools, and handles exhausted pools cleanly (`already_collected_all=True`).
    - **Cumulative Star Milestones**: `sync_star_milestones()` sums `stage_progress.stars` without ever deducting stars and unlocks `star_milestone` items (`5..60` stars) both on stage clear and retroactively at `POST /api/v1/sessions/start`.
  - Updated `app/services/encounter_service.py`, `app/services/telemetry_service.py`, `app/routes/sessions.py`, and `app/routes/parent.py` for `visible_avatar_parts()`, `daily_gift` 1-tap equip bypassing the 60s locker timer while keeping IDOR/ownership/layer checks, `sfx_enabled` setting, and parent-only daily mission `reason_code` diagnostics.
  - Upgraded `world_registry/avatar_parts.json` with **38 new cute reward items** (220 total parts: 9 `pet_companion` including 7 wish-list animals, 7 matching `headgear` animal hoods, 10 `hand_prop`, 8 `scene_bg`, 2 `chest_badge`, 2 `cape_back`), curated WebP-in-SVG `world_registry/assets/characters/red_panda.svg` and 7 cutout `world_registry/assets/parts/pet_*.svg` companions, 8–10 warm storybook SVG archetypes per layer in `tools/generate_placeholder_assets.py`, and 2 new stdlib WAV chimes (`sfx_equip_pop.wav`, `sfx_gift_open.wav`) in `world_registry/sfx.json`.
  - Added pure-Hanzi IVS copy registry `world_registry/rewards_copy.json`, expanded `content_src/dict/bpmfvs_map.json` and `base_charset_tw_g2.txt`, and updated `tools/expand_and_validate.py` (`validate_world_asset_references()`) and `tools/compile_bpmf_font.py` (`validate_pure_hanzi_ivs()`).
  - Upgraded `web/js/components/paper_doll_svg.js` to the 10-layer plush Q-version chibi SVG rig (with bounded `pet_companion` placement beside the doll's feet, equip bounce, and idle animation), `web/js/media_controller.js` (`preloadSfx()` + independent non-interrupting `playSfx()` `GainNode` channel), `web/js/components/gear_locker.js` (layer filter tabs + pastel locked silhouettes with unlock hints), `web/js/ui_workspace.js` (Stage Map daily 3-mission bar, `DAILY_GIFT_UNBOX` celebration modal, retroactive star toast), `web/js/parent_dashboard.js` (`sfx_enabled` toggle + parent-only mission `reason_code` card), and `web/styles/workspace.css`.
  - Added M1 unit and Playwright E2E suites (`tests/unit/test_cute_rewards_schema.py`, `test_reward_service.py`, `test_rewards_api.py`, `test_cute_assets_and_validation.py`, `test_media_sfx.py`, `tests/e2e/test_cute_rewards_playwright.py`) and updated `tests/unit/test_db_and_config.py` (`user_version = 5`) and `tests/e2e/test_m1_gameplay_playwright.py` (10-layer Z-order).

- **Milestone 2 — 3 Favorite Outfits & My Secret Base 5-Slot Photo Scene**:
  - Extended `app/schemas.py`, `app/services/reward_service.py`, `app/routes/profiles.py`, and `app/routes/sessions.py` with `PUT /api/v1/profiles/{profile_id}/outfits/{slot_index}` (`1..3`) and `PUT /api/v1/profiles/{profile_id}/secret-base` (`0..4` unique slots, max 5 items, `ALLOWED_SECRET_BASE_LAYERS = {"pet_companion", "hand_prop", "chest_badge"}`, `scene_bg` validation, IDOR & active locker window checks), hydrating `outfits` and `secret_base` in `SessionStartResponse`.
  - Added `web/js/components/secret_base.js` (`renderSecretBase`, `renderSecretBaseMiniPreview`, `exportSecretBasePhotoCard` offline 1280×800 `<canvas>` PNG export with same-origin avatar inlining and safe fallback), integrated dual `換裝穿搭` / `我的秘密基地` tabs and the 3-slot Favorite Outfits preset bar into `web/js/components/gear_locker.js` and `web/js/ui_workspace.js` (preserving the single 60s ADHD locker timer across tab switches and rendering monotonic `reward_days_completed` treehouse decorations + Stage Map mini preview).
  - Added M2 tests (`tests/unit/test_secret_base_outfits.py`, `tests/e2e/test_secret_base_playwright.py`) and updated `tests/unit/test_openapi_contract.py`.

## [1.9.0] - 2027-01-02

### Added

- **Local 52-d Blendshapes Expression Calibration & Parent-Only Question-Reaction Analytics**:
  - Added `app/db/migrations/002_biometrics_expressions.sql` (`biometrics.db` -> `PRAGMA user_version = 2`, table `expression_prototypes` storing pure **208-byte** float32 vectors, zero photos) and `app/db/migrations/004_learning_expression_telemetry.sql` (`learning.db` -> `PRAGMA user_version = 4`, adding `'expression_reaction'` to `telemetry_events.event_type`).
  - Added pure-Python `app/vision/expression_engine.py` (`BLENDSHAPE_NAMES`, `pack_blendshapes_208b`, `unpack_blendshapes_208b`, zero-shot heuristic scoring for `FOCUSED` / `HAPPY` / `PUZZLED` / `DISCOURAGED`, personalized centroid cosine blending, and `ExpressionSessionTracker` EMA smoothing & throttling).
  - Extended `app/vision/worker.py` (`attention_frame` piggybacks all 52 blendshapes with zero extra inference + `extract_blendshapes` IPC), `app/vision/enroll_helper.py` (`extract_expression_vector()`), `app/services/vision_port.py`, `app/vision/manager.py`, `app/vision/attention_engine.py`, and `app/routes/vision.py` (`POST /api/v1/vision/frame` optionally accepts `stage_id`/`slot_id`/`variant_id`/`question_age_sec` and records throttled parent-only `expression_reaction` telemetry; `VisionFrameResponse` remains strictly unchanged so children never see expression labels).
  - Added `POST /api/v1/parent/expressions/{profile_id}` and `DELETE /api/v1/parent/expressions/{profile_id}`, extended `DELETE /api/v1/parent/biometrics` to wipe `expression_prototypes` and scrub `expression_reaction` telemetry, and exposed `expression_diagnostics` in `GET /api/v1/parent/overview`.
  - Added **「見題表情反應摘要（僅家長可見）」** card on `/parent/status` and **「3. 表情特徵校準（純 52 維向量，不存照片）」** card on `/parent/enroll` (`web/js/parent_dashboard.js`, `web/styles/parent.css`).
  - Added unit tests `tests/unit/test_expression_tracking.py`, OpenAPI contract check in `tests/unit/test_openapi_contract.py`, and Playwright E2E suite `tests/e2e/test_expression_tracking_playwright.py`.

## [1.8.0] - 2027-01-02

### Added

- **Parent Dashboard Zhuyin Display Toggle (Global + Per-Child Override)**:
  - Zero-repack client toggle via `body[data-zhuyin="off"]` CSS rules (`web/styles/base.css`) and `stripBpmfIvs()` in `web/js/components/story_panels.js` (also wired into `mission_dispatch.js`), switching `.zh-vertical` / `.zh-inline-bpmf` to clean non-ruby rounded typography and stripping `U+E0100..U+E01EF` variation selectors.
  - Added global `show_zhuyin` toggle in `/parent/status` (`POST /api/v1/parent/settings`) plus per-child `inherit / on / off` override dropdowns inside each active profile card.
- **AOT Taiwan Mandarin (`cmn-TW`) Speech Pipeline & Playback Toggle (Global + Per-Child Override)**:
  - Extended `tools/build_audio_gemini.py` and `tools/build_pack.py` with `--with-zh-audio` and `--tts-zh-voice` (plus optional `"zh_tw"` section in `voice_map.json` — zero hard-coded voice names), `MAX_ZH_AUDIO_SEC = 20.0`, `ZH_ATEMPO = 0.92`, `strip_ivs_selectors()`, and `collect_zh_audio_cues()` covering all paired `LocalizedRichCue` items and `chinese_quest_v1` `zh_story_*` / `zh_evidence_*` tracks under `audio/zh/`.
  - Preserved exact historical `compute_tts_cache_key()` format for default `en-US` / `atempo=0.85` so all existing English TTS cache files remain 100% cache hits.
  - Extended `web/js/media_controller.js` (`_zhBuffers`, `hasZhAudio`, `playZhCue`, `playCueWithOptionalZh`) and added compact **「🔊 聽中文」** buttons (`data-testid="btn-play-zh-audio"`) across `mission_dispatch.js`, `story_panels.js`, `eco_comic.js`, `english_quest.js`, and `chinese_quest.js` supporting **`off` / `on_tap` / `auto`** modes globally and per child.
  - Added `zh_audio_assets_count` health pill in `/parent/status`, unit tests `tests/unit/test_zhuyin_and_zh_audio.py`, and Playwright E2E suite `tests/e2e/test_zhuyin_and_zh_audio_playwright.py`.

## [1.7.0] - 2027-01-02

### Added

- **Dynamic Child Profile Management (No Hardcoded Twins)**:
  - Added migration `app/db/migrations/003_learning_profile_management.sql` (`PRAGMA user_version = 3`) adding `is_active`, `sort_order`, `show_zhuyin`, and `zh_speech_mode` columns to `profiles` with index `idx_profiles_active_sort`.
  - Updated `app/db/seed.py` to seed default profiles (`twin_a`/`twin_b`) **only when `profiles` is empty**, so renamed or archived profiles are never resurrected across restarts while existing databases remain intact.
  - Added `app/services/profile_service.py` and parent CRUD endpoints (`POST /api/v1/parent/profiles`, `PATCH /api/v1/parent/profiles/{profile_id}`, `DELETE /api/v1/parent/profiles/{profile_id}` soft-archive preserving all learning history, plus last-active-profile `409` guard and automatic active-session termination on archive).
  - Updated `/api/v1/profiles`, `/api/v1/sessions/start`, `/api/v1/auth/face-scan`, and `quota_service.py` (`_sibling_can_play_today()` and daily auto-backup count) to operate strictly on active profiles.
  - Added **「小隊員角色管理（新增／編輯／停用）」** card in `/parent/status`, removed hardcoded `twin_a`/`twin_b` fallbacks in `web/js/parent_dashboard.js`, and updated `.mq-twin-grid` for responsive 1–6+ child login cards.
  - Added unit tests `tests/unit/test_profile_management.py`, OpenAPI contract coverage in `tests/unit/test_openapi_contract.py`, and Playwright E2E suite `tests/e2e/test_profile_management_playwright.py`.

## [1.6.0] - 2027-01-02

### Added

- **Dedicated Mandarin Reading Comprehension Track (`chinese_quest_v1`, 20 Progressive Stages Across Ch1–Ch20)**:
  - Focused on genuine **reading & question comprehension (題目理解力)** with **4 interactive modes** ramping across 4 difficulty tiers (`order: 301..320`, `stg_zh_01` unlocked Day 1 with `unlock_after_stage_id: null`, `boss_id: null`, `boss_damage_weight: 0`, 40 pools, 242 unique variants):
    - **`block_build`**: Pure-tap spatial block placement (`上面/下面/左邊/右邊/中間`, negation `別放/不要放`, starring all 7 wish-list animals in Day-1 `stg_zh_01`).
    - **`order_blocks`**: Pure-tap 2→3 step sequence ordering (`先…再…最後…`, reversed phrasing `…之前要先…`, and `最後才…`).
    - **`condition_pick`**: Multi-clue, negation (`不是/不要`), and math-bridge comparison (`最便宜/比…長/只有`) rescue-box filtering.
    - **`body_action`**: Real-time camera comprehension checks — **Face/Head** (`nod_yes`, `shake_no`, `look_left`, `look_right`, `look_up`, `open_mouth`, `smile_big` via existing `face_landmarker.task` with `output_face_blendshapes=True`) and **Hand Gestures** (`thumb_up`, `open_palm`, `victory`, `point_up`, `closed_fist` via optional `gesture_recognizer.task` registered in `content_src/assets_manifest.json`) — with **zero-lockout tactile touch-action fallback** in M1 mode, when gesture model is absent, or after 8s.
  - Added `POST /api/v1/vision/action` (`VisionActionResponse`), pure-Python `AttentionEngine.evaluate_body_action()`, `worker.py` `detect_action` IPC handler, `web/js/components/chinese_quest.js`, `SUB_PHASES.CHINESE_QUEST`, triple-track zero-scroll Stage Map (`.mq-logic-stage-band.has-triple-tracks`), warm coral `國語理解` badge on `/parent/status`, 20 dispatch beats (`beat_zh_01`–`beat_zh_20`, led by `red_panda` on Day 1 & Ch19), and 21 coral-gold avatar reward parts (`badge_zh_01`–`frame_zh_master_20`).
  - Expanded verified font dictionaries (`content_src/dict/bpmfvs_map.json`, `base_charset_tw_g2.txt`, `polyphone_watchlist.json`) with 156 verified Hanzi present in `BpmfGenSenRounded-Regular.ttf`.
  - Full curriculum now totals **20 chapters, 160 stages (`100` core + `20` logic + `20` English + `20` Chinese), 364 slots, 330 pools, and 1,890 unique variants**.
  - Added unit tests (`test_content_pipeline.py`, `test_vision_and_attention.py`, `test_encounter_and_quota.py`, `test_openapi_contract.py`) and isolated Playwright E2E suite `tests/e2e/test_chinese_quest_playwright.py`.

## [1.5.0] - 2027-01-02

### Added

- **Paper-Doll Option A1 Feathered Fusion & New Squad Member Red Panda (`red_panda` / 小貓熊)**:
  - Added 7th squad member **`red_panda`（小貓熊）** in `world_registry/characters.json` with a dedicated russet-cinnamon storybook SVG (`_red_panda_svg()` in `tools/generate_placeholder_assets.py` featuring round cream-rimmed ears, white eyebrow spots, and fluffy ringed tail), theme color `#D95D39`, `eco_comic.js`/`font_audit.html` fallback entries, and Day-1 English Quest dispatches (`beat_eng_01`, `beat_eng_07`).
  - Upgraded `web/js/components/paper_doll_svg.js` to **Option A1 (local feathered face fusion)** keeping the species-aware animal head shell (Red Panda ears/tufts/tail/brow dots or Rescue Cat ears/whiskers) visible around an SVG `<radialGradient>` + `<mask>` feathered portrait (`cartoon` mode) or crisp circular frame (`original` mode), while keeping strict 7-layer Z-order and 404 fallback behavior.
  - Upgraded `app/vision/enroll_helper.py` with gentle two-pass bilateral storybook smoothing + warm tone harmonization and local **YuNet automatic facial anchor detection** (`detect_avatar_anchor()`), exposed via `POST /api/v1/parent/avatar/auto-anchor` and optional `auto_align=true` on `POST /api/v1/parent/avatar/{profile_id}`.
  - Added child/parent partner switching APIs (`PUT /api/v1/profiles/{profile_id}/partner` with strict IDOR guard, `PUT /api/v1/parent/profiles/{profile_id}/partner`), hydrated saved avatars/partners in `GET /api/v1/parent/overview` (`available_partners`), and added dynamic **「選擇救援夥伴頭套」** pickers in Gear Locker / Reward Equip and `/parent/enroll` plus the **「自動對準五官」** button.
  - Added unit tests (`test_vision_and_attention.py`, `test_content_pipeline.py`, `test_encounter_and_quota.py`, `test_openapi_contract.py`) and extended `tests/e2e/test_english_quest_playwright.py` to cover `red_panda` switching, persistence, `feathered_fusion` mask, 404 fallback, and `/parent/enroll` controls.
- **Dedicated English Subject Track (`english_quest_v1`, 20 Parallel Stages Across Ch1–Ch20)**:
  - Extended `app/schemas.py`, `app/services/encounter_service.py`, `app/routes/parent.py`, `tools/expand_and_validate.py`, `tools/compile_bpmf_font.py`, `tools/build_audio_gemini.py`, and `web/js/components/english_quest.js` with `english_quest_v1` supporting 3 pure-tap modes: **`listen_picture`** (no Chinese translation spoiler at L0), **`phonics_letter`** (masks first letter such as `_agle` / `_olar bear` at L0 with anti-spoiler prompt validation), and **`sentence_scene`** (4–6 word rescue sentences).
  - Appended 20 non-blocking `stage_track: "english_quest"` stages (`order: 201..220`, `stg_eng_01` unlocked Day 1 with `unlock_after_stage_id: null`, `boss_id: null`, `boss_damage_weight: 0`, 40 pools, 244 unique variants), bringing the full curriculum to **20 chapters, 140 stages (`100` core + `20` logic + `20` English), 324 slots, 290 pools, and 1,648 variants**.
  - Added **7 wish-list animal SVG icons** (`eagle` 老鷹, `panda` 熊貓, `sheep` 笑笑羊, `polar_bear` 北極熊, `penguin` 企鵝, `taiwan_black_bear` 台灣黑熊, `reindeer` 馴鹿) featured right from Day-1 `stg_eng_01` and `stg_eng_07` rescue stories, plus 51 additional Grade 2–3 English vocabulary item SVGs (`tools/generate_placeholder_assets.py`), 21 English-explorer avatar reward parts (`badge_eng_01`–`frame_eng_master_20`), and 20 dispatch beats (`beat_eng_01`–`beat_eng_20`).
  - Added dual-track side-by-side Stage Map layout (`.mq-logic-stage-band.has-dual-tracks`), `SUB_PHASES.ENGLISH_QUEST`, deterministic option shuffling, `english_demo` `CLOSURE_DEMO` playback, `3★`/`2★`/`1★` scoring, teal `英文冒險` badge on `/parent/status`, and `/dev/font-audit` coverage of `prompt_cue` and `options[].label_ivs`.
  - Added `tests/unit/test_content_pipeline.py` English/animal/typo regression checks, `tests/unit/test_encounter_and_quota.py` lifecycle test, `tests/unit/test_openapi_contract.py` enum checks, and isolated Playwright E2E suite `tests/e2e/test_english_quest_playwright.py` (verifying zero vertical scroll at `1280×800` & `1024×768`).
- Added repository-wide **Apache License 2.0** (`LICENSE`), declared `license = { file = "LICENSE" }` and OSI classifier in `pyproject.toml`, and documented code vs. external asset licenses in `README.md` and `README.zh-TW.md`.
- Added per-speaker TTS voice mapping (`--voice-map-file` / `--tts-voice-map-file` / `TTS_VOICE_MAP_FILE`) in `tools/build_audio_gemini.py` and `tools/build_pack.py` so male/female rescue cats can use distinct voices while keeping shared multi-voice cues on the neutral narrator/default voice and preserving existing cache hits.
- Added Google Cloud Text-to-Speech (`--tts-engine gcp-tts`) OAuth2 REST support in `tools/build_audio_gemini.py` and `tools/build_pack.py` (service account JSON via `--credentials-file` / `--tts-credentials-file` / `GCP_TTS_CREDENTIALS_FILE` or ADC, using existing `google-auth` + stdlib `urllib.request`, isolated `gcp-tts` cache keys, fast-fail on `400/401/403/404`, and retry backoff on `429/5xx`), plus offline unit tests and `.env.example` / README updates.
- Added optional local character nickname BpmfIVS subset support in `tools/compile_bpmf_font.py` (collecting `world_registry/local/names.json` glyphs when present, plus `乖`, `湯`, `餃`, `阿`, `董` entries in `content_src/dict/bpmfvs_map.json` and `content_src/dict/base_charset_tw_g2.txt`), polished character portrait cards (`web/js/components/mission_dispatch.js`, `web/js/components/story_panels.js`, `web/styles/workspace.css`), hid inline fallback ears behind loaded character portraits (`web/js/components/paper_doll_svg.js`), and documented the canonical design system (`DESIGN.md` compact map, `.impeccable/design-full.md`, and `.impeccable/design.json` sidecar).

### Fixed

- Updated `tools/build_audio_gemini.py` to send clean verbatim English cues to Gemini TTS (keeping `prompt_version` strictly in cache keys so instructions are never spoken aloud), fall back to `Say: "<text>"` after `FinishReason.OTHER` empty payloads, and treat `DEADLINE_EXCEEDED` timeouts as retryable, with regression assertions in `tests/unit/test_content_pipeline.py`.
- Rewrote all 10 Grade-3 ethics micro-comics (`ethics_g3_ch11_01.json`–`ethics_g3_ch20_01.json`) into natural Taiwan Grade 2–3 Mandarin (6–10 visible Hanzi, `還` `U+E01E1` IVS for `歸還`, preserving existing English audio transcripts).
- Fixed typos in `math_s51_02.json` (`本書本` → `本書`), `math_s53_01.json` (`瓶水瓶` → `瓶水`), `math_s62_01/02`, `math_s63_02`, `math_s64_02`, `math_s65_02` (`要要幾組？` → `需要幾組？`), and `world_registry/mission_dispatch.json` (`六六八九` → `六七八九`, `合合兩步驟` → `綜合兩步驟`).
- Removed clock-reading answer spoilers from all 8 non-elapsed `clock_face_v1` templates (`math_s16_01/02`, `math_s17_01`, `math_s19_01`, `math_s20_04`, `math_s41_01/02`, `math_s86_01`) and added strict anti-spoiler checks to `validate_clock_variant()` in `tools/expand_and_validate.py`.
- Expanded `content_src/dict/bpmfvs_map.json`, `content_src/dict/base_charset_tw_g2.txt`, and `content_src/dict/polyphone_watchlist.json` (`數量`, `還多`, `好像`, `約好`, etc.) with 146 verified Hanzi present in `BpmfGenSenRounded-Regular.ttf` (removing nonexistent `E01E1` entries for `綜` and `馴`).

## [1.4.0] - 2026-12-29

### Added

- **Phase 2 Track A (`5×5`/`6×6` Zone-Zoom & Reasoning Diagnostics)**:
  - Added `app/db/migrations/002_learning_reasoning_telemetry.sql` (`PRAGMA user_version = 2` for `learning.db`) expanding `telemetry_events.event_type` with `puzzle_step_violation`, `puzzle_rule_check`, and `puzzle_loop_rescue` while preserving existing rows and indexes.
  - Extended `RuleGridPayload` (`grid_size: 3..6`, `focus_mode: "none" | "zone_zoom"`) and `app/services/puzzle_engine.py` (`6×6` `2×3` subgrid validation, `max_nodes = 2000` bounded runtime backtracking with conservative truncation fallback).
  - Updated `app/services/encounter_service.py` to emit dedicated reasoning telemetry events (never `attempt_lock1`/`attempt_lock2`) and `app/services/telemetry_service.py` + `web/js/parent_dashboard.js` to display `reasoning_diagnostics` per twin.
  - Added `5×5`/`6×6` split desktop layout, two-step zone-zoom selector, read-only mini locator grid, and `查看全盤` button in `web/js/components/grid_board_svg.js`, `rule_puzzle.js`, and `web/styles/workspace.css`.
- **Phase 2 Track B (`math_path_v1` 2–3 Layer Arithmetic Paths)**:
  - Added `"math_path_v1"`, `MathPathNode`, and `MathPathPayload` in `app/schemas.py` and full server-authoritative evaluation (`choose_node`, Zero Game Over `board_solvable=False` + `RULE_DEAD_END`, `undo`/`reset`/`hint` `path_node`, out-of-order `RULE_TOP_ONLY`, and 2-violation rule check) in `app/services/puzzle_engine.py` and `app/services/encounter_service.py`.
  - Added `validate_math_path_pool()` in `tools/expand_and_validate.py` and pure-tap horizontal board component `web/js/components/math_path_svg.js` (`>=88×88px` nodes, live running total vs. boss target).
- **Phase 2 Track C (`S51–S100` Ch11–Ch20, 10 Phase 2 Challenges & 20-Chapter Volume Pager)**:
  - Expanded curriculum to **20 chapters / 120 stages (`100` core + `20` logic challenges) / 284 slots / 250 pools / 1,404 variants** while freezing `S1–S50` and `logic 101..110` verbatim (`S51` unlocks directly after `stg_math_boss_halfway_050`).
  - Added Chapters 11–20 (`S51–S100` Grade-3 bridge: 3-digit double-carry add, double-borrow sub/compare, high `6–9` mul & missing factor, 2-step `mul_add`/`mul_sub`, exact/remainder division, hundred-dollar coins & change, meters/cm conversion & ruler ops, 45–120 min cross-hour clocks, fractions mastery, and the `S100` 4-armor Grand Aurora Boss with 6-piece legendary gear set) plus 10 Grade-3 ethics micro-comics (`ethics_g3_ch11_01`–`ethics_g3_ch20_01`).
  - Added 10 Phase 2 parallel `logic_challenge` stages (`order: 111..120`), alternating `math_path_v1` (2-layer `+/-` → 2-layer `+/-/*` → 3-layer `+/-/*` → 3-layer `+/-/*/÷` → 3×3 boss maze) and `rule_grid_v1` `5×5`/`6×6` `zone_zoom` (with and without blocked cells), culminating in dual-slot `stg_logic_master_20`.
  - Added 10-chapter volume pager (`.mq-chapter-pager`: `第 1–10 章` / `第 11–20 章`) in `web/js/ui_workspace.js` and `web/styles/workspace.css` to maintain zero vertical scroll at `1280×800` and `1024×768`.
  - Upgraded `tools/generate_placeholder_assets.py` with Ch11–Ch20 boss palettes and deterministic layer-aligned paper-doll part SVGs; relaxed `validate_chapters_and_frozen_s1_s50()` in `tools/expand_and_validate.py` to keep `S1–S50` frozen while supporting `S1–S100` and `order 101..120`.
  - Compiled and verified `v1.4.0` content pack (`font_source: "BpmfGenSenRounded-Regular"`, `ivs_verified: true`, `files_count: 2647`, `audio_count: 2109`, rollback drill `v1.4.0 <-> v1.3.0` passed).

### Fixed

- Updated `tools/build_audio_gemini.py` to default `genai.Client` `http_options.api_version` to `v1beta` (configurable via `GEMINI_TTS_API_VERSION` or `--api-version`, avoiding `speechConfig` rejection on the default API version) and to parse PCM sample rate dynamically from the returned `mime_type`.
- Hardened `tools/build_audio_gemini.py` and `tools/build_pack.py` for full-pack live TTS runs: raised `MAX_AUDIO_SEC` to `8.0s`, expanded retry backoff (`MAX_RETRIES = 6` with `retry-after` parsing), added `--delay-sec` / `GEMINI_TTS_DELAY_SEC`, `--max-new` resumable batch pre-warming, stderr progress output, and forwarded `--tts-api-version` / `--tts-delay-sec` through `tools/build_pack.py`.
- Treated transient Gemini TTS `empty audio payload` (`FinishReason.OTHER`), timeout, and connection reset errors as retryable in `tools/build_audio_gemini.py`, including `finish_reasons` diagnostics and stderr retry logs.

## [1.3.0] - 2026-12-28

### Added

- **Model B-Branch Parallel `logic_challenge` Track Across Chapters 1–10 (`60` Stages Total)**:
  - Frozen `S1–S50` core stages verbatim (backfilling explicit `"chapter": 1` on `S1–S5`) and introduced top-level `chapters[]` SSOT (`ChapterSpec`) in `content_src/curriculum_v1.json`.
  - Added 10 non-blocking parallel `logic_challenge` stages (`order: 101..110`, unlocking after each chapter's 2nd core stage) rendered in `.mq-logic-stage-band` below each chapter's 5-card core row:
    - **`tower_hanoi_v1`**: Ch1 2-disk intro with `Show-One, Try-One` micro-onboarding (`stg_logic_hanoi2_01`, `demo_hanoi_v1`), Ch3 3-disk (`stg_logic_hanoi3_03`), Ch6 4-disk midgame (`stg_logic_hanoi4_mid_06`), Ch8 4-disk full 15-step with 3 `goal_prefix` milestones (`stg_logic_hanoi4_full_08`), and Ch10 slot 2 (`stg_logic_master_10`), with all 6 `(start_peg, goal_peg)` permutations.
    - **`rule_grid_v1`**: Ch2 `3×3` easy with micro-onboarding (`stg_logic_grid3_easy_02`, `demo_grid_v1`), Ch4 `3×3` with blocked rock cells (`stg_logic_grid3_block_04`), Ch5 `4×4` with `2×2` subgrids (`stg_logic_grid4_easy_05`), Ch7 `4×4` with blocked cells (`stg_logic_grid4_block_07`), Ch9 `4×4` advanced naked-single (`stg_logic_grid4_hard_09`), and Ch10 2-slot finale (`stg_logic_master_10`: `rule_grid_v1` `4×4` + `tower_hanoi_v1` 4-disk full).
  - Added 11 unlockable logic avatar parts (`badge_logic_bronze`, `goggles_logic_lens`, `hat_logic_beret`, `cape_logic_compass`, `vest_logic_grid`, `frame_logic_rover`, `badge_logic_silver`, `hat_logic_crown`, `cape_logic_aurora`, `badge_logic_grandmaster`, `frame_logic_airship`), SVG assets (`world_registry/assets/parts/logic_*.svg`), and dispatch beats (`beat_logic_01`–`beat_logic_10`).
- **Closed-Set Coordinate-Free Rule Feedback (`content_src/rule_feedback_catalog.json`)**:
  - Added 8 closed-set rule cues (`RULE_BIG_ON_SMALL`, `RULE_TOP_ONLY`, `RULE_ROW_DUP`, `RULE_COL_DUP`, `RULE_BOX_DUP`, `RULE_CELL_BLOCKED`, `RULE_GIVEN_LOCKED`, `RULE_DEAD_END`), each formatted as a 7-character `BpmfIVS` cue (including `U+E01E1` polyphone selectors for `行` `ㄏㄤˊ` and `重` `ㄔㄨㄥˊ`) paired with `0.85×` `.m4a` audio cues and tracked in `files_sha256`.
- **Server-Authoritative Puzzle Engine, Single-Row v2 Checkpoints & Discrete Scoring (`app/`)**:
  - Added pure-Python `app/services/puzzle_engine.py` shared by `encounter_service.py` and `tools/expand_and_validate.py`, with `sanitize_variant_for_client()` stripping `rule_grid_v1.solution_grid` from all API responses.
  - Supports `move`, `place`, `undo`, `reset`, `hint`, and `rule_check_answer`, enforcing `expected_step_seq` monotonicity (`stale_seq_sync` resync without `attempt_receipts` pollution), bounded `undo_stack` (`MAX_UNDO_STACK_LEN = 50`) and `visit_counts` (`MAX_VISIT_COUNTS_KEYS = 100`), BFS loop detection (`<= 81` states), and unique naked-single / bounded dead-end detection (`board_solvable` + `RULE_DEAD_END`).
  - Persists `checkpoint_schema_version = 2` and `puzzle_state` inside single-row `active_encounter_checkpoint.boss_frame_json` with zero SQLite DDL changes (`PRAGMA user_version = 1`).
  - Updated `app/routes/sessions.py` (`start_session`) to boot parked stateful puzzle checkpoints into `STAGE_MAP` for the Q3 2-choice resume bar (`resume: true` / `resume: false`) and cross-stage overwrite warning, enforced `grace` settlement strictly on `step_status in {"solved", "milestone_reached"}`, and applied scoped 4-tier discrete `slot_score ∈ {1.0, 0.8, 0.5, 0.25}` (`3★ >= 0.85`, `2★ >= 0.50`, `1★ < 0.50`) to `logic_challenge` stages.
  - Added active-pack orphan checkpoint cleanup in `load_checkpoint_with_fallback()` and visible-part filtering + hidden-layer preservation in `list_profiles()` and `update_equipment()` for safe `v1.3.0 <-> v1.2.0` rollbacks.
- **Pure-Tap Puzzle UI, Dynamic Chapters & Font Audit (`web/`)**:
  - Added `web/js/components/rule_puzzle.js`, `hanoi_board_svg.js`, and `grid_board_svg.js` with `Tap-Source -> Tap-Target` controls (`>=64×64px` targets, `>=180×240px` whole-peg Hanoi hotzones, zero vertical scroll at `1280×800` & `1024×768`), 3-stage causal in-place revert animations (`0.8–1.2s`), 2-consecutive-error 2-choice visual rule check cards, and Undo/Reset/Hint buttons.
  - Updated `web/js/state_machine.js` (`LOGIC_ONBOARDING`, `LOGIC_BOARD`, `LOGIC_RULE_CHECK`, `PUZZLE_STEP_DEBOUNCE_MS = 220`, `recordIllegalPuzzleTap()` telemetry isolation) and `web/js/ui_workspace.js` / `web/styles/workspace.css` (dynamic `chapters[]`, `.mq-logic-stage-band`, Q3 resume bar, overwrite confirmation modal).
  - Removed `10`-chapter hardcoding in `app/schemas.py`, `app/services/telemetry_service.py`, `web/js/parent_dashboard.js`, and `web/font_audit.html`, adding `邏輯挑戰` badges in `/parent/status` and per-entry `ivs_ok` validation in `/dev/font-audit`.
- **AOT Build Pipeline & `v1.3.0` Pack (`tools/`)**:
  - Extended `tools/expand_and_validate.py`, `tools/compile_bpmf_font.py`, `tools/build_audio_gemini.py`, `tools/build_pack.py`, and `tools/generate_placeholder_assets.py` to preserve `chapters[]`, validate logic pools and `rule_feedback_catalog.json`, and compile `v1.3.0` (`chapters: 10`, `stages: 60`, `slots: 143`, `pools: 127`, `variants: 716`, `font_source: BpmfGenSenRounded-Regular`, `ivs_verified: true`) with `--mock-silence` support.
  - Isolated `tests/e2e/test_s6_s20_playwright.py` and `tests/e2e/test_s21_s50_playwright.py` via temporary pack directories and `ACTIVE_PACK_PATH` so running v1.2.0 E2E suites never modifies `content_packs/active_pack.json` or `content_packs/v1.2.0/`.

## [1.2.0] - 2026-12-27

### Added

- **Stages S21–S50 Curriculum Across Chapters 5–10 (50 Stages Total)**:
  - Preserved 100% backward compatibility for existing S1–S20 `learning.db` state (`stg_math_add3d_hundreds_021` unlocks directly after `stg_math_boss_final_020`, with zero SQLite DDL changes required).
  - **Chapter 5 (S21–S25)**: Three-digit numbers and addition/subtraction within 999 (multiples of 100, no-carry/carry addition, no-borrow/borrow subtraction, daily-life word problems), water/energy saving micro-comic (`ethics_water_01`, S24), and Chapter 5 4-armor Boss (`boss_leak_bot`, S25).
  - **Chapter 6 (S26–S30)**: Taiwanese NTD coins (`1/5/10/50/100`) and change (coin conversion, shopping sum, payment & change, grocery word problems), honesty/returning lost items micro-comic (`ethics_honesty_01`, S29), and Chapter 6 4-armor Boss (`boss_coin_greed_mech`, S30).
  - **Chapter 7 (S31–S35)**: Length (`cm`/`m`) and comparison (0-aligned measurement, non-0-start ruler subtraction, aligned length difference `cmp_diff`, and `m_to_cm` conversion), helping classmates/teamwork micro-comic (`ethics_teamwork_01`, S34), and Chapter 7 4-armor Boss (`boss_stretch_mech`, S35).
  - **Chapter 8 (S36–S40)**: Advanced multiplication and concise 2-step daily-life word problems (commutativity, missing factor `? × b = c`, `mul_add`, and `mul_sub` while keeping two-lock gating without cognitive overload), emotion regulation/deep-breathing micro-comic (`ethics_emotion_01`, S39), and Chapter 8 4-armor Boss (`boss_spiral_storm_mech`, S40).
  - **Chapter 9 (S41–S45)**: Quarter-hour (`15/30/45` min) & cross-hour elapsed clock reading plus equal-sharing with remainder (`div_rem`), screen-time/cyber-safety self-protection micro-comic (`ethics_cybersafety_01`, S44), and Chapter 9 4-armor Boss (`boss_screen_static_mech`, S45).
  - **Chapter 10 (S46–S50)**: Equal parts and basic fractions (`1/2`, `1/3`, `1/4` identification, same-denominator comparison, and sharing problems), respect/inclusion micro-comic (`ethics_respect_01`, S49), and the S50 comprehensive 4-armor half-way Boss (`boss_prism_guardian_mech`) across arithmetic, coins, ruler, cross-hour clock, and fractions, unlocking the **S50 legendary 6-piece paper-doll equipment set** (`hat_legend_prism`, `goggles_legend_prism`, `vest_legend_prism`, `cape_legend_prism`, `badge_legend_prism`, `frame_legend_prism`).
- **New & Expanded Interactive SVG Visual Components (`web/js/components/`)**:
  - Expanded `place_value_blocks_svg.js` with `10×10` hundreds flats (`hundred-flat`), `carry-bundle-100`, and `borrow-break-hundred` callouts for 3-digit numbers up to 999.
  - Added `coin_purse_svg.js` (`coin_purse_v1`) with greedy NTD coin/note decomposition, Lock 1 pay-vs-change gating, and Lock 2 ten-making/change visual hints (`coin-make10-hint`, `coin-change-hint`).
  - Added `ruler_measure_svg.js` (`ruler_measure_v1`) supporting 0-aligned measurement, non-0-start tick subtraction (`ruler-non0-start`), two-bar comparison (`ruler-diff-hint`), and meter-cm conversion (`ruler-meter-hint`).
  - Expanded `group_array_svg.js` with `group_array_missing_v1` (`mul-missing-hint`), `group_array_2step_v1` (`mul-2step-add`, `mul-2step-sub`), and `group_basket_rem_v1` (`div-remainder-tray` for leftover items).
  - Expanded `clock_svg.js` with a dashed ghost target hour hand (`clock-hour-cross-hint`) for cross-hour elapsed-time challenges.
  - Added `fraction_pie_svg.js` (`fraction_pie_v1` and `fraction_bar_v1`) for single identification and side-by-side comparison with Lock 2 partition hints (`fraction-l2-hint`).
  - Updated `two_lock_math.js` and `ui_workspace.js` with `m_to_cm`, `missing_mul`, `mul_add`, `mul_sub`, `div_rem`, `coin_purse_v1`, `ruler_measure_v1`, and `fraction_v1` Lock 1/Lock 2 prompts plus `hideCountPill` on `fraction_v1` story panels.
- **10-Chapter Stage Map & `/parent/status` 10-Chapter Diagnostics**:
  - Updated `ui_workspace.js` and `workspace.css` to render 10 chapter tabs in a clean 5×2 desktop grid (`gap: 16px`, `min-height >= 64px`) while strictly displaying only the active chapter's 5 stage cards in a single 5-column desktop row with zero vertical Bopomofo (`BpmfIVS`) clipping.
  - Extended `app/schemas.py`, `app/services/telemetry_service.py`, `app/routes/parent.py`, `web/js/parent_dashboard.js`, `web/styles/parent.css`, and `web/font_audit.html` for 10-chapter (`1..10`) `/parent/status` progress/stars/independent-solve diagnostics and S1–S50 `/dev/font-audit` coverage.
- **Content Pipeline, Schemas & `v1.2.0` Pack (`app/`, `content_src/`, `world_registry/`, `tools/`)**:
  - Extended `app/schemas.py` (`MathOp`, `LayoutFrame`, `InteractionType`, `ClosureSpec.mode`, `FractionPayload`, `FractionVariant`, `ChapterDiagnostics`) and `app/services/encounter_service.py` (`fraction_v1` two-lock handling and `coin_demo`/`ruler_demo`/`fraction_demo` closure specs).
  - Extended `tools/expand_and_validate.py` without `eval()` for 2/3-operand arithmetic, carry/borrow bounds up to 999, fraction Mandarin `"X分之Y"` 4-way consistency validation, Role-Callsign Linter, world asset cross-checks, and S5–S50 Boss convergence.
  - Added S21–S50 biomes (`biome_hydro_dam`..`biome_prism_garden`), 6 bosses, mission dispatch beats (`beat_s21_01`–`beat_s50_01`), layered avatar parts, and uniform placeholder SVG generation (`tools/generate_placeholder_assets.py`).
  - Compiled and verified `v1.2.0` content pack (`stages: 50`, `slots: 132`, `pools: 116`, `variants: 650`) with `font_source: "BpmfGenSenRounded-Regular"` and `ivs_verified: true` (zero missing glyphs across S1–S50).

## [1.1.0] - 2026-12-27

### Added

- **Stages S6–S20 Curriculum Across Chapters 2–4 (20 Stages Total)**:
  - Preserved 100% backward compatibility for existing S1–S5 `learning.db` state (`stg_math_add2d_nocarry_006` unlocks directly after `stg_math_boss_005`).
  - **Chapter 2 (S6–S10)**: Two-digit addition & subtraction within 99 (tens, no-carry, carry bundling 10 ones into 1 ten-rod, no-borrow, borrow breaking 1 ten-rod into 10 ones), quiet-voice public etiquette micro-comic starring Builder Cat (`ethics_quiet_01`), and Chapter 2 4-armor Boss (`boss_noise_bot`).
  - **Chapter 3 (S11–S15)**: 9×9 multiplication via equal groups (`×2/×5`, `×3/×4`, `×6–×9` with built-in dashed 5-group split hint), self-protection stranger/lost-safety micro-comic starring Sky Cat (`ethics_safety_01`), and Chapter 3 4-armor Boss (`boss_maze_drone`).
  - **Chapter 4 (S16–S20)**: Analog clock reading (hour/half-hour, 5-minute ticks, elapsed time), fair-share basket division (`÷`), daily routine + sharing + queue/traffic stop-look-listen micro-comic starring Patrol Cat (`ethics_traffic_01`), and 4-pillar final Boss (`boss_time_dragon_mech`) unlocking ultimate rescue gear (`hat_ultimate_hero`, `frame_ultimate_skyship`).
- **Interactive Visual Components & Strict Two-Lock Gating (`web/js/components/`)**:
  - Added `place_value_blocks_svg.js` (ten-rods + one-cubes with carry-bundle and borrow-break-ten closure/L2 demonstrations).
  - Added `group_array_svg.js` (equal-group multiplication trays with `mul-5split-hint` dashed divider + fair-share basket division `group_basket_div_v1`).
  - Added `clock_svg.js` (interactive analog clock with Lock 1 short hour-hand focus, Lock 2 minute/elapsed-time focus, outer 5-minute helpers, and elapsed sweep arc).
  - Generalized `eco_comic.js` across all 4 ethics micro-comics and updated `two_lock_math.js` + `ui_workspace.js` to enforce `mul`/`div`/`clock_read` two-lock gating without premature option exposure.
- **Stage Map 4-Chapter Pagination & Parent Chapter Diagnostics**:
  - Updated `ui_workspace.js` and `workspace.css` to render 4 chapter tabs with 5 stage cards per page (single 5-column desktop row) and per-stage boss metadata lookup, resetting active chapter cleanly on player switch.
  - Extended `app/schemas.py`, `app/services/telemetry_service.py`, `app/routes/parent.py`, and `web/js/parent_dashboard.js` with `ChapterDiagnostics` (`chapter_progress`) for `/parent/status` per-chapter cleared counts, stars, and independent solve rates, plus S1–S20 `/dev/font-audit` coverage.
- **Offline Content Pipeline & World Registry (`content_src/`, `world_registry/`, `tools/`)**:
  - Added `ClockReadPayload` / `ClockVariant`, `mul` / `div` / `clock_read` deterministic expansion without `eval()`, 4-way numeric/text/visual consistency checks, Boss convergence checks across S5/S10/S15/S20, Role-Callsign Linter enforcement, and expanded `BpmfGenSenRounded-Regular` charset/IVS verification (`v1.1.0` pack).
  - Added S6–S20 biomes, bosses, mission dispatch beats (`beat_s6_01`–`beat_s20_01`), layered avatar parts, and uniform placeholder SVGs (`tools/generate_placeholder_assets.py`).

### Fixed

- **Vertical Zhuyin (`BpmfIVS`) Non-Clipping Layout**: Fixed vertical Bopomofo edge clipping on `.mq-story-zh` (`story_panels.js`), `.mq-stage-zh` (`ui_workspace.js`), and `eco_comic.js` across Chromium and WebKit (`padding >= border-radius`, `line-height: 1.9`, `.zh-tcu` horizontal 2-digit numerals, `overflow: visible`, and `min-height: 260px` stage cards).
- **Clock Two-Lock Grace & String Coercion**: Included `clock_face_v1` in `TWO_LOCK_INTERACTION_TYPES` (`app/services/encounter_service.py`) so Lock 1 during `grace` never triggers premature question completion, and preserved string `"H:MM"` Lock 2 answers across UI buttons and keyboard shortcuts (`normalizeLock2Value`).

## [1.0.0] - 2026-12-27

### Added

- **Phase 1 — Project Skeleton, Configuration, Shared Schemas & Dual SQLite Storage**:
  - Added `pyproject.toml` with Python `>=3.11` packaging, `[build]`, `[vision]`, and `[dev]` optional dependency groups, plus `ruff`, `mypy`, and `pytest` (`vision` marker, `asyncio_mode="auto"`) configuration.
  - Added `.env.example` and `app/config.py` (`Settings` + locked M1/M2 domain constants, dynamic TTS and vision model configuration).
  - Added `app/schemas.py` with stdlib+Pydantic-only shared contracts for build tooling and runtime APIs.
  - Added dual SQLite WAL persistence (`data/learning.db` with 10 tables and `data/biometrics.db` with `face_embeddings`), `chmod 600` enforcement, `PRAGMA user_version` migrations, 14-snapshot online backup rotation excluding biometrics/avatars, and idempotent twin/settings seeding (`app/db/`).
  - Added `app/cli.py` (`init-db`, `reset-pin`, `backup-now`, `preflight`) and unit coverage (`tests/unit/test_db_and_config.py`).

- **Phase 2 — Offline Content Pipeline, Bopomofo IVS Typography & Audio Builder**:
  - Added `scripts/fetch_assets.py` and declarative `content_src/assets_manifest.json` for SHA-256 verified downloads of `BpmfGenSenRounded-Regular.ttf` and optional M2 vision models.
  - Added `tools/generate_placeholder_assets.py` generating uniform 512x512 cute storybook SVGs and placeholder WAV SFX in `world_registry/assets/`.
  - Added `content_src/curriculum_v1.json`, `content_src/dict/`, `content_src/templates/` (`math_s1..s5` + `ethics_eco_01`), and `world_registry/*.json` for Cat Tree HQ characters, vehicles, bosses, biomes, SFX, mission dispatch beats, and layered avatar parts.
  - Added `tools/expand_and_validate.py` (deterministic template expansion, bounds/grammar checks, Role-Callsign Linter, 4-way numeric consistency, Boss convergence check).
  - Added `tools/compile_bpmf_font.py` (`BpmfIVS` validation, `U+E01E0` guard, 6–10 visible-char bounds, `pyftsubset` WOFF2 compilation + `fallback_stub` generator, `cmap` Format 4/12 & Format 14 `uvsDict` verification).
  - Added `tools/build_audio_gemini.py` (build-time `google-genai` TTS + `ffmpeg atempo=0.85` + `loudnorm` `.m4a`, SHA-256 cache, offline `--mock-silence` mode, `ffprobe` verification) and `tools/build_pack.py` (immutable `content_packs/vX.Y.Z/` builds, atomic `active_pack.json` switch, `--strict`, `--rollback`), covered by `tests/unit/test_content_pipeline.py`.

- **Phase 3 — M1 Core Backend Services, REST APIs & OpenAPI Contract**:
  - Added `app/services/vision_port.py` defining the `VisionPort` protocol and `NullVisionPort` M1 fallback with zero `[vision]` imports.
  - Added `ContentLoader` (SHA-256 pack verification, `world_registry/local/` override & `names.json` validation), `AuthService` (device pairing, 45s session leases, `scrypt` parent PIN + 5-fail lockout), `QuotaService` (active-time billing, `TWILIGHT`, 90s `GRACE`, `TURN_COOLDOWN` vs `SINGLE_REST`, `DAILY_LOCKED`, cross-midnight reset, Gear Locker 1/turn & `<=60s` cap), `EncounterService` (Shuffle-Bag with twin cycle-0 swap, Two-Lock gate, `L0`/`L2`/`RECHARGE_SUBROUND`, `closure_spec`, `attempt_receipts` idempotency, stage stars & `independent_rate`), `AvatarService` (<=100KB streaming byte check, 4MP guard, EXIF transpose & strip -> `.webp`), `TelemetryService` (60-day TTL purge, per-twin diagnostics, blind-tap detectors, redacted export), and `preflight`.
  - Added REST endpoints (`app/routes/*`), HTML shell routes (`/`, `/stage/*`, `/parent`, `/parent/*`, `/dev/font-audit`), immutable `/assets/` with HTTP Range/206, `/world-assets/`, `/api/*` JSON 404 guard, and `RLIMIT_CORE=0` in `app/main.py`, covered by `tests/unit/test_encounter_and_quota.py` and `tests/unit/test_openapi_contract.py`.

- **Phase 4 — Zero-Build Frontend & M1 Playwright E2E**:
  - Added warm storybook / Q-version cartoon UI (`web/index.html`, `web/parent.html`, `web/font_audit.html`, `web/styles/*.css`) with vertical Bopomofo typography, `>=64x64px` touch targets, and zero solve timers.
  - Added native ES Module client (`state_machine.js`, `media_controller.js`, `api_client.js`, `ui_workspace.js`, `parent_dashboard.js`) and modular components (`login_scanner.js`, `mission_dispatch.js`, `paper_doll_svg.js`, `gear_locker.js`, `story_panels.js`, `two_lock_math.js`, `ten_frame_svg.js`, `bar_compare_svg.js`, `boss_arena.js`, `eco_comic.js`, `twilight_overlay.js`).
  - Added M1 Playwright E2E suite (`tests/e2e/test_m1_gameplay_playwright.py`) covering Chromium and WebKit with `VISION_ENABLED=false`.

- **Phase 5 — M2 Local HTTPS, Isolated Vision Supervisor & M2 Tests**:
  - Added `scripts/setup_local_https.sh` (`mkcert` Root CA + 365-day SAN leaf certs with HSTS disabled), `scripts/run_server.sh` (preflight + conditional TLS + `systemd-inhibit`), and `scripts/launch_kiosk_client.sh` (isolated fullscreen kiosk browser launcher).
  - Added isolated M2 vision subsystem (`app/vision/manager.py`, `worker.py`, `enroll_helper.py`, `attention_engine.py`): single `spawn` worker (`max_workers=1`) with `1.0s` watchdog timeout and 30s circuit breaker, `YuNet` + `SFace` twin login thresholds (`S_top1=0.43`, `margin=0.10`), and stateless `MediaPipe FaceLandmarker` + touch-override attention scoring.
  - Added `vision`-marked unit and Playwright E2E tests (`tests/unit/test_vision_and_attention.py`, `tests/e2e/test_m2_vision_playwright.py`).

- **Phase 6 — Bilingual Documentation & Changelog**:
  - Synchronized `README.md` and `README.zh-TW.md` with implemented V1 architecture, `.venv` extras, offline/strict pack builds, M1 vs M2 HTTPS/kiosk deployment, Linux WebKit GStreamer dependencies, CLI & parent routes, and verification commands.
  - Created `CHANGELOG.md`.
