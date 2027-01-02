/**
 * Meow Quest V2.1 — My Secret Base 5-Slot Photo Scene & Offline PNG Photo Card Exporter
 *
 * Pure-tap 5-slot arrangement (pet_companion, hand_prop, chest_badge) around the
 * child's live dressed 10-layer paper doll, with monotonic day-visit flourishes
 * and zero-network same-origin <canvas> PNG export.
 */

import { worldAssetUrl } from "../asset_urls.js";
import { pickLocalized, t } from "../i18n.js";
import { renderPaperDollSvg } from "./paper_doll_svg.js";

export const SECRET_BASE_ALLOWED_LAYERS = Object.freeze([
  "pet_companion",
  "hand_prop",
  "chest_badge",
]);

const SNAP_SLOT_COORDS = Object.freeze([
  { index: 0, cx: 195, cy: 205, leftPct: 15.2, topPct: 25.6 },
  { index: 1, cx: 245, cy: 565, leftPct: 19.1, topPct: 70.6 },
  { index: 2, cx: 1085, cy: 205, leftPct: 84.8, topPct: 25.6 },
  { index: 3, cx: 1035, cy: 565, leftPct: 80.9, topPct: 70.6 },
  { index: 4, cx: 1125, cy: 385, leftPct: 87.9, topPct: 48.1 },
]);

function esc(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function buildDefaultMeadowSvg() {
  return `
    <g data-role="default-treehouse-meadow">
      <defs>
        <linearGradient id="mq-sb-sky" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stop-color="#D5ECFF" />
          <stop offset="65%" stop-color="#EBF6FF" />
          <stop offset="100%" stop-color="#FFF9EE" />
        </linearGradient>
      </defs>
      <rect x="0" y="0" width="1280" height="800" fill="url(#mq-sb-sky)" />
      <!-- Pastel rainbow arc -->
      <path d="M160 520 A480 390 0 0 1 1120 520" fill="none" stroke="#F47C98" stroke-width="26" stroke-linecap="round" opacity="0.28" />
      <path d="M188 520 A452 362 0 0 1 1092 520" fill="none" stroke="#F7C948" stroke-width="26" stroke-linecap="round" opacity="0.28" />
      <path d="M216 520 A424 334 0 0 1 1064 520" fill="none" stroke="#58B970" stroke-width="26" stroke-linecap="round" opacity="0.24" />
      <!-- Soft clouds -->
      <g fill="#FFFFFF" opacity="0.88">
        <ellipse cx="260" cy="135" rx="76" ry="34" />
        <ellipse cx="305" cy="120" rx="52" ry="28" />
        <ellipse cx="990" cy="125" rx="80" ry="32" />
        <ellipse cx="945" cy="112" rx="48" ry="26" />
      </g>
      <!-- Cozy treehouse canopy & trunk framing -->
      <path d="M0 0 L340 0 Q300 130 180 160 Q70 190 0 140 Z" fill="#8CD49B" opacity="0.72" />
      <path d="M1280 0 L940 0 Q980 130 1100 160 Q1210 190 1280 140 Z" fill="#8CD49B" opacity="0.72" />
      <!-- Rolling sunny meadow hills -->
      <path d="M0 575 Q320 500 640 555 Q960 610 1280 530 L1280 800 L0 800 Z" fill="#BCE8C8" />
      <path d="M0 635 Q420 585 820 630 Q1080 658 1280 610 L1280 800 L0 800 Z" fill="#9FDCA9" />
      <!-- Warm wooden stage deck under the paper doll -->
      <ellipse cx="640" cy="616" rx="220" ry="44" fill="#F6DFB8" stroke="#C7A472" stroke-width="6" />
    </g>
  `;
}

function buildMonotonicFlourishesSvg(rewardDaysCompleted = 0) {
  const days = Math.max(0, Number(rewardDaysCompleted) || 0);
  const parts = [];

  if (days >= 1) {
    parts.push(`
      <g data-flourish="bunting">
        <path d="M310 48 Q640 122 970 48" fill="none" stroke="#8A5E36" stroke-width="4" />
        <polygon points="350,60 382,66 362,98" fill="#FF8C42" stroke="#4A3528" stroke-width="3" />
        <polygon points="435,76 467,80 448,112" fill="#F7C948" stroke="#4A3528" stroke-width="3" />
        <polygon points="525,88 557,90 539,122" fill="#F47C98" stroke="#4A3528" stroke-width="3" />
        <polygon points="620,92 652,92 636,124" fill="#4A90E2" stroke="#4A3528" stroke-width="3" />
        <polygon points="715,89 747,87 732,120" fill="#58B970" stroke="#4A3528" stroke-width="3" />
        <polygon points="805,79 837,75 824,108" fill="#F7C948" stroke="#4A3528" stroke-width="3" />
        <polygon points="890,65 922,59 910,92" fill="#F47C98" stroke="#4A3528" stroke-width="3" />
      </g>
    `);
  }

  if (days >= 3) {
    const flowers = [
      { x: 115, y: 690, c: "#F47C98" },
      { x: 172, y: 725, c: "#F7C948" },
      { x: 372, y: 692, c: "#FFFFFF" },
      { x: 912, y: 695, c: "#F47C98" },
      { x: 1110, y: 718, c: "#F7C948" },
      { x: 1175, y: 678, c: "#FFFFFF" },
    ];
    parts.push(`
      <g data-flourish="flowers">
        ${flowers
          .map(
            (f) => `
          <g transform="translate(${f.x} ${f.y})">
            <circle cx="0" cy="-12" r="9" fill="${f.c}" stroke="#4A3528" stroke-width="2.5" />
            <circle cx="11" cy="-3" r="9" fill="${f.c}" stroke="#4A3528" stroke-width="2.5" />
            <circle cx="7" cy="10" r="9" fill="${f.c}" stroke="#4A3528" stroke-width="2.5" />
            <circle cx="-7" cy="10" r="9" fill="${f.c}" stroke="#4A3528" stroke-width="2.5" />
            <circle cx="-11" cy="-3" r="9" fill="${f.c}" stroke="#4A3528" stroke-width="2.5" />
            <circle cx="0" cy="0" r="7" fill="#F7C948" stroke="#4A3528" stroke-width="2.5" />
          </g>
        `
          )
          .join("")}
      </g>
    `);
  }

  if (days >= 5) {
    parts.push(`
      <g data-flourish="balloons">
        <path d="M108 165 Q98 205 112 245" fill="none" stroke="#8A5E36" stroke-width="3" />
        <ellipse cx="108" cy="134" rx="26" ry="32" fill="#F47C98" stroke="#4A3528" stroke-width="3.5" />
        <path d="M148 182 Q142 222 152 258" fill="none" stroke="#8A5E36" stroke-width="3" />
        <ellipse cx="148" cy="152" rx="24" ry="30" fill="#F7C948" stroke="#4A3528" stroke-width="3.5" />
        <path d="M1174 172 Q1182 212 1170 250" fill="none" stroke="#8A5E36" stroke-width="3" />
        <ellipse cx="1174" cy="142" rx="25" ry="31" fill="#4A90E2" stroke="#4A3528" stroke-width="3.5" />
      </g>
    `);
  }

  if (days >= 7) {
    const fireflies = [
      [355, 290],
      [410, 175],
      [885, 195],
      [940, 310],
      [510, 140],
      [775, 145],
    ];
    parts.push(`
      <g data-flourish="fireflies">
        ${fireflies
          .map(
            ([x, y]) => `
          <g transform="translate(${x} ${y})">
            <circle cx="0" cy="0" r="14" fill="#FDE047" opacity="0.35" />
            <path d="M0 -11 L3 -3 L11 0 L3 3 L0 11 L-3 3 L-11 0 L-3 -3 Z" fill="#FFFDF7" stroke="#C9981B" stroke-width="2" />
          </g>
        `
          )
          .join("")}
      </g>
    `);
  }

  return parts.join("");
}

function buildSceneSvgElement(
  hostEl,
  {
    profile = {},
    worldManifest = {},
    secretBase = {},
    rewardDaysCompleted = 0,
    includeCaption = true,
    showEmptySlotsInSvg = false,
  } = {}
) {
  const avatarParts = worldManifest.avatar_parts || {};
  const characters = worldManifest.characters || {};
  const sha8 = worldManifest.world_assets_sha8 || "";

  const sceneBgId = secretBase?.scene_bg_part_id || null;
  const sceneBgSpec = sceneBgId ? avatarParts[sceneBgId] : null;
  const sceneBgUrl = sceneBgSpec?.asset_path ? worldAssetUrl(sceneBgSpec.asset_path, sha8) : "";

  const placedBySlot = new Map();
  for (const item of secretBase?.placed_items || []) {
    if (item && Number.isInteger(item.slot_index)) {
      placedBySlot.set(item.slot_index, item.part_id);
    }
  }

  // Render the child's live 10-layer paper doll into an offscreen container to extract its SVG inner markup
  const tempDollHost = document.createElement("div");
  const dollSvg = renderPaperDollSvg(tempDollHost, {
    profile,
    equippedParts: profile.equipped_parts || {},
    avatarPartsCatalog: avatarParts,
    charactersCatalog: characters,
    worldSha8: sha8,
    size: 430,
    showIdle: false,
  });

  const dollInner = dollSvg ? dollSvg.innerHTML : "";
  const dollAttrs = dollSvg
    ? `data-avatar-fallback="${esc(dollSvg.getAttribute("data-avatar-fallback") || "true")}" data-partner-id="${esc(dollSvg.getAttribute("data-partner-id") || "patrol_blue")}"`
    : "";

  const slotMedallionsSvg = SNAP_SLOT_COORDS.map((slot) => {
    const partId = placedBySlot.get(slot.index);
    const spec = partId ? avatarParts[partId] : null;
    if (!spec) {
      if (!showEmptySlotsInSvg) return "";
      return `
        <g data-sb-slot="${slot.index}" transform="translate(${slot.cx} ${slot.cy})">
          <circle cx="0" cy="0" r="64" fill="#FFF9EE" fill-opacity="0.72" stroke="#C7A472" stroke-width="4" stroke-dasharray="8 6" />
        </g>
      `;
    }
    const imgUrl = worldAssetUrl(spec.asset_path, sha8);
    return `
      <g data-sb-slot="${slot.index}" data-part-id="${esc(partId)}" transform="translate(${slot.cx} ${slot.cy})">
        <circle cx="0" cy="4" r="70" fill="#C7A472" opacity="0.45" />
        <circle cx="0" cy="0" r="68" fill="#FFFDF7" stroke="#E3C9A2" stroke-width="6" />
        <image href="${esc(imgUrl)}" x="-54" y="-54" width="108" height="108" preserveAspectRatio="xMidYMid meet" />
      </g>
    `;
  }).join("");

  const displayName = profile.display_name || t("common.default_captain_label");
  const captionSvg = includeCaption
    ? `
      <g data-role="sb-caption">
        <rect x="440" y="722" width="400" height="52" rx="26" fill="#FFF9EE" stroke="#E3C9A2" stroke-width="4" />
        <text x="640" y="756" text-anchor="middle" font-family="Noto Sans TC, PingFang TC, Microsoft JhengHei, sans-serif" font-size="26" font-weight="800" fill="#3A2C22">
          ${esc(t("secret_base.caption", { name: displayName }))}
        </text>
      </g>
    `
    : "";

  hostEl.innerHTML = `
    <svg
      xmlns="http://www.w3.org/2000/svg"
      xmlns:xlink="http://www.w3.org/1999/xlink"
      class="mq-secret-base-svg"
      viewBox="0 0 1280 800"
      role="img"
      aria-label="${esc(t("secret_base.aria_label", { name: displayName }))}"
    >
      <defs>
        <clipPath id="mq-sb-stage-clip">
          <rect x="0" y="0" width="1280" height="800" rx="28" />
        </clipPath>
      </defs>
      <g clip-path="url(#mq-sb-stage-clip)">
        ${
          sceneBgUrl
            ? `<rect x="0" y="0" width="1280" height="800" fill="#FFF9EE" /><image href="${esc(sceneBgUrl)}" x="0" y="0" width="1280" height="800" preserveAspectRatio="xMidYMid slice" />`
            : buildDefaultMeadowSvg()
        }
        ${buildMonotonicFlourishesSvg(rewardDaysCompleted)}
        ${slotMedallionsSvg}
        <svg x="425" y="155" width="430" height="430" viewBox="0 0 512 512" class="mq-sb-center-doll" ${dollAttrs}>
          ${dollInner}
        </svg>
        ${captionSvg}
      </g>
    </svg>
  `;

  const svgRoot = hostEl.querySelector("svg.mq-secret-base-svg");
  const nestedDoll = svgRoot?.querySelector("svg.mq-sb-center-doll");
  if (nestedDoll) {
    const faceLayer = nestedDoll.querySelector('g[data-layer="face_portrait"]');
    const photoEl = nestedDoll.querySelector('image[data-role="avatar-photo"]');
    const customShellEl = nestedDoll.querySelector('g[data-role="custom-photo-shell"]');
    const fallbackGroup = nestedDoll.querySelector('g[data-role="default-cat-fallback"]');
    if (photoEl && fallbackGroup) {
      photoEl.addEventListener("error", () => {
        if (customShellEl) customShellEl.style.display = "none";
        photoEl.style.display = "none";
        fallbackGroup.style.display = "";
        nestedDoll.setAttribute("data-avatar-fallback", "true");
        faceLayer?.setAttribute("data-face-mode", "default_partner");
      });
    }
    const partnerImgEl = nestedDoll.querySelector('image[data-role="partner-cat-svg"]');
    const inlineFallbackEl = nestedDoll.querySelector('g[data-role="inline-cat-fallback"]');
    if (partnerImgEl) {
      partnerImgEl.addEventListener("load", () => {
        if (inlineFallbackEl) inlineFallbackEl.style.display = "none";
      });
      partnerImgEl.addEventListener("error", () => {
        partnerImgEl.style.display = "none";
        if (inlineFallbackEl) inlineFallbackEl.style.display = "";
      });
    }
  }
  return svgRoot;
}

function blobToDataUrl(blob) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result || ""));
    reader.onerror = () => reject(reader.error || new Error("FileReader failed"));
    reader.readAsDataURL(blob);
  });
}

/**
 * Render an SVG scene onto a 1280x800 offscreen <canvas> with same-origin
 * image inlining (no canvas taint) and trigger a local PNG download.
 */
export async function exportSecretBasePhotoCard({
  svgRootEl,
  filename = "meow-quest-secret-base.png",
} = {}) {
  if (!svgRootEl) return false;

  const clone = svgRootEl.cloneNode(true);
  clone.setAttribute("xmlns", "http://www.w3.org/2000/svg");
  clone.setAttribute("xmlns:xlink", "http://www.w3.org/1999/xlink");
  clone.setAttribute("width", "1280");
  clone.setAttribute("height", "800");

  clone.querySelectorAll(".mq-doll-idle, .mq-doll-bounce, .mq-pet-bob").forEach((el) => {
    el.classList.remove("mq-doll-idle", "mq-doll-bounce", "mq-pet-bob");
  });

  const images = [...clone.querySelectorAll("image")];
  await Promise.all(
    images.map(async (imgEl) => {
      const href =
        imgEl.getAttribute("href") ||
        imgEl.getAttributeNS("http://www.w3.org/1999/xlink", "href");
      if (!href || href.startsWith("data:")) return;

      const isAvatarPhoto = imgEl.getAttribute("data-role") === "avatar-photo";
      const isPartnerCatSvg = imgEl.getAttribute("data-role") === "partner-cat-svg";
      const fallbackToPartner = () => {
        const dollRoot =
          imgEl.closest("svg.mq-sb-center-doll") ||
          imgEl.closest("svg.mq-paper-doll-svg") ||
          clone;
        if (isPartnerCatSvg) {
          imgEl.remove();
          const inlineFb = dollRoot.querySelector('g[data-role="inline-cat-fallback"]');
          if (inlineFb) inlineFb.style.display = "";
          return;
        }
        if (!isAvatarPhoto) {
          imgEl.remove();
          return;
        }
        const customShell = dollRoot.querySelector('g[data-role="custom-photo-shell"]');
        const fallbackGroup = dollRoot.querySelector('g[data-role="default-cat-fallback"]');
        const faceLayer = dollRoot.querySelector('g[data-layer="face_portrait"]');
        if (customShell) customShell.style.display = "none";
        imgEl.style.display = "none";
        if (fallbackGroup) fallbackGroup.style.display = "";
        dollRoot.setAttribute("data-avatar-fallback", "true");
        faceLayer?.setAttribute("data-face-mode", "default_partner");
      };

      try {
        const resp = await fetch(href, { credentials: "same-origin" });
        if (!resp.ok) {
          fallbackToPartner();
          return;
        }
        const blob = await resp.blob();
        const dataUrl = await blobToDataUrl(blob);
        imgEl.setAttribute("href", dataUrl);
      } catch (_) {
        fallbackToPartner();
      }
    })
  );

  const serializer = new XMLSerializer();
  const svgXml = serializer.serializeToString(clone);
  const svgBlob = new Blob([svgXml], { type: "image/svg+xml;charset=utf-8" });
  const svgUrl = URL.createObjectURL(svgBlob);

  try {
    const img = new Image();
    img.width = 1280;
    img.height = 800;
    await new Promise((resolve, reject) => {
      img.onload = () => resolve();
      img.onerror = (err) => reject(err);
      img.src = svgUrl;
    });

    const canvas = document.createElement("canvas");
    canvas.width = 1280;
    canvas.height = 800;
    const ctx = canvas.getContext("2d");
    if (!ctx) return false;
    ctx.drawImage(img, 0, 0, 1280, 800);

    const pngBlob = await new Promise((resolve) =>
      canvas.toBlob((b) => resolve(b), "image/png")
    );
    if (!pngBlob) return false;

    const pngUrl = URL.createObjectURL(pngBlob);
    try {
      const a = document.createElement("a");
      a.href = pngUrl;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      a.remove();
    } finally {
      setTimeout(() => URL.revokeObjectURL(pngUrl), 1000);
    }
    return true;
  } finally {
    URL.revokeObjectURL(svgUrl);
  }
}

export function renderSecretBaseMiniPreview(
  containerEl,
  {
    profile = {},
    worldManifest = {},
    secretBase = {},
    rewardDaysCompleted = 0,
  } = {}
) {
  if (!containerEl) return;
  const placedCount = Array.isArray(secretBase?.placed_items)
    ? secretBase.placed_items.length
    : 0;

  containerEl.innerHTML = `
    <div class="mq-sb-mini-card" data-testid="secret-base-mini-preview">
      <div class="mq-sb-mini-svg-wrap" id="sb-mini-svg-host"></div>
      <div class="mq-sb-mini-meta">
        <span style="font-weight:800;font-size:0.95rem;">${esc(t("secret_base.mini_title"))}</span>
        <span class="mq-pill" style="padding:2px 10px;font-size:0.95rem;" data-testid="secret-base-mini-count">
          ${esc(t("secret_base.mini_partners_count", { placed: placedCount }))}
        </span>
      </div>
    </div>
  `;

  const svgHost = containerEl.querySelector("#sb-mini-svg-host");
  if (svgHost) {
    buildSceneSvgElement(svgHost, {
      profile,
      worldManifest,
      secretBase,
      rewardDaysCompleted,
      includeCaption: false,
      showEmptySlotsInSvg: false,
    });
  }
}

export function renderSecretBase(
  containerEl,
  {
    profile = {},
    worldManifest = {},
    secretBase = {},
    rewardDaysCompleted = 0,
    lockerRemainingSec = 60,
    selectedSlotIndex = 0,
    onSelectSlot = null,
    onSecretBaseChange = null,
    onModeTabChange = null,
    onPlaySfx = null,
    onDone = null,
  } = {}
) {
  if (!containerEl) return;

  const avatarParts = worldManifest.avatar_parts || {};
  const unlockedSet = new Set(profile.unlocked_parts || []);
  const sha8 = worldManifest.world_assets_sha8 || "";
  const shaSuffix = sha8 ? `?v=${encodeURIComponent(sha8)}` : "";

  const currentBase = {
    scene_bg_part_id: secretBase?.scene_bg_part_id || null,
    placed_items: Array.isArray(secretBase?.placed_items)
      ? secretBase.placed_items.map((x) => ({ ...x }))
      : [],
  };

  const placedBySlot = new Map();
  const slotByPart = new Map();
  for (const item of currentBase.placed_items) {
    if (item && Number.isInteger(item.slot_index)) {
      placedBySlot.set(item.slot_index, item.part_id);
      slotByPart.set(item.part_id, item.slot_index);
    }
  }

  const activeSlot =
    Number.isInteger(selectedSlotIndex) && selectedSlotIndex >= 0 && selectedSlotIndex <= 4
      ? selectedSlotIndex
      : 0;

  const unlockedSceneBgs = Object.values(avatarParts).filter(
    (p) => p.layer === "scene_bg" && unlockedSet.has(p.part_id)
  );
  const placeableUnlocked = Object.values(avatarParts).filter(
    (p) => SECRET_BASE_ALLOWED_LAYERS.includes(p.layer) && unlockedSet.has(p.part_id)
  );
  const placeableLocked = Object.values(avatarParts).filter(
    (p) => SECRET_BASE_ALLOWED_LAYERS.includes(p.layer) && !unlockedSet.has(p.part_id)
  );

  containerEl.innerHTML = `
    <section class="mq-card mq-locker-card mq-secret-base-view" data-testid="secret-base-view">
      <div class="mq-row" style="justify-content:space-between;margin-bottom:14px;">
        <div class="mq-row" style="gap:16px;">
          <div class="mq-mode-tabs" role="tablist" aria-label="${esc(t("gear_locker.tablist_label"))}">
            <button
              type="button"
              role="tab"
              aria-selected="false"
              class="mq-btn mq-btn-secondary mq-mode-tab"
              data-mode-tab="outfit"
              data-testid="locker-tab-outfit"
            >
              ${esc(t("gear_locker.outfit_tab"))}
            </button>
            <button
              type="button"
              role="tab"
              aria-selected="true"
              class="mq-btn mq-btn-blue mq-mode-tab"
              data-mode-tab="secret_base"
              data-testid="locker-tab-secret-base"
            >
              ${esc(t("gear_locker.secret_base_tab"))}
            </button>
          </div>
          <span class="mq-pill" data-testid="secret-base-days-pill">
            ${esc(t("secret_base.days_pill", { days: Math.max(0, Number(rewardDaysCompleted) || 0) }))}
          </span>
        </div>

        <div class="mq-row">
          <div class="mq-pill mq-timer-pill" data-testid="locker-countdown">
            ${esc(t("gear_locker.timer", { sec: Math.max(0, Math.round(lockerRemainingSec)) }))}
          </div>
          <button
            type="button"
            id="btn-export-photo-card"
            class="mq-btn mq-btn-primary"
            data-testid="btn-export-photo-card"
          >
            ${esc(t("secret_base.export_btn"))}
          </button>
          <button
            type="button"
            id="btn-locker-done"
            class="mq-btn mq-btn-green"
            data-testid="btn-locker-done"
          >
            ${esc(t("secret_base.done_btn"))}
          </button>
        </div>
      </div>

      <div class="mq-secret-base-stage" data-testid="secret-base-stage">
        <div class="mq-secret-base-svg-host" id="secret-base-svg-host"></div>
        ${SNAP_SLOT_COORDS.map((slot) => {
          const partId = placedBySlot.get(slot.index) || null;
          const partSpec = partId ? avatarParts[partId] : null;
          const partName = partSpec ? pickLocalized(partSpec, "name") || partSpec.part_id : "";
          const slotLabel = t(`secret_base.slot_labels.${slot.index}`);
          const isSel = activeSlot === slot.index;
          const slotAria = partSpec
            ? t("secret_base.slot_aria_filled", { label: slotLabel, name: partName })
            : t("secret_base.slot_aria_empty", { label: slotLabel });
          return `
            <div
              class="mq-sb-slot-anchor"
              style="left:${slot.leftPct}%;top:${slot.topPct}%;"
            >
              <button
                type="button"
                class="mq-btn mq-btn-secondary mq-sb-slot-btn ${isSel ? "is-selected" : ""} ${partSpec ? "is-filled" : ""}"
                data-slot-index="${slot.index}"
                data-filled="${partSpec ? "true" : "false"}"
                data-selected="${isSel ? "true" : "false"}"
                data-testid="secret-base-slot-${slot.index}"
                aria-label="${esc(slotAria)}"
              >
                <span class="mq-sb-slot-num">${esc(t("secret_base.slot_num", { num: slot.index + 1 }))}</span>
                ${
                  partSpec
                    ? `<span class="mq-sb-slot-name">${esc(partName)}</span>`
                    : `<span class="mq-sb-slot-empty">${esc(t("secret_base.slot_empty"))}</span>`
                }
              </button>
              ${
                partSpec
                  ? `
                    <button
                      type="button"
                      class="mq-btn mq-btn-secondary mq-sb-clear-btn"
                      data-clear-slot="${slot.index}"
                      data-testid="secret-base-clear-${slot.index}"
                      aria-label="${esc(t("secret_base.clear_slot_aria", { name: partName }))}"
                    >
                      ✕
                    </button>
                  `
                  : ""
              }
            </div>
          `;
        }).join("")}
      </div>

      <div class="mq-secret-base-dock" data-testid="secret-base-dock">
        <div class="mq-sb-bg-row" data-testid="secret-base-bg-picker">
          <span style="font-weight:800;font-size:0.95rem;">${esc(t("secret_base.bg_picker_label"))}</span>
          <button
            type="button"
            class="mq-btn ${!currentBase.scene_bg_part_id ? "mq-btn-blue" : "mq-btn-secondary"} mq-sb-bg-btn"
            data-sb-bg=""
            data-testid="secret-base-bg-default"
          >
            ${esc(t("secret_base.bg_default"))}
          </button>
          ${unlockedSceneBgs
            .map((bg) => {
              const isActiveBg = currentBase.scene_bg_part_id === bg.part_id;
              const bgName = pickLocalized(bg, "name") || bg.part_id;
              return `
                <button
                  type="button"
                  class="mq-btn ${isActiveBg ? "mq-btn-blue" : "mq-btn-secondary"} mq-sb-bg-btn"
                  data-sb-bg="${esc(bg.part_id)}"
                  data-testid="secret-base-bg-${esc(bg.part_id)}"
                >
                  ${esc(bgName)}
                </button>
              `;
            })
            .join("")}
        </div>

        <div>
          <div class="mq-row" style="justify-content:space-between;margin-bottom:10px;">
            <span style="font-weight:800;font-size:0.95rem;">
              ${esc(t("secret_base.dock_instruction", { slot: activeSlot + 1 }))}
            </span>
            <span class="mq-pill" style="font-size:0.95rem;">
              ${esc(t("secret_base.placed_count", { placed: currentBase.placed_items.length }))}
            </span>
          </div>

          <div class="mq-sb-item-dock" data-testid="secret-base-item-dock">
            ${
              placeableUnlocked.length === 0
                ? `<div class="mq-pill">${esc(t("secret_base.empty_dock_hint"))}</div>`
                : placeableUnlocked
                    .map((part) => {
                      const placedIdx = slotByPart.get(part.part_id);
                      const isPlaced = placedIdx !== undefined;
                      const imgUrl = worldAssetUrl(part.asset_path, sha8);
                      const partName = pickLocalized(part, "name") || part.part_id;
                      return `
                        <button
                          type="button"
                          class="mq-btn mq-btn-secondary mq-sb-dock-item ${isPlaced ? "is-placed" : ""}"
                          data-sb-item="${esc(part.part_id)}"
                          data-placed="${isPlaced ? "true" : "false"}"
                          data-testid="secret-base-item-${esc(part.part_id)}"
                        >
                          <div class="mq-part-thumb mq-thumb-${esc(part.layer)}">
                            <img src="${esc(imgUrl)}" alt="${esc(partName)}" width="72" height="72" loading="lazy" />
                          </div>
                          <span style="font-size:0.95rem;font-weight:800;">${esc(partName)}</span>
                          ${
                            isPlaced
                              ? `<span class="mq-pill" style="padding:2px 8px;font-size:0.95rem;">${esc(t("secret_base.slot_placed_label", { num: placedIdx + 1 }))}</span>`
                              : ""
                          }
                        </button>
                      `;
                    })
                    .join("")
            }
            ${placeableLocked
              .slice(0, 4)
              .map(
                (part) => {
                  const partName = pickLocalized(part, "name") || part.part_id;
                  return `
                  <button
                    type="button"
                    class="mq-btn mq-btn-secondary mq-sb-dock-item mq-part-locked"
                    disabled
                    data-locked="true"
                  >
                    <div class="mq-part-thumb mq-thumb-${esc(part.layer)}">
                      <img class="mq-part-silhouette" src="${esc(worldAssetUrl(part.asset_path, sha8))}" alt="${esc(partName)}" width="72" height="72" loading="lazy" />
                    </div>
                    <span style="font-size:0.95rem;font-weight:800;">${esc(partName)}</span>
                    <span style="font-size:0.95rem;color:var(--ink-muted);">${esc(t("secret_base.badge_locked"))}</span>
                  </button>
                `;
                }
              )
              .join("")}
          </div>
        </div>
      </div>
    </section>
  `;

  const svgHost = containerEl.querySelector("#secret-base-svg-host");
  const svgRootEl = buildSceneSvgElement(svgHost, {
    profile,
    worldManifest,
    secretBase: currentBase,
    rewardDaysCompleted,
    includeCaption: true,
    showEmptySlotsInSvg: false,
  });

  containerEl.querySelectorAll("[data-mode-tab]").forEach((btn) => {
    btn.addEventListener("pointerup", () => {
      const nextMode = btn.dataset.modeTab;
      if (!nextMode || nextMode === "secret_base") return;
      onPlaySfx?.("sfx_click");
      onModeTabChange?.(nextMode);
    });
  });

  containerEl.querySelector("#btn-locker-done")?.addEventListener("pointerup", () => {
    onPlaySfx?.("sfx_click");
    onDone?.();
  });

  containerEl.querySelector("#btn-export-photo-card")?.addEventListener("pointerup", async () => {
    onPlaySfx?.("sfx_click");
    const ok = await exportSecretBasePhotoCard({
      svgRootEl,
      filename: `meow-quest-secret-base-${profile.profile_id || "hero"}.png`,
    });
    if (ok) {
      onPlaySfx?.("sfx_gift_open");
    }
  });

  containerEl.querySelectorAll("[data-slot-index]").forEach((btn) => {
    btn.addEventListener("pointerup", () => {
      const idx = Number(btn.dataset.slotIndex);
      if (!Number.isInteger(idx)) return;
      onPlaySfx?.("sfx_click");
      onSelectSlot?.(idx);
    });
  });

  containerEl.querySelectorAll("[data-clear-slot]").forEach((btn) => {
    btn.addEventListener("pointerup", (e) => {
      e.stopPropagation();
      const idx = Number(btn.dataset.clearSlot);
      if (!Number.isInteger(idx)) return;
      onPlaySfx?.("sfx_equip_pop");
      const nextItems = currentBase.placed_items.filter((x) => x.slot_index !== idx);
      onSecretBaseChange?.({
        scene_bg_part_id: currentBase.scene_bg_part_id,
        placed_items: nextItems,
      });
    });
  });

  containerEl.querySelectorAll("[data-sb-bg]").forEach((btn) => {
    btn.addEventListener("pointerup", () => {
      const bgId = btn.dataset.sbBg || null;
      if (bgId === currentBase.scene_bg_part_id) return;
      onPlaySfx?.("sfx_equip_pop");
      onSecretBaseChange?.({
        scene_bg_part_id: bgId,
        placed_items: currentBase.placed_items,
      });
    });
  });

  containerEl.querySelectorAll("[data-sb-item]").forEach((btn) => {
    btn.addEventListener("pointerup", () => {
      const partId = btn.dataset.sbItem;
      if (!partId) return;
      onPlaySfx?.("sfx_equip_pop");
      const filtered = currentBase.placed_items.filter(
        (x) => x.slot_index !== activeSlot && x.part_id !== partId
      );
      filtered.push({ part_id: partId, slot_index: activeSlot });
      filtered.sort((a, b) => a.slot_index - b.slot_index);
      onSecretBaseChange?.({
        scene_bg_part_id: currentBase.scene_bg_part_id,
        placed_items: filtered,
      });
    });
  });
}
