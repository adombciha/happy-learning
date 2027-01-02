/**
 * Meow Quest V1 — SVG Ten-Frame Visualization
 * Supports ten_frame_single_v1, ten_frame_merge_v1, ten_frame_take_v1,
 * plus L2 dashed Make-10 / Break-10 hints and 2.0s closure demo highlights.
 */

import { t } from "../i18n.js";

function esc(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function renderSingleTenGrid({
  offsetX,
  offsetY,
  filledCount,
  crossedCount = 0,
  fillColor = "#FF8C42",
  secondaryCount = 0,
  secondaryColor = "#4A90E2",
  dashedMakeTen = false,
  highlightGroup = false,
}) {
  const cellW = 38;
  const cellH = 38;
  const gap = 6;
  const frameW = 5 * cellW + 4 * gap + 16;
  const frameH = 2 * cellH + gap + 16;

  let cells = "";
  for (let i = 0; i < 10; i += 1) {
    const col = i % 5;
    const row = Math.floor(i / 5);
    const x = offsetX + 8 + col * (cellW + gap);
    const y = offsetY + 8 + row * (cellH + gap);

    const isPrimary = i < filledCount;
    const isSecondary = !isPrimary && i < filledCount + secondaryCount;
    const isCrossed = isPrimary && i >= filledCount - crossedCount;

    let token = "";
    if (isPrimary) {
      token = `<circle cx="${x + cellW / 2}" cy="${y + cellH / 2}" r="13" fill="${esc(fillColor)}" opacity="${isCrossed ? "0.35" : "1"}" />`;
      if (isCrossed) {
        token += `<line x1="${x + 7}" y1="${y + 7}" x2="${x + cellW - 7}" y2="${y + cellH - 7}" stroke="#C44A4A" stroke-width="4" stroke-linecap="round" />`;
      }
    } else if (isSecondary) {
      token = `<circle cx="${x + cellW / 2}" cy="${y + cellH / 2}" r="13" fill="${esc(secondaryColor)}" />`;
    } else if (dashedMakeTen) {
      token = `<circle cx="${x + cellW / 2}" cy="${y + cellH / 2}" r="11" fill="none" stroke="#4A90E2" stroke-width="3" stroke-dasharray="4 3" />`;
    }

    cells += `
      <rect x="${x}" y="${y}" width="${cellW}" height="${cellH}" rx="8" fill="#FFFDF8" stroke="#E3C9A2" stroke-width="2" />
      ${token}
    `;
  }

  const borderStroke = highlightGroup ? "#F7C948" : dashedMakeTen ? "#4A90E2" : "#C7A472";
  const borderDash = dashedMakeTen ? 'stroke-dasharray="8 5"' : "";

  return `
    <g>
      <rect x="${offsetX}" y="${offsetY}" width="${frameW}" height="${frameH}" rx="14" fill="#FFF6E5" stroke="${borderStroke}" stroke-width="${highlightGroup ? 4 : 3}" ${borderDash} />
      ${cells}
    </g>
  `;
}

export function renderTenFrameSvg(
  containerEl,
  {
    layoutFrame = "ten_frame_merge_v1",
    visualGroups = [],
    op = "add",
    scaffoldLevel = "L0",
    closureSpec = null,
    handDemoActive = false,
  } = {}
) {
  if (!containerEl) return;

  const g0 = Math.max(0, Number(visualGroups?.[0] ?? 0));
  const g1 = Math.max(0, Number(visualGroups?.[1] ?? 0));
  const isL2 = scaffoldLevel === "L2" || scaffoldLevel === "guided_completion";
  const isDemo = Boolean(closureSpec) || handDemoActive;

  let svgContent = "";
  let caption = "";
  let ariaLabel = t("encounter.math_helpers.ten_frame_merge");

  if (layoutFrame === "ten_frame_single_v1") {
    ariaLabel = t("encounter.math_helpers.ten_frame_single");
    if (op === "sub") {
      svgContent = renderSingleTenGrid({
        offsetX: 160,
        offsetY: 16,
        filledCount: Math.min(10, g0),
        crossedCount: Math.min(g0, g1),
        highlightGroup: isDemo,
      });
      caption = t("encounter.math_helpers.ten_frame_single_sub_caption", { a: g0, b: g1 });
    } else {
      svgContent = renderSingleTenGrid({
        offsetX: 160,
        offsetY: 16,
        filledCount: Math.min(10, g0),
        secondaryCount: Math.max(0, Math.min(10 - g0, g1)),
        dashedMakeTen: isL2,
        highlightGroup: isDemo,
      });
      caption = t("encounter.math_helpers.ten_frame_single_add_caption", { a: g0, b: g1 });
    }
  } else if (layoutFrame === "ten_frame_take_v1") {
    ariaLabel = t("encounter.math_helpers.ten_frame_take");
    // 10-20 subtraction (Break-10): first frame of 10, second frame of (g0 - 10)
    const firstTen = Math.min(10, g0);
    const secondPart = Math.max(0, g0 - 10);
    let crossFirst = 0;
    let crossSecond = 0;
    if (g1 <= secondPart) {
      crossSecond = g1;
    } else {
      crossSecond = secondPart;
      crossFirst = Math.min(firstTen, g1 - secondPart);
    }

    svgContent = `
      ${renderSingleTenGrid({
        offsetX: 28,
        offsetY: 16,
        filledCount: firstTen,
        crossedCount: crossFirst,
        dashedMakeTen: isL2,
        highlightGroup: isDemo,
      })}
      ${renderSingleTenGrid({
        offsetX: 294,
        offsetY: 16,
        filledCount: secondPart,
        crossedCount: crossSecond,
        fillColor: "#58B970",
        highlightGroup: isDemo,
      })}
    `;
    caption = isL2
      ? t("encounter.math_helpers.ten_frame_break10_l2_caption")
      : t("encounter.math_helpers.ten_frame_take_caption", { a: g0, b: g1 });
  } else {
    // ten_frame_merge_v1 (Make-10)
    const fillNeed = Math.max(0, 10 - g0);
    const moveCount = Math.min(fillNeed, g1);
    const remSecond = Math.max(0, g1 - moveCount);

    svgContent = `
      ${renderSingleTenGrid({
        offsetX: 28,
        offsetY: 16,
        filledCount: Math.min(10, g0),
        secondaryCount: isL2 || isDemo ? moveCount : 0,
        dashedMakeTen: isL2,
        highlightGroup: isDemo,
      })}
      ${renderSingleTenGrid({
        offsetX: 294,
        offsetY: 16,
        filledCount: isL2 || isDemo ? remSecond : Math.min(10, g1),
        fillColor: "#4A90E2",
        highlightGroup: isDemo,
      })}
      ${
        isL2 || isDemo
          ? `<path d="M294,64 Q270,28 242,58" fill="none" stroke="#4A90E2" stroke-width="4" stroke-dasharray="6 4" />`
          : ""
      }
    `;
    caption = isL2
      ? t("encounter.math_helpers.ten_frame_make10_l2_caption", {
          need: fillNeed,
          move: moveCount,
        })
      : t("encounter.math_helpers.ten_frame_merge_caption", { a: g0, b: g1 });
  }

  containerEl.innerHTML = `
    <div class="mq-visual-board" data-testid="ten-frame-board" data-layout="${esc(layoutFrame)}" data-scaffold="${esc(scaffoldLevel)}">
      <svg viewBox="0 0 552 138" width="100%" style="max-width:560px;" role="img" aria-label="${esc(ariaLabel)}">
        ${svgContent}
      </svg>
      <div style="font-weight:800;color:var(--ink-muted);font-size:0.98rem;">
        ${esc(caption)}
      </div>
    </div>
  `;
}
