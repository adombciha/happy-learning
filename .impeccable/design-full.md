---
name: "Meow Quest (Happy Learning)"
description: "Warm storybook Q-version rescue RPG design system for Taiwan Grade 2 twins."
colors:
  sky-canvas: "#EBF6FF"
  sky-deep: "#D5ECFF"
  parchment-card: "#FFF9EE"
  parchment-soft: "#FFFDF7"
  treehouse-wood: "#F6DFB8"
  warm-border: "#E3C9A2"
  ledge-shadow: "#C7A472"
  espresso-ink: "#3A2C22"
  cocoa-muted: "#766150"
  pure-white: "#FFFFFF"
  rescue-orange: "#FF8C42"
  rescue-orange-deep: "#D96922"
  patrol-blue: "#4A90E2"
  patrol-blue-deep: "#2C6CB5"
  meadow-green: "#58B970"
  meadow-green-deep: "#3B9150"
  star-gold: "#F7C948"
  star-gold-deep: "#C9981B"
  blossom-pink: "#F47C98"
  blossom-pink-deep: "#C7526E"
  coral-alert: "#F26C6C"
  coral-alert-deep: "#C44A4A"
typography:
  display:
    fontFamily: "\"Noto Sans TC\", \"PingFang TC\", \"Microsoft JhengHei\", \"Hiragino Sans\", sans-serif"
    fontSize: "2rem"
    fontWeight: 800
    lineHeight: 1.25
  headline:
    fontFamily: "\"Noto Sans TC\", \"PingFang TC\", \"Microsoft JhengHei\", \"Hiragino Sans\", sans-serif"
    fontSize: "1.35rem"
    fontWeight: 800
    lineHeight: 1.3
  body:
    fontFamily: "\"Noto Sans TC\", \"PingFang TC\", \"Microsoft JhengHei\", \"Hiragino Sans\", sans-serif"
    fontSize: "1.15rem"
    fontWeight: 700
    lineHeight: 1.5
  label:
    fontFamily: "\"Noto Sans TC\", \"PingFang TC\", \"Microsoft JhengHei\", \"Hiragino Sans\", sans-serif"
    fontSize: "0.95rem"
    fontWeight: 700
    lineHeight: 1.2
  zhuyin-vertical:
    fontFamily: "\"BpmfSubset\", \"Noto Sans TC\", \"PingFang TC\", \"Microsoft JhengHei\", sans-serif"
    fontSize: "1.85rem"
    fontWeight: 500
    lineHeight: 1.9
    letterSpacing: "0.08em"
rounded:
  md: "18px"
  lg: "24px"
  pill: "999px"
spacing:
  base: "16px"
  lg: "24px"
  touch-min: "64px"
components:
  button-primary:
    backgroundColor: "{colors.rescue-orange}"
    textColor: "{colors.pure-white}"
    rounded: "{rounded.md}"
    padding: "12px 22px"
    height: "64px"
  button-secondary:
    backgroundColor: "{colors.parchment-soft}"
    textColor: "{colors.espresso-ink}"
    rounded: "{rounded.md}"
    padding: "12px 22px"
    height: "64px"
  button-blue:
    backgroundColor: "{colors.patrol-blue}"
    textColor: "{colors.pure-white}"
    rounded: "{rounded.md}"
    padding: "12px 22px"
    height: "64px"
  button-green:
    backgroundColor: "{colors.meadow-green}"
    textColor: "{colors.pure-white}"
    rounded: "{rounded.md}"
    padding: "12px 22px"
    height: "64px"
  card-surface:
    backgroundColor: "{colors.parchment-card}"
    textColor: "{colors.espresso-ink}"
    rounded: "{rounded.lg}"
    padding: "20px"
  status-pill:
    backgroundColor: "{colors.treehouse-wood}"
    textColor: "{colors.espresso-ink}"
    rounded: "{rounded.pill}"
    padding: "6px 14px"
  chapter-tab:
    backgroundColor: "{colors.parchment-soft}"
    textColor: "{colors.espresso-ink}"
    rounded: "{rounded.md}"
    padding: "4px 10px"
    height: "64px"
  chapter-tab-active:
    backgroundColor: "{colors.patrol-blue}"
    textColor: "{colors.pure-white}"
    rounded: "{rounded.md}"
    padding: "4px 10px"
    height: "64px"
---

# Design System: Meow Quest (Happy Learning)

## Overview
**Creative North Star: "The Sunny Treehouse Picture Book"**

Meow Quest is a warm, low-stress, Q-version picture-book rescue RPG built for Taiwan Grade 2 fraternal twins with developmental delay and ADHD. Every screen is designed for calm focus under bright indoor family-room lighting: a soft sky gradient (`#EBF6FF` to `#D5ECFF`) cradles warm cream parchment cards (`#FFF9EE`) framed by chunky wooden borders (`#E3C9A2` with `#C7A472` bottom ledges).

Clinical grays, flashing countdown timers, Game Over resets, and sibling rankings are explicitly rejected. Controls favor confident pure-tap (`Tap-Source -> Tap-Target`) interaction on generous `64px` targets with tactile downward press states instead of fine-motor dragging.

**Key Characteristics:**
- Warm sunlit storybook palette grounded in parchment, sky blue, and wood trim (zero clinical grays).
- Generous `64px` minimum touch targets with `16px` spacing gaps and zero vertical scroll on desktop/tablet child views (`1280×800`, `1024×768`).
- Channel-separated Taiwan vertical Bopomofo (`BpmfSubset` IVS) that dims during `0.85×` English audio and lights up gently on completion.
- Tactile wooden-ledge depth on cards and buttons, paired with soft warm drop shadows.

## Colors
Sunlit pastel sky and warm cream parchment grounds keep visual glare low while saturated rescue-squad accents guide a single clear action per screen.

### Primary
- **Rescue Orange** (`#FF8C42`, pressed/edge `#D96922`): Primary action buttons (`.mq-btn-primary`) and mission launch CTAs.
- **Patrol Blue** (`#4A90E2`, pressed/edge `#2C6CB5`): Secondary mission actions (`.mq-btn-blue`), active chapter tabs, and English prompt text.

### Secondary
- **Meadow Green** (`#58B970`, pressed/edge `#3B9150`): Confirmation, return-to-map, and completion states (`.mq-btn-green`).
- **Star Gold** (`#F7C948`, pressed/edge `#C9981B`): Focus rings (`4px solid`), reward badges, and parked-stage highlights.

### Tertiary
- **Blossom Pink** (`#F47C98`, pressed/edge `#C7526E`): Sky-pink squad accents and gentle companion highlights.
- **Coral Alert** (`#F26C6C`, pressed/edge `#C44A4A`): Destructive parent actions or gentle rule-check warnings (`.mq-btn-danger`), never harsh neon red.

### Neutral
- **Sky Canvas / Sky Deep** (`#EBF6FF` / `#D5ECFF`): Full-viewport vertical gradient background.
- **Parchment Card / Parchment Soft** (`#FFF9EE` / `#FFFDF7`): Elevated card surfaces, story panel interiors, and secondary buttons.
- **Treehouse Wood / Warm Border / Ledge Shadow** (`#F6DFB8` / `#E3C9A2` / `#C7A472`): Status pills, structural outlines, and tactile 3D bottom ledges.
- **Espresso Ink / Cocoa Muted / Pure White** (`#3A2C22` / `#766150` / `#FFFFFF`): High-contrast warm text, secondary metadata, and inverted button labels.

### Squad Role Reference Accents
Captain Milo gold (`#F59E0B`), Patrol blue (`#3B82F6`), Builder orange (`#F97316`), Eco green (`#22C55E`), Fire soft red (`#EF4444`), and Sky pink (`#EC4899`) distinguish the six rescue cats across character portraits and badges.

### Named Rules
**The Zero Clinical Gray Rule.** Never introduce cold neutral grays (`#808080`, `#E5E7EB`, `#F3F4F6`) for surfaces, borders, or copy; tint every neutral toward cream parchment (`#FFF9EE`), sky (`#EBF6FF`), or warm espresso (`#3A2C22`).

## Typography
**Display / Body / Label Fonts:** `"Noto Sans TC", "PingFang TC", "Microsoft JhengHei", "Hiragino Sans", sans-serif` — bold, rounded-friendly Traditional Chinese sans-serif for crisp readability on tablets and monitors.

**Vertical Zhuyin Font:** `"BpmfSubset"` (subsetted `BpmfGenSenRounded-Regular.ttf` with `cmap` Format 4/12 + Format 14 `uvsDict`), always rendered with `writing-mode: vertical-rl`, `text-orientation: upright`, `line-height: 1.9`, `letter-spacing: 0.08em`, and `overflow: visible` so ruby tone marks never clip. Two-digit numerals inside vertical Zhuyin wrap in `.zh-tcu` (`text-combine-upright: all`).

### Hierarchy
- **Display** (800, `2rem`, line-height `1.25`): Landing titles and victory stars/headers.
- **Headline** (800, `1.35rem`, line-height `1.3`): Mission dispatch titles and card headers.
- **Body** (700, `1.15rem`, line-height `1.5`): Button labels, English audio cues, and friendly instructions.
- **Label** (700, `0.95rem`, line-height `1.2`): Status pills, chapter tab counts, and portrait name captions.
- **Zhuyin Vertical** (500, `1.85rem`, line-height `1.9`, tracking `0.08em`): Short 6–10 visible-character Traditional Chinese story and dispatch frames.

### Named Rules
**The Channel Separation Rule.** Vertical Zhuyin frames stay dimmed (`.zh-subtitle-dim`, `opacity: 0.35`) while the `0.85×` English audio cue plays, then transition smoothly (`280ms ease`) to full contrast (`.zh-subtitle-lit`, `opacity: 1`) on completion.

## Layout
- **App Shell**: Centered `.mq-app-shell` (`max-width: 1100px`, `padding: 16px`, vertical flex gap `16px`).
- **Spacing Rhythm**: Base unit `--gap-base: 16px`, generous section gap `--gap-lg: 24px`, minimum hit target `--touch-min: 64px`.
- **Stage Map Grid**: Responsive grid scaling to 5 equal columns at `@media (min-width: 960px)` for both `.mq-chapter-tabs` and `.mq-stage-grid`, paired with the 10-chapter volume pager (`.mq-chapter-pager`: Chapters 1–10 / 11–20).
- **Zero Vertical Scroll**: Child workspace phases (`STAGE_MAP`, `MISSION_DISPATCH`, puzzle boards) fit inside `1280×800` and `1024×768` without vertical scrollbars.

## Elevation & Depth
Depth comes from warm storybook paper layering and wood-cut bottom ledges rather than heavy modern blur shadows.

### Shadow Vocabulary
- **Card Ambient** (`0 8px 20px rgba(84, 62, 42, 0.10)`): Applied via `--shadow-card` to `.mq-card` surfaces.
- **Portrait Tactile Ledge** (`0 5px 0 #C7A472, 0 8px 16px rgba(84, 62, 42, 0.14)`): Applied to `.mq-dispatch-portrait img` so rounded corners stay crisp without thick clipped border-bottom accents.
- **Parked Stage Ring** (`0 0 0 4px rgba(247, 201, 72, 0.45)`): Gentle gold halo highlighting a paused/resumable stage card.

## Shapes
- **Corner Radii**: `--radius-md: 18px` for buttons, chapter tabs, and story panels; `--radius-lg: 24px` for main cards, stage cards, and topbar; `--radius-pill: 999px` for status pills and circular avatars (`50%`).
- **Borders**: Consistent `3px solid` warm borders (`#E3C9A2`) on containers and `3px solid` semantic edges on action buttons.
- **Circular Portrait Clip**: Local cat portraits wrap `512×512` WebP images inside `<clipPath><circle cx="256" cy="256" r="246"/></clipPath>` so modular paper-doll gear layers behind the face are never obscured by square corners.

## Components
- **Buttons (`.mq-btn`)**: Tactile chunky press buttons with rounded edges (`18px`), minimum `64×64px` hit target, `12px 22px` padding, bold `1.15rem` text, `3px` border and `5px` bottom ledge. Variants: `.mq-btn-primary` (Rescue Orange), `.mq-btn-secondary` (Parchment Soft), `.mq-btn-blue` (Patrol Blue), `.mq-btn-green` (Meadow Green), `.mq-btn-gold` (Star Gold), `.mq-btn-danger` (Coral Alert). States: `:active` presses down (`translateY(3px)`, ledge shrinks to `2px`), `:focus-visible` draws a `4px solid` Star Gold outline (`outline-offset: 2px`), `:disabled` drops to `opacity: 0.48`.
- **Cards (`.mq-card`, `.mq-stage-card`)**: Warm cream parchment containers (`#FFF9EE`) with `24px` radius, `3px` warm border, `6px` (or `5px` on stage cards) wood ledge shadow, and `20px` padding (`10px` on compact stage cards).
- **Status Pills (`.mq-pill`)**: Compact rounded tags (`999px` radius), Treehouse Wood fill (`#F6DFB8`), `2px` warm border, `6px 14px` padding, bold `0.95rem` Espresso Ink label.
- **Navigation (`.mq-topbar`, `.mq-chapter-tab`, `.mq-chapter-pager`)**: Topbar shows twin avatar (`52×52px` circle), remaining gentle session info, and switch-player button. Chapter tabs maintain `>=64px` height, truncate long titles cleanly, and invert to Patrol Blue when `aria-selected="true"`.
- **Signature — Mission Dispatch Portrait (`.mq-dispatch-portrait`)**: `148×148px` rounded (`22px`) `object-fit: cover` bust illustration using dual shadow ledge (`0 5px 0 #C7A472, 0 8px 16px rgba(84, 62, 42, 0.14)`) with bold `<figcaption>` character nickname directly below.
- **Signature — Vertical Bopomofo Frame (`.zh-vertical`)**: Upright right-to-left Zhuyin column on `#FFF6DF` with `10px 14px` padding, `line-height: 1.9`, and dim-to-lit audio synchronization.
- **Signature — 7-Layer Paper-Doll SVG (`.mq-paper-doll-svg`)**: `512×512` viewBox rendering `vehicle_frame` -> `cape_back` -> `uniform_body` -> `face_portrait` -> `eyewear` -> `headgear` -> `chest_badge`. Inline fallback ears stay hidden whenever a partner SVG image loads, revealing only on `error`.

## Do's and Don'ts
### Do:
- **Do** keep every interactive child target at least `64×64px` (`--touch-min: 64px`) with at least `16px` (`--gap-base: 16px`) spacing between adjacent buttons.
- **Do** use warm cream (`#FFF9EE`), sky (`#EBF6FF`), wood (`#E3C9A2` / `#C7A472`), and espresso (`#3A2C22`) tokens for all surfaces, borders, and copy.
- **Do** use `box-shadow` ledges on rounded portrait frames (`22px` radius) instead of uneven thick `border-bottom` strokes.
- **Do** set `overflow: visible`, `line-height: 1.9`, and generous padding on `.zh-vertical` blocks so Zhuyin tone marks never clip.
- **Do** keep character portrait heads bare and centered inside `512×512` canvases so paper-doll eyewear and headgear align cleanly.

### Don't:
- **Don't** introduce cold clinical grays, neon alerts, countdown timers, Game Over penalties, or sibling leaderboards anywhere in the child workspace.
- **Don't** rely on drag-and-drop gestures as the only way to solve puzzles; keep every interaction pure-tap (`Tap-Source -> Tap-Target`).
- **Don't** clip `.zh-vertical` containers with `overflow: hidden` or tight line-heights below `1.9`.
- **Don't** commit personal cat photos, portraits, or custom nicknames inside `world_registry/local/` to git.

## Family Six-Cat Rescue Squad (Local Personalization Reference)
*(Local photos, portraits, and custom nicknames live under `.gitignore`-excluded `world_registry/local/`.)*
- **Collar Grammar**: Male cats (4) wear sporty side-knotted triangular rescue bandanas; Female cats (2) wear soft knotted ribbon-bow scarves with subtle gentle eyelashes/blush.

1. **`captain_milo` — 小乖隊長** (Male · Seniority #1 Grandpa · Orange-white Taiwan Mix, slender face, pointed ears with subtle left-ear TNR notch, gold side-knotted triangle bandana with star emblem, theme `#F59E0B`)
2. **`patrol_blue` — 藍藍** (Female · Seniority #2 · Silver classic tabby American Shorthair, dark forehead `M`, marble swirls, golden-yellow/green eyes, gentle eyelashes & soft blush, sky-blue knotted ribbon-bow scarf with small silver shield charm, theme `#3B82F6`)
3. **`builder_yellow` — 阿董** (Male · Seniority #3 · Blue-and-white tuxedo British Shorthair, round plush face, symmetric white inverted-V blaze & white bib, amber eyes, orange side-knotted triangle bandana, theme `#F97316`)
4. **`eco_green` — 湯圓** (Male · Seniority #4 · Blue-golden shaded British Shorthair, predominantly warm creamy champagne-gold face, cheeks, and chest with soft powdery dusty blue-grey tipping on crown, outer ear rims, and shoulders — no heavy grey tabby stripes — emerald-green eyes, green side-knotted triangle bandana with leaf emblem, theme `#22C55E`)
5. **`fire_red` — 湯包** (Male · Seniority #5 · Golden shaded British Shorthair, honey-gold coat fading to creamy white chest, olive-gold eyes, red side-knotted triangle bandana, theme `#EF4444`)
6. **`sky_pink` — 湯餃** (Female · Seniority #6 Youngest · Blue-and-white British Shorthair, strictly asymmetric face — large blue-grey patch over viewer's right ear/eye/cheek, snow-white left cheek, NOT tuxedo — pink knotted ribbon-bow scarf, theme `#EC4899`)
