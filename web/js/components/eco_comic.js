/**
 * Meow Quest V1.1 — Ethics & Life Micro-Comic (micro_comic_v1: S4, S9, S14, S19)
 */

import { worldAssetUrl } from "../asset_urls.js";
import {
  getLanguageMeta,
  getVoiceMeta,
  pickCueText,
  pickLocalized,
  t,
} from "../i18n.js";
import { formatVerticalZhHtml } from "./story_panels.js";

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

const PARTNER_THEMES = {
  eco_green: {
    pillBg: "#DDF5E4",
    pillBorder: "#3B9150",
    boxBg: "#F2FBF5",
    boxBorder: "#58B970",
    textColor: "var(--accent-green-dark)",
    btnClass: "mq-btn-green",
  },
  builder_yellow: {
    pillBg: "#FFF3CF",
    pillBorder: "#C9981B",
    boxBg: "#FFF9E6",
    boxBorder: "#E0A82E",
    textColor: "#9A6F08",
    btnClass: "mq-btn-gold",
  },
  sky_pink: {
    pillBg: "#FFE6EE",
    pillBorder: "#C7526E",
    boxBg: "#FFF4F7",
    boxBorder: "#F47C98",
    textColor: "var(--accent-pink-dark)",
    btnClass: "mq-btn-primary",
  },
  patrol_blue: {
    pillBg: "#E3F1FF",
    pillBorder: "#2C6CB5",
    boxBg: "#F2F8FF",
    boxBorder: "#4A90E2",
    textColor: "var(--accent-blue-dark)",
    btnClass: "mq-btn-blue",
  },
  red_panda: {
    pillBg: "#FDECE6",
    pillBorder: "#B84727",
    boxBg: "#FFF5F1",
    boxBorder: "#D95D39",
    textColor: "#8F3219",
    btnClass: "mq-btn-primary",
  },
};

const ACCENT_PRESETS = {
  green: PARTNER_THEMES.eco_green,
  gold: PARTNER_THEMES.builder_yellow,
  yellow: PARTNER_THEMES.builder_yellow,
  pink: PARTNER_THEMES.sky_pink,
  blue: PARTNER_THEMES.patrol_blue,
  cinnamon: PARTNER_THEMES.red_panda,
};

export function renderEcoComic(
  containerEl,
  {
    variant = {},
    worldManifest = {},
    subtitleLit = false,
    closureMessage = null,
    inputsDisabled = false,
    zhSpeechMode = "off",
    hasZhAudio = null,
    onSelectOption = null,
    onReplayCue = null,
    onPlayZhAudio = null,
  } = {}
) {
  if (!containerEl) return;

  const langMeta = getLanguageMeta();
  const voiceMeta = getVoiceMeta();
  const hideZhHints = Boolean(langMeta.hide_zh_hints);
  const showEnSubtitle = Boolean(langMeta.show_en_subtitle);
  const allowZhBtn = voiceMeta.secondary_trigger !== "none" || zhSpeechMode !== "off";

  const payload = variant.payload || {};
  const questionCue = payload.question_cue || {};
  const qEn = questionCue.transcript?.en || "";
  const qPrimary = pickCueText(questionCue) || t("encounter.eco_comic.default_question");
  const options = payload.options || [];
  const sha8 = worldManifest.world_assets_sha8 || "";
  const isDisabled = Boolean(inputsDisabled);

  const firstPartnerId =
    variant.story_panels?.[0]?.partner_id ||
    payload.panels?.[0]?.partner_id ||
    "eco_green";
  const baseTheme =
    (payload.accent_style && ACCENT_PRESETS[payload.accent_style]) ||
    PARTNER_THEMES[firstPartnerId] ||
    PARTNER_THEMES.eco_green;
  const themeKey = Object.prototype.hasOwnProperty.call(PARTNER_THEMES, firstPartnerId)
    ? firstPartnerId
    : "eco_green";
  const badgeText =
    pickLocalized(payload, "theme_badge") ||
    t(`encounter.eco_comic.partner_themes.${themeKey}`);
  const defaultOptIcon = `characters/${firstPartnerId}.svg`;

  const questionHtml = hideZhHints
    ? `
      <div
        class="${subtitleLit ? "zh-subtitle-lit" : "zh-subtitle-dim"}"
        data-testid="eco-question-en"
        style="font-size:1.3rem;font-weight:800;color:${esc(baseTheme.textColor)};background:${esc(baseTheme.boxBg)};border:2px solid ${esc(baseTheme.boxBorder)};padding:14px 20px;border-radius:14px;text-align:center;"
      >${esc(qPrimary)}</div>
    `
    : `
      <div
        class="mq-eco-zh zh-vertical ${subtitleLit ? "zh-subtitle-lit" : "zh-subtitle-dim"}"
        data-testid="eco-question-zh"
        style="background:${esc(baseTheme.boxBg)};border:2px solid ${esc(baseTheme.boxBorder)};"
      >${formatVerticalZhHtml(qPrimary)}</div>
      ${
        showEnSubtitle && qEn
          ? `<div style="font-size:1.25rem;font-weight:800;color:${esc(baseTheme.textColor)};" data-testid="eco-question-en">${esc(qEn)}</div>`
          : ""
      }
    `;

  containerEl.innerHTML = `
    <section class="mq-card mq-lock-section" data-testid="eco-comic">
      <div class="mq-row" style="justify-content:space-between;">
        <span class="mq-pill" style="background:${esc(baseTheme.pillBg)};border-color:${esc(baseTheme.pillBorder)};" data-testid="eco-theme-badge">${esc(badgeText)}</span>
        <div class="mq-row" style="gap:8px;">
          <button type="button" id="btn-eco-replay" class="mq-btn mq-btn-secondary" style="padding:8px 16px;font-size:0.95rem;">
            ${esc(t("encounter.eco_comic.replay_question"))}
          </button>
          ${
            allowZhBtn &&
            questionCue?.audio?.asset_id &&
            typeof hasZhAudio === "function" &&
            hasZhAudio(questionCue.audio.asset_id)
              ? `<button type="button" id="btn-eco-zh" class="mq-btn mq-btn-secondary" style="padding:8px 12px;font-size:0.9rem;" data-testid="btn-play-zh-audio">${esc(t("common.play_zh_audio"))}</button>`
              : ""
          }
        </div>
      </div>

      ${
        closureMessage
          ? `<div class="mq-closure-banner" data-testid="eco-closure-banner">${esc(closureMessage)}</div>`
          : ""
      }

      <div style="display:flex;align-items:center;justify-content:center;gap:18px;padding:10px;">
        ${questionHtml}
      </div>

      <div class="mq-lock-options">
        ${options
          .map((opt, idx) => {
            const iconPath = opt.icon_item_id ? `items/${opt.icon_item_id}.svg` : defaultOptIcon;
            const optLabel = pickLocalized(opt, "label") || opt.option_id;
            return `
            <button
              type="button"
              class="mq-btn ${esc(baseTheme.btnClass)} mq-option-btn"
              data-eco-option="${esc(opt.option_id)}"
              data-opt-idx="${idx}"
              data-testid="eco-opt-${esc(opt.option_id)}"
              ${isDisabled ? 'disabled aria-disabled="true"' : ""}
            >
              <img src="${esc(worldImg(iconPath, sha8))}" alt="" width="36" height="36" />
              <span>${esc(optLabel)}</span>
              <span style="font-size:0.8rem;opacity:0.9;">[${idx + 1}]</span>
            </button>
          `;
          })
          .join("")}
      </div>
    </section>
  `;

  containerEl.querySelector("#btn-eco-replay")?.addEventListener("pointerup", () => {
    onReplayCue?.(questionCue);
  });
  containerEl.querySelector("#btn-eco-zh")?.addEventListener("pointerup", () => {
    if (questionCue?.audio?.asset_id) {
      onPlayZhAudio?.(questionCue.audio.asset_id);
    }
  });

  if (!isDisabled) {
    containerEl.querySelectorAll("[data-eco-option]").forEach((btn) => {
      btn.addEventListener("pointerup", () => {
        onSelectOption?.(btn.dataset.ecoOption, Number(btn.dataset.optIdx));
      });
    });
  }
}
