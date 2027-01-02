/**
 * Meow Quest V1 — Cat Tree HQ Captain Milo Mission Dispatch & Victory Payoff
 */

import { formatVerticalZhHtml } from "./story_panels.js";

function esc(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function resolveWorldImg(assetPath, sha8) {
  if (!assetPath) return "";
  const clean = String(assetPath).replace(/^\/+/, "");
  const suffix = sha8 ? `?v=${encodeURIComponent(sha8)}` : "";
  return `/world-assets/${clean}${suffix}`;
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

  const hqName = worldManifest.hq_name || "喵喵樹屋基地";
  const chars = worldManifest.characters || {};
  const captain = chars.captain_milo || { display_name: "米樂隊長", asset_path: "characters/captain_milo.svg" };
  const partnerId = dispatchBeat?.partner_id || "patrol_blue";
  const partner = chars[partnerId] || { display_name: "救援小貓", asset_path: `characters/${partnerId}.svg` };
  const sha8 = worldManifest.world_assets_sha8 || "";

  const cue = mode === "victory" ? dispatchBeat?.victory_cue : dispatchBeat?.dispatch_cue;
  const enText = cue?.transcript?.en || (mode === "victory" ? "Mission clear!" : "Captain calling!");
  const zhText =
    cue?.transcript?.zh_tw?.ivs ||
    cue?.transcript?.zh_tw?.plain ||
    (mode === "victory" ? "太棒了！救援任務完成！" : stage.title_ivs || stage.title_zh || "隊長出發救援囉！");

  const starStr = "★".repeat(Math.max(1, Number(stars) || 1)) + "☆".repeat(Math.max(0, 3 - (Number(stars) || 1)));

  containerEl.innerHTML = `
    <section class="mq-card mq-dispatch-card" data-testid="mission-${esc(mode)}">
      <div class="mq-pill">${esc(hqName)} · ${esc(captain.display_name || "米樂隊長")}</div>
      <h2 style="margin:0;">${esc(stage.title_zh || "救援任務")}</h2>
      ${mode === "victory" ? `<div class="mq-stars" style="font-size:2rem;">${esc(starStr)}</div>` : ""}

      <div class="mq-dispatch-stage">
        <figure class="mq-dispatch-portrait">
          <img
            src="${esc(resolveWorldImg(captain.asset_path, sha8))}"
            alt="${esc(captain.display_name || "米樂隊長")}"
            width="148"
            height="148"
          />
          <figcaption class="mq-dispatch-portrait-name">${esc(captain.display_name || "米樂隊長")}</figcaption>
        </figure>
        <div
          class="zh-vertical ${subtitleLit ? "zh-subtitle-lit" : "zh-subtitle-dim"}"
          style="font-size:1.85rem;min-height:140px;padding:10px 14px;background:#FFF6DF;border-radius:16px;border:2px solid var(--border-warm);"
          data-testid="dispatch-zh"
        >
          ${formatVerticalZhHtml(zhText)}
        </div>
        <figure class="mq-dispatch-portrait">
          <img
            src="${esc(resolveWorldImg(partner.asset_path, sha8))}"
            alt="${esc(partner.display_name || "救援貓")}"
            width="148"
            height="148"
          />
          <figcaption class="mq-dispatch-portrait-name">${esc(partner.display_name || "救援貓")}</figcaption>
        </figure>
      </div>

      <div style="font-size:1.25rem;font-weight:800;color:var(--accent-blue-dark);">
        ${esc(enText)}
      </div>

      <div class="mq-row" style="justify-content:center;">
        <button type="button" id="btn-dispatch-replay" class="mq-btn mq-btn-secondary">
          再聽一次 (Space)
        </button>
        ${
          zhSpeechMode !== "off" &&
          cue?.audio?.asset_id &&
          typeof hasZhAudio === "function" &&
          hasZhAudio(cue.audio.asset_id)
            ? `<button type="button" id="btn-dispatch-zh" class="mq-btn mq-btn-secondary" data-testid="btn-play-zh-audio">🔊 聽中文</button>`
            : ""
        }
        <button type="button" id="btn-dispatch-continue" class="mq-btn mq-btn-primary" data-testid="btn-dispatch-continue">
          ${mode === "victory" ? "領取救援裝備！" : "準備好出發！"}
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
