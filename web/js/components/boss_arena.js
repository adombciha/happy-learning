/**
 * Meow Quest V1 — Calm Boss Arena & Celebratory Payoff
 *
 * Calm-Solve -> Exciting-Payoff:
 *   - Collapsed calm top bar during solve (4 armor plates, RECHARGE_SUBROUND badge).
 *   - 2-3s celebratory payoff banner on armor hit or boss clear.
 */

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

  const bossName = bossMeta.name_zh || "亂丟垃圾機械怪";
  const bossAsset = bossMeta.asset_path || "bosses/boss_litter_mech.svg";
  const bossUrl = `/world-assets/${String(bossAsset).replace(/^\/+/, "")}${
    worldSha8 ? `?v=${encodeURIComponent(worldSha8)}` : ""
  }`;
  const isRecharge = phase === "recharge_subround";

  const plates = Array.from({ length: bossHpMax })
    .map((_, idx) => {
      const intact = idx < bossHpCurrent;
      return `<div class="mq-armor-plate" data-intact="${intact ? "true" : "false"}" title="護甲 ${idx + 1}"></div>`;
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
              剩餘護甲：${bossHpCurrent} / ${bossHpMax} · 夥伴充能：${rechargeCharges} / 2
            </div>
          </div>
        </div>
        <div class="mq-row">
          ${
            isRecharge
              ? `<span class="mq-pill" style="background:#D8F3DC;border-color:#3B9150;" data-testid="recharge-badge">夥伴充能暖身中 (+1 格)</span>`
              : ""
          }
          <div class="mq-armor-plates" aria-label="Boss 護甲">${plates}</div>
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
