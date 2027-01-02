/**
 * Meow Quest V1 — Story Panels (2-3 Rescue Cat Panels + Dim -> Lit Vertical Bopomofo)
 */

function esc(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function worldImg(path, sha8) {
  const clean = String(path || "").replace(/^\/+/, "");
  return `/world-assets/${clean}${sha8 ? `?v=${encodeURIComponent(sha8)}` : ""}`;
}

export function stripBpmfIvs(text) {
  return String(text ?? "").replace(/[\u{E0100}-\u{E01EF}\uFE00-\uFE0F]/gu, "");
}

export function formatVerticalZhHtml(text) {
  const hideZhuyin =
    typeof document !== "undefined" && document.body?.dataset?.zhuyin === "off";
  const raw = hideZhuyin ? stripBpmfIvs(text) : String(text ?? "");
  const trimmed = raw.trim();
  return esc(trimmed).replace(/\d+/g, (m) =>
    m.length === 2 ? `<span class="zh-tcu">${m}</span>` : m
  );
}

export function renderStoryPanels(
  containerEl,
  {
    panels = [],
    worldManifest = {},
    subtitleLit = false,
    activePanelIndex = -1,
    hideCountPill = false,
    zhSpeechMode = "off",
    hasZhAudio = null,
    onReplayCue = null,
    onPlayZhAudio = null,
  } = {}
) {
  if (!containerEl) return;
  const chars = worldManifest.characters || {};
  const sha8 = worldManifest.world_assets_sha8 || "";

  containerEl.innerHTML = `
    <div class="mq-story-panels" data-testid="story-panels">
      ${panels
        .map((panel, idx) => {
          const charMeta = chars[panel.partner_id] || {};
          const charUrl = worldImg(charMeta.asset_path || `characters/${panel.partner_id}.svg`, sha8);
          const itemUrl = worldImg(`items/${panel.item_id || "treat"}.svg`, sha8);
          const zhText =
            panel.cue?.transcript?.zh_tw?.ivs ||
            panel.cue?.transcript?.zh_tw?.plain ||
            "";
          const enText = panel.cue?.transcript?.en || "";
          const showZh = panel.cue?.zh_display_mode !== "hidden";
          const isLit = subtitleLit || (activePanelIndex >= 0 && idx < activePanelIndex);

          const maxIcons = hideCountPill ? 1 : Math.min(10, Math.max(0, Number(panel.count) || 0));
          const iconSize = hideCountPill ? 34 : 26;
          const iconsHtml = Array.from({ length: maxIcons })
            .map(
              () =>
                `<img src="${esc(itemUrl)}" alt="${esc(panel.item_id)}" width="${iconSize}" height="${iconSize}" />`
            )
            .join("");

          return `
            <article class="mq-story-panel" data-panel-idx="${idx}" data-testid="story-panel-${idx}">
              <div class="mq-story-visual">
                <div class="mq-row" style="justify-content:center;gap:10px;">
                  <img class="mq-story-cat-avatar" src="${esc(charUrl)}" alt="${esc(charMeta.display_name || panel.partner_id)}" width="58" height="58" />
                  ${
                    hideCountPill
                      ? ""
                      : `<span class="mq-pill" style="font-size:1.1rem;">${esc(panel.count)}</span>`
                  }
                </div>
                <div style="display:flex;flex-wrap:wrap;justify-content:center;gap:4px;max-width:160px;">
                  ${iconsHtml}
                </div>
                <div style="font-size:0.95rem;font-weight:700;color:var(--accent-blue-dark);text-align:center;">
                  ${esc(enText)}
                </div>
                ${
                  panel.cue?.audio?.asset_id
                    ? `<button type="button" class="mq-btn mq-btn-secondary" style="padding:8px 16px;font-size:0.95rem;" data-replay-panel="${idx}">再聽</button>`
                    : ""
                }
                ${
                  zhSpeechMode !== "off" &&
                  panel.cue?.audio?.asset_id &&
                  typeof hasZhAudio === "function" &&
                  hasZhAudio(panel.cue.audio.asset_id)
                    ? `<button type="button" class="mq-btn mq-btn-secondary" style="padding:8px 12px;font-size:0.9rem;" data-play-zh-panel="${idx}" data-testid="btn-play-zh-audio">🔊 聽中文</button>`
                    : ""
                }
              </div>
              ${
                showZh
                  ? `<div
                  class="mq-story-zh zh-vertical ${isLit ? "zh-subtitle-lit" : "zh-subtitle-dim"}"
                  data-testid="story-zh-${idx}"
                  data-lit="${isLit ? "true" : "false"}"
                >${formatVerticalZhHtml(zhText)}</div>`
                  : ""
              }
            </article>
          `;
        })
        .join("")}
    </div>
  `;

  containerEl.querySelectorAll("[data-replay-panel]").forEach((btn) => {
    btn.addEventListener("pointerup", () => {
      const idx = Number(btn.dataset.replayPanel);
      if (Number.isInteger(idx) && panels[idx]) {
        onReplayCue?.(panels[idx].cue);
      }
    });
  });

  containerEl.querySelectorAll("[data-play-zh-panel]").forEach((btn) => {
    btn.addEventListener("pointerup", () => {
      const idx = Number(btn.dataset.playZhPanel);
      const aid = panels[idx]?.cue?.audio?.asset_id;
      if (aid) {
        onPlayZhAudio?.(aid);
      }
    });
  });
}
