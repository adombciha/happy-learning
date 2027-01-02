# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

- **Primary users:** Taiwan Grade 2 children (including learners with developmental delay and ADHD) playing on a family tablet, laptop, or desktop over a local home network. The system supports dynamically created multi-child profiles with zero hardcoded child count or names.
- **Secondary users:** Parents managing child profiles, display/audio preferences (Zhuyin toggle, Mandarin speech mode, SFX), device pairing, local camera/expression calibration, and read-only learning diagnostics.

## Product Purpose

Meow Quest (Happy Learning) is a local offline Q-version picture-book rescue RPG covering Math, Logic & Reasoning, English listening/phonics, and Mandarin reading comprehension. Explicit parent priority places **daily intrinsic desire to open and play above pure targeted remediation of weak subjects**—delight and curiosity carry gentle practice forward.

## Positioning

A zero-cloud, privacy-first home learning RPG that unites Taiwan Zhuyin (`BpmfGenSenRounded-Regular`) vertical subtitles with audio-first channel separation, tactile pure-tap puzzles, local face/expression vision analytics (parent-only), and a cute multi-layer paper-doll & reward loop that silently wraps puzzled or lower-mastery stages into cheerful animal-helper missions.

## Operating Context

- Runs locally on LAN (`FastAPI` + `SQLite WAL` + zero-build native ES Modules/SVG) under bright indoor family-room lighting.
- Enforces a calm 10-minute active turn structure with twilight/grace handoff, daily rest lockouts, and a 1-visit-per-turn 60-second dress-up locker guard.
- Audio cues (`en-US` and optional `cmn-TW`) are generated ahead-of-time into versioned content packs (`content_packs/`); runtime never calls cloud APIs.

## Capabilities and Constraints

- 100% offline/local runtime during child play; no external APIs or runtime AI image generation.
- Dynamic multi-child profile management (`V1.7.0`), global + per-child Zhuyin display toggle and AOT `cmn-TW` speech (`V1.8.0`), and local 52-d blendshapes expression calibration with parent-only analytics (`V1.9.0`).
- Strict IDOR checks on all child-scoped mutations; biometric/personal avatar data and local overrides remain gitignored (`world_registry/local/`, `data/`).
- No new external dependencies without explicit owner approval.
- All new Hanzi UI/reward strings intended for Zhuyin rendering must be stored in JSON registries scanned by `tools/compile_bpmf_font.py` and pass strict IVS verification.

## Brand Commitments

- Established visual world recorded in `DESIGN.md` ("The Sunny Treehouse Picture Book") and existing Stitch project `Meow Quest (Happy Learning) — Art & UI` (`17203202320348185104`).
- Warm storybook Q-version pastel aesthetic, zero clinical grays, zero sibling rankings or comparisons, zero broken-streak penalties, and zero negative/clinical labels exposed to children (no "錯題", "弱項", "補救", or "表情分析" in child UI).
- Existing 7 TTS-voiced rescue character role slots in `world_registry/characters.json` remain intact; personal family overrides live exclusively in gitignored `world_registry/local/`.

## Evidence on Hand

- `DESIGN.md` and `.impeccable/design.json` (Sunny Treehouse Picture Book design system)
- `world_registry/` (182 avatar parts, 7 rescue character roles, 7 wish-list animal item SVGs, 6 WAV SFX)
- `content_packs/` (`v1.9.0`, 160 stages / 330 pools)
- `docs/superpowers/specs/2027-01-02-cute-paper-doll-rewards-design.md` (Approach C design specification)
- Absences not to fabricate: no public customer metrics, pricing, external user testimonials, or cloud deployment claims.

## Product Principles

1. **Daily delight carries learning.** Children should eagerly open the app for cute dress-up, animal companions, and surprise gifts; gentle weak-spot review rides inside cheerful missions.
2. **Calm-Solve → Exciting-Payoff rhythm.** Focused, low-clutter problem solving transitions cleanly into tactile celebratory rewards, strictly bounded by the 60-second ADHD dress-up guard.
3. **Zero comparison, zero loss aversion.** Never compare children, never punish missed days, use cumulative (non-deducted) stars, and guarantee non-duplicate rewards.
4. **Local privacy by construction.** Biometrics, expression telemetry, custom photos, and local overrides stay on-device and out of git.
5. **Pure-tap accessibility first.** Every child interaction works cleanly via generous tap targets without requiring drag-and-drop dexterity.

## Accessibility & Inclusion

- Minimum `64×64px` interactive child touch targets with `>= 16px` spacing (`--touch-min`, `--gap-base`).
- Pure-tap (`Tap-Source -> Tap-Target`) interaction everywhere; never drag-only.
- Unclipped vertical Zhuyin frames (`line-height: 1.9`, `overflow: visible`, generous padding).
- Full `@media (prefers-reduced-motion: reduce)` support for idle, bounce, and celebration animations.
- Warm, soft, non-flashing colors and gentle SFX on an independent audio channel that never interrupts speech cues.
