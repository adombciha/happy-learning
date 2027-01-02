/**
 * Meow Quest V1 — Calm Boss Arena & Celebratory Payoff
 *
 * Calm-Solve -> Exciting-Payoff:
 *   - Collapsed calm top bar during solve (4 armor plates, RECHARGE_SUBROUND badge).
 *   - 2-3s celebratory payoff banner on armor hit or boss clear.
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

export function renderBossArena(
  containerEl,
  {
    bossMeta = {},
    worldSha8 = "",
    bossHpCurrent = 4,
    bossHpMax = 4,
    rechargeCharges = 0,
    phase = "boss_frame", // "boss_frame" | "recharge_subround"
    payoffMessage = null, // null | string
  } = {}
) {
  if (!containerEl) return;
  if (bossHpMax <= 0) {
    containerEl.innerHTML = "";
    return;
  }

  const bossName = pickLocalized(bossMeta, "name") || t("encounter.boss_arena.default_boss_name");
  const bossAsset = bossMeta.asset_path || "bosses/boss_litter_mech.svg";
  const bossUrl = worldAssetUrl(bossAsset, worldSha8);
  const isRecharge = phase === "recharge_subround";

  const plates = Array.from({ length: bossHpMax })
    .map((_, idx) => {
      const intact = idx < bossHpCurrent;
      return `<div class="mq-armor-plate" data-intact="${intact ? "true" : "false"}" title="${esc(t("encounter.boss_arena.armor_title", { index: idx + 1 }))}"></div>`;
    })
    .join("");

  containerEl.innerHTML = `
    <div data-testid="boss-arena">
      <div class="mq-boss-bar">
        <div class="mq-row">
          <img src="${esc(bossUrl)}" alt="${esc(bossName)}" width="52" height="52" style="border-radius:12px;" />
          <div>
            <div style="font-weight:900;font-size:1.05rem;">${esc(bossName)}</div>
            <div style="font-size:0.85rem;color:var(--ink-muted);">
              ${esc(t("encounter.boss_arena.remaining_hp", { current: bossHpCurrent, max: bossHpMax }))} · ${esc(t("encounter.boss_arena.partner_charge", { charges: rechargeCharges }))}
            </div>
          </div>
        </div>
        <div class="mq-row">
          ${
            isRecharge
              ? `<span class="mq-pill" style="background:#D8F3DC;border-color:#3B9150;" data-testid="recharge-badge">${esc(t("encounter.boss_arena.recharge_badge"))}</span>`
              : ""
          }
          <div class="mq-armor-plates" aria-label="${esc(t("encounter.boss_arena.armor_group_label"))}">${plates}</div>
        </div>
      </div>

      ${
        payoffMessage
          ? `<div class="mq-boss-payoff" style="margin-top:12px;" data-testid="boss-payoff">
              <div style="font-size:1.5rem;font-weight:900;">${esc(payoffMessage)}</div>
            </div>`
          : ""
      }
    </div>
  `;
}
