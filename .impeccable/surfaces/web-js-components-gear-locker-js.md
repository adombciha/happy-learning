---
version: 1
slug: "web-js-components-gear-locker-js"
primary_target: "web/js/components/gear_locker.js"
related_targets: ["web/js/components/paper_doll_svg.js","web/js/ui_workspace.js"]
---

# Surface Brief — Cute Paper Doll, Daily Rewards & Secret Base (Approach C)

- **Scope:** `web/js/components/gear_locker.js`, `web/js/components/paper_doll_svg.js`, `web/js/ui_workspace.js`
- **Mode:** Operate (primary task workspace with strict 60s ADHD guard) + Experience (child dress-up showcase & Secret Base photo scene)
- **Audience:** Taiwan Grade 2 children (including developmental delay & ADHD; dynamic multi-child profiles)
- **Job:** Dress up a genuinely adorable Q-version paper doll with animal companions and props, see upcoming silhouettes to look forward to, complete 3 gentle daily missions for a non-duplicate surprise gift box, save 3 favorite outfits, and arrange unlocked companions in a cozy Secret Base photo scene.
- **Constraints:** Preserve `DESIGN.md` ("The Sunny Treehouse Picture Book") tokens, zero clinical gray, `>= 64px` pure-tap targets, 1-visit-per-turn 60s `GEAR_LOCKER` guard, `body[data-zhuyin="off"]` toggle, `prefers-reduced-motion: reduce`, 100% offline local assets, independent SFX channel, zero negative/clinical labels, zero sibling comparisons, zero personal names in tracked files.

## Direction contract

- **THESIS:** Upgrade the dress-up locker, stage map mission board, and Secret Base from flat placeholder geometry into a cohesive Sunny Treehouse Picture Book sticker-book showcase where plush Q-version animals, tactile wooden tabs, and mystery silhouettes spark daily return—refusing cold flat grids, hidden locked items, and stressful countdown alarms.
- **OWN-WORLD:** Warm sky-canvas (`#EBF6FF`→`#D5ECFF`) framing cream parchment cards (`#FFF9EE`) with wooden borders (`#E3C9A2`) and tactile bottom ledges (`#C7A472`), espresso ink (`#3A2C22`), warm `#4A3528`/`#5C4033` plush illustration outlines, butter-gold (`#F7C948`), meadow-green (`#58B970`), patrol-blue (`#4A90E2`), and blossom-pink (`#F47C98`) accents.
- **STORY:** On arrival at the Stage Map, the child immediately sees 3 cheerful daily missions (1 silently wrapping a gentle review stage as an animal helper request) and a bouncing gift box when ready; inside the Locker, they browse tabbed sticker cards with encouraging silhouettes, dress a plush 10-layer paper doll with 1 tap, save 3 favorites, and place unlocked animals into 5 cozy wooden snap-spots in My Secret Base.
- **FIRST VIEWPORT:** Gear Locker pairs a left tall storybook showcase stage (dreamy rounded `scene_bg`, full-body plush Q-version doll + waving paw prop + beside-foot animal companion, compact 3-slot favorites bar) with a right column of circular partner avatars, scrollable layer filter tabs, and a generous 3-column sticker card grid mixing equipped golden-glow cards, `新獲得` tags, and dotted pastel locked silhouettes with star/gift hints.
- **FORM:** seed: none (pinned) — user pinned the established "The Sunny Treehouse Picture Book" `DESIGN.md` world and existing Stitch project `17203202320348185104` ("延續現有「陽光樹屋繪本風」（保留 DESIGN.md 與 6 隻 Stitch 貓咪畫風），把紙娃娃、小動物與新畫面統一拉到同一個繪本水準").
- **FINISH:** "unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance"
