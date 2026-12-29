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

<!-- impeccable:design-map -->
Name: Meow Quest (Happy Learning)
Colors: primary: rescue-orange #FF8C42; secondary: meadow-green #58B970; tertiary: blossom-pink #F47C98; neutral: sky-canvas #EBF6FF; primary: rescue-orange-deep #D96922; primary: patrol-blue #4A90E2 (+16 more in the sidecar)
Fonts: Noto Sans TC (display, headline, body, label); BpmfSubset (zhuyin-vertical)
Type sizes: display 2rem, headline 1.35rem, body 1.15rem, label 0.95rem, zhuyin-vertical 1.85rem
Spacing: base 16px, lg 24px, touch-min 64px
Radius: md 18px, lg 24px, pill 999px
North Star: "The Sunny Treehouse Picture Book"
Rules:
- The Zero Clinical Gray Rule. Never introduce cold neutral grays (`#808080`, `#E5E7EB`, `#F3F4F6`) for surfaces, borders, or copy; tint every neutral toward cream parchment (`#FFF9EE`), sky (`#EBF6FF`), or warm espresso (`#3A2C22`).
- The Channel Separation Rule. Vertical Zhuyin frames stay dimmed (`.zh-subtitle-dim`, `opacity: 0.35`) while the `0.85×` English audio cue plays, then transition smoothly (`280ms ease`) to full contrast (`.zh-subtitle-lit`, `opacity: 1`) on completion.
Elevation:
- Card Ambient: 0 8px 20px rgba(84, 62, 42, 0.10)
- Portrait Tactile Ledge: 0 5px 0 #C7A472, 0 8px 16px rgba(84, 62, 42, 0.14)
- Parked Stage Ring: 0 0 0 4px rgba(247, 201, 72, 0.45)
Don't:
- Don't introduce cold clinical grays, neon alerts, countdown timers, Game Over penalties, or sibling leaderboards anywhere in the child workspace.
- Don't rely on drag-and-drop gestures as the only way to solve puzzles; keep every interaction pure-tap (`Tap-Source -> Tap-Target`).
- Don't clip `.zh-vertical` containers with `overflow: hidden` or tight line-heights below `1.9`.
- Don't commit personal cat photos, portraits, or custom nicknames inside `world_registry/local/` to git.
Do:
- Do keep every interactive child target at least `64×64px` (`--touch-min: 64px`) with at least `16px` (`--gap-base: 16px`) spacing between adjacent buttons.
- Do use warm cream (`#FFF9EE`), sky (`#EBF6FF`), wood (`#E3C9A2` / `#C7A472`), and espresso (`#3A2C22`) tokens for all surfaces, borders, and copy.
- Do use `box-shadow` ledges on rounded portrait frames (`22px` radius) instead of uneven thick `border-bottom` strokes.
- Do set `overflow: visible`, `line-height: 1.9`, and generous padding on `.zh-vertical` blocks so Zhuyin tone marks never clip.
- Do keep character portrait heads bare and centered inside `512×512` canvases so paper-doll eyewear and headgear align cleanly.
Components (9): Buttons (`.mq-btn`), Cards (`.mq-card`, `.mq-stage-card`), Status Pills (`.mq-pill`), Primary Button, Secondary Button, Warm Parchment Card, Wood Status Pill, Chapter Tab, Rescue Portrait Frame
Map: world_registry/local/
Map: .gitignore
Full: .impeccable/design-full.md (read a section when you need its detail)
