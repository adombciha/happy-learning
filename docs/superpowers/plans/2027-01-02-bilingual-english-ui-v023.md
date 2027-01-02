# Meow Quest `v0.23.0` Dual-Axis i18n (`language` × `voice`) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use teamwork (already approved by user) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Deliver independent `language` (`zh-TW-bpmf` 繁中含注音 / `zh-TW` 繁中無注音 / `en-US` English, with pure-Chinese display under `zh-TW-bpmf`/`zh-TW`) and `voice` (`en-US` / `cmn-TW` / `en-US+cmn-TW-tap` / `en-US+cmn-TW-auto` / `off`) settings across both FastAPI Server mode and `v0.22.0` offline standalone builds, with 5 lightweight i18n extensibility hooks and zero new TTS spend.

**Architecture:** `web/locales/index.json` is the single capability-driven registry declaring `languages[]` and `voices[]` (served via unauthenticated `GET /api/v1/locales` + `GET /locales/{file_path:path}` in Server mode, and copied/precached into `./locales/` by `tools/build_offline.py`). `web/js/i18n.js` provides zero-dependency `t()` with native `Intl.PluralRules`/`NumberFormat`/`DateTimeFormat` and 3-tier `pickLocalized()` (optional `content_overlay_file` → inline `obj.i18n` → co-located `*_ivs`/`*_zh`/`*_en`/BCP-47 subtag → cycle-guarded `fallback_language`), while `app/db/migrations/006_learning_ui_locale.sql` and `profile_service.py` add independent nullable `ui_language`/`voice_locale` overrides with one-time legacy backfill and write mirroring.

**Tech Stack:** FastAPI + SQLite WAL (migration `006_learning_ui_locale.sql`), zero-build native ES Modules (`web/js/i18n.js`), browser-native `Intl` APIs, existing `en-US` (2,603 `.m4a`) & `cmn-TW` (3,087 `.m4a`) audio cues, `tools/build_offline.py`, pytest + Node.js parity tests + Playwright E2E.

**Spec:** [`docs/superpowers/specs/2027-01-02-bilingual-english-ui-v023-design.md`](file:///home/oss-gp/happy-learning/docs/superpowers/specs/2027-01-02-bilingual-english-ui-v023-design.md)

## Global Constraints

- Zero new npm or Python packages; zero-build native ES Modules (no i18next, no Vite/Webpack).
- Use `.venv/bin/python`, `.venv/bin/pytest`, `.venv/bin/ruff`, and `node --check`.
- Zero hardcoded locale/voice filenames or `locale.startsWith("en")` / `data-locale^="en"` / SQL `CHECK` locale lists; drive all behavior from `web/locales/index.json` capabilities.
- User-confirmed display rule: `show_en_subtitle: false` on BOTH `zh-TW-bpmf` and `zh-TW` (pure Chinese UI/story cards without English subtitles; audio remains controlled independently by `voice`, and `english_quest_v1` keeps its English learning targets).
- Zero new TTS spend: reuse existing 2,603 `en-US` + 3,087 `cmn-TW` `.m4a` files; any pack rebuild handoff command MUST preserve `--with-zh-audio`.
- Hard privacy rule: zero personal family cat names or `world_registry/local/` contents in git-tracked files, locale JSONs, `*_en` fields, or offline builds.
- Follow `DESIGN.md` (`>= 64px` pure-tap targets, `>= 16px` gaps, CSS logical properties `margin-inline`/`padding-inline`/`text-align: start`, zero clipping, `prefers-reduced-motion`).
- Code comments in English; Traditional Chinese summaries; update `README.md`, `README.zh-TW.md`, and `CHANGELOG.md` under `v0.23.0`.
- Do NOT run `git commit`, `git push`, `tools.build_pack`, or mutate `data/`, `world_registry/local/`, `models/`, or `content_packs/active_pack.json`.

## Review Focus

1. **`english_quest_v1` L0 answer spoilers under `en-US`**: `prompt_cue.transcript.en` literally contains the target word (`"Find the eagle!"`, `"Which letter starts eagle?"`, `"See the bright red apple."`) → L0 MUST show non-spoiling dictionary prompts and keep `phonics_letter` masked (`_agle`) until L2/closure (pinned in Task 4 + Task 6 E2E).
2. **Cross-axis audio routing leaks**: Playing `cmn-TW` narration over English reading passages (`story_lines_en`) or replacing English phonics pronunciation with Mandarin when `voice = cmn-TW` → pinned by Task 4 `media_controller.js` matrix tests + Task 6 E2E.
3. **Legacy override clobbering & shadowed API writes**: Profiles with pre-existing `show_zhuyin=0` or `zh_speech_mode='on_tap'` losing their override after upgrading to `006_learning_ui_locale.sql`, or existing tests writing only legacy fields getting shadowed by `ui_language`/`voice_locale` → pinned by Task 2 migration + write-mirror tests.
4. **Missed pure-Chinese data sources & stale `daily_missions` snapshots**: `anchor_blocks` (65), `math_path_v1` rule-check options (72), `theme_badge` (3), `VisionActionResponse.feedback_zh` (13), and `daily_missions` snapshot titles failing to update mid-day when switching languages → pinned by Task 3 validation + Task 2/6 dynamic-title tests.
5. **Non-vertical-safe English rendering**: English words rendered upright inside `.zh-vertical` (`writing-mode: vertical-rl`) → pinned by Task 4 `body[data-writing-mode="horizontal"]` CSS + Task 6 Playwright `getComputedStyle(...).writingMode` assertion.

---

### Task 1: Capability-Driven `web/locales/`, `GET /locales/` Route & `web/js/i18n.js`

**Files:**
- Create: `web/locales/index.json`
- Create: `web/locales/<zh_file>.json` (declared in `index.json`, shared by `zh-TW-bpmf` and `zh-TW`)
- Create: `web/locales/<en_file>.json` (declared in `index.json`)
- Create: `web/js/i18n.js`
- Modify: `app/routes/assets.py` (add unauthenticated `GET /locales/{file_path:path}` with path containment guard + cache headers, isomorphic to offline `./locales/...`)
- Modify: `app/routes/health.py` or `app/routes/profiles.py` (add unauthenticated `GET /api/v1/locales` returning manifest + `active_global_language` + `active_global_voice`)
- Test: `tests/unit/test_bilingual_locales.py`

**Interfaces:**
- Produces `web/locales/index.json` with `schema_version`, `default_language: "zh-TW-bpmf"`, `default_voice: "en-US"`, `languages[]` (`code`, `base_locale`, `label`, `short_label`, `html_lang`, `dir`, `writing_mode`, `show_zhuyin`, `show_en_subtitle` [`false` on `zh-TW-bpmf` & `zh-TW`, `true` on `en-US`], `hide_zh_hints`, `allow_zh_story_audio`, `fallback_language`, `resource_file`, `content_overlay_file: null`, `is_default`), and `voices[]` (`code`, `label`, `short_label`, `primary_audio_locale`, `secondary_audio_locale`, `secondary_trigger`, `fallback_audio_locale`, `is_default`).
- Produces `web/js/i18n.js`:
  - `loadLocales(apiClient?)`, `setLanguage(code)`, `setVoice(code)`, `getLanguageMeta(code?)`, `getVoiceMeta(code?)`, `getAvailableLanguages()`, `getAvailableVoices()`, `applyDocumentLocale(langMeta)`
  - `t(key, vars?)` (named `{var}` interpolation + native `Intl.PluralRules(langMeta.html_lang)` `${key}.${category}` lookup when `typeof vars?.count === "number"`)
  - `formatNumber(value, opts?)`, `formatDate(ts, opts?)`
  - `pickLocalized(obj, baseKey, { namespace, entityId, language }?)` (3-tier: `content_overlay_file` → inline `obj.i18n` → co-located `_ivs`/`_zh`/`_en`/BCP-47 primary subtag → cycle-guarded `fallback_language` chain)

- [ ] **Step 1: Write failing tests in `tests/unit/test_bilingual_locales.py`**
  - Verify `GET /api/v1/locales` and `GET /locales/<file>` return valid data and reject path traversal (`../`).
  - Verify `zh-TW-bpmf`/`zh-TW` have `show_en_subtitle: false`, `en-US` has `writing_mode: "horizontal"`, `hide_zh_hints: true`, `allow_zh_story_audio: false`.
  - Verify 100% key and `{var}` placeholder symmetry across all registered UI dictionaries (incl. `encounter.english_quest.prompt_listen_picture`, `prompt_phonics_letter`, `prompt_sentence_scene`, `vision_feedback.*` 13 keys, `parent.*`, `offline_demo.*`).
  - Node.js test verifying `pickLocalized()` 3-tier resolution with mock 3rd language `content_overlay_file` + `dir: "rtl"`, `fallback_language` cycle guard, and `Intl.PluralRules`.
  - Static scan asserting zero hardcoded locale filenames and zero `startsWith("en")` / `data-locale^="en"` across `app/` and `web/`.
- [ ] **Step 2: Run test to verify failure** → `.venv/bin/pytest tests/unit/test_bilingual_locales.py -v`
- [ ] **Step 3: Implement `web/locales/`, `web/js/i18n.js`, `GET /locales/{file_path:path}`, and `GET /api/v1/locales`.**
  - Include comprehensive dictionary entries covering `common`, `login`, `stage_map`, `dispatch`, `encounter`, `gear_locker`, `rewards`, `secret_base`, `rest_lock`, `vision_feedback` (all 13 codes), `parent`, and `offline_demo`.
- [ ] **Step 4: Run verification** → `.venv/bin/pytest tests/unit/test_bilingual_locales.py -v` and `node --check web/js/i18n.js` → PASS.

---

### Task 2: Migration `006_learning_ui_locale.sql`, Dual-Axis `profile_service.py`, Local Overrides, `rewards_copy` & `VisionActionResponse.feedback_code`

**Files:**
- Create: `app/db/migrations/006_learning_ui_locale.sql`
- Modify: `app/schemas.py` (additive `i18n`, `*_en` on `AvatarPartSpec`, `CharacterNameOverride`, `ChapterSpec`, `StageSpec`, `ChapterDiagnostics`, `StageProgressSummary`, `StageExpressionHotspot`, `ParentDailyMissionItem`, `ParentOverviewResponse.rewards_copy`, `ChineseQuestPayload` incl. `anchor_blocks[].label_en`, `MathPathRuleCheckOption`, `MicroComicPayload`, `VisionActionResponse.feedback_code`, `ui_language`/`voice_locale`/`*_override` on settings/profile/session DTOs)
- Modify: `app/services/profile_service.py` (dynamic validation against `web/locales/index.json`, legacy backfill compatibility, write mirroring between old `show_zhuyin`/`zh_speech_mode` and new `ui_language`/`voice_locale`, independent resolution + legacy field projection)
- Modify: `app/services/content_loader.py` (merge `LocalNameOverrides` without clobbering generic `display_name_en`/`role_callsign`; support optional `hq_name_en`/`hq_name_i18n`/`display_name_en`/`i18n`; export `rewards_copy` in `LoadedWorldRegistry.to_manifest_dict()`)
- Modify: `app/services/reward_service.py` & `app/services/telemetry_service.py` (dynamic `daily_missions` title resolution by `kind` + `title_en` on diagnostics/progress/hotspots/CSV/JSON exports)
- Modify: `app/routes/parent.py`, `app/routes/profiles.py`, `app/routes/sessions.py` (wire `ui_language`/`voice_locale` & `rewards_copy` in `ParentOverviewResponse`)
- Modify: `app/services/vision_port.py:226`, `app/vision/manager.py:576`, `app/vision/attention_engine.py:507-675` (populate additive `feedback_code` for all 13 messages while keeping `feedback_zh`)
- Test: `tests/unit/test_profile_ui_locale.py`

**Interfaces:**
- Consumes: `web/locales/index.json` (dynamic loader helper)
- Produces:
  - Migration `006_learning_ui_locale.sql` (`PRAGMA user_version = 6`): adds nullable `ui_language TEXT NULL`, `voice_locale TEXT NULL` (no SQL `CHECK`), one-time backfill for non-NULL legacy `show_zhuyin`/`zh_speech_mode`.
  - `resolve_effective_display_prefs()` returns `ui_language`, `ui_language_override`, `voice_locale`, `voice_locale_override`, plus projected `show_zhuyin`, `zh_speech_mode`, `show_zhuyin_override`, `zh_speech_mode_override`.

- [ ] **Step 1: Write failing tests in `tests/unit/test_profile_ui_locale.py`**
  - Verify `006_learning_ui_locale.sql` upgrades v5 DB preserving non-NULL legacy per-child overrides while keeping NULL (`inherit`) following new global `parent_settings["ui_language"]`.
  - Verify legacy API writes (`show_zhuyin` / `zh_speech_mode` only) mirror into `ui_language` / `voice_locale` without shadowing.
  - Verify independent cross-combinations (`en-US` + `cmn-TW`, `zh-TW` + `en-US`, `zh-TW-bpmf` + `off`) never clobber the other axis.
  - Verify `local/names.json`中文 override preserves generic `display_name_en`/`role_callsign`, and optional `display_name_en`/`hq_name_en` override works in English mode.
  - Verify `LoadedWorldRegistry.to_manifest_dict()` and `ParentOverviewResponse` both include `rewards_copy`, `daily_missions` dynamically resolve titles by `kind` on mid-day switch, and all 13 `VisionActionResponse.feedback_code` values exist in `web/locales/`.
- [ ] **Step 2: Run test to verify failure** → `.venv/bin/pytest tests/unit/test_profile_ui_locale.py -v`
- [ ] **Step 3: Implement migration, schema additions, `profile_service.py`, `content_loader.py`, `reward_service.py`, `telemetry_service.py`, routes, and vision `feedback_code`.**
- [ ] **Step 4: Run verification** → `.venv/bin/pytest tests/unit/test_profile_ui_locale.py tests/unit/test_profile_management.py tests/unit/test_db_and_config.py tests/unit/test_openapi_contract.py -v` (with isolated `TLS_CERT_FILE="" TLS_KEY_FILE="" APP_HOST="127.0.0.1"`) → PASS.

---

### Task 3: Bilingual Content Completion & `tools/expand_and_validate.py` Validation

**Files:**
- Modify: `world_registry/avatar_parts.json` (220 items: `name_en`)
- Modify: `world_registry/biomes.json` (20 items: `name_en`)
- Modify: `world_registry/bosses.json` (20 items: `name_en`)
- Modify: `world_registry/characters.json` (7 items: generic `display_name_en`, zero personal names)
- Modify: `world_registry/vehicles.json` (4 items: `name_en`)
- Modify: `world_registry/rewards_copy.json` (3 groups: `title_en`, `text_en`, `heading_en`, `subtitle_en`, `collected_all_en`, `*_btn_en`)
- Modify: `content_src/curriculum_v1.json` (20 chapters & 160 stages: `title_en`)
- Modify: `content_src/templates/zh_*.json` (40 files / 242 variants: `story_lines_en`, `question_en`, `clue_label_en`, `evidence_en`, `anchor_blocks[].label_en` [65], `blocks[].label_en`, `action_options[].label_en`)
- Modify: `content_src/templates/logic_*.json` (`math_path_v1`: 6 pools / 36 variants / 72 `rule_check_templates[].options[].label_en`)
- Modify: `content_src/templates/ethics_*.json` (`micro_comic_v1`: 3 variants `ethics_quiet_01`, `ethics_safety_01`, `ethics_traffic_01`: `payload.theme_badge_en`)
- Modify: `tools/expand_and_validate.py` (enforce bilingual completeness, length alignment for `story_lines_en`/options, zero Chinese leaks in `*_en`, zero personal names, manifest `languages[]`/`voices[]` + `fallback_language` cycle check + dictionary symmetry)
- Extend: `tests/unit/test_bilingual_locales.py`

- [ ] **Step 1: Write failing bilingual content completeness assertions in `tests/unit/test_bilingual_locales.py`** (checking every registry count, 20 ch / 160 stages, 40 `zh_*.json` / 242 variants incl. 65 `anchor_blocks`, 72 `math_path_v1` rule-check options, 3 `theme_badge_en`).
- [ ] **Step 2: Run validator/test to confirm failures before translating** → `.venv/bin/python -m tools.expand_and_validate --content-src content_src --world-dir world_registry`
- [ ] **Step 3: Populate concise, Grade-2-appropriate, child-friendly English `*_en` fields across all listed JSONs and extend `tools/expand_and_validate.py`.**
  - Preserve existing `*_zh`, `*_ivs`, `expected_placements`, `expected_order`, `expected_ids`, `expected_action`, and all `cue` structures untouched.
  - Ensure zero personal family cat names anywhere in `*_en`.
- [ ] **Step 4: Run verification** → `.venv/bin/python -m tools.expand_and_validate --content-src content_src --world-dir world_registry` and `.venv/bin/python -m tools.compile_bpmf_font --validate-only` and `.venv/bin/pytest tests/unit/test_bilingual_locales.py -v` → PASS.

---

### Task 4: Attribute-Driven CSS, Multi-Locale Audio Routing & Frontend UI Integration

**Files:**
- Modify: `web/styles/base.css` (add `body[data-writing-mode="horizontal"] .zh-vertical, body[data-writing-mode="horizontal"] .zh-inline-bpmf` horizontal rules; CSS logical properties on new i18n controls)
- Modify: `web/js/media_controller.js` (`resolveAudioFile(assetId, targetAudioLocale, audioManifest)` checking optional `audioManifest.locales?.[lang]?.[assetId]` first, then legacy `files`/`zh_files`, then `fallback_audio_locale`; `playCueForVoice()` implementing exact cross-axis matrix incl. `english_quest_v1` target audio locked to `en-US` and `allow_zh_story_audio=false` blocking BOTH `zh_story_*` and `zh_evidence_*` while playing short `zh_files[prompt_cue.asset_id]` when `voice=cmn-TW`; dynamic preload skipping when `voice=off`)
- Modify: `web/js/components/story_panels.js`, `web/js/components/mission_dispatch.js`, `web/js/components/eco_comic.js` (gate English subtitle by `langMeta.show_en_subtitle` — **false** on `zh-TW-bpmf`/`zh-TW` pure Chinese display!; `theme_badge` via `pickLocalized()`)
- Modify: `web/js/components/english_quest.js` (L0 non-spoiling dictionary prompt under `hide_zh_hints=true`, keep `phonics_letter` masked until L2/closure, hide `hint_zh` under `hide_zh_hints=true`)
- Modify: `web/js/components/chinese_quest.js` (`story_lines`, `question`, `clue_label`, `evidence`, `anchor_blocks[].label`, `blocks[].label`, `action_options[].label` via `pickLocalized()`)
- Modify: `web/js/components/rule_puzzle.js` (`math_path_v1` rule-check `options[].label` via `pickLocalized()`)
- Modify: `web/js/components/login_scanner.js`, `web/js/components/gear_locker.js`, `web/js/components/secret_base.js`, `web/js/ui_workspace.js` (wire `i18n.js`, `t()`, `pickLocalized()`, `vision_feedback` code translation, quick switcher ONLY on `v0.22.0` Demo header / pre-login `index.html` / `parent.html` header — hidden during active play in LAN/full mode)
- Modify: `web/js/parent_dashboard.js` (replace split Zhuyin/speech toggles with independent `ui_language` & `voice_locale` selectors populated from `GET /api/v1/locales`, both global & per-child `inherit`/override; translate UI, diagnostics, mission titles, CSV/JSON headers via `t()` + `formatNumber()`/`formatDate()`)
- Modify: `web/index.html`, `web/parent.html` (pre-login safe attributes)
- Test: `tests/unit/test_media_audio_routing.py` (Node.js tests for `resolveAudioFile()` & full `voice × language` routing matrix)

- [ ] **Step 1: Write failing audio routing unit test `tests/unit/test_media_audio_routing.py`** covering all 7 matrix rows from Spec §5.3 + future `audioManifest.locales["ja-JP"]` lookup.
- [ ] **Step 2: Run test to verify failure** → `.venv/bin/pytest tests/unit/test_media_audio_routing.py -v`
- [ ] **Step 3: Implement CSS, `media_controller.js` routing, and all frontend component updates.**
- [ ] **Step 4: Run verification** → `.venv/bin/pytest tests/unit/test_media_audio_routing.py tests/unit/test_media_sfx.py tests/unit/test_media_preload_abort_regression.py -v` and `node --check` on all modified JS files → PASS.

---

### Task 5: Offline Mode (`v0.22.0`) Parity for Dual-Axis i18n

**Files:**
- Modify: `web/js/offline/offline_api_client.js` (implement `getLocales()`, dual-axis `ui_language`/`voice_locale` persistence & legacy mirror in IndexedDB, `rewards_copy` & `title_en` in `getParentOverview()`, dynamic `daily_missions` title resolution, `feedback_code` in mock vision response)
- Modify: `web/js/offline/reward_engine.js` (dynamic `daily_missions` title resolution by `kind`)
- Modify: `tools/build_offline.py` (dynamically copy `web/locales/index.json` + every `resource_file` and non-null `content_overlay_file` into `dist/offline/locales/`; include in `precache_manifest.json` `app_shell`; synthesize `display_name_en` in `demo_seed.json` & public `world_manifest.json`)
- Modify: `web/sw.js` (ensure `./locales/...` precached on install)
- Extend: `tests/unit/test_offline_parity.py` & `tests/unit/test_build_offline.py`

- [ ] **Step 1: Add failing offline i18n parity & bundler assertions** in `test_offline_parity.py` (Python vs JS `ui_language`/`voice_locale` resolution + legacy mirroring) and `test_build_offline.py` (`locales/` copied dynamically, non-null `content_overlay_file` supported, zero hardcoded locale names, privacy gate passes).
- [ ] **Step 2: Run tests to verify failure.**
- [ ] **Step 3: Implement offline API client, reward engine, `build_offline.py`, and `sw.js` updates.**
- [ ] **Step 4: Run verification** → `.venv/bin/pytest tests/unit/test_offline_parity.py tests/unit/test_build_offline.py tests/unit/test_offline_api_client.py -v` → PASS.

---

### Task 6: Dual-Axis Playwright E2E, Full Regression & `v0.23.0` Docs

**Files:**
- Create: `tests/e2e/test_bilingual_locale_playwright.py`
- Modify: `README.md`
- Modify: `README.zh-TW.md`
- Modify: `CHANGELOG.md`

- [ ] **Step 1: Write `tests/e2e/test_bilingual_locale_playwright.py`**
  - Test 1 (Server mode): switch `zh-TW-bpmf` → `zh-TW` → `en-US` → `zh-TW-bpmf`; verify `lang`, `dir`, `data-writing-mode`, `data-zhuyin`, `getComputedStyle(...).writingMode === "horizontal-tb"` in `en-US`.
  - Test 2 (Pure-Chinese display under `zh-TW-bpmf` & `zh-TW`): verify `story_panels.js`, `eco_comic.js`, `mission_dispatch.js` hide English subtitles (`show_en_subtitle: false`).
  - Test 3 (`english_quest_v1` L0 non-spoiler + `hint_zh` hidden + `en-US` audio locked under `en-US` & `voice = cmn-TW`).
  - Test 4 (`chinese_quest_v1` all 4 modes incl. `anchor_blocks`, `math_path_v1` rule-check options, `micro_comic_v1` `theme_badge`, and cross-axis audio blocking `zh_story_*`/`zh_evidence_*` under `en-US`).
  - Test 5 (`parent.html` independent `ui_language` × `voice_locale` controls, dual-child mix: Child A `en-US`+`en-US` vs Child B `zh-TW`+`cmn-TW`, mid-day `daily_missions` title switch, Demo header quick switcher).
  - Test 6 (Offline standalone `--mode demo` under `/happy-learning/`): 0 `/api/v1/*` requests, language/voice switcher works cleanly with zero 404/console/page errors.
- [ ] **Step 2: Run full verification suite**
  - `.venv/bin/pytest tests/e2e/test_bilingual_locale_playwright.py -v`
  - `.venv/bin/pytest tests/unit/ -v` (with `TLS_CERT_FILE="" TLS_KEY_FILE="" APP_HOST="127.0.0.1"`)
  - `.venv/bin/pytest tests/e2e/test_m1_gameplay_playwright.py tests/e2e/test_cute_rewards_playwright.py tests/e2e/test_secret_base_playwright.py tests/e2e/test_offline_standalone_playwright.py -v`
  - `.venv/bin/python -m tools.expand_and_validate --content-src content_src --world-dir world_registry`
  - `.venv/bin/python -m tools.compile_bpmf_font --validate-only`
  - `.venv/bin/ruff check app/ tools/ tests/unit/ tests/e2e/test_bilingual_locale_playwright.py`
  - `node --check` on all new/modified JS files
- [ ] **Step 3: Update `README.md`, `README.zh-TW.md`, and `CHANGELOG.md` under `v0.23.0`**
  - Document dual-axis `language` × `voice`, pure-Chinese `zh-TW-bpmf`/`zh-TW` display, i18n extensibility backdoor (`web/locales/index.json` + `content_overlay_file`), zero new TTS spend, and the mandatory `--with-zh-audio` pack rebuild command.
- [ ] **Step 4: Final hygiene check**
  - Verify `git status` shows zero commits/pushes, zero mutations to `data/`, `world_registry/local/`, `models/`, or `content_packs/active_pack.json`, zero residual `dist/`, and zero personal cat names in tracked files.
