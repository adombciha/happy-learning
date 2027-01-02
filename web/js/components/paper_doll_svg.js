/**
 * Meow Quest V1 — 7-Layer Paper-Doll SVG Component
 *
 * Strict bottom-to-top Z-order:
 *   1. vehicle_frame
 *   2. cape_back
 *   3. uniform_body
 *   4. face_portrait (<image clip-path> with avatar_anchor_json + 404 fallback to default rescue cat SVG)
 *   5. eyewear
 *   6. headgear
 *   7. chest_badge
 */

export const PAPER_DOLL_LAYERS = Object.freeze([
  "vehicle_frame",
  "cape_back",
  "uniform_body",
  "face_portrait",
  "eyewear",
  "headgear",
  "chest_badge",
]);

function esc(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function worldAssetUrl(assetPath, worldSha8) {
  if (!assetPath) return "";
  const clean = String(assetPath).replace(/^\/+/, "");
  const suffix = worldSha8 ? `?v=${encodeURIComponent(worldSha8)}` : "";
  if (clean.startsWith("world-assets/")) return `/${clean}${suffix}`;
  return `/world-assets/${clean}${suffix}`;
}

const PARTNER_FUR_PALETTES = Object.freeze({
  red_panda: {
    fur: "#D95D39",
    furDark: "#5C2818",
    cheekCream: "#FFF5E6",
    earInner: "#FFF5E6",
    faceBed: "#FDE8D2",
    accent: "#D95D39",
  },
  patrol_blue: { fur: "#DBEAFE", earInner: "#FBCFE8", faceBed: "#FFF2DF", accent: "#3B82F6" },
  fire_red: { fur: "#FEE2E2", earInner: "#FBCFE8", faceBed: "#FFF2DF", accent: "#EF4444" },
  builder_yellow: { fur: "#FFEDD5", earInner: "#FBCFE8", faceBed: "#FFF2DF", accent: "#F97316" },
  sky_pink: { fur: "#FCE7F3", earInner: "#FBCFE8", faceBed: "#FFF2DF", accent: "#EC4899" },
  eco_green: { fur: "#DCFCE7", earInner: "#FBCFE8", faceBed: "#FFF2DF", accent: "#22C55E" },
  captain_milo: { fur: "#FDE68A", earInner: "#FBCFE8", faceBed: "#FFF2DF", accent: "#F59E0B" },
});

function resolveSpeciesPalette(partnerId, themeColor) {
  return (
    PARTNER_FUR_PALETTES[partnerId] || {
      fur: "#FFE6C2",
      earInner: "#FBCFE8",
      faceBed: "#FFF2DF",
      accent: themeColor || "#4A90E2",
    }
  );
}

function buildRedPandaTailSvg(palette) {
  const fur = esc(palette.fur);
  const cream = esc(palette.cheekCream || "#FFF5E6");
  const darkChoc = esc(palette.furDark || "#5C2818");
  return `
    <g data-role="red-panda-tail">
      <path d="M318 408 Q418 390 434 298 Q442 246 404 242 Q370 240 368 288 Q364 338 310 358 Z" fill="${fur}" stroke="#334155" stroke-width="6" stroke-linejoin="round" />
      <path d="M366 334 Q394 326 416 338 Q410 358 388 368 Q366 358 358 350 Z" fill="${cream}" opacity="0.92" />
      <path d="M372 290 Q398 280 430 292 Q428 312 404 322 Q380 312 370 304 Z" fill="${cream}" opacity="0.92" />
      <path d="M380 252 Q404 240 426 256 Q418 274 398 278 Q380 270 374 264 Z" fill="${darkChoc}" opacity="0.88" />
    </g>
  `;
}

function buildInlineFallbackAnimalSvg(partnerId, themeColor = "#4A90E2", { hidden = false } = {}) {
  const isRedPanda = partnerId === "red_panda";
  const palette = resolveSpeciesPalette(partnerId, themeColor);
  if (isRedPanda) {
    const fur = esc(palette.fur);
    const darkChoc = esc(palette.furDark || "#5C2818");
    const cream = esc(palette.cheekCream || "#FFF5E6");
    return `
      <g data-role="inline-cat-fallback"${hidden ? ' style="display:none;"' : ""}>
        <circle cx="172" cy="144" r="34" fill="${darkChoc}" stroke="#334155" stroke-width="6" />
        <circle cx="174" cy="146" r="24" fill="${fur}" />
        <circle cx="176" cy="150" r="16" fill="${cream}" />
        <circle cx="340" cy="144" r="34" fill="${darkChoc}" stroke="#334155" stroke-width="6" />
        <circle cx="338" cy="146" r="24" fill="${fur}" />
        <circle cx="336" cy="150" r="16" fill="${cream}" />
        <ellipse cx="256" cy="228" rx="98" ry="86" fill="${fur}" stroke="#334155" stroke-width="7" />
        <ellipse cx="198" cy="256" rx="34" ry="26" fill="${cream}" />
        <ellipse cx="314" cy="256" rx="34" ry="26" fill="${cream}" />
        <ellipse cx="256" cy="264" rx="44" ry="30" fill="${cream}" />
        <ellipse cx="220" cy="186" rx="14" ry="8" transform="rotate(-14 220 186)" fill="#FFFDF9" />
        <ellipse cx="292" cy="186" rx="14" ry="8" transform="rotate(14 292 186)" fill="#FFFDF9" />
        <circle cx="222" cy="220" r="10" fill="#1E293B" />
        <circle cx="290" cy="220" r="10" fill="#1E293B" />
        <ellipse cx="256" cy="242" rx="10" ry="7" fill="${darkChoc}" />
        <path d="M238,260 Q256,274 274,260" fill="none" stroke="#334155" stroke-width="5" stroke-linecap="round" />
      </g>
    `;
  }
  return `
    <g data-role="inline-cat-fallback"${hidden ? ' style="display:none;"' : ""}>
      <circle cx="256" cy="230" r="90" fill="${esc(palette.fur)}" stroke="${esc(themeColor)}" stroke-width="8" />
      <polygon points="182,175 196,116 232,158" fill="${esc(palette.fur)}" stroke="${esc(themeColor)}" stroke-width="7" stroke-linejoin="round" />
      <polygon points="330,175 316,116 280,158" fill="${esc(palette.fur)}" stroke="${esc(themeColor)}" stroke-width="7" stroke-linejoin="round" />
      <circle cx="224" cy="222" r="10" fill="#3A2C22" />
      <circle cx="288" cy="222" r="10" fill="#3A2C22" />
      <polygon points="248,242 264,242 256,252" fill="#F47C98" />
      <path d="M238,262 Q256,278 274,262" fill="none" stroke="#3A2C22" stroke-width="5" stroke-linecap="round" />
    </g>
  `;
}

function buildAnimalHeadShellBack(partnerId, themeColor) {
  const palette = resolveSpeciesPalette(partnerId, themeColor);
  const fur = esc(palette.fur);
  const earInner = esc(palette.earInner || "#FBCFE8");
  const faceBed = esc(palette.faceBed || "#FFF2DF");
  const stroke = "#334155";

  if (partnerId === "red_panda") {
    const darkChoc = esc(palette.furDark || "#5C2818");
    const cream = esc(palette.cheekCream || "#FFF5E6");
    return `
      <g data-role="animal-head-shell-back">
        <!-- Round russet ears with dark chocolate rim & cream inner fur -->
        <circle cx="164" cy="140" r="40" fill="${darkChoc}" stroke="${stroke}" stroke-width="6" />
        <circle cx="166" cy="142" r="29" fill="#C85A32" />
        <circle cx="168" cy="146" r="20" fill="${cream}" />
        <circle cx="348" cy="140" r="40" fill="${darkChoc}" stroke="${stroke}" stroke-width="6" />
        <circle cx="346" cy="142" r="29" fill="#C85A32" />
        <circle cx="344" cy="146" r="20" fill="${cream}" />
        <!-- Fluffy side cheek tufts -->
        <path d="M148 218 L122 238 L148 252 L130 274 L166 280 Z" fill="${cream}" stroke="${stroke}" stroke-width="5" stroke-linejoin="round" />
        <path d="M364 218 L390 238 L364 252 L382 274 L346 280 Z" fill="${cream}" stroke="${stroke}" stroke-width="5" stroke-linejoin="round" />
        <!-- Soft cinnamon head contour & warm face bed for feathered blend -->
        <ellipse cx="256" cy="226" rx="110" ry="96" fill="${fur}" stroke="${stroke}" stroke-width="6" />
        <ellipse cx="256" cy="228" rx="90" ry="84" fill="${faceBed}" />
      </g>
    `;
  }

  return `
    <g data-role="animal-head-shell-back">
      <!-- Pointed storybook cat ears -->
      <path d="M154 196 L142 104 L224 156 Z" fill="${fur}" stroke="${stroke}" stroke-width="6" stroke-linejoin="round" />
      <path d="M162 182 L154 122 L208 158 Z" fill="${earInner}" />
      <path d="M358 196 L370 104 L288 156 Z" fill="${fur}" stroke="${stroke}" stroke-width="6" stroke-linejoin="round" />
      <path d="M350 182 L358 122 L304 158 Z" fill="${earInner}" />
      <!-- Rounded fur head contour & warm cream face bed -->
      <ellipse cx="256" cy="226" rx="108" ry="94" fill="${fur}" stroke="${stroke}" stroke-width="6" />
      <ellipse cx="256" cy="228" rx="89" ry="83" fill="${faceBed}" />
    </g>
  `;
}

function buildAnimalHeadShellFront(partnerId, isFeathered) {
  if (partnerId === "red_panda") {
    const blushOpacity = isFeathered ? "0.42" : "0.28";
    return `
      <g data-role="animal-head-shell-front" pointer-events="none">
        <!-- Signature creamy-white eyebrow dots on upper forehead rim -->
        <ellipse cx="212" cy="152" rx="13" ry="7" transform="rotate(-14 212 152)" fill="#FFFDF9" opacity="0.92" />
        <ellipse cx="300" cy="152" rx="13" ry="7" transform="rotate(14 300 152)" fill="#FFFDF9" opacity="0.92" />
        <!-- Subtle outer cheek wisps & rosy blush -->
        <path d="M154 246 Q168 262 182 272" fill="none" stroke="#8F3219" stroke-width="4" stroke-linecap="round" opacity="0.45" />
        <path d="M358 246 Q344 262 330 272" fill="none" stroke="#8F3219" stroke-width="4" stroke-linecap="round" opacity="0.45" />
        <ellipse cx="174" cy="252" rx="15" ry="9" fill="#FDA4AF" opacity="${blushOpacity}" />
        <ellipse cx="338" cy="252" rx="15" ry="9" fill="#FDA4AF" opacity="${blushOpacity}" />
        <!-- Soft chin cream curve at bottom rim -->
        <path d="M214 304 Q256 320 298 304" fill="none" stroke="#FFF5E6" stroke-width="7" stroke-linecap="round" opacity="0.85" />
      </g>
    `;
  }

  return `
    <g data-role="animal-head-shell-front" pointer-events="none">
      <!-- Cute side whiskers kept well outside eyes/nose/mouth -->
      <path d="M136 226 L174 232 M134 248 L174 246 M376 226 L338 232 M378 248 L338 246" stroke="#334155" stroke-width="4.5" stroke-linecap="round" opacity="0.88" />
      <ellipse cx="178" cy="254" rx="14" ry="8" fill="#FDA4AF" opacity="0.34" />
      <ellipse cx="334" cy="254" rx="14" ry="8" fill="#FDA4AF" opacity="0.34" />
    </g>
  `;
}

let clipCounter = 0;

/**
 * Render a 7-layer paper-doll SVG into `containerEl`.
 */
export function renderPaperDollSvg(
  containerEl,
  {
    profile = {},
    equippedParts = {},
    avatarPartsCatalog = {},
    charactersCatalog = {},
    worldSha8 = "",
    size = 260,
    anchorOverride = null,
    styleOverride = null,
    forcePhotoUrl = null,
  } = {}
) {
  if (!containerEl) return null;
  clipCounter += 1;
  const clipId = `mq-face-clip-${clipCounter}`;
  const featherGradId = `mq-feather-grad-${clipCounter}`;
  const featherMaskId = `mq-face-feather-${clipCounter}`;

  const partnerId = profile.partner_id || "patrol_blue";
  const isRedPanda = partnerId === "red_panda";
  const charMeta = charactersCatalog?.[partnerId] || {};
  const partnerAsset = charMeta.asset_path || `characters/${partnerId}.svg`;
  const partnerImgUrl = worldAssetUrl(partnerAsset, worldSha8);
  const themeColor = profile.theme_color || charMeta.theme_color || "#4A90E2";
  const speciesPalette = resolveSpeciesPalette(partnerId, themeColor);

  const effectiveStyle = styleOverride || profile.avatar_style || "default_partner";
  const rawAvatarUrl = forcePhotoUrl || profile.avatar_url || null;
  const useCustomPhoto = Boolean(rawAvatarUrl) && effectiveStyle !== "default_partner";
  const isFeathered = useCustomPhoto && effectiveStyle === "cartoon";
  const faceMode = useCustomPhoto
    ? isFeathered
      ? "feathered_fusion"
      : "photo_frame"
    : "default_partner";

  let anchor = anchorOverride || profile.avatar_anchor || { cx: 0.5, cy: 0.48, scale: 1.0, rot_deg: 0.0 };
  if (typeof anchor === "string") {
    try {
      anchor = JSON.parse(anchor);
    } catch (_) {
      anchor = { cx: 0.5, cy: 0.48, scale: 1.0, rot_deg: 0.0 };
    }
  }
  const cx = Number.isFinite(Number(anchor?.cx)) ? Number(anchor.cx) : 0.5;
  const cy = Number.isFinite(Number(anchor?.cy)) ? Number(anchor.cy) : 0.48;
  const scale = Number.isFinite(Number(anchor?.scale)) ? Number(anchor.scale) : 1.0;
  const rotDeg = Number.isFinite(Number(anchor?.rot_deg)) ? Number(anchor.rot_deg) : 0.0;

  // Face window centered at (256, 226) inside 512x512 canvas
  const faceCenterX = 256;
  const faceCenterY = 226;
  const faceRadius = 82;
  const imgSize = 190 * scale;
  const imgX = faceCenterX - cx * imgSize;
  const imgY = faceCenterY - cy * imgSize;

  const partUrlForLayer = (layerName) => {
    const partId = equippedParts?.[layerName];
    if (!partId) return "";
    const spec = avatarPartsCatalog?.[partId];
    if (!spec || !spec.asset_path) return "";
    return worldAssetUrl(spec.asset_path, worldSha8);
  };

  const renderPartLayer = (layerName) => {
    const url = partUrlForLayer(layerName);
    const partId = equippedParts?.[layerName] || "";
    const inner = url
      ? `<image href="${esc(url)}" x="0" y="0" width="512" height="512" preserveAspectRatio="xMidYMid meet" />`
      : "";
    return `<g data-layer="${esc(layerName)}" data-part-id="${esc(partId)}">${inner}</g>`;
  };

  const cartoonFilterAttr = isFeathered ? ' style="filter: saturate(1.08) contrast(1.02);"' : "";

  const svgHtml = `
    <svg
      class="mq-paper-doll-svg"
      viewBox="0 0 512 512"
      width="${esc(size)}"
      height="${esc(size)}"
      role="img"
      aria-label="${esc(profile.display_name || "救援隊員")} 紙娃娃"
      data-avatar-fallback="${useCustomPhoto ? "false" : "true"}"
      data-partner-id="${esc(partnerId)}"
    >
      <defs>
        <clipPath id="${esc(clipId)}">
          <circle cx="${faceCenterX}" cy="${faceCenterY}" r="${faceRadius}" />
        </clipPath>
        <radialGradient id="${esc(featherGradId)}" cx="50%" cy="50%" r="50%">
          <stop offset="0%" stop-color="#FFFFFF" stop-opacity="1" />
          <stop offset="60%" stop-color="#FFFFFF" stop-opacity="1" />
          <stop offset="78%" stop-color="#FFFFFF" stop-opacity="0.74" />
          <stop offset="92%" stop-color="#FFFFFF" stop-opacity="0.22" />
          <stop offset="100%" stop-color="#FFFFFF" stop-opacity="0" />
        </radialGradient>
        <mask id="${esc(featherMaskId)}">
          <ellipse cx="${faceCenterX}" cy="${faceCenterY}" rx="86" ry="82" fill="url(#${esc(featherGradId)})" />
        </mask>
      </defs>

      <!-- 1. vehicle_frame -->
      ${renderPartLayer("vehicle_frame")}

      <!-- 2. cape_back -->
      ${renderPartLayer("cape_back")}

      <!-- 3. uniform_body (plus base character body silhouette & species tail) -->
      <g data-layer="uniform_body" data-part-id="${esc(equippedParts?.uniform_body || "")}">
        ${isRedPanda ? buildRedPandaTailSvg(speciesPalette) : ""}
        <ellipse cx="256" cy="368" rx="92" ry="74" fill="${esc(themeColor)}" opacity="0.20" />
        ${
          partUrlForLayer("uniform_body")
            ? `<image href="${esc(partUrlForLayer("uniform_body"))}" x="0" y="0" width="512" height="512" preserveAspectRatio="xMidYMid meet" />`
            : ""
        }
      </g>

      <!-- 4. face_portrait -->
      <g data-layer="face_portrait" data-face-mode="${esc(faceMode)}" data-partner-id="${esc(partnerId)}">
        <g data-role="default-cat-fallback" ${useCustomPhoto ? 'style="display:none;"' : ""}>
          ${buildInlineFallbackAnimalSvg(partnerId, themeColor, { hidden: Boolean(partnerImgUrl) })}
          <image
            data-role="partner-cat-svg"
            href="${esc(partnerImgUrl)}"
            x="146"
            y="114"
            width="220"
            height="220"
            preserveAspectRatio="xMidYMid meet"
          />
        </g>
        ${
          useCustomPhoto
            ? `
          <g data-role="custom-photo-shell">
            ${buildAnimalHeadShellBack(partnerId, themeColor)}
            <g ${
              isFeathered
                ? `mask="url(#${esc(featherMaskId)})"`
                : `clip-path="url(#${esc(clipId)})"`
            } transform="rotate(${rotDeg} ${faceCenterX} ${faceCenterY})">
              <image
                data-role="avatar-photo"
                href="${esc(rawAvatarUrl)}"
                x="${imgX.toFixed(1)}"
                y="${imgY.toFixed(1)}"
                width="${imgSize.toFixed(1)}"
                height="${imgSize.toFixed(1)}"
                preserveAspectRatio="xMidYMid slice"
                ${cartoonFilterAttr}
              />
            </g>
            ${
              isFeathered
                ? ""
                : `<circle cx="${faceCenterX}" cy="${faceCenterY}" r="${faceRadius}" fill="none" stroke="${esc(themeColor)}" stroke-width="5" />`
            }
            ${buildAnimalHeadShellFront(partnerId, isFeathered)}
          </g>
        `
            : ""
        }
      </g>

      <!-- 5. eyewear -->
      ${renderPartLayer("eyewear")}

      <!-- 6. headgear -->
      ${renderPartLayer("headgear")}

      <!-- 7. chest_badge -->
      ${renderPartLayer("chest_badge")}
    </svg>
  `;

  containerEl.innerHTML = svgHtml;
  const svgEl = containerEl.querySelector("svg.mq-paper-doll-svg");
  const faceLayer = svgEl?.querySelector('g[data-layer="face_portrait"]');
  const photoEl = svgEl?.querySelector('image[data-role="avatar-photo"]');
  const customShellEl = svgEl?.querySelector('g[data-role="custom-photo-shell"]');
  const fallbackGroup = svgEl?.querySelector('g[data-role="default-cat-fallback"]');
  if (photoEl && fallbackGroup) {
    photoEl.addEventListener("error", () => {
      if (customShellEl) customShellEl.style.display = "none";
      photoEl.style.display = "none";
      fallbackGroup.style.display = "";
      svgEl.setAttribute("data-avatar-fallback", "true");
      faceLayer?.setAttribute("data-face-mode", "default_partner");
    });
  }
  const partnerImgEl = svgEl?.querySelector('image[data-role="partner-cat-svg"]');
  const inlineFallbackEl = svgEl?.querySelector('g[data-role="inline-cat-fallback"]');
  if (partnerImgEl) {
    partnerImgEl.addEventListener("load", () => {
      if (inlineFallbackEl) inlineFallbackEl.style.display = "none";
    });
    partnerImgEl.addEventListener("error", () => {
      partnerImgEl.style.display = "none";
      if (inlineFallbackEl) inlineFallbackEl.style.display = "";
    });
  }
  return svgEl;
}
