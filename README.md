# Meow Quest (Happy Learning)

**Language:** English | [繁體中文](README.zh-TW.md)

> **Project Status:** **V0.23.0 Implemented (Dual-Axis i18n: Independent `language` × `voice` Settings, Pure-Chinese `zh-TW-bpmf`/`zh-TW` Display & 5-Layer Extensibility Architecture + V0.22.0 Zero-Server Offline Standalone PWA + V0.21.0 Cute 10-Layer Paper Doll, Daily Missions & Secret Base)** — Adds independent `ui_language` (`zh-TW-bpmf` Traditional Chinese with Zhuyin / `zh-TW` Traditional Chinese without Zhuyin / `en-US` English; pure-Chinese display `show_en_subtitle: false` under `zh-TW-bpmf`/`zh-TW`) and `voice_locale` (`en-US` / `cmn-TW` / `en-US+cmn-TW-tap` / `en-US+cmn-TW-auto` / `off`) settings across both FastAPI Server mode and `v0.22.0` offline builds, driven by capability-based `web/locales/index.json` + optional `content_overlay_file` / inline `i18n` / native `Intl` APIs / attribute-driven CSS / multi-locale `resolveAudioFile()`. Reuses all existing 2,603 `en-US` + 3,087 `cmn-TW` `.m4a` audio cues with zero new TTS spend (keep `--with-zh-audio` when rebuilding packs). Previous V0.22.0 adds zero-server subpath-safe static PWA offline builds (`--mode demo` and `--mode full`) backed by IndexedDB (`meow_quest_offline_v1`) and a hard privacy audit gate (`tools/build_offline.py`). Previous V0.21.0 delivers the 10-layer Q-version chibi paper-doll rig, Daily 3 Missions, surprise gift box, 3 favorite outfits, and My Secret Base photo scene. Build and activate the pack via `.venv/bin/python -m tools.build_pack --version v0.23.0 --strict --with-zh-audio ...` or export a static offline bundle via `.venv/bin/python -m tools.build_offline ...` (see below). See [docs/designs/meow_quest_v1_design.md](docs/designs/meow_quest_v1_design.md), [docs/designs/rule_based_reasoning_puzzles.md](docs/designs/rule_based_reasoning_puzzles.md), and [CHANGELOG.md](CHANGELOG.md).

A self-hosted, local-network learning RPG built by a parent for fraternal twin brothers in Taiwan Grade 2 who have developmental delay and ADHD—and shared openly for other parents facing similar daily study challenges.

---

## Part 1: Background & Motivation

*(Author's Note: This section outlines the initial problem context. Deeper personal notes and family background details will be expanded here to help other parents understand the real-world reasoning behind each design trade-off.)*

### Why This Project Exists

Standard workbooks and mainstream kids' learning apps rarely fit children who have both developmental delay and attention deficit (ADHD). In our case, the twin brothers are in Grade 2 in Taiwan and face a specific combination of learning bottlenecks:

1. **Word-problem comprehension breakdown**: They can already do basic addition and subtraction and read short 6–10 character Traditional Chinese sentences with vertical Zhuyin (Bopomofo). However, typical Grade 2 word problems are 25–40 characters long. Unable to map the text into a math relationship ("add together", "take away", "how many more"), they default to guessing random numbers.
2. **Slow, error-prone calculation without timer pressure**: They still rely heavily on counting one-by-one on their fingers, leading to frequent mistakes and slow pace. Adding countdown timers only triggers ADHD anxiety and even faster random tapping.
3. **Short attention spans during unsupervised daily practice**: Parents cannot always sit beside both children for 30 minutes every day to read prompts aloud or soothe frustration. Plain drill apps lose their attention in minutes, while traditional RPGs with heavy text, mazes, or "Game Over" resets cause meltdowns when no adult is present.
4. **Motivation, bilingual exposure, and daily habits**: The twins stay engaged with original rescue-cat squad themes (Cat Tree HQ: Captain and 5 color-coded rescue cats—Patrol Cat, Fire Cat, Builder Cat, Sky Cat, and Eco Cat) and adventure progression (similar in spirit to Dragon Quest). Beyond math, we also want natural daily English listening exposure and practical character habits (environmental care, quiet voices in public, self-protection, and queuing/traffic safety).

### Core Design Principles for Parents

- **Understand the derivation, never reward blind guessing**: Every math word problem, clock task, and fraction problem uses a strict two-lock gate. Children first choose the story-to-math relationship (`+` / `-` / `×` / `÷` / `m→cm` / `?×` / `×,+` / `×,−` / `÷…`), pay-vs-change intent, short hour hand, or equal-part denominator before Lock 2 number/minute/fraction options even appear, then derive the result visually on Ten-Frames, bar diagrams, place-value blocks, coin purses, rulers, group arrays/baskets, analog clocks, or fraction pies/bars. In V1.3, parallel logic challenges (`tower_hanoi_v1`, `rule_grid_v1`) extend this to multi-step rule inhibition via pure `Tap-Source -> Tap-Target` controls, 3-stage causal in-place revert animations, 2-consecutive-error 2-choice visual rule checks, and BFS/naked-single compass hints.
- **No Game Over, no countdown timers, no sibling rankings**: Mistakes in core stages trigger a calm 2.0-second visual walkthrough, followed by a fresh isomorphic problem testing the same concept (preventing answer memorization). Logic puzzle violations keep the in-progress board intact, animate the conflicting elements (`0.8–1.2s`), and show a 7-character `BpmfIVS` cue plus Undo/Reset/Hint controls. Boss battles use discrete armor plates with preserved progress—never wiping a stage on failure.
- **ADHD-friendly chapter pagination & non-blocking logic branches**: Instead of overwhelming children with 60 cards at once, the Stage Map groups stages dynamically from `chapters[]` into chapter tabs (arranged in a clean 5×2 desktop grid), displaying only the active chapter's 5 core cards in a single 5-column row with the parallel non-blocking `logic_challenge` band (`.mq-logic-stage-band`) tucked cleanly beneath it.
- **Privacy-first and offline-capable at home**: Runs strictly on a parent's laptop over home Wi-Fi (never exposed to the public internet) with zero cloud subscription fees. All 0.5 FPS in-session attention frames and login-scan snapshots are processed strictly in RAM (0 raw frames written to disk); the sole optional image on disk is 1 parent-confirmed static face portrait per twin for the paper-doll avatar, stored locally in `.gitignore`-excluded `data/avatars/` (`chmod 600`) with 1-click deletion.

### Curriculum Roadmap (V1.5.0: S1–S100 Across 20 Chapters + 20 Logic Challenges + 20 English Quests)

- **Chapter 1 (S1–S5) — Warm-up 10–20 Add/Sub/Compare & Eco Action**:
  - Ten-Frame fluency within 10–20 (`altogether`, `left over`), aligned bar comparisons (`more`/`fewer`) via `ten_frame_svg.js` and `bar_compare_svg.js`, an environmental recycling micro-comic starring Eco Cat (`ethics_eco_01`, S4), Captain mission dispatches, and the Chapter 1 4-armor Boss (`boss_litter_mech`, S5).
- **Chapter 2 (S6–S10) — Two-Digit Add/Sub Within 99 & Public Quietness**:
  - Interactive place-value blocks (`place_value_blocks_svg.js`: ten-rods + one-cubes) guiding tens-only addition, no-carry/carry addition (bundling 10 ones into 1 ten-rod), and no-borrow/borrow subtraction (breaking 1 ten-rod into 10 ones), a library/restaurant quiet-voice micro-comic starring Builder Cat (`ethics_quiet_01`, S9), and the Chapter 2 4-armor Boss (`boss_noise_bot`, S10).
- **Chapter 3 (S11–S15) — 9×9 Multiplication (5-Group Split) & Self-Protection**:
  - Equal-group array visuals (`group_array_svg.js`) distinguishing "equal groups (`×`)" vs "combine (`+`)" across `×2, ×5` (S11), `×3, ×4` (S12), and `×6–×9` (S13) with a built-in dashed `5 groups + remaining` split hint, a stranger/lost-seek-uniformed-adult safety micro-comic starring Sky Cat (`ethics_safety_01`, S14), and the Chapter 3 4-armor Boss (`boss_maze_drone`, S15).
- **Chapter 4 (S16–S20) — Analog Clocks, Fair-Share Division & Chapter 4 Finale**:
  - Interactive analog clock (`clock_svg.js`) with two-lock short-hour then long-minute/elapsed-time gating (S16–S17), fair-share basket division via `group_array_svg.js` distinguishing "fair share (`÷`)" vs "equal groups (`×`)" (S18), daily routine + sharing + queue/traffic stop-look-listen micro-comic starring Patrol Cat (`ethics_traffic_01`, S19), and the Chapter 4 4-pillar Boss (`boss_time_dragon_mech`, S20) unlocking ultimate rescue gear (`hat_ultimate_hero`, `frame_ultimate_skyship`).
- **Chapter 5 (S21–S25) — Three-Digit Numbers & Add/Sub Within 999 & Water/Energy Saving**:
  - Expanded `place_value_blocks_svg.js` adding `10×10` hundreds flats alongside ten-rods and one-cubes (multiples of 100 add/sub, 3-digit addition without/with carry bundling 10 tens into 1 hundred, 3-digit subtraction with borrowing breaking 1 hundred into 10 tens, and daily-life word problems), a water/energy saving micro-comic (`ethics_water_01`, S24), and the Chapter 5 4-armor Boss (`boss_leak_bot`, S25).
- **Chapter 6 (S26–S30) — Taiwanese NTD Coins, Change & Honesty**:
  - New interactive coin purse (`coin_purse_svg.js`) supporting `1/5/10/50/100` NTD coins/notes where Lock 1 distinguishes total-to-pay vs change-to-return and Lock 2 renders visual coin ten-making and payment-minus-price change hints (coin conversion, shopping sum, payment & change, grocery word problems), an honesty/returning lost items micro-comic (`ethics_honesty_01`, S29), and the Chapter 6 4-armor Boss (`boss_coin_greed_mech`, S30).
- **Chapter 7 (S31–S35) — Length (`cm`/`m`), Ruler Comparison & Teamwork**:
  - New interactive ruler (`ruler_measure_svg.js`) supporting 0-aligned segment addition, non-0-start ruler subtraction, aligned length comparison (`cmp_diff`), and meter-to-centimeter conversion (`m_to_cm`, `1 m = 100 cm`), a helping classmates/teamwork micro-comic (`ethics_teamwork_01`, S34), and the Chapter 7 4-armor Boss (`boss_stretch_mech`, S35).
- **Chapter 8 (S36–S40) — Advanced Multiplication, 2-Step Word Problems & Emotion Regulation**:
  - Expanded `group_array_svg.js` covering multiplication commutativity, missing-factor problems (`? × b = c` via `group_array_missing_v1`), and concise 2-step word problems (`mul_add`, `mul_sub` via `group_array_2step_v1`) preserving two-lock gating without cognitive overload, an emotion regulation / deep-breathing micro-comic (`ethics_emotion_01`, S39), and the Chapter 8 4-armor Boss (`boss_spiral_storm_mech`, S40).
- **Chapter 9 (S41–S45) — Quarter-Hour/Cross-Hour Clocks, Division with Remainder & Cyber-Safety**:
  - Expanded `clock_svg.js` for `15/30/45`-minute quarter-hour intervals and cross-hour elapsed time (with dashed ghost target hour hand) paired with `group_array_svg.js` equal-sharing with remainder baskets (`div_rem`, `group_basket_rem_v1` showing leftover items in a remainder tray), a screen-time & cyber-safety self-protection micro-comic (`ethics_cybersafety_01`, S44), and the Chapter 9 4-armor Boss (`boss_screen_static_mech`, S45).
- **Chapter 10 (S46–S50) — Equal Parts, Basic Fractions (`1/2`, `1/3`, `1/4`), Respect & S50 Half-Way Boss**:
  - New interactive fraction visuals (`fraction_pie_svg.js`: `fraction_pie_v1` pizza/cake circles and `fraction_bar_v1` bars) where Lock 1 verifies equal partitioning (`equal_2`/`equal_3`/`equal_4`/`unequal`) and Lock 2 counts shaded parts or compares same-denominator fractions, a respect/inclusion micro-comic (`ethics_respect_01`, S49), and the S50 comprehensive 4-armor half-way Boss (`boss_prism_guardian_mech` across 3-digit arithmetic/coins, ruler/2-step/remainder, cross-hour clock, and fractions) unlocking the **S50 legendary 6-piece paper-doll equipment set** (`hat_legend_prism`, `goggles_legend_prism`, `vest_legend_prism`, `cape_legend_prism`, `badge_legend_prism`, `frame_legend_prism`).
- **Parallel Logic Challenge Track (V1.3.0 — Model B-Branch Across Chapters 1–10)**:
  - Each chapter (Ch1–Ch10) adds 1 non-blocking `logic_challenge` stage (`order: 101..110`, `stg_logic_hanoi2_01`–`stg_logic_master_10`) unlocked after that chapter's 2nd core stage (`unlock_after_stage_id`), rendered in `.mq-logic-stage-band` below the 5-card core row so getting stuck never blocks `S1–S50` progression.
  - **`tower_hanoi_v1` (Pure-Tap Pegs)**: 2-disk 3-step intro with `Show-One, Try-One` micro-onboarding (`stg_logic_hanoi2_01`, `demo_hanoi_v1`), 3-disk 7-step (`stg_logic_hanoi3_03`), 4-disk midgame (`stg_logic_hanoi4_mid_06`), 4-disk full 15-step with 3 `goal_prefix` milestones (`stg_logic_hanoi4_full_08`), and Ch10 slot 2 (`stg_logic_master_10`), featuring `>=180×240px` whole-peg tap targets and all 6 `(start_peg, goal_peg)` pool permutations.
  - **`rule_grid_v1` (Pure-Tap Symbol Grids)**: `3×3` easy with `Show-One, Try-One` onboarding (`stg_logic_grid3_easy_02`, `demo_grid_v1`), `3×3` with blocked rock cells (`stg_logic_grid3_block_04`), `4×4` with `2×2` subgrids (`stg_logic_grid4_easy_05`), `4×4` with blocked cells (`stg_logic_grid4_block_07`), `4×4` advanced naked-single (`stg_logic_grid4_hard_09`), and Ch10 2-slot finale (`stg_logic_master_10` slot 1 `rule_grid_v1` 4×4 + slot 2 `tower_hanoi_v1` 4-disk full).
  - **11 Unlockable Logic Avatar Parts**: `badge_logic_bronze`, `goggles_logic_lens`, `hat_logic_beret`, `cape_logic_compass`, `vest_logic_grid`, `frame_logic_rover`, `badge_logic_silver`, `hat_logic_crown`, `cape_logic_aurora`, `badge_logic_grandmaster`, and `frame_logic_airship`.
- **Chapters 11–20 (`S51–S100`, V1.4.0 Grade-3 Bridge)**: Extends the frozen `S1–S50` core with 50 new stages (double-carry 3-digit addition, double-borrow subtraction/comparison, high `6–9` multiplication & missing factors, 2-step `mul_add`/`mul_sub`, exact & remainder division, hundred-dollar coins & change, `m_to_cm` & ruler operations, `45–120` min cross-hour clocks, fraction identify/compare mastery, 10 Grade-3 ethics micro-comics, and the `S100` 4-armor Grand Aurora Boss unlocking a 6-piece legendary set). Stage Map displays 10 chapters per volume (`.mq-chapter-pager`: `第 1–10 章` / `第 11–20 章`) to preserve zero vertical scroll at `1280×800` and `1024×768`.
- **Phase 2 Parallel Logic Challenge Track (`order: 111..120`, V1.4.0)**: Adds 10 more non-blocking challenges across Ch11–Ch20 alternating **`math_path_v1`** (2–3 layer `+/-/*/÷` arithmetic paths vs. boss target with Zero Game Over Undo/Reset) and **`rule_grid_v1` `5×5`/`6×6` `focus_mode: "zone_zoom"`** (split desktop layout + tablet two-step subgrid zoom & mini locator), culminating in dual-slot `stg_logic_master_20`.
- **Dedicated English Subject Track (`order: 201..220`, V1.5.0 — `english_quest_v1`)**: Adds 20 non-blocking parallel English stages across Ch1–Ch20 (`stg_eng_01` unlocked on Day 1, rendered side-by-side with `logic_challenge` in `.mq-logic-stage-band.has-dual-tracks` with zero vertical scroll at `1280×800` & `1024×768`). Includes 3 pure-tap modes (`listen_picture`, `phonics_letter` with masked first letter & anti-spoiler checks, and `sentence_scene`), 40 pools / 244 unique variants, **7 wish-list animal icons** (`eagle`, `panda`, `sheep`, `polar_bear`, `penguin`, `taiwan_black_bear`, `reindeer`) starred in `stg_eng_01` and `stg_eng_07`, 51 extra vocabulary SVGs, 21 English-explorer avatar parts (`badge_eng_01`–`frame_eng_master_20`), and teal `英文冒險` badges in `/parent/status`.

---

## Part 2: Technical Architecture & Details

### High-Level Architecture

- **Deployment Model**: Single-process Python **FastAPI** server + **SQLite (WAL mode)** running on a parent's Linux laptop over a private LAN, with OS keep-awake (`systemd-inhibit`) and automated daily SQLite online backups (14-snapshot rotation on `learning.db`).
- **Cross-Platform Web Client (V1 Laptop-First Launch)**: Zero-build **native ES Modules + HTML/CSS + SVG** served directly by FastAPI. Primary V1 launch runs on a single shared laptop (external mouse + isolated fullscreen browser profile) with 10-minute eye-protection turns, while keeping cross-platform Pointer Events support for tablets (Android Chrome, iPadOS standard Safari) (`≥ 64×64px` targets, Tap-to-Select instead of fine-motor dragging).
- **Hard Isolation Inside V1 (`M1 Core → M2 Vision`)**: Controlled via a `VISION_ENABLED` flag so the core 5-stage Math RPG (M1) runs independently with zero `[vision]` dependencies installed even if camera/HTTPS/ML components (M2) are disabled or fail at runtime.

### Bilingual Sensory & Typography Pipeline

- **Time-Separated English Audio + Vertical Zhuyin Subtitles**:
  - **Audio**: Pre-generated static `en-US` mono `.m4a` clips (AAC-LC, 48 kHz, 64 kbps, `-16 LUFS`, no `.ogg`, no runtime Web Speech API), batch-compiled via build-time Gemini API TTS (`1.0×` natural generation → `ffmpeg atempo=0.85` pitch-preserving slowdown) with `sha256` content caching (keyed by model, voice, prompt version, and speed) and an offline `--mock-silence` mode for zero-key development. Decoded per-stage into Web Audio `AudioBuffer`.
  - **Subtitles**: Pinned 6–10 character Traditional Chinese action frames rendered with **Bopomofo IVS (`BpmfIVS`, `BpmfGenSenRounded-Regular.ttf`)** subset WOFF2 fonts (default reading uses no IVS, `U+E01E0` hides Zhuyin, readings 2–6 use `U+E01E1`–`U+E01E5`, verified against `cmap` Format 4/12 and Format 14 `uvsDict`). `.mq-story-zh` and `.mq-stage-zh` include generous vertical/horizontal clearance (`padding >= border-radius`, `line-height: 1.9`, `.zh-tcu` upright 2-digit numerals, `overflow: visible`) so vertical Bopomofo glyphs never clip in Chromium or WebKit. When the external TTF is absent in offline dev builds, `compile_bpmf_font.py` emits a verified `fallback_stub` WOFF2 so `<link rel="preload">` and font loading never 404.
  - **Temporal Channel Separation**: Short hand demo → English audio-first window (1–4 concrete words at 0.85× speed while subtitles stay dim) → quiet subtitle reveal on audio end → card workspace (100% visually solvable even at zero volume).

### Rule-Based Reasoning Engine, Multi-Step Checkpoints & Rollback Compatibility (V1.3.0)

- **Server-Authoritative Pure-Python Engine (`app/services/puzzle_engine.py`)**: Drives both `tower_hanoi_v1` and `rule_grid_v1` across runtime encounters and build-time validation (`tools/expand_and_validate.py`), keeping `rule_grid_v1.solution_grid` stripped from all API responses via `sanitize_variant_for_client()`. Supports `move`, `place`, `undo`, `reset`, `hint`, and `rule_check_answer` with `expected_step_seq` monotonicity (`stale_seq_sync` resync without polluting `attempt_receipts`), bounded `undo_stack` (`MAX_UNDO_STACK_LEN = 50`) and `visit_counts` (`MAX_VISIT_COUNTS_KEYS = 100`), BFS loop detection (`<= 81` states for Hanoi), and unique naked-single solvability / bounded dead-end detection (`board_solvable` + `RULE_DEAD_END` without revealing `solution_grid`).
- **Closed-Set Coordinate-Free Rule Feedback (`content_src/rule_feedback_catalog.json`)**: Defines 8 closed-set rule entries (`RULE_BIG_ON_SMALL`, `RULE_TOP_ONLY`, `RULE_ROW_DUP`, `RULE_COL_DUP`, `RULE_BOX_DUP`, `RULE_CELL_BLOCKED`, `RULE_GIVEN_LOCKED`, `RULE_DEAD_END`), each carrying a 7-character `BpmfIVS` cue (including `U+E01E1` polyphone selectors for `行` `ㄏㄤˊ` and `重` `ㄔㄨㄥˊ`) and a `0.85×` `.m4a` cue packed into `content_packs/vX.Y.Z/` with `files_sha256`.
- **Pure-Tap UI, Debounce & Telemetry Isolation (`web/js/`)**: `rule_puzzle.js`, `hanoi_board_svg.js`, and `grid_board_svg.js` implement `Tap-Source -> Tap-Target` controls (`>=64×64px` cells/buttons, `>=180×240px` whole-peg targets, zero vertical scroll at `1280×800` & `1024×768`), 3-stage causal in-place revert animations (`0.8–1.2s`), 2-consecutive-error 2-choice visual rule check cards, and persistent Undo/Reset/Hint buttons. `state_machine.js` uses `PUZZLE_STEP_DEBOUNCE_MS = 220` for legal steps (`1200ms` on violations) and isolates multi-step taps from `recordAnswerTap()`—recording `rapid_tap_burst` (`source: "illegal_puzzle_tap"`) only on >=4 illegal taps within 3s without emitting `attempt_lock1`, `attempt_lock2`, or `position_bias`.
- **Single-Row `checkpoint_schema_version = 2`, Q3 Resume & Discrete Scoring**: Stores `puzzle_state` inside `active_encounter_checkpoint.boss_frame_json` with zero SQLite DDL changes (`PRAGMA user_version = 1` preserved). When a `logic_challenge` checkpoint is parked, `POST /api/v1/sessions/start` boots into `STAGE_MAP` so clicking the highlighted stage opens the Q3 2-choice resume bar (`resume: true` / `resume: false`), while switching to another stage displays an explicit overwrite confirmation warning. During `grace`, `question_finished` is set only on `step_status in {"solved", "milestone_reached"}`. `logic_challenge` stages use scoped discrete 4-tier `slot_score ∈ {1.0, 0.8, 0.5, 0.25}` (`3★ >= 0.85`, `2★ >= 0.50`, `1★ < 0.50`) without altering `S1–S50` thresholds.
- **Pack Rollback Compatibility (`v1.3.0 <-> v1.2.0`)**: `load_checkpoint_with_fallback()` checks `content_loader.active_pack` and cleans up orphan checkpoints whose `stage_id` does not exist in the active pack, while `list_profiles()` and `update_equipment()` filter visible avatar parts by active pack and preserve hidden-layer DB entries across rollbacks.

### Content, Retry Invariant & Save Architecture

- **Three-Layer Normalized Schema & Local World Overrides**: `curriculum_graph` (`chapters[]` SSOT + `stages[]`) → `challenge_slot` → `variant_pool` with immutable semantic IDs (`S1–S50` preserved verbatim so existing `learning.db` unlocks seamlessly, with `S1–S5` explicitly tagged `"chapter": 1`, and `S51–S100` reserved before `order: 101..110` logic challenges) and `active: false` soft retirement, plus a declarative external `world_registry` (original Cat Tree HQ roster: Captain + 5 rescue cats Patrol Cat, Fire Cat, Builder Cat, Sky Cat, and Eco Cat; mission dispatch beats `beat_s1_01`–`beat_s50_01` and `beat_logic_01`–`beat_logic_10`; 10 chapter bosses; 10 biomes; and layered SVG gear including 11 logic challenge parts; `world_registry/local/` lets parents override artwork and `names.json` display names locally without touching code or re-recording role-callsign audio) and a locale-agnostic `LocalizedRichCue` object.
- **Face-Portrait Paper-Doll Reward System (Option A1 Feathered Fusion + Red Panda)**: Parents optionally confirm 1 static frontal portrait per twin in `/parent/enroll` (SVG helmet/goggles alignment guide overlay, **local YuNet automatic facial anchor alignment** via `POST /api/v1/parent/avatar/auto-anchor`, gentle local OpenCV two-pass smoothing + SVG `<radialGradient>`/`<mask>` feathered face blend inside the species-aware animal head suit or crisp circular portrait frame, EXIF-transposed and stripped into `data/avatars/` at `chmod 600`, excluded from DB backups, served with `Cache-Control: private, no-store`, and independently deletable alongside a 1-click full wipe). Both children and parents can dynamically switch among all 7 squad animal head suits — including **Red Panda (`red_panda` / 小貓熊)** — via `PUT /api/v1/profiles/{profile_id}/partner` (IDOR-protected) and `PUT /api/v1/parent/profiles/{profile_id}/partner` in Gear Locker / Reward Equip and `/parent/enroll`. Clearing S1–S100, the 20 logic challenges, and 20 English quests unlocks pure-click layered SVG gear (`vehicle_frame`, `cape_back`, `uniform_body`, `eyewear`, `headgear`, `chest_badge`), including S20 ultimate rescue gear (`hat_ultimate_hero`, `frame_ultimate_skyship`), the **S50 legendary 6-piece paper-doll equipment set**, **S100 Grand Aurora 6-piece set**, **logic challenge parts**, and **21 English explorer parts**. Instant 1-tap equipping triggers on stage clear; the map Gear Locker is capped at 1 visit per turn and ≤ 60 seconds (zero dressing during puzzle/math solving).
- **10-Layer Q-Version Paper-Doll, Daily Missions, Gift Box, Outfits & Secret Base (`v0.21.0`)**:
  - **SQLite Schema & Copy Registry**: Migration `app/db/migrations/005_learning_cute_rewards.sql` (`PRAGMA user_version = 5`) adds `daily_missions`, `profile_reward_meta`, `profile_outfits`, and `profile_secret_base` for dynamic multi-child profiles. `world_registry/rewards_copy.json` provides a pure-Hanzi IVS copy registry validated alongside `world_registry/avatar_parts.json` by `tools/compile_bpmf_font.py` (`validate_pure_hanzi_ivs()`) and `tools/expand_and_validate.py` (`validate_world_asset_references()`).
  - **10-Layer Chibi Rig & 38 New Cute Items**: `web/js/components/paper_doll_svg.js` upgrades the avatar to a 10-layer Q-version chibi rig (`scene_bg` → `vehicle_frame` → `cape_back` → `uniform_body` → `face_portrait` → `eyewear` → `headgear` → `chest_badge` → `hand_prop` → `pet_companion`), pairing `world_registry/assets/characters/red_panda.svg` and 7 cutout wish-list animal companions (`pet_*.svg`) + matching animal hoods (`hood_*`) with 38 new cute items (220 total parts: 182 stage rewards, 23 `daily_gift`, 15 `star_milestone`) and 8–10 warm storybook SVG archetypes per layer (`tools/generate_placeholder_assets.py`).
  - **Daily 3 Missions, Surprise Gift Box & Cumulative Star Milestones (`app/services/reward_service.py`)**:
    - Daily 3 missions (`explore_new`, `animal_helper_review`, `earn_stars` counting both new stars and replays) use a silent 4-tier weak-spot waterfall (`expression_puzzled` over 14 days → `low_mastery` → `spaced_review` ≥ 5 days → `track_variety`) wrapped strictly as positive animal helper requests in child UI (zero clinical/negative labels).
    - Completing all 3 missions earns a non-duplicate surprise gift box (`POST /api/v1/sessions/{session_id}/daily-gift/claim`) whose unclaimed dates persist in `unclaimed_gift_dates_json` across `grace`/lockout days, prioritizes unowned wish-list animal companions on odd claims (`1, 3, 5, ...`), falls back across remaining `daily_gift` and `star_milestone` pools, and handles exhausted pools cleanly (`already_collected_all=True`).
    - Cumulative star milestones (`5..60` stars) never deduct stars and sync retroactively at `POST /api/v1/sessions/start` as well as on stage clear.
  - **Gear Locker V2, 3 Favorite Outfits & My Secret Base (`web/js/components/gear_locker.js`, `secret_base.js`)**: Adds layer filter tabs, pastel locked silhouettes with unlock hints, a 3-slot Favorite Outfits preset bar (`PUT /api/v1/profiles/{profile_id}/outfits/{slot_index}`), and the 5-slot pure-tap My Secret Base photo scene (`PUT /api/v1/profiles/{profile_id}/secret-base`, restricted to `pet_companion`/`hand_prop`/`chest_badge` + `scene_bg`) with monotonic `reward_days_completed` treehouse decorations, a Stage Map mini preview, and offline 1280×800 `<canvas>` PNG photo card export. Both `換裝穿搭` and `我的秘密基地` share the single 1-visit-per-turn, 60s ADHD locker limit, while `daily_gift` 1-tap equip (`source="daily_gift"`) bypasses the locker timer.
  - **Independent Non-Interrupting SFX (`web/js/media_controller.js`)**: Adds `sfx_equip_pop.wav` and `sfx_gift_open.wav` alongside the 6 existing cues (`world_registry/sfx.json`) via an independent `AudioBufferSourceNode -> GainNode -> audioCtx.destination` channel that never interrupts English/Mandarin TTS playback, controlled by a parent `sfx_enabled` toggle.
- **Mandatory Isomorphic Retry Without Authoring Bloat**: Parents author parametric templates (`290` templates in `content_src/templates/` covering S1–S100, 20 ethics comics, 22 logic puzzle pools, and 40 English quest pools, expanding into `324` slots and `1,648` unique variants) instead of hand-writing every variant. A deterministic build script (`tools/expand_and_validate.py`) expands verified isomorphic variants per slot without `eval()` (checking 2/3-digit carry/borrow bounds, `mul`/`div`/`div_rem`/`missing_mul`/`mul_add`/`mul_sub`/`m_to_cm` bounds, 12-hour `clock_read` elapsed arithmetic & **anti-spoiler prompt checks**, `fraction_v1` equal-partition, anti-spoiler & Mandarin `"X分之Y"` consistency, `english_quest_v1` phonics anti-spoiler & unique icons, `tower_hanoi_v1` 6-permutation pools, `rule_grid_v1` unique naked-single solvability, `math_path_v1` reachability, `chapters[]` coverage, frozen `S1–S50` invariants, `rule_feedback_catalog.json` bounds, grammar, Role-Callsign Linter, world asset cross-checks, Boss convergence across S5–S100, and 4-way consistency across payload, audio script, subtitle, and visuals).
- **Server-Authoritative State, Active-Time Billing & 10-Minute Turn Cap**:
  - Per-profile isolated SQLite WAL tables (`variant_exposure`, two-frame `active_encounter_checkpoint` isolating `boss_frame` and `recharge_frame`, and `daily_usage_ledger`).
  - Deterministic server-side Shuffle-Bag (`SHA-256` seeded per twin) prevents siblings from copying button positions and guarantees retries never repeat the immediately preceding variant.
  - Active-time billing pauses after >60s of no discrete input and absence. Defaults to a 10-minute eye-protection turn soft cap + 10-minute sibling handoff cooldown (or 3-minute solo short eye-rest if only one child is playing; adjustable up to 30 min in `/parent/status`), a 30-minute daily active quota, and a 45-minute cumulative session wall-clock hard cap—with twilight wind-down, 90s completion grace window, step-level auto-save, and scrypt-hashed parent PIN unlock.

### Local HTTPS, OpenCV Face Pre-Selection & Dual-Audience Attention Scoring (M2)

- **Local HTTPS (`mkcert`) & Standard Browser Mode**:
  - Browsers block camera access (`navigator.mediaDevices`) on plain LAN HTTP. For LAN use, the server runs Uvicorn TLS using a `mkcert` local Root CA paired with `openssl x509 -req -days 365` SAN leaf certificates (covering static DHCP IP + Avahi `.local`, `rootCA-key.pem` moved offline after signing, HSTS disabled). Local same-machine play via `http://127.0.0.1` / `http://localhost` works cert-free.
  - Because iPadOS Standalone PWAs suffer from cold-launch camera permission re-prompts (WebKit Bug `#215884`), tablets run in standard browser mode with persisted per-site camera permission paired with OS-level screen locking (iPadOS Guided Access with address-bar touch disabled / Android App Pinning).
- **Zero-Training Fraternal Twin Face Login**:
  - Runs on the Linux laptop inside a **single resident `multiprocessing` (`spawn`) worker (`max_workers=1`)** managed by a Watchdog Supervisor (priority `maxlen=1` drop-oldest mailbox, `1.0s` timeout with `terminate()`/`kill()` respawn and 30s Circuit Breaker). One-time enrollment/portrait processing runs in a separate helper (`app/vision/enroll_helper.py`) so it never blocks live 0.5 FPS inference.
  - Uses `opencv-python-headless >= 4.8.0` pretrained ONNX models (**`YuNet` + `SFace`**), whose filenames are resolved dynamically from `content_src/assets_manifest.json` or `.env`. Biometric embeddings live in a separate `data/biometrics.db` excluded from the 14-day `learning.db` backups (raw enrollment photos are never written to disk).
  - Applies closed-set double thresholds (`S_top1 >= 0.43`, sibling `margin >= 0.10`, 2/3-frame vote, `faces == 1`), with a 3.5-second automatic fallback to one-tap avatar buttons so unsupervised kids are never locked out.
- **Multimodal Real-Time Attention Evaluation (Privacy & ADHD Guardrails)**:
  - Clients capture 0.5 FPS low-res JPEGs (`<= 100 KB` via raw `application/octet-stream`, never `UploadFile` or Base64 JSON) processed in RAM and immediately discarded (0 stream or login frames written to disk; only the optional parent-confirmed single paper-doll portrait per twin is saved locally in `data/avatars/`).
  - Linux laptop runs stateless **MediaPipe `FaceLandmarker` (`RunningMode.IMAGE`)** calibrated against the login-time baseline `(yaw_0, pitch_0)` to cancel side-bezel camera offsets.
  - **Touch Overrides Camera**: Discrete `pointerup`/`keydown` interaction within 20s always counts as engaged; downward head pitch (`THINKING_DOWN`, e.g., finger counting) is never penalized.
  - **Asymmetric Output**: Parents see separate per-twin tabs on PIN-protected `/parent/status` (word-problem comprehension rate vs calculation speed/accuracy, 0–100 EMA attention score, state breakdown, cert expiry alerts, 1-click biometric wipe); children never see camera previews or live numeric meters during math—only positive stage-clear badges and a calm story nudge after ≥22s confirmed absence (105s cooldown).

### Zero-Server Offline Standalone PWA & Demo Mode (V0.22.0)

- **Subpath-Safe Static Architecture & Deepened Client/Backend Seams (`web/js/asset_urls.js`, `web/js/offline/`, `web/js/workspace_coordinator.js`, `web/sw.js`)**: All client asset paths (`worldAssetUrl()`, `packAssetUrl()`, `poolJsonUrl()`, `resolveAvatarUrl()`, `parentPageUrl()`, `childPageUrl()`) resolve relative to `#mq-offline-config` (`./` by default, or any custom `--base-path`) so the identical static bundle runs cleanly at root `/` or under subpaths such as GitHub Pages `/happy-learning/`. Both `ApiClient` (`web/js/api_client.js`) and `OfflineApiClient` (`web/js/offline/offline_api_client.js`, backed by `offline_auth.js`, `offline_profiles.js`, `offline_telemetry.js`, and shared `telemetry_queue.js`) expose uniform `getCapabilities()` and `downloadReport()` seams so `ui_workspace.js`, headless `WorkspaceCoordinator` (`web/js/workspace_coordinator.js` + stateless `web/js/views/*.js`), and `parent_dashboard.js` require zero online/offline mode branching while sharing `locale_prefs.js`, `chapter_defaults.js`, and `capture_jpeg.js`. On the backend, `locale_service.py`, `settings_service.py`, `parent_service.py`, `pack_walker.py`, `content_loader.py`, and `VisionPort` centralize dual-axis locale precedence/mirroring, `parent_settings` SQL/redaction, content-pack cue/IVS traversal, and session/expression port contracts.
- **IndexedDB Persistence & Pure-JS Parity Engines**: Browser state persists locally across 11 object stores in IndexedDB (`meow_quest_offline_v1` via `web/js/offline/storage_idb.js`), paired with deterministic pure-JS engines (`puzzle_engine.js`, `encounter_engine.js`, `reward_engine.js`, `quota_engine.js`, `pack_store.js`) covering all 9 interaction types, scaffold escalation, Daily 3 Missions, surprise gift boxes, outfits, and My Secret Base.
- **Offline Camera-Free Capabilities & Parent Tools**:
  - `chinese_quest_v1` `body_action` stages render pure-tap action option cards directly without requiring a camera.
  - Parent dashboard uses hash routing (`#/status`, `#/enroll`), crops uploaded avatars locally to 512×512 EXIF-stripped WebP `<canvas>` data URLs, supports JSON backup export/restore (`mq_offline_backup_v1`) and redacted JSON/CSV report downloads via `Blob`, and includes a hard privacy audit gate in `tools/build_offline.py` ensuring `world_registry/local/`, `data/`, `models/`, `certs/`, `.env`, `backups/`, `build_cache/`, and `font_audit.html` are never bundled.
- **`--mode demo` vs. `--mode full`**:
  - **Demo Mode (`--mode demo`)**: Trims the pack to 15 curated stages spanning all 4 tracks and all 9 interaction types (~15–25 MB total), auto-seeds `demo_hero` and `demo_rookie` profiles from `demo_seed.json`, shows the Demo banner with a 1-click **`重置體驗`** reset button, relaxes turn/daily lockout cooldowns (`demoRelaxedQuota`), and uses default parent PIN **`1234`**.
  - **Full Mode (`--mode full`)**: Ships the complete 160-stage / 330-pool curriculum, shows an empty-DB starter welcome card (`前往家長後台建立角色` / `一鍵建立預設新手角色`), enforces a first-run custom parent PIN setup with a one-time recovery code (`XXXX-XXXX`, hashed via Web Crypto SHA-256), enforces standard quota lockouts, and provides a selective chapter/locale (`en-US` / `cmn-TW`) PWA precache UI (`離線語音預先快取`) tailored for iOS Safari storage limits.

---

## Part 3: Setup, Deployment & Verification

### Directory Layout

```text
happy-learning/
├── app/                         # FastAPI backend (M1 core + isolated M2 vision)
│   ├── cli.py                   # Admin CLI: init-db, reset-pin, backup-now, preflight
│   ├── config.py                # Pydantic Settings (.env) & locked domain constants
│   ├── main.py                  # App factory, RLIMIT_CORE=0, HTML shells, /api 404 guard
│   ├── schemas.py               # Shared Pydantic v2 schemas (stdlib + pydantic only)
│   ├── db/                      # Dual SQLite WAL (learning.db 001..006 migrations & biometrics.db) + seeds
│   ├── routes/                  # Thin REST API routes (auth, profiles, sessions, encounters, vision, telemetry, parent, assets, health)
│   ├── services/                # Core domain services (locale_service, settings_service, parent_service, pack_walker, content_loader, puzzle_engine, reward_service, VisionPort)
│   └── vision/                  # M2-only isolated supervisor, spawn worker, enroll_helper, AttentionEngine
├── content_src/                 # Authoring sources, curriculum graph, rule catalog, BpmfIVS dicts, asset manifest
│   ├── assets_manifest.json     # Declarative URLs & checksums for external font/dicts/models
│   ├── curriculum_v1.json       # chapters[] SSOT, S1–S100 core + 20 logic + 20 English stages, slots & rewards
│   ├── rule_feedback_catalog.json # 8 closed-set coordinate-free BpmfIVS + 0.85x audio cues for puzzle rules
│   ├── dict/                    # base_charset_tw_g2.txt, bpmfvs_map.json, polyphone_watchlist.json
│   └── templates/               # Parametric math/clock/fraction, 20 ethics comics, 22 logic & 40 English templates (290 files)
├── world_registry/              # Original Cat Tree HQ roster, mission dispatch, gear, rewards_copy.json & SVG/WAV assets
│   └── assets/                  # Uniform SVGs (512x512 / 128x128 items, WebP-in-SVG pets/red_panda) & WAV SFX
├── tools/                       # Offline content build pipeline
│   ├── generate_placeholder_assets.py
│   ├── expand_and_validate.py
│   ├── compile_bpmf_font.py
│   ├── build_audio_gemini.py
│   ├── build_pack.py
│   └── build_offline.py         # Zero-server static PWA exporter (--mode demo|full + privacy gate)
├── scripts/                     # Asset fetcher, LAN TLS setup, server launcher & kiosk launcher
│   ├── fetch_assets.py
│   ├── setup_local_https.sh
│   ├── run_server.sh
│   └── launch_kiosk_client.sh
├── web/                         # Zero-build frontend (index.html, parent.html, sw.js, js/workspace_coordinator.js, js/views/, js/locale_prefs.js, js/chapter_defaults.js, js/capture_jpeg.js, js/telemetry_queue.js, js/asset_urls.js, js/offline/offline_{auth,profiles,telemetry}.js)
├── tests/                       # Unit & Playwright E2E tests (M1 vs `vision` marker)
│   ├── conftest.py
│   ├── unit/
│   └── e2e/
├── docs/designs/                # Formal V1 design document
├── .env.example                 # Environment configuration template
├── pyproject.toml               # Python >=3.11 packaging, extras, ruff, mypy & pytest config
└── CHANGELOG.md                 # Keep a Changelog release history

# Git-ignored runtime & build directories (created locally):
# data/ (learning.db, biometrics.db, avatars/), backups/, certs/, content_packs/, build_cache/, models/, world_registry/local/, dist/
```

### Environment & `.venv` Setup

1. **Create and activate the project virtual environment (Python ≥ 3.11):**

   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   python -m pip install --upgrade pip
   ```

2. **Install core package and optional dependency groups from `pyproject.toml`:**

   - **M1 Core + Offline Content Build + Dev/Test (no vision dependencies):**
     ```bash
     pip install -e ".[build,dev]"
     ```
   - **Full M1 + M2 Vision Stack (adds `[vision]`: `opencv-python-headless`, `mediapipe`, `numpy`):**
     ```bash
     pip install -e ".[build,vision,dev]"
     ```
   - **Production runtime only:** `pip install -e .` (M1) or `pip install -e ".[vision]"` (M2).

3. **Install OS / Browser Audio & Playwright Prerequisites:**

   - `ffmpeg` and `ffprobe` are required for building `.m4a` audio cues (`tools/build_audio_gemini.py`).
   - On **Linux**, Playwright WebKit requires GStreamer AAC-LC plugins to decode `.m4a` audio during E2E tests:
     ```bash
     sudo apt-get update && sudo apt-get install -y ffmpeg gstreamer1.0-plugins-bad gstreamer1.0-libav
     playwright install chromium webkit
     ```

4. **Create `.env` from `.env.example`:**

   ```bash
   cp .env.example .env
   ```
   Key variables in `.env` (never commit `.env` or secret files):
   - `APP_HOST` / `APP_PORT`: Defaults to `127.0.0.1` / `8000` for M1 local play.
   - `VISION_ENABLED`: `false` for M1 touch-only mode; `true` for M2 camera & attention supervisor.
   - `PARENT_PIN_INITIAL`: Optional initial parent PIN (4–32 chars, hashed with `scrypt` on `init-db`).
   - `TTS_ENGINE` (`gemini` default or `gcp-tts` for Google Cloud Text-to-Speech Neural2 / Chirp 3 HD), `GCP_TTS_CREDENTIALS_FILE` (service account JSON path outside the repo, or ADC; override with `--credentials-file` / `--tts-credentials-file`), `TTS_VOICE_MAP_FILE` (optional JSON mapping `speaker_id` to per-character voices; override with `--voice-map-file` / `--tts-voice-map-file`), `GEMINI_API_KEY_FILE`, `GEMINI_TTS_MODEL`, `GEMINI_TTS_VOICE`, `GEMINI_TTS_API_VERSION` (defaults to `v1beta`; override with `--api-version` / `--tts-api-version`), `GEMINI_TTS_DELAY_SEC` (optional pacing between live requests; override with `--delay-sec` / `--tts-delay-sec`), `PROMPT_TEMPLATE_VERSION`: Build-time-only config for live TTS generation (`MAX_AUDIO_SEC = 8.0`, retry backoff with `retry-after` parsing, `--max-new` resumable batching, credentials/keys loaded outside the repo, e.g., `~/keys/...`).
   - `YUNET_MODEL_FILE`, `SFACE_MODEL_FILE`, `LANDMARKER_MODEL_FILE`: Optional overrides inside `MODELS_DIR` (derived dynamically from `content_src/assets_manifest.json` when blank).

### Fetching Assets & Building a Content Pack

1. **Generate placeholder storybook SVGs & SFX (included in repo, regenerable anytime):**

   ```bash
   python -m tools.generate_placeholder_assets
   ```

2. **Download external Bopomofo IVS font (and optionally M2 vision models):**

   ```bash
   # Core font asset (content_src/fonts/BpmfGenSenRounded-Regular.ttf)
   python -m scripts.fetch_assets

   # Also download M2 vision models into models/
   python -m scripts.fetch_assets --with-vision
   ```
   *(Use `--dry-run` to preview planned downloads or `--force` to re-download.)*

3. **Build & activate the immutable content pack (`content_packs/v0.21.0/` + `content_packs/active_pack.json`, covering 20 chapters / 160 stages with `chinese_quest_v1` + `v0.21.0` 220-part cute rewards & `rewards_copy.json`):**

   - **Offline / Zero-Key Development Build (`--mock-silence`):**
     ```bash
     .venv/bin/python -m tools.build_pack --version v0.21.0 --mock-silence
     ```
     Expands and validates all S1–S100 core, logic challenge, English quest, and Chinese comprehension templates (`puzzle_engine.py`, `chapters[]` SSOT, `rule_feedback_catalog.json`, `world_registry/rewards_copy.json` pure-Hanzi IVS, and clock/fraction/phonics anti-spoiler rules), compiles & verifies the WOFF2 font (using local `content_src/fonts/BpmfGenSenRounded-Regular.ttf` for `font_source: "BpmfGenSenRounded-Regular"` and `ivs_verified: true`, or falling back to a verified `fallback_stub` WOFF2 if the TTF is not downloaded), synthesizes valid silent AAC-LC `.m4a` clips via `ffmpeg`, and atomically updates `content_packs/active_pack.json`.
   - **Strict Font Validation Only (with local `BpmfGenSenRounded-Regular.ttf`):**
     ```bash
     .venv/bin/python -m tools.compile_bpmf_font --strict
     ```
   - **Strict Production Build (requires real `BpmfGenSenRounded-Regular.ttf` and live TTS env vars; add `--with-zh-audio` for AOT Mandarin clips):**
     ```bash
     .venv/bin/python -m tools.build_pack --version v0.21.0 --strict --with-zh-audio --tts-engine gcp-tts --tts-voice-map-file world_registry/local/voice_map.json
     ```
   - **Instant Rollback to an Earlier Verified Pack (e.g. `v1.5.0` and back to `v0.21.0`):**
     ```bash
     .venv/bin/python -m tools.build_pack --rollback v1.5.0
     .venv/bin/python -m tools.build_pack --rollback v0.21.0
     ```

### Building & Deploying the Zero-Server Offline Standalone PWA (`tools.build_offline`)

Export a static zero-server bundle from a built content pack (`content_packs/v1.9.0/` or newer) for hosting on any static file server, local preview, or subpath deployment such as GitHub Pages (`/happy-learning/`):

- **Demo Build (15 stages across all 4 tracks & 9 interaction types, ~15–25 MB, default PIN `1234`):**
  ```bash
  .venv/bin/python -m tools.build_offline --pack-version v1.9.0 --mode demo --out dist/offline
  ```
- **Full Offline Build (complete 160 stages / 330 pools, first-run custom PIN + `XXXX-XXXX` recovery code, selective chapter/locale PWA audio precache):**
  ```bash
  .venv/bin/python -m tools.build_offline --pack-version v1.9.0 --mode full --out dist/offline_full
  ```
- **Subpath-Safe Deployment (`--base-path`):**
  By default `--base-path` is `.`, producing `./...` relative paths that work identically whether served from root (`/`) or a subpath (`/happy-learning/`). Pass `--base-path /happy-learning` if you explicitly need absolute subpath URLs baked into HTML/config.
- **Built-in Hard Privacy Audit Gate:**
  `tools.build_offline` reads `content_packs/` and public `world_registry/` strictly read-only, omits `font_audit.html`, and aborts non-zero if any private path (`world_registry/local/`, `data/`, `models/`, `certs/`, `.env`, `backups/`, `build_cache/`, `biometrics`) or local registry content appears anywhere in `--out`.

### Database Initialization & Admin CLI (`app.cli`)

All administrative commands run through `python -m app.cli` (or the installed `meow-quest-cli` entrypoint):

```bash
# 1. Initialize & seed data/learning.db + data/biometrics.db (chmod 600)
python -m app.cli init-db

# 2. Set or reset the scrypt-hashed parent dashboard PIN (interactive prompt or --pin)
python -m app.cli reset-pin

# 3. Trigger an immediate WAL online backup of learning.db (14-snapshot rotation) + TTL purge
python -m app.cli backup-now

# 4. Run M1/M2 readiness checks (DBs, active pack, TLS certs on non-loopback, vision pkgs/models)
python -m app.cli preflight
```

### Running the Application

#### Mode A: M1 Local HTTP (`VISION_ENABLED=false`)

Ideal for development, CI, and touch/mouse-only play on the same laptop (`127.0.0.1` / `localhost` is a browser Secure Context):

```bash
# Ensure .env has APP_HOST=127.0.0.1, VISION_ENABLED=false, and blank TLS_* vars
./scripts/run_server.sh
```

Open `http://127.0.0.1:8000/` in a browser, or launch the isolated kiosk client:

```bash
./scripts/launch_kiosk_client.sh http://127.0.0.1:8000/
```

#### Mode B: M2 Home LAN HTTPS + Vision Supervisor (`VISION_ENABLED=true`)

1. **Install `mkcert` and generate a 365-day SAN leaf certificate (HSTS disabled):**

   Ensure `mkcert` and `openssl` are installed, run `mkcert -install` once, configure `TLS_SAN_IPS` in `.env` with your laptop's static LAN IP, and run:

   ```bash
   ./scripts/setup_local_https.sh
   ```
   > **Security Reminder:** After signing `certs/server.crt` and `certs/server.key`, move `rootCA-key.pem` from `$(mkcert -CAROOT)` to offline storage, and import only `rootCA.pem` on client tablets so Safari/Chrome trusts the local LAN server.

2. **Enable M2 in `.env` and start the server:**

   Set `VISION_ENABLED=true`, `APP_HOST=0.0.0.0` (or your LAN bind IP), `TLS_CERT_FILE=certs/server.crt`, and `TLS_KEY_FILE=certs/server.key`, ensure models are present (`python -m scripts.fetch_assets --with-vision`), verify with `python -m app.cli preflight`, and launch:

   ```bash
   ./scripts/run_server.sh
   ```

#### Isolated Fullscreen Kiosk Browser Profiles (Shared Laptop)

- **Linux (`./scripts/launch_kiosk_client.sh`):** Auto-detects `chromium`, `chromium-browser`, `google-chrome`, or `microsoft-edge` and launches with an isolated profile (`~/.local/share/meow-quest-kiosk-profile`), `--app=<URL>`, `--kiosk`, and disabled session-restore/overscroll navigation.
- **Windows Equivalent (PowerShell / Shortcut):**
  ```powershell
  & "C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe" `
    --user-data-dir="$env:LOCALAPPDATA\MeowQuestKiosk" `
    --app="https://<SERVER_HOST>:8000/" `
    --kiosk --no-first-run --no-default-browser-check `
    --disable-session-crashed-bubble --overscroll-history-navigation=0
  ```
- **macOS Equivalent (Terminal):**
  ```bash
  "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" \
    --user-data-dir="$HOME/Library/Application Support/MeowQuestKiosk" \
    --app="https://<SERVER_HOST>:8000/" \
    --kiosk --no-first-run --no-default-browser-check \
    --disable-session-crashed-bubble --overscroll-history-navigation=0
  ```

### Parent & Developer Web Routes

- **`/parent/status`** (PIN-protected, 15-min `parent_session` cookie): Per-child isolated diagnostic tabs (Lock 1 comprehension rate, Lock 2 speed, 0–100 EMA attention score, parent-only Blendshapes expression summary, parent-only **daily mission `reason_code` diagnostics**, blind-tap counters, face-scan audit metrics, and **dynamic chapter diagnostics** showing per-chapter cleared stage counts, earned stars, mean independent solve rates, and `邏輯挑戰` / `英文冒險` / `國語理解` badges across all `chapters[]`), system health indicators (TLS cert days remaining, font source/IVS verification, English & `cmn-TW` audio pack counts, backup count), `VISION_ENABLED`, `sfx_enabled`, global/per-child Zhuyin & Mandarin speech toggles, dynamic child profile CRUD, `turn_soft_cap_seconds` (10 min / 30 min), `unlock_today`, 6-digit 5-minute device pairing code generator, and redacted JSON/CSV export.
- **`/parent/enroll`** (PIN-protected): 60-second camera calibration preview (`calibration_mode`), SVG helmet/goggles alignment overlay, 5–10 enrollment photos per twin into `data/biometrics.db`, 1-photo static paper-doll portrait upload (`cartoon` or `original` + `cx`/`cy`/`scale`/`rot_deg` sliders) into `data/avatars/`, and separate `DELETE` biometrics, `DELETE` avatar, and 1-click full wipe controls.
- **`/dev/font-audit`** (PIN-protected): Audits all vertical Zhuyin (`BpmfIVS`) strings across S1–S50 core stages (`two_lock_math_v1`, `clock_face_v1`, `fraction_v1`, `micro_comic_v1`), `logic_challenge` stages, `rule_feedback_catalog.json` cues, polyphone watchlist entries, and `world_registry/local/names.json` overrides against the active WOFF2 subset with per-entry `ivs_ok` status.

### Verification, Linting, Typechecking & Tests

Run all checks from `/home/oss-gp/happy-learning` inside `.venv`:

```bash
# Static lint & type checks
ruff check app tools tests scripts
mypy app tools scripts/fetch_assets.py

# M1-only unit tests (requires zero [vision] packages or TLS certs)
pytest tests/unit -m "not vision" --cov=app --cov=tools --cov-fail-under=80

# Full unit tests (M1 + M2 vision/attention)
pytest tests/unit --cov=app --cov=tools --cov-fail-under=80

# M1 Playwright E2E suite (Chromium & WebKit, VISION_ENABLED=false; includes cute rewards & secret base suites)
pytest tests/e2e -m "not vision"
pytest tests/e2e/test_cute_rewards_playwright.py tests/e2e/test_secret_base_playwright.py -v

# Zero-server offline & headless Node ESM coordinator unit + subpath Playwright E2E suites (no FastAPI server)
.venv/bin/pytest tests/unit/test_offline_asset_urls.py tests/unit/test_offline_storage_and_quota.py tests/unit/test_offline_parity.py tests/unit/test_offline_api_client.py tests/unit/test_build_offline.py tests/unit/test_ui_stage_clear_state_persistence.py -v
.venv/bin/pytest tests/e2e/test_offline_standalone_playwright.py -v

# Full Playwright E2E suite (M1 + M2 simulated camera & attention flows)
pytest tests/e2e
```

---

## Project Documents

- [V1 Formal Design Document (Traditional Chinese)](docs/designs/meow_quest_v1_design.md)
- [V1.3 Rule-Based Reasoning Puzzles Design Document (Traditional Chinese)](docs/designs/rule_based_reasoning_puzzles.md)
- [Changelog](CHANGELOG.md)
- [License (Apache-2.0)](LICENSE)

---

## License

This project's source code and original assets are licensed under the [Apache License 2.0](LICENSE). External third-party fonts, dictionaries, and optional vision models fetched via `scripts/fetch_assets.py` remain governed by their respective upstream licenses listed in [content_src/assets_manifest.json](content_src/assets_manifest.json) (for example, `OFL-1.1` for `BpmfGenSenRounded-Regular.ttf` and `CC0-1.0 / CC-BY-4.0` for `bpmfvs_map.json`).
