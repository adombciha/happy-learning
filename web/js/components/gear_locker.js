/**
 * Meow Quest V2 — Tabbed Storybook Gear Locker & Silhouette Collection Album
 *
 * Distinction:
 *   - REWARD_EQUIP: 1-tap instant equip of newly unlocked parts, NO 60s timer, does not consume locker visit.
 *   - GEAR_LOCKER: 1 visit per turn, <= 60s visible countdown, auto-returns to STAGE_MAP on expiry.
 */

import { worldAssetUrl } from "../asset_urls.js";
import { pickLocalized, t } from "../i18n.js";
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
  { id: "all", icon: "✨" },
  { id: "pet_companion", icon: "🐾" },
  { id: "scene_bg", icon: "🌈" },
  { id: "headgear", icon: "🎀" },
  { id: "eyewear", icon: "👓" },
  { id: "uniform_body", icon: "👕" },
  { id: "cape_back", icon: "🦋" },
  { id: "hand_prop", icon: "🪄" },
  { id: "chest_badge", icon: "⭐" },
  { id: "vehicle_frame", icon: "🚀" },
];

function getUnlockHintText(part, rewardsCopy = {}) {
  const hints = rewardsCopy?.unlock_hints || {};
  if (part.unlock_source === "star_milestone") {
    const cost = Number(part.star_cost || 0);
    if (cost > 0) {
      return t("gear_locker.unlock_star_cost", { cost });
    }
    return pickLocalized(hints.star_milestone, "text") || t("gear_locker.unlock_hints.star_milestone");
  }
  if (part.unlock_source === "daily_gift") {
    return pickLocalized(hints.daily_gift, "text") || t("gear_locker.unlock_hints.daily_gift");
  }
  return pickLocalized(hints.stage, "text") || t("gear_locker.unlock_hints.stage");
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
  const currentFilter = LAYER_TABS.some((tTab) => tTab.id === activeLayerFilter)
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
  const sha8 = worldManifest.world_assets_sha8 || "";
  const outfitsBySlot = new Map();
  for (const o of outfits || []) {
    if (o && Number.isInteger(o.slot_index)) {
      outfitsBySlot.set(o.slot_index, o);
    }
  }
  const activeOutfitSlot = [1, 2, 3].includes(Number(selectedOutfitSlot))
    ? Number(selectedOutfitSlot)
    : 1;
  const displayName = profile.display_name || t("common.default_captain_label");

  containerEl.innerHTML = `
    <section class="mq-card mq-locker-card" data-testid="${isLocker ? "gear-locker-view" : "reward-equip-view"}">
      <div class="mq-row" style="justify-content:space-between;margin-bottom:14px;">
        <div>
          <div class="mq-row" style="gap:8px;">
            ${
              isLocker
                ? `
              <div class="mq-mode-tabs" role="tablist" aria-label="${esc(t("gear_locker.tablist_label"))}">
                <button
                  type="button"
                  role="tab"
                  aria-selected="true"
                  class="mq-btn mq-btn-blue mq-mode-tab"
                  data-mode-tab="outfit"
                  data-testid="locker-tab-outfit"
                >
                  ${esc(t("gear_locker.outfit_tab"))}
                </button>
                <button
                  type="button"
                  role="tab"
                  aria-selected="false"
                  class="mq-btn mq-btn-secondary mq-mode-tab"
                  data-mode-tab="secret_base"
                  data-testid="locker-tab-secret-base"
                >
                  ${esc(t("gear_locker.secret_base_tab"))}
                </button>
              </div>
            `
                : `<span class="mq-pill">${esc(t("gear_locker.reward_pill"))}</span>`
            }
            <span class="mq-pill" style="background:#FFFDF7;">${esc(t("gear_locker.collected_count", { unlocked: unlockedCount, total: totalCount }))}</span>
            <span class="mq-pill" style="background:#FFFDF7;">${esc(t("gear_locker.stars_count", { stars: Math.max(0, Number(totalStars) || 0) }))}</span>
          </div>
          <h2 style="margin:8px 0 0;">${esc(t("gear_locker.title", { name: displayName }))}</h2>
        </div>
        <div class="mq-row">
          ${
            isLocker
              ? `<div class="mq-pill mq-timer-pill" data-testid="locker-countdown">${esc(t("gear_locker.timer", { sec: Math.max(0, Math.round(lockerRemainingSec)) }))}</div>`
              : ""
          }
          <button type="button" id="btn-locker-done" class="mq-btn mq-btn-green" data-testid="btn-locker-done">
            ${esc(isLocker ? t("gear_locker.done_locker") : t("gear_locker.done_reward"))}
          </button>
        </div>
      </div>

      <div class="mq-locker-layout">
        <div class="mq-doll-stage">
          <div class="mq-doll-showcase-label">
            <span>${esc(t("gear_locker.stage_label", { name: displayName }))}</span>
          </div>
          <div id="locker-doll-canvas"></div>
          <div style="font-size:0.95rem;color:var(--ink-muted);font-weight:700;text-align:center;">
            ${esc(t("gear_locker.stage_hint"))}
          </div>
          ${
            isLocker
              ? `
            <div class="mq-favorites-bar" data-testid="favorites-outfits-bar">
              <div class="mq-favorites-title">${esc(t("gear_locker.favorites_title"))}</div>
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
                        ${saved ? "★ " : ""}${esc(t("gear_locker.outfit_slot", { slot: slotIdx }))}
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
                  ${esc(t("gear_locker.save_outfit_btn"))}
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
              <div style="font-weight:800;font-size:0.95rem;margin-bottom:8px;">${esc(t("gear_locker.partner_picker_title"))}</div>
              <div class="mq-partner-grid">
                ${characterList
                  .map((charSpec) => {
                    const cid = charSpec.character_id;
                    const isSel = cid === currentPartnerId;
                    const cUrl = worldAssetUrl(
                      charSpec.asset_path || `characters/${cid}.svg`,
                      sha8
                    );
                    const cName = pickLocalized(charSpec, "display_name") || cid;
                    return `
                    <button
                      type="button"
                      class="mq-btn mq-btn-secondary mq-partner-btn"
                      data-partner-id="${esc(cid)}"
                      data-selected="${isSel ? "true" : "false"}"
                      data-testid="partner-btn-${esc(cid)}"
                    >
                      <img src="${esc(cUrl)}" alt="${esc(cName)}" width="44" height="44" />
                      <span style="font-size:0.95rem;font-weight:800;">${esc(cName)}</span>
                    </button>
                  `;
                  })
                  .join("")}
              </div>
            </div>
          `
              : ""
          }

          <div class="mq-layer-tabs" role="tablist" aria-label="${esc(t("gear_locker.layer_tabs_label"))}" data-testid="locker-layer-tabs">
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
                  <span>${esc(t(`gear_locker.layers.${tab.id}`))}</span>
                </button>
              `;
            }).join("")}
          </div>

          ${
            allParts.length === 0
              ? `<div class="mq-card" style="text-align:center;">${esc(t("gear_locker.empty_filter"))}</div>`
              : `
            <div class="mq-sticker-grid" data-testid="locker-parts-grid">
              ${allParts
                .map((part) => {
                  const isUnlocked = unlockedSet.has(part.part_id);
                  const isEq = isUnlocked && equipped[part.layer] === part.part_id;
                  const isNew = isUnlocked && newSet.has(part.part_id);
                  const imgUrl = worldAssetUrl(part.asset_path, sha8);
                  const hintText = getUnlockHintText(part, rewardsCopy);
                  const partName = pickLocalized(part, "name") || part.part_id;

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
                        <span class="mq-part-badge mq-part-badge-locked">${esc(t("gear_locker.badge_locked"))}</span>
                        <div class="mq-part-thumb mq-thumb-${esc(part.layer)}">
                          <img class="mq-part-silhouette" src="${esc(imgUrl)}" alt="${esc(partName)}" width="72" height="72" loading="lazy" />
                        </div>
                        <div class="mq-part-name">${esc(partName)}</div>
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
                          ? `<span class="mq-part-badge mq-part-badge-equipped">${esc(t("gear_locker.badge_equipped"))}</span>`
                          : isNew
                          ? `<span class="mq-part-badge mq-part-badge-new">${esc(t("gear_locker.badge_new"))}</span>`
                          : ""
                      }
                      <div class="mq-part-thumb mq-thumb-${esc(part.layer)}">
                        <img src="${esc(imgUrl)}" alt="${esc(partName)}" width="72" height="72" loading="lazy" />
                      </div>
                      <div class="mq-part-name">${esc(partName)}</div>
                      <div class="mq-part-layer-sub">${esc(t(`gear_locker.layers.${part.layer}`))}</div>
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
