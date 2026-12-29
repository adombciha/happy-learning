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

function buildInlineFallbackCatSvg(themeColor = "#4A90E2", { hidden = false } = {}) {
  return `
    <g data-role="inline-cat-fallback"${hidden ? ' style="display:none;"' : ""}>
      <circle cx="256" cy="230" r="90" fill="#FFE6C2" stroke="${esc(themeColor)}" stroke-width="8" />
      <polygon points="182,175 196,116 232,158" fill="#FFE6C2" stroke="${esc(themeColor)}" stroke-width="7" stroke-linejoin="round" />
      <polygon points="330,175 316,116 280,158" fill="#FFE6C2" stroke="${esc(themeColor)}" stroke-width="7" stroke-linejoin="round" />
      <circle cx="224" cy="222" r="10" fill="#3A2C22" />
      <circle cx="288" cy="222" r="10" fill="#3A2C22" />
      <polygon points="248,242 264,242 256,252" fill="#F47C98" />
      <path d="M238,262 Q256,278 274,262" fill="none" stroke="#3A2C22" stroke-width="5" stroke-linecap="round" />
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

  const partnerId = profile.partner_id || "patrol_blue";
  const charMeta = charactersCatalog?.[partnerId] || {};
  const partnerAsset = charMeta.asset_path || `characters/${partnerId}.svg`;
  const partnerImgUrl = worldAssetUrl(partnerAsset, worldSha8);
  const themeColor = profile.theme_color || charMeta.theme_color || "#4A90E2";

  const effectiveStyle = styleOverride || profile.avatar_style || "default_partner";
  const rawAvatarUrl = forcePhotoUrl || profile.avatar_url || null;
  const useCustomPhoto = Boolean(rawAvatarUrl) && effectiveStyle !== "default_partner";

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

  // Face window centered at (256, 224) with radius 86 inside 512x512 canvas
  const faceCenterX = 256;
  const faceCenterY = 224;
  const faceRadius = 86;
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

  const cartoonFilterAttr = effectiveStyle === "cartoon" ? ' style="filter: saturate(1.12) contrast(1.04);"' : "";

  const svgHtml = `
    <svg
      class="mq-paper-doll-svg"
      viewBox="0 0 512 512"
      width="${esc(size)}"
      height="${esc(size)}"
      role="img"
      aria-label="${esc(profile.display_name || "救援隊員")} 紙娃娃"
      data-avatar-fallback="${useCustomPhoto ? "false" : "true"}"
    >
      <defs>
        <clipPath id="${esc(clipId)}">
          <circle cx="${faceCenterX}" cy="${faceCenterY}" r="${faceRadius}" />
        </clipPath>
      </defs>

      <!-- 1. vehicle_frame -->
      ${renderPartLayer("vehicle_frame")}

      <!-- 2. cape_back -->
      ${renderPartLayer("cape_back")}

      <!-- 3. uniform_body (plus base character body silhouette) -->
      <g data-layer="uniform_body" data-part-id="${esc(equippedParts?.uniform_body || "")}">
        <ellipse cx="256" cy="368" rx="92" ry="74" fill="${esc(themeColor)}" opacity="0.20" />
        ${
          partUrlForLayer("uniform_body")
            ? `<image href="${esc(partUrlForLayer("uniform_body"))}" x="0" y="0" width="512" height="512" preserveAspectRatio="xMidYMid meet" />`
            : ""
        }
      </g>

      <!-- 4. face_portrait -->
      <g data-layer="face_portrait">
        <g data-role="default-cat-fallback" ${useCustomPhoto ? 'style="display:none;"' : ""}>
          ${buildInlineFallbackCatSvg(themeColor, { hidden: Boolean(partnerImgUrl) })}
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
          <g clip-path="url(#${esc(clipId)})" transform="rotate(${rotDeg} ${faceCenterX} ${faceCenterY})">
            <circle cx="${faceCenterX}" cy="${faceCenterY}" r="${faceRadius}" fill="#FFF9EE" />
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
          <circle cx="${faceCenterX}" cy="${faceCenterY}" r="${faceRadius}" fill="none" stroke="${esc(themeColor)}" stroke-width="6" />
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
  const photoEl = svgEl?.querySelector('image[data-role="avatar-photo"]');
  const fallbackGroup = svgEl?.querySelector('g[data-role="default-cat-fallback"]');
  if (photoEl && fallbackGroup) {
    photoEl.addEventListener("error", () => {
      photoEl.style.display = "none";
      fallbackGroup.style.display = "";
      svgEl.setAttribute("data-avatar-fallback", "true");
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
