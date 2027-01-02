/**
 * Meow Quest V1 — Cat Tree HQ Captain Milo Mission Dispatch & Victory Payoff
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

function resolveWorldImg(assetPath, sha8) {
  return worldAssetUrl(assetPath, sha8);
}

export function renderMissionDispatch(
  containerEl,
  {
    mode = "dispatch", // "dispatch" | "victory"
    stage = {},
    dispatchBeat = null,
    worldManifest = {},
    subtitleLit = false,
    stars = 3,
    zhSpeechMode = "off",
    hasZhAudio = null,
    onReplayAudio = null,
    onPlayZhAudio = null,
    onSkipOrContinue = null,
  } = {}
) {
  if (!containerEl) return;

  const langMeta = getLanguageMeta();
  const voiceMeta = getVoiceMeta();
  const hideZhHints = Boolean(langMeta.hide_zh_hints);
  const showEnSubtitle = Boolean(langMeta.show_en_subtitle);
  const allowZhBtn = voiceMeta.secondary_trigger !== "none" || zhSpeechMode !== "off";

  const hqName = pickLocalized(worldManifest, "hq_name") || t("common.default_hq_name");
  const chars = worldManifest.characters || {};
  const captain = chars.captain_milo || { asset_path: "characters/captain_milo.svg" };
  const captainName = pickLocalized(captain, "display_name") || t("common.default_captain_label");
  const partnerId = dispatchBeat?.partner_id || "patrol_blue";
  const partner = chars[partnerId] || { asset_path: `characters/${partnerId}.svg` };
  const partnerName = pickLocalized(partner, "display_name") || t("common.default_partner_label");
  const sha8 = worldManifest.world_assets_sha8 || "";

  const stageTitle = pickLocalized(stage, "title") || t("dispatch.default_stage_title");
  const cue = mode === "victory" ? dispatchBeat?.victory_cue : dispatchBeat?.dispatch_cue;
  const enText =
    cue?.transcript?.en ||
    (mode === "victory" ? t("dispatch.default_victory_en") : t("dispatch.default_dispatch_en"));
  const primaryText =
    pickCueText(cue) ||
    (hideZhHints
      ? enText
      : mode === "victory"
      ? t("dispatch.default_victory_zh")
      : stageTitle || t("dispatch.default_dispatch_zh"));

  const starStr = "★".repeat(Math.max(1, Number(stars) || 1)) + "☆".repeat(Math.max(0, 3 - (Number(stars) || 1)));

  const centerTextHtml = hideZhHints
    ? `
      <div
        class="${subtitleLit ? "zh-subtitle-lit" : "zh-subtitle-dim"}"
        style="font-size:1.35rem;font-weight:800;color:var(--accent-blue-dark);padding:18px 22px;background:#FFF6DF;border-radius:16px;border:2px solid var(--border-warm);max-width:340px;"
        data-testid="dispatch-text"
      >
        ${esc(primaryText)}
      </div>
    `
    : `
      <div
        class="zh-vertical ${subtitleLit ? "zh-subtitle-lit" : "zh-subtitle-dim"}"
        style="font-size:1.85rem;min-height:140px;padding:10px 14px;background:#FFF6DF;border-radius:16px;border:2px solid var(--border-warm);"
        data-testid="dispatch-zh"
      >
        ${formatVerticalZhHtml(primaryText)}
      </div>
    `;

  containerEl.innerHTML = `
    <section class="mq-card mq-dispatch-card" data-testid="mission-${esc(mode)}">
      <div class="mq-pill">${esc(hqName)} · ${esc(captainName)}</div>
      <h2 style="margin:0;">${esc(stageTitle)}</h2>
      ${mode === "victory" ? `<div class="mq-stars" style="font-size:2rem;">${esc(starStr)}</div>` : ""}

      <div class="mq-dispatch-stage">
        <figure class="mq-dispatch-portrait">
          <img
            src="${esc(resolveWorldImg(captain.asset_path, sha8))}"
            alt="${esc(captainName)}"
            width="148"
            height="148"
          />
          <figcaption class="mq-dispatch-portrait-name">${esc(captainName)}</figcaption>
        </figure>
        ${centerTextHtml}
        <figure class="mq-dispatch-portrait">
          <img
            src="${esc(resolveWorldImg(partner.asset_path, sha8))}"
            alt="${esc(partnerName)}"
            width="148"
            height="148"
          />
          <figcaption class="mq-dispatch-portrait-name">${esc(partnerName)}</figcaption>
        </figure>
      </div>

      ${
        !hideZhHints && showEnSubtitle && enText
          ? `<div style="font-size:1.25rem;font-weight:800;color:var(--accent-blue-dark);" data-testid="dispatch-en">${esc(enText)}</div>`
          : ""
      }

      <div class="mq-row" style="justify-content:center;">
        <button type="button" id="btn-dispatch-replay" class="mq-btn mq-btn-secondary">
          ${esc(t("dispatch.replay_btn"))}
        </button>
        ${
          allowZhBtn &&
          cue?.audio?.asset_id &&
          typeof hasZhAudio === "function" &&
          hasZhAudio(cue.audio.asset_id)
            ? `<button type="button" id="btn-dispatch-zh" class="mq-btn mq-btn-secondary" data-testid="btn-play-zh-audio">${esc(t("common.play_zh_audio"))}</button>`
            : ""
        }
        <button type="button" id="btn-dispatch-continue" class="mq-btn mq-btn-primary" data-testid="btn-dispatch-continue">
          ${esc(mode === "victory" ? t("dispatch.victory_btn") : t("dispatch.dispatch_btn"))}
        </button>
      </div>
    </section>
  `;

  containerEl.querySelector("#btn-dispatch-replay")?.addEventListener("pointerup", () => {
    onReplayAudio?.();
  });
  containerEl.querySelector("#btn-dispatch-zh")?.addEventListener("pointerup", () => {
    if (cue?.audio?.asset_id) {
      onPlayZhAudio?.(cue.audio.asset_id);
    }
  });
  containerEl.querySelector("#btn-dispatch-continue")?.addEventListener("pointerup", () => {
    onSkipOrContinue?.();
  });
}
