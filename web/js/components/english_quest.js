/**
 * Meow Quest V1.5 — English Quest Component (english_quest_v1)
 *
 * Modes:
 *   - listen_picture: listen to en-US audio cue and pick matching picture card (no zh translation spoiler at L0).
 *   - phonics_letter: see target picture + masked word ("_agle", "_olar bear") and pick starting letter.
 *   - sentence_scene: listen to 4-6 word rescue sentence and pick matching picture card.
 */

import { formatVerticalZhHtml } from "./story_panels.js";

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

function maskFirstLetter(word) {
  const s = String(word || "").trim();
  if (!s) return "";
  return `_${s.slice(1)}`;
}

const MODE_LABELS = {
  listen_picture: "英文冒險 · 聽音辨圖",
  phonics_letter: "英文冒險 · 自然發音",
  sentence_scene: "英文冒險 · 生活短句",
};

export function renderEnglishQuest(
  containerEl,
  {
    variant = {},
    worldManifest = {},
    subPhase = "ENGLISH_QUEST",
    subtitleLit = false,
    closureMessage = null,
    guidedAnswer = null,
    flipAnimate = false,
    inputsDisabled = false,
    zhSpeechMode = "off",
    hasZhAudio = null,
    onSelectOption = null,
    onReplayCue = null,
    onPlayZhAudio = null,
  } = {}
) {
  if (!containerEl) return;

  const payload = variant.payload || {};
  const mode = payload.mode || "listen_picture";
  const promptCue = payload.prompt_cue || {};
  const pZh =
    promptCue.transcript?.zh_tw?.ivs ||
    promptCue.transcript?.zh_tw?.plain ||
    "聽英文選出正確圖卡！";
  const options = Array.isArray(payload.options) ? payload.options : [];
  const sha8 = worldManifest.world_assets_sha8 || "";
  const scaffoldLevel = variant.scaffold_level || "L0";
  const isClosure = subPhase === "CLOSURE_DEMO";
  const isDisabled = isClosure || Boolean(inputsDisabled);
  const showL2Hint =
    scaffoldLevel === "L2" || scaffoldLevel === "guided_completion" || isClosure;
  const targetEn = String(payload.target_en || "");
  const targetPhonics = String(payload.target_phonics || "");
  const hintZh = String(payload.hint_zh || "");
  const badgeText = MODE_LABELS[mode] || "英文冒險";

  const l2Banner =
    scaffoldLevel === "L2"
      ? `<div class="mq-pill" style="background:#FFF1B8;border-color:#C9981B;" data-testid="eng-l2-badge">小幫手提示：${esc(hintZh)}${targetPhonics ? ` · ${esc(targetPhonics)}` : ""}</div>`
      : scaffoldLevel === "guided_completion"
      ? `<div class="mq-pill" style="background:#FFE49A;border-color:#C9981B;" data-testid="eng-guided-badge">跟著金色亮框一起選喔！${esc(hintZh)}</div>`
      : "";

  const revealText = isClosure
    ? `${targetEn}${hintZh ? `（${hintZh}）` : ""}`
    : "";

  let heroVisualHtml = "";
  if (mode === "phonics_letter") {
    const iconId = payload.target_item_id || "star";
    const displayWord = isClosure ? targetEn : maskFirstLetter(targetEn);
    heroVisualHtml = `
      <div class="mq-eng-phonics-hero" data-testid="eng-phonics-hero">
        <img src="${esc(worldImg(`items/${iconId}.svg`, sha8))}" alt="" width="88" height="88" />
        <div class="mq-eng-phonics-blank" data-testid="eng-phonics-word">${esc(displayWord)}</div>
      </div>
    `;
  } else if (isClosure && payload.target_item_id) {
    heroVisualHtml = `
      <div class="mq-eng-phonics-hero">
        <img src="${esc(worldImg(`items/${payload.target_item_id}.svg`, sha8))}" alt="" width="76" height="76" />
        <div class="mq-eng-target-word">${esc(targetEn)}</div>
      </div>
    `;
  } else if (showL2Hint && mode === "sentence_scene") {
    heroVisualHtml = `
      <div class="mq-eng-target-word" data-testid="eng-l2-sentence">${esc(targetEn)}</div>
    `;
  }

  containerEl.innerHTML = `
    <section
      class="mq-card mq-lock-section mq-eng-card ${flipAnimate ? "mq-card-flip-anim" : ""}"
      data-testid="english-quest"
      data-mode="${esc(mode)}"
      data-sub-phase="${esc(subPhase)}"
    >
      <div class="mq-row" style="justify-content:space-between;">
        <div class="mq-row" style="gap:10px;">
          <span class="mq-pill mq-eng-badge" data-testid="eng-mode-badge">${esc(badgeText)}</span>
          ${l2Banner}
        </div>
        <div class="mq-row" style="gap:8px;">
          <button
            type="button"
            id="btn-eng-replay"
            class="mq-btn mq-btn-blue"
            data-testid="btn-eng-replay"
          >
            再聽一次 (Space)
          </button>
          ${
            zhSpeechMode !== "off" &&
            promptCue?.audio?.asset_id &&
            typeof hasZhAudio === "function" &&
            hasZhAudio(promptCue.audio.asset_id)
              ? `<button type="button" id="btn-eng-zh" class="mq-btn mq-btn-secondary" data-testid="btn-play-zh-audio">🔊 聽中文</button>`
              : ""
          }
        </div>
      </div>

      ${
        closureMessage
          ? `<div class="mq-closure-banner" data-testid="eng-closure-banner">
              ${esc(closureMessage)}${revealText ? ` · ${esc(revealText)}` : ""}
            </div>`
          : ""
      }

      <div class="mq-eng-prompt-box">
        <div
          class="mq-eco-zh zh-vertical ${subtitleLit || isClosure ? "zh-subtitle-lit" : "zh-subtitle-dim"}"
          data-testid="eng-prompt-zh"
          style="background:#EEFBF8;border:2px solid #5EC2B2;"
        >${formatVerticalZhHtml(pZh)}</div>
        ${heroVisualHtml}
      </div>

      <div class="mq-eng-options-grid" data-testid="eng-options-grid">
        ${options
          .map((opt, idx) => {
            const isGuided =
              scaffoldLevel === "guided_completion" &&
              guidedAnswer !== null &&
              guidedAnswer !== undefined &&
              String(guidedAnswer) === String(opt.option_id);
            if (mode === "phonics_letter") {
              const badge = String(opt.letter_badge || opt.label_en || "").toUpperCase();
              return `
                <button
                  type="button"
                  class="mq-btn mq-btn-secondary mq-eng-opt-btn mq-eng-letter-btn"
                  data-eng-option="${esc(opt.option_id)}"
                  data-opt-idx="${idx}"
                  data-guided="${isGuided ? "true" : "false"}"
                  data-testid="eng-opt-${esc(opt.option_id)}"
                  ${isDisabled ? 'disabled aria-disabled="true"' : ""}
                >
                  <span class="mq-eng-letter-glyph">${esc(badge)}</span>
                  <span class="mq-eng-opt-key">[${idx + 1}]</span>
                </button>
              `;
            }
            const iconPath = `items/${opt.icon_item_id || "star"}.svg`;
            return `
              <button
                type="button"
                class="mq-btn mq-btn-secondary mq-eng-opt-btn"
                data-eng-option="${esc(opt.option_id)}"
                data-opt-idx="${idx}"
                data-guided="${isGuided ? "true" : "false"}"
                data-testid="eng-opt-${esc(opt.option_id)}"
                ${isDisabled ? 'disabled aria-disabled="true"' : ""}
              >
                <img src="${esc(worldImg(iconPath, sha8))}" alt="" width="76" height="76" />
                ${
                  showL2Hint
                    ? `<span class="mq-eng-opt-word">${esc(opt.label_en || "")}</span>`
                    : ""
                }
                <span class="mq-eng-opt-key">[${idx + 1}]</span>
              </button>
            `;
          })
          .join("")}
      </div>
    </section>
  `;

  containerEl.querySelector("#btn-eng-replay")?.addEventListener("pointerup", () => {
    onReplayCue?.(promptCue);
  });
  containerEl.querySelector("#btn-eng-zh")?.addEventListener("pointerup", () => {
    if (promptCue?.audio?.asset_id) {
      onPlayZhAudio?.(promptCue.audio.asset_id);
    }
  });

  if (!isDisabled) {
    containerEl.querySelectorAll("[data-eng-option]").forEach((btn) => {
      btn.addEventListener("pointerup", () => {
        onSelectOption?.(btn.dataset.engOption, Number(btn.dataset.optIdx));
      });
    });
  }
}
