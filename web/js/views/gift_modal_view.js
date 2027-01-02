/**
 * Meow Quest — Stateless Daily Gift Unboxing Modal View
 */

import { worldAssetUrl } from "../asset_urls.js";
import { pickLocalized, t } from "../i18n.js";

function esc(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

export function renderDailyGiftUnboxModalHtml(snapshot) {
  const modal = snapshot?.giftUnboxModal;
  if (!modal) return "";

  const confettiColors = ["#FF8C42", "#F7C948", "#F47C98", "#58B970", "#4A90E2"];
  const confettiHtml =
    !modal.loading && !modal.error
      ? `<div class="mq-confetti-layer" aria-hidden="true">${Array.from(
          { length: 12 },
          (_, idx) =>
            `<span class="mq-confetti-piece" style="--c:${confettiColors[idx % confettiColors.length]};--x:${8 + idx * 7.5}%;--d:${(idx % 5) * 90}ms;"></span>`
        ).join("")}</div>`
      : "";

  let bodyHtml = "";
  if (modal.loading) {
    bodyHtml = `
      <div class="mq-pill">${esc(t("rewards.gift_modal.badge"))}</div>
      <h2 style="margin:8px 0;">${esc(t("rewards.gift_modal.loading_title"))}</h2>
    `;
  } else if (modal.error) {
    bodyHtml = `
      <div class="mq-pill">${esc(t("rewards.gift_modal.error_title"))}</div>
      <h2 style="margin:8px 0;">${esc(modal.error)}</h2>
      <button type="button" id="btn-close-daily-gift" class="mq-btn mq-btn-secondary" data-testid="btn-close-daily-gift">
        ${esc(t("rewards.gift_modal.done_btn"))}
      </button>
    `;
  } else if (modal.claimedPartId) {
    const worldManifest = snapshot?.worldManifest || {};
    const part = worldManifest.avatar_parts?.[modal.claimedPartId] || null;
    const imgUrl = part?.asset_path
      ? worldAssetUrl(part.asset_path, worldManifest.world_assets_sha8 || "")
      : "";
    const partName = (part && pickLocalized(part, "name")) || modal.claimedPartId;
    bodyHtml = `
      <div class="mq-pill" style="background:#FFF1B8;border-color:#C9981B;">${esc(t("rewards.gift_modal.badge"))}</div>
      <h2 style="margin:6px 0 4px;">${esc(t("rewards.gift_modal.unbox_title"))}</h2>
      ${
        imgUrl
          ? `
            <div class="mq-gift-artwork-frame">
              <img src="${esc(imgUrl)}" alt="${esc(partName)}" width="136" height="136" />
            </div>
          `
          : ""
      }
      <div class="mq-gift-part-name" data-testid="gift-claimed-part-name">${esc(partName)}</div>
      <p style="margin:0;color:var(--ink-muted);font-weight:700;">
        ${esc(t("rewards.gift_modal.unbox_sub"))}
      </p>
      <div class="mq-row" style="justify-content:center;margin-top:8px;">
        <button
          type="button"
          id="btn-equip-daily-gift"
          class="mq-btn mq-btn-green"
          data-testid="btn-equip-daily-gift"
          ${modal.equipped ? "disabled" : ""}
        >
          ${esc(modal.equipped ? t("rewards.gift_modal.equipped_btn") : t("rewards.gift_modal.equip_btn"))}
        </button>
        <button
          type="button"
          id="btn-close-daily-gift"
          class="mq-btn mq-btn-secondary"
          data-testid="btn-close-daily-gift"
        >
          ${esc(t("rewards.gift_modal.stash_btn"))}
        </button>
      </div>
    `;
  } else {
    const msg = modal.alreadyCollectedAll
      ? t("rewards.gift_modal.all_collected_msg")
      : t("rewards.gift_modal.already_claimed_msg");
    bodyHtml = `
      <div class="mq-pill" style="background:#FFF1B8;border-color:#C9981B;">${esc(t("rewards.gift_modal.celebrate_badge"))}</div>
      <h2 style="margin:8px 0 4px;">${esc(t("rewards.gift_modal.celebrate_title"))}</h2>
      <div class="mq-gift-sticker-celebrate" aria-hidden="true">🌟🎖️🌟</div>
      <p style="margin:0;color:var(--ink-muted);font-weight:700;">${esc(msg)}</p>
      <div class="mq-row" style="justify-content:center;margin-top:8px;">
        <button
          type="button"
          id="btn-close-daily-gift"
          class="mq-btn mq-btn-primary"
          data-testid="btn-close-daily-gift"
        >
          ${esc(t("rewards.gift_modal.done_all_btn"))}
        </button>
      </div>
    `;
  }

  return `
    <div class="mq-modal-backdrop" data-testid="daily-gift-unbox-modal" role="dialog" aria-modal="true">
      <div class="mq-card mq-gift-modal">
        ${confettiHtml}
        ${bodyHtml}
      </div>
    </div>
  `;
}

export function bindGiftModalEvents(mainEl, snapshot, handlers) {
  if (!mainEl) return;
  mainEl.querySelector("#btn-equip-daily-gift")?.addEventListener("pointerup", () => {
    const partId = snapshot?.giftUnboxModal?.claimedPartId;
    if (partId) {
      handlers?.onEquipDailyGiftPart?.(partId);
    }
  });

  mainEl.querySelector("#btn-close-daily-gift")?.addEventListener("pointerup", () => {
    handlers?.onCloseDailyGiftModal?.();
  });
}
