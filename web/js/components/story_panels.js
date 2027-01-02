/**
 * Meow Quest V1 — Story Panels (2-3 Rescue Cat Panels + Dim -> Lit Vertical Bopomofo)
 */

import { worldAssetUrl } from "../asset_urls.js";
import {
  getLanguageMeta,
  getVoiceMeta,
  pickCueText,
  pickLocalized,
  t,
} from "../i18n.js";

function esc(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function worldImg(path, sha8) {
  return worldAssetUrl(path, sha8);
}

export function stripBpmfIvs(text) {
  return String(text ?? "").replace(/[\u{E0100}-\u{E01EF}\uFE00-\uFE0F]/gu, "");
}

export function formatVerticalZhHtml(text) {
  const langMeta = getLanguageMeta();
  const hideZhuyin =
    !langMeta.show_zhuyin ||
    (typeof document !== "undefined" && document.body?.dataset?.zhuyin === "off");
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
  const langMeta = getLanguageMeta();
  const voiceMeta = getVoiceMeta();
  const hideZhHints = Boolean(langMeta.hide_zh_hints);
  const showEnSubtitle = Boolean(langMeta.show_en_subtitle);
  const allowZhBtn = voiceMeta.secondary_trigger !== "none" || zhSpeechMode !== "off";

  containerEl.innerHTML = `
    <div class="mq-story-panels" data-testid="story-panels">
      ${panels
        .map((panel, idx) => {
          const charMeta = chars[panel.partner_id] || {};
          const charUrl = worldImg(charMeta.asset_path || `characters/${panel.partner_id}.svg`, sha8);
          const charName = pickLocalized(charMeta, "display_name") || panel.partner_id;
          const itemUrl = worldImg(`items/${panel.item_id || "treat"}.svg`, sha8);
          const primaryText = pickCueText(panel.cue);
          const enText = panel.cue?.transcript?.en || "";
          const showZh = !hideZhHints && panel.cue?.zh_display_mode !== "hidden";
          const showSecondaryEn = !hideZhHints && showEnSubtitle && Boolean(enText);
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
                  <img class="mq-story-cat-avatar" src="${esc(charUrl)}" alt="${esc(charName)}" width="58" height="58" />
                  ${
                    hideCountPill
                      ? ""
                      : `<span class="mq-pill" style="font-size:1.1rem;">${esc(panel.count)}</span>`
                  }
                </div>
                <div style="display:flex;flex-wrap:wrap;justify-content:center;gap:4px;max-width:160px;">
                  ${iconsHtml}
                </div>
                ${
                  hideZhHints
                    ? `<div
                        class="${isLit ? "zh-subtitle-lit" : "zh-subtitle-dim"}"
                        data-testid="story-primary-${idx}"
                        data-lit="${isLit ? "true" : "false"}"
                        style="font-size:1.05rem;font-weight:800;color:var(--ink-primary);text-align:center;line-height:1.45;"
                      >${esc(primaryText)}</div>`
                    : showSecondaryEn
                    ? `<div style="font-size:0.95rem;font-weight:700;color:var(--accent-blue-dark);text-align:center;">
                        ${esc(enText)}
                      </div>`
                    : ""
                }
                ${
                  panel.cue?.audio?.asset_id
                    ? `<button type="button" class="mq-btn mq-btn-secondary" style="padding:8px 16px;font-size:0.95rem;" data-replay-panel="${idx}">${esc(t("common.replay_audio"))}</button>`
                    : ""
                }
                ${
                  allowZhBtn &&
                  panel.cue?.audio?.asset_id &&
                  typeof hasZhAudio === "function" &&
                  hasZhAudio(panel.cue.audio.asset_id)
                    ? `<button type="button" class="mq-btn mq-btn-secondary" style="padding:8px 12px;font-size:0.9rem;" data-play-zh-panel="${idx}" data-testid="btn-play-zh-audio">${esc(t("common.play_zh_audio"))}</button>`
                    : ""
                }
              </div>
              ${
                showZh
                  ? `<div
                  class="mq-story-zh zh-vertical ${isLit ? "zh-subtitle-lit" : "zh-subtitle-dim"}"
                  data-testid="story-zh-${idx}"
                  data-lit="${isLit ? "true" : "false"}"
                >${formatVerticalZhHtml(primaryText)}</div>`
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
