# Changelog

All notable changes to **Meow Quest: Cat Rescue Squad (Happy Learning)** will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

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
