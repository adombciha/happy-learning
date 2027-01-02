/**
 * Meow Quest V1 — Paper-Doll Gear Locker & Reward Equip
 *
 * Distinction:
 *   - REWARD_EQUIP: 1-tap instant equip of newly unlocked parts, NO 60s timer, does not consume locker visit.
 *   - GEAR_LOCKER: 1 visit per turn, <= 60s visible countdown, auto-returns to STAGE_MAP on expiry.
 */

import { renderPaperDollSvg } from "./paper_doll_svg.js";

function esc(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

const LAYER_LABELS = {
  vehicle_frame: "載具框",
  cape_back: "披風",
  uniform_body: "隊服",
  eyewear: "護目鏡",
  headgear: "頭盔帽",
  chest_badge: "任務徽章",
};

export function renderGearLocker(
  containerEl,
  {
    mode = "GEAR_LOCKER", // "REWARD_EQUIP" | "GEAR_LOCKER"
    profile = {},
    worldManifest = {},
    newlyUnlockedParts = [],
    lockerRemainingSec = 60,
    onEquipChange = null,
    onPartnerChange = null,
    onDone = null,
  } = {}
) {
  if (!containerEl) return;

  const avatarParts = worldManifest.avatar_parts || {};
  const characters = worldManifest.characters || {};
  const characterList = Object.values(characters);
  const currentPartnerId = profile.partner_id || "patrol_blue";
  const unlockedSet = new Set(profile.unlocked_parts || []);
  for (const p of newlyUnlockedParts || []) {
    unlockedSet.add(p);
  }
  const equipped = { ...(profile.equipped_parts || {}) };

  const visibleParts = Object.values(avatarParts).filter((spec) => unlockedSet.has(spec.part_id));
  const newSet = new Set(newlyUnlockedParts || []);
  // In REWARD_EQUIP, highlight newly unlocked parts first
  visibleParts.sort((a, b) => Number(newSet.has(b.part_id)) - Number(newSet.has(a.part_id)));

  const isLocker = mode === "GEAR_LOCKER";

  containerEl.innerHTML = `
    <section class="mq-card" data-testid="${isLocker ? "gear-locker-view" : "reward-equip-view"}">
      <div class="mq-row" style="justify-content:space-between;margin-bottom:16px;">
        <div>
          <div class="mq-pill">${isLocker ? "救援裝備櫃（每輪 1 次）" : "過關獎勵！立刻試穿新裝備"}</div>
          <h2 style="margin:8px 0 0;">${esc(profile.display_name || "隊長")} 的紙娃娃造型</h2>
        </div>
        <div class="mq-row">
          ${
            isLocker
              ? `<div class="mq-pill" data-testid="locker-countdown">裝備時間：${Math.max(0, Math.round(lockerRemainingSec))} 秒</div>`
              : ""
          }
          <button type="button" id="btn-locker-done" class="mq-btn mq-btn-green" data-testid="btn-locker-done">
            ${isLocker ? "回到關卡地圖" : "收好裝備，繼續冒險！"}
          </button>
        </div>
      </div>

      <div class="mq-locker-layout">
        <div class="mq-doll-stage">
          <div id="locker-doll-canvas"></div>
          <div style="font-size:0.95rem;color:var(--ink-muted);font-weight:700;">
            點選右邊已解鎖的裝備，即可穿戴或卸下！
          </div>
        </div>

        <div>
          ${
            characterList.length > 0
              ? `
            <div class="mq-partner-picker" data-testid="partner-picker">
              <div style="font-weight:800;font-size:0.95rem;margin-bottom:8px;">選擇救援夥伴頭套</div>
              <div class="mq-partner-grid">
                ${characterList
                  .map((charSpec) => {
                    const cid = charSpec.character_id;
                    const isSel = cid === currentPartnerId;
                    const cUrl = `/world-assets/${String(
                      charSpec.asset_path || `characters/${cid}.svg`
                    ).replace(/^\/+/, "")}${
                      worldManifest.world_assets_sha8
                        ? `?v=${encodeURIComponent(worldManifest.world_assets_sha8)}`
                        : ""
                    }`;
                    return `
                    <button
                      type="button"
                      class="mq-btn mq-btn-secondary mq-partner-btn"
                      data-partner-id="${esc(cid)}"
                      data-selected="${isSel ? "true" : "false"}"
                      data-testid="partner-btn-${esc(cid)}"
                    >
                      <img src="${esc(cUrl)}" alt="${esc(charSpec.display_name || cid)}" width="44" height="44" />
                      <span style="font-size:0.9rem;font-weight:800;">${esc(charSpec.display_name || cid)}</span>
                    </button>
                  `;
                  })
                  .join("")}
              </div>
            </div>
          `
              : ""
          }
          ${
            visibleParts.length === 0
              ? `<div class="mq-card" style="text-align:center;">完成關卡就能解鎖帥氣救援裝備喔！</div>`
              : `
            <div class="mq-parts-grid">
              ${visibleParts
                .map((part) => {
                  const isEq = equipped[part.layer] === part.part_id;
                  const isNew = newSet.has(part.part_id);
                  const imgUrl = `/world-assets/${String(part.asset_path).replace(/^\/+/, "")}${
                    worldManifest.world_assets_sha8 ? `?v=${encodeURIComponent(worldManifest.world_assets_sha8)}` : ""
                  }`;
                  return `
                  <button
                    type="button"
                    class="mq-btn mq-btn-secondary mq-part-btn"
                    data-part-id="${esc(part.part_id)}"
                    data-layer="${esc(part.layer)}"
                    data-equipped="${isEq ? "true" : "false"}"
                    data-testid="part-btn-${esc(part.part_id)}"
                  >
                    ${isNew ? `<span class="mq-pill" style="background:#FFE49A;font-size:0.75rem;">新解鎖</span>` : ""}
                    <img src="${esc(imgUrl)}" alt="${esc(part.name_zh)}" width="54" height="54" />
                    <div style="font-size:1rem;">${esc(part.name_zh)}</div>
                    <div style="font-size:0.8rem;color:var(--ink-muted);">
                      ${esc(LAYER_LABELS[part.layer] || part.layer)} ${isEq ? "· 已穿戴" : ""}
                    </div>
                  </button>
                `;
                })
                .join("")}
            </div>
          `
          }
        </div>
      </div>
    </section>
  `;

  const dollCanvas = containerEl.querySelector("#locker-doll-canvas");
  renderPaperDollSvg(dollCanvas, {
    profile,
    equippedParts: equipped,
    avatarPartsCatalog: avatarParts,
    charactersCatalog: worldManifest.characters || {},
    worldSha8: worldManifest.world_assets_sha8 || "",
    size: 270,
  });

  containerEl.querySelectorAll(".mq-partner-btn").forEach((btn) => {
    btn.addEventListener("pointerup", () => {
      const nextPartnerId = btn.dataset.partnerId;
      if (!nextPartnerId || nextPartnerId === currentPartnerId) return;
      onPartnerChange?.(nextPartnerId);
    });
  });

  containerEl.querySelectorAll(".mq-part-btn").forEach((btn) => {
    btn.addEventListener("pointerup", () => {
      const partId = btn.dataset.partId;
      const layer = btn.dataset.layer;
      if (!partId || !layer) return;
      const nextEquipped = { ...equipped };
      if (nextEquipped[layer] === partId) {
        delete nextEquipped[layer];
      } else {
        nextEquipped[layer] = partId;
      }
      onEquipChange?.(nextEquipped, isLocker ? "gear_locker" : "reward_equip");
    });
  });

  containerEl.querySelector("#btn-locker-done")?.addEventListener("pointerup", () => {
    onDone?.();
  });
}
