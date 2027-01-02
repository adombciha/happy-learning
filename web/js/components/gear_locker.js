/**
 * Meow Quest V2 — Tabbed Storybook Gear Locker & Silhouette Collection Album
 *
 * Distinction:
 *   - REWARD_EQUIP: 1-tap instant equip of newly unlocked parts, NO 60s timer, does not consume locker visit.
 *   - GEAR_LOCKER: 1 visit per turn, <= 60s visible countdown, auto-returns to STAGE_MAP on expiry.
 */

import { renderPaperDollSvg } from "./paper_doll_svg.js";
import { renderSecretBase } from "./secret_base.js";

function esc(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

const LAYER_TABS = [
  { id: "all", label: "全部", icon: "✨" },
  { id: "pet_companion", label: "小動物夥伴", icon: "🐾" },
  { id: "scene_bg", label: "夢幻背景", icon: "🌈" },
  { id: "headgear", label: "帽飾", icon: "🎀" },
  { id: "eyewear", label: "眼鏡", icon: "👓" },
  { id: "uniform_body", label: "隊服", icon: "👕" },
  { id: "cape_back", label: "披風翅膀", icon: "🦋" },
  { id: "hand_prop", label: "手持小物", icon: "🪄" },
  { id: "chest_badge", label: "徽章", icon: "⭐" },
  { id: "vehicle_frame", label: "載具", icon: "🚀" },
];

const LAYER_LABELS = {
  pet_companion: "小動物夥伴",
  scene_bg: "夢幻背景",
  headgear: "帽飾",
  eyewear: "眼鏡",
  uniform_body: "隊服",
  cape_back: "披風翅膀",
  hand_prop: "手持小物",
  chest_badge: "徽章",
  vehicle_frame: "載具",
};

function getUnlockHintText(part, rewardsCopy = {}) {
  const hints = rewardsCopy?.unlock_hints || {};
  if (part.unlock_source === "star_milestone") {
    const cost = Number(part.star_cost || 0);
    if (cost > 0) {
      return `累積 ${cost} 顆星解鎖`;
    }
    return hints.star_milestone?.text_zh || "累積星星解鎖";
  }
  if (part.unlock_source === "daily_gift") {
    return hints.daily_gift?.text_zh || "完成今日禮盒解鎖";
  }
  return hints.stage?.text_zh || "過關解鎖";
}

export function renderGearLocker(
  containerEl,
  {
    mode = "GEAR_LOCKER", // "REWARD_EQUIP" | "GEAR_LOCKER"
    profile = {},
    worldManifest = {},
    newlyUnlockedParts = [],
    lockerRemainingSec = 60,
    totalStars = 0,
    activeModeTab = "outfit", // "outfit" | "secret_base"
    activeLayerFilter = "all",
    animateEquipLayer = null,
    outfits = [],
    selectedOutfitSlot = 1,
    secretBase = null,
    rewardDaysCompleted = 0,
    selectedSecretBaseSlot = 0,
    onModeTabChange = null,
    onLayerFilterChange = null,
    onEquipChange = null,
    onPartnerChange = null,
    onApplyOutfit = null,
    onSaveOutfit = null,
    onSelectSecretBaseSlot = null,
    onSecretBaseChange = null,
    onPlaySfx = null,
    onDone = null,
  } = {}
) {
  if (!containerEl) return;

  const isLocker = mode === "GEAR_LOCKER";
  if (isLocker && activeModeTab === "secret_base") {
    renderSecretBase(containerEl, {
      profile,
      worldManifest,
      secretBase: secretBase || { scene_bg_part_id: null, placed_items: [] },
      rewardDaysCompleted,
      lockerRemainingSec,
      selectedSlotIndex: selectedSecretBaseSlot,
      onSelectSlot: onSelectSecretBaseSlot,
      onSecretBaseChange,
      onModeTabChange,
      onPlaySfx,
      onDone,
    });
    return;
  }

  const avatarParts = worldManifest.avatar_parts || {};
  const characters = worldManifest.characters || {};
  const rewardsCopy = worldManifest.rewards_copy || {};
  const characterList = Object.values(characters);
  const currentPartnerId = profile.partner_id || "patrol_blue";
  const unlockedSet = new Set(profile.unlocked_parts || []);
  for (const p of newlyUnlockedParts || []) {
    unlockedSet.add(p);
  }
  const equipped = { ...(profile.equipped_parts || {}) };
  const newSet = new Set(newlyUnlockedParts || []);
  const currentFilter = LAYER_TABS.some((t) => t.id === activeLayerFilter)
    ? activeLayerFilter
    : "all";

  const allParts = Object.values(avatarParts).filter((spec) =>
    currentFilter === "all" ? true : spec.layer === currentFilter
  );

  // Sort: newly unlocked -> currently equipped -> unlocked -> locked silhouettes
  allParts.sort((a, b) => {
    const aUnlocked = unlockedSet.has(a.part_id);
    const bUnlocked = unlockedSet.has(b.part_id);
    if (aUnlocked !== bUnlocked) return aUnlocked ? -1 : 1;

    const aNew = newSet.has(a.part_id);
    const bNew = newSet.has(b.part_id);
    if (aNew !== bNew) return aNew ? -1 : 1;

    const aEq = equipped[a.layer] === a.part_id;
    const bEq = equipped[b.layer] === b.part_id;
    if (aEq !== bEq) return aEq ? -1 : 1;

    if (!aUnlocked && !bUnlocked) {
      const aStar = a.unlock_source === "star_milestone" ? Number(a.star_cost || 999) : 1000;
      const bStar = b.unlock_source === "star_milestone" ? Number(b.star_cost || 999) : 1000;
      if (aStar !== bStar) return aStar - bStar;
    }
    return String(a.part_id).localeCompare(String(b.part_id));
  });

  const unlockedCount = Object.values(avatarParts).filter((p) => unlockedSet.has(p.part_id)).length;
  const totalCount = Object.values(avatarParts).length;
  const shaSuffix = worldManifest.world_assets_sha8
    ? `?v=${encodeURIComponent(worldManifest.world_assets_sha8)}`
    : "";
  const outfitsBySlot = new Map();
  for (const o of outfits || []) {
    if (o && Number.isInteger(o.slot_index)) {
      outfitsBySlot.set(o.slot_index, o);
    }
  }
  const activeOutfitSlot = [1, 2, 3].includes(Number(selectedOutfitSlot))
    ? Number(selectedOutfitSlot)
    : 1;

  containerEl.innerHTML = `
    <section class="mq-card mq-locker-card" data-testid="${isLocker ? "gear-locker-view" : "reward-equip-view"}">
      <div class="mq-row" style="justify-content:space-between;margin-bottom:14px;">
        <div>
          <div class="mq-row" style="gap:8px;">
            ${
              isLocker
                ? `
              <div class="mq-mode-tabs" role="tablist" aria-label="裝備櫃與秘密基地切換">
                <button
                  type="button"
                  role="tab"
                  aria-selected="true"
                  class="mq-btn mq-btn-blue mq-mode-tab"
                  data-mode-tab="outfit"
                  data-testid="locker-tab-outfit"
                >
                  換裝穿搭
                </button>
                <button
                  type="button"
                  role="tab"
                  aria-selected="false"
                  class="mq-btn mq-btn-secondary mq-mode-tab"
                  data-mode-tab="secret_base"
                  data-testid="locker-tab-secret-base"
                >
                  我的秘密基地
                </button>
              </div>
            `
                : `<span class="mq-pill">過關獎勵！立刻試穿新裝備</span>`
            }
            <span class="mq-pill" style="background:#FFFDF7;">已收集 ${unlockedCount} / ${totalCount}</span>
            <span class="mq-pill" style="background:#FFFDF7;">累積 ★ ${Math.max(0, Number(totalStars) || 0)}</span>
          </div>
          <h2 style="margin:8px 0 0;">${esc(profile.display_name || "隊長")} 的紙娃娃造型</h2>
        </div>
        <div class="mq-row">
          ${
            isLocker
              ? `<div class="mq-pill mq-timer-pill" data-testid="locker-countdown">裝備時間：${Math.max(0, Math.round(lockerRemainingSec))} 秒</div>`
              : ""
          }
          <button type="button" id="btn-locker-done" class="mq-btn mq-btn-green" data-testid="btn-locker-done">
            ${isLocker ? "收好裝備，出發！" : "收好裝備，繼續冒險！"}
          </button>
        </div>
      </div>

      <div class="mq-locker-layout">
        <div class="mq-doll-stage">
          <div class="mq-doll-showcase-label">
            <span>✨ ${esc(profile.display_name || "隊長")} 的造型舞台</span>
          </div>
          <div id="locker-doll-canvas"></div>
          <div style="font-size:0.95rem;color:var(--ink-muted);font-weight:700;text-align:center;">
            點選右邊已解鎖的貼紙卡片，即可穿戴或卸下！
          </div>
          ${
            isLocker
              ? `
            <div class="mq-favorites-bar" data-testid="favorites-outfits-bar">
              <div class="mq-favorites-title">♡ 我的最愛穿搭</div>
              <div class="mq-favorites-row">
                ${[1, 2, 3]
                  .map((slotIdx) => {
                    const saved = outfitsBySlot.get(slotIdx);
                    const isSel = activeOutfitSlot === slotIdx;
                    return `
                      <button
                        type="button"
                        class="mq-btn ${isSel ? "mq-btn-blue" : "mq-btn-secondary"} mq-fav-slot-btn"
                        data-outfit-slot="${slotIdx}"
                        data-saved="${saved ? "true" : "false"}"
                        data-testid="outfit-slot-${slotIdx}"
                      >
                        ${saved ? "★ " : ""}穿搭 ${slotIdx}
                      </button>
                    `;
                  })
                  .join("")}
                <button
                  type="button"
                  id="btn-save-outfit"
                  class="mq-btn mq-btn-gold mq-fav-save-btn"
                  data-testid="btn-save-outfit"
                >
                  存成最愛
                </button>
              </div>
            </div>
          `
              : ""
          }
        </div>

        <div class="mq-locker-catalog-col">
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
                    ).replace(/^\/+/, "")}${shaSuffix}`;
                    return `
                    <button
                      type="button"
                      class="mq-btn mq-btn-secondary mq-partner-btn"
                      data-partner-id="${esc(cid)}"
                      data-selected="${isSel ? "true" : "false"}"
                      data-testid="partner-btn-${esc(cid)}"
                    >
                      <img src="${esc(cUrl)}" alt="${esc(charSpec.display_name || cid)}" width="44" height="44" />
                      <span style="font-size:0.95rem;font-weight:800;">${esc(charSpec.display_name || cid)}</span>
                    </button>
                  `;
                  })
                  .join("")}
              </div>
            </div>
          `
              : ""
          }

          <div class="mq-layer-tabs" role="tablist" aria-label="裝備分類分頁" data-testid="locker-layer-tabs">
            ${LAYER_TABS.map((tab) => {
              const isSelected = tab.id === currentFilter;
              return `
                <button
                  type="button"
                  role="tab"
                  aria-selected="${isSelected ? "true" : "false"}"
                  class="mq-btn mq-layer-tab ${isSelected ? "mq-btn-blue mq-layer-tab-active" : "mq-btn-secondary"}"
                  data-layer-tab="${esc(tab.id)}"
                  data-testid="layer-tab-${esc(tab.id)}"
                >
                  <span>${esc(tab.icon)}</span>
                  <span>${esc(tab.label)}</span>
                </button>
              `;
            }).join("")}
          </div>

          ${
            allParts.length === 0
              ? `<div class="mq-card" style="text-align:center;">這個分類還沒有裝備喔，看看其他分類吧！</div>`
              : `
            <div class="mq-sticker-grid" data-testid="locker-parts-grid">
              ${allParts
                .map((part) => {
                  const isUnlocked = unlockedSet.has(part.part_id);
                  const isEq = isUnlocked && equipped[part.layer] === part.part_id;
                  const isNew = isUnlocked && newSet.has(part.part_id);
                  const imgUrl = `/world-assets/${String(part.asset_path).replace(/^\/+/, "")}${shaSuffix}`;
                  const hintText = getUnlockHintText(part, rewardsCopy);

                  if (!isUnlocked) {
                    return `
                      <button
                        type="button"
                        class="mq-btn mq-btn-secondary mq-part-btn mq-part-locked"
                        data-part-id="${esc(part.part_id)}"
                        data-layer="${esc(part.layer)}"
                        data-locked="true"
                        data-testid="part-btn-${esc(part.part_id)}"
                        disabled
                      >
                        <span class="mq-part-badge mq-part-badge-locked">未解鎖</span>
                        <div class="mq-part-thumb mq-thumb-${esc(part.layer)}">
                          <img class="mq-part-silhouette" src="${esc(imgUrl)}" alt="${esc(part.name_zh)}" width="72" height="72" loading="lazy" />
                        </div>
                        <div class="mq-part-name">${esc(part.name_zh)}</div>
                        <div class="mq-part-hint">${esc(hintText)}</div>
                      </button>
                    `;
                  }

                  return `
                    <button
                      type="button"
                      class="mq-btn mq-btn-secondary mq-part-btn"
                      data-part-id="${esc(part.part_id)}"
                      data-layer="${esc(part.layer)}"
                      data-equipped="${isEq ? "true" : "false"}"
                      data-locked="false"
                      data-testid="part-btn-${esc(part.part_id)}"
                    >
                      ${
                        isEq
                          ? `<span class="mq-part-badge mq-part-badge-equipped">穿戴中</span>`
                          : isNew
                          ? `<span class="mq-part-badge mq-part-badge-new">新獲得</span>`
                          : ""
                      }
                      <div class="mq-part-thumb mq-thumb-${esc(part.layer)}">
                        <img src="${esc(imgUrl)}" alt="${esc(part.name_zh)}" width="72" height="72" loading="lazy" />
                      </div>
                      <div class="mq-part-name">${esc(part.name_zh)}</div>
                      <div class="mq-part-layer-sub">${esc(LAYER_LABELS[part.layer] || part.layer)}</div>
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
    size: 280,
    animateEquipLayer,
    showIdle: true,
  });

  containerEl.querySelectorAll("[data-layer-tab]").forEach((tabBtn) => {
    tabBtn.addEventListener("pointerup", () => {
      const nextLayer = tabBtn.dataset.layerTab;
      if (!nextLayer || nextLayer === currentFilter) return;
      onPlaySfx?.("sfx_click");
      onLayerFilterChange?.(nextLayer);
    });
  });

  containerEl.querySelectorAll(".mq-partner-btn").forEach((btn) => {
    btn.addEventListener("pointerup", () => {
      const nextPartnerId = btn.dataset.partnerId;
      if (!nextPartnerId || nextPartnerId === currentPartnerId) return;
      onPlaySfx?.("sfx_equip_pop");
      onPartnerChange?.(nextPartnerId);
    });
  });

  containerEl.querySelectorAll('.mq-part-btn[data-locked="false"]').forEach((btn) => {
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
      onPlaySfx?.("sfx_equip_pop");
      onEquipChange?.(nextEquipped, isLocker ? "gear_locker" : "reward_equip", layer);
    });
  });

  containerEl.querySelectorAll("[data-mode-tab]").forEach((btn) => {
    btn.addEventListener("pointerup", () => {
      const nextMode = btn.dataset.modeTab;
      if (!nextMode || nextMode === "outfit") return;
      onPlaySfx?.("sfx_click");
      onModeTabChange?.(nextMode);
    });
  });

  containerEl.querySelectorAll("[data-outfit-slot]").forEach((btn) => {
    btn.addEventListener("pointerup", () => {
      const slotIdx = Number(btn.dataset.outfitSlot);
      if (![1, 2, 3].includes(slotIdx)) return;
      onPlaySfx?.("sfx_equip_pop");
      onApplyOutfit?.(slotIdx);
    });
  });

  containerEl.querySelector("#btn-save-outfit")?.addEventListener("pointerup", () => {
    onPlaySfx?.("sfx_gift_open");
    onSaveOutfit?.(activeOutfitSlot);
  });

  containerEl.querySelector("#btn-locker-done")?.addEventListener("pointerup", () => {
    onPlaySfx?.("sfx_click");
    onDone?.();
  });
}
