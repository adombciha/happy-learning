# Meow Quest (Happy Learning)

**Language:** English | [繁體中文](README.zh-TW.md)

> **Project Status:** V1 Design Proposed (remediated after full Stage 5–9 design review, pending implementation). See the full V1 design document in [docs/designs/meow_quest_v1_design.md](docs/designs/meow_quest_v1_design.md) and the superseded historical RFC in [docs/designs/happy_learning_rpg.md](docs/designs/happy_learning_rpg.md).

A self-hosted, local-network learning RPG built by a parent for fraternal twin brothers in Taiwan Grade 2 who have developmental delay and ADHD—and shared openly for other parents facing similar daily study challenges.

---

## Part 1: Background & Motivation

*(Author's Note: This section outlines the initial problem context. Deeper personal notes and family background details will be expanded here to help other parents understand the real-world reasoning behind each design trade-off.)*

### Why This Project Exists

Standard workbooks and mainstream kids' learning apps rarely fit children who have both developmental delay and attention deficit (ADHD). In our case, the twin brothers are in Grade 2 in Taiwan and face a specific combination of learning bottlenecks:

1. **Word-problem comprehension breakdown**: They can already do basic addition and subtraction and read short 6–10 character Traditional Chinese sentences with vertical Zhuyin (Bopomofo). However, typical Grade 2 word problems are 25–40 characters long. Unable to map the text into a math relationship ("add together", "take away", "how many more"), they default to guessing random numbers.
2. **Slow, error-prone calculation without timer pressure**: They still rely heavily on counting one-by-one on their fingers, leading to frequent mistakes and slow pace. Adding countdown timers only triggers ADHD anxiety and even faster random tapping.
3. **Short attention spans during unsupervised daily practice**: Parents cannot always sit beside both children for 30 minutes every day to read prompts aloud or soothe frustration. Plain drill apps lose their attention in minutes, while traditional RPGs with heavy text, mazes, or "Game Over" resets cause meltdowns when no adult is present.
4. **Motivation, bilingual exposure, and daily habits**: The twins stay engaged with original rescue-cat squad themes (Cat Tree HQ: Captain Milo and 5 color-coded rescue cats—Bolt, Blaze, Rusty, Pip, and Moss) and adventure progression (similar in spirit to Dragon Quest). Beyond math, we also want natural daily English listening exposure and practical character habits (environmental care, quiet voices in public, and self-protection).

### Core Design Principles for Parents

- **Understand the derivation, never reward blind guessing**: Every math word problem uses a two-lock gate. Children first choose the story-to-math relationship (`+` / `-`) before number choices even appear, then derive the result visually on a Ten-Frame or aligned bar diagram.
- **No Game Over, no countdown timers, no sibling rankings**: Mistakes trigger a calm 1.5–3 second visual walkthrough, followed by a fresh isomorphic problem testing the same concept (preventing answer memorization). Boss battles use discrete armor plates with preserved progress—never wiping a stage on failure.
- **Privacy-first and offline-capable at home**: Runs strictly on a parent's laptop over home Wi-Fi (never exposed to the public internet) with zero cloud subscription fees. All 0.5 FPS in-session attention frames and login-scan snapshots are processed strictly in RAM (0 raw frames written to disk); the sole optional image on disk is 1 parent-confirmed static face portrait per twin for the paper-doll avatar, stored locally in `.gitignore`-excluded `data/avatars/` (`chmod 600`) with 1-click deletion.

### Curriculum Roadmap (100 Stages, Starting Small)

- **V1 Vertical Slice (5 Stages + 1 Character Beat + Paper-Doll Rewards)**: Focused on the twins' immediate bottleneck—Grade 2 addition/subtraction word-problem comprehension and Ten-Frame fluency within 10–20 (`altogether`, `left over`, `more/fewer` bar comparisons, and a mixed Boss battle), plus 1 visual micro-comic on environmental recycling starring Moss (Eco Cat), a 3–5s Cat Tree HQ Captain Milo mission dispatch cutscene, and S1–S5 layered SVG gear rewards worn on each child's face-portrait paper-doll avatar.
- **Stages 6–100 Expansion**: Five core math pillars (**addition, subtraction, multiplication & the 9×9 multiplication table, division, and analog clocks**), expanding horizontally into dedicated English, everyday character/ethics scenarios, and Chinese.

---

## Part 2: Technical Architecture & Details

### High-Level Architecture

- **Deployment Model**: Single-process Python **FastAPI** server + **SQLite (WAL mode)** running on a parent's Linux laptop over a private LAN, with OS keep-awake (`systemd-inhibit`) and automated daily SQLite online backups.
- **Cross-Platform Web Client (V1 Laptop-First Launch)**: Zero-build **native ES Modules + HTML/CSS + SVG** served directly by FastAPI. Primary V1 launch runs on a single shared laptop (external mouse + isolated fullscreen browser profile) with 10-minute eye-protection turns, while keeping cross-platform Pointer Events support for tablets (Android Chrome, iPadOS standard Safari) (`≥ 64×64px` targets, Tap-to-Select instead of fine-motor dragging).
- **Hard Isolation Inside V1 (`M1 Core → M2 Vision`)**: Controlled via a `VISION_ENABLED` flag so the core 5-stage Math RPG (M1) runs independently even if camera/HTTPS/ML components (M2) are disabled or fail at runtime.

### Bilingual Sensory & Typography Pipeline

- **Time-Separated English Audio + Vertical Zhuyin Subtitles**:
  - **Audio**: Pre-generated static `en-US` mono `.m4a` clips (AAC-LC, 48 kHz, 64 kbps, `-16 LUFS`, no `.ogg`, no runtime Web Speech API), batch-compiled via build-time Gemini API TTS (`1.0×` natural generation → `ffmpeg atempo=0.85` pitch-preserving slowdown) with `sha256` content caching (keyed by model, voice, prompt version, and speed) and an offline `--mock-silence` mode for zero-key development. Decoded per-stage into Web Audio `AudioBuffer`.
  - **Subtitles**: Pinned 6–10 character Traditional Chinese action frames rendered with **Bopomofo IVS (`BpmfIVS`, `BpmfGenSenRounded-Regular.ttf`)** subset WOFF2 fonts (default reading uses no IVS, `U+E01E0` hides Zhuyin, readings 2–6 use `U+E01E1`–`U+E01E5`, verified against `cmap` Format 4/12 and Format 14 `uvsDict`).
  - **Temporal Channel Separation**: Short hand demo (4–6s) → English audio-first window (1–4 concrete words at 0.8–0.85× speed while subtitles stay dim) → quiet subtitle reveal on audio end → card workspace (100% visually solvable even at zero volume).

### Content, Retry Invariant & Save Architecture

- **Three-Layer Normalized Schema & Local World Overrides**: `curriculum_graph` → `challenge_slot` → `variant_pool` with immutable semantic IDs and `active: false` soft retirement, plus a declarative external `world_registry` (original Cat Tree HQ roster: Captain Milo + 5 rescue cats Bolt, Blaze, Rusty, Pip, and Moss; mission dispatch beats; and layered SVG gear; `world_registry/local/` lets parents override artwork and `names.json` display names locally without touching code or re-recording role-callsign audio) and a locale-agnostic `LocalizedRichCue` object.
- **Face-Portrait Paper-Doll Reward System**: Parents optionally confirm 1 static frontal portrait per twin in `/parent/enroll` (SVG helmet/goggles alignment guide overlay, lightweight local OpenCV cartoon filter or original crop, EXIF-transposed and stripped into `data/avatars/` at `chmod 600`, excluded from DB backups, served with `Cache-Control: private, no-store`, and independently deletable alongside a 1-click full wipe). Clearing S1–S5 unlocks pure-click layered SVG gear (`badge`, `helmet`, `goggles`, `vest`/`cape`, `captain hat`/`vehicle frame`). Instant 1-tap equipping triggers on stage clear; the map Gear Locker is capped at 1 visit per turn and ≤ 60 seconds (zero dressing during math solving).
- **Mandatory Isomorphic Retry Without Authoring Bloat**: Parents author ~10–15 parametric math word-problem templates instead of hand-writing every variant. A deterministic build script expands 4–8 verified isomorphic variants per slot (checking no-carry/no-borrow bounds, grammar, and 4-way consistency across math payload, audio script, subtitle, and visuals).
- **Server-Authoritative State, Active-Time Billing & 10-Minute Turn Cap**:
  - Per-profile isolated SQLite WAL tables (`variant_exposure`, two-frame `active_encounter_checkpoint` isolating `boss_frame` and `recharge_frame`, and `daily_usage_ledger`).
  - Deterministic server-side Shuffle-Bag (`SHA-256` seeded per twin) prevents siblings from copying button positions and guarantees retries never repeat the immediately preceding variant.
  - Active-time billing pauses after >60s of no discrete input and absence. Defaults to a 10-minute eye-protection turn soft cap + 10-minute sibling handoff cooldown (or 3-minute solo short eye-rest if only one child is playing; adjustable up to 30 min in `/parent/status`), a 30-minute daily active quota, and a 45-minute cumulative session wall-clock hard cap—with twilight wind-down, 90s completion grace window, step-level auto-save, and scrypt-hashed parent PIN unlock.

### Local HTTPS, OpenCV Face Pre-Selection & Dual-Audience Attention Scoring (M2)

- **Local HTTPS (`mkcert`) & Standard Browser Mode**:
  - Browsers block camera access (`navigator.mediaDevices`) on plain LAN HTTP. The server runs Uvicorn TLS using a `mkcert` local Root CA paired with `openssl x509 -req -days 365` SAN leaf certificates (covering static DHCP IP + Avahi `.local`, `rootCA-key.pem` moved offline after signing, HSTS disabled). Local same-machine play via `http://localhost` works cert-free.
  - Because iPadOS Standalone PWAs suffer from cold-launch camera permission re-prompts (WebKit Bug `#215884`), tablets run in standard browser mode with persisted per-site camera permission paired with OS-level screen locking (iPadOS Guided Access with address-bar touch disabled / Android App Pinning).
- **Zero-Training Fraternal Twin Face Login**:
  - Runs on the Linux laptop inside a **single resident `multiprocessing` (`spawn`) worker (`max_workers=1`)** managed by a Watchdog Supervisor (priority `maxlen=1` drop-oldest mailbox, `1.0s` timeout with `terminate()`/`kill()` respawn and Circuit Breaker). One-time enrollment/portrait processing runs in a separate helper so it never blocks live 0.5 FPS inference.
  - Uses `opencv-python-headless >= 4.8.0` pretrained ONNX models (**`YuNet` + `SFace`**). Biometric embeddings live in a separate `data/biometrics.db` excluded from the 14-day `learning.db` backups (raw enrollment photos are never written to disk).
  - Applies closed-set double thresholds (`S_top1 >= 0.42–0.45`, sibling `margin >= 0.08–0.12`, 2/3-frame vote, `faces == 1`), with a 3–4 second automatic fallback to one-tap avatar buttons so unsupervised kids are never locked out.
- **Multimodal Real-Time Attention Evaluation (Privacy & ADHD Guardrails)**:
  - Tablets capture 0.5 FPS low-res JPEGs (`~10–18 KB` via raw `application/octet-stream`, never `UploadFile` or Base64 JSON) processed in RAM and immediately discarded (0 stream or login frames written to disk; only the optional parent-confirmed single paper-doll portrait per twin is saved locally in `data/avatars/`).
  - Linux laptop runs stateless **MediaPipe `FaceLandmarker` (`RunningMode.IMAGE`)** calibrated against the login-time baseline `(yaw_0, pitch_0)` to cancel side-bezel tablet camera offsets.
  - **Touch Overrides Camera**: Active card interaction within 15–20s always counts as engaged; downward head pitch (`THINKING_DOWN`, e.g., finger counting) is never penalized.
  - **Asymmetric Output**: Parents see separate per-twin tabs on PIN-protected `/parent/status` (word-problem comprehension rate vs calculation speed/accuracy, 0–100 attention score, state breakdown, cert expiry alerts, 1-click biometric wipe); children never see camera previews or live numeric meters during math—only positive stage-clear badges and a calm story nudge after ≥20–25s confirmed absence (90–120s cooldown).

---

## Project Documents

- [V1 Formal Design Document (Traditional Chinese, Proposed)](docs/designs/meow_quest_v1_design.md)
- [RFC / Concept Brief (Traditional Chinese)](docs/designs/happy_learning_rpg.md)
- [Working Ideation Brief](concepts_brief.md)
