/**
 * Meow Quest V1.2 — Fraction Pie & Bar SVG (S46-S50)
 *
 * Supports:
 *   - fraction_pie_v1: equal-sector circle (pizza/cake), single (identify) or dual (compare).
 *   - fraction_bar_v1: equal-segment bar, single (identify) or dual (compare).
 *   - data-testid="fraction-part" on every sector/segment.
 *   - L2 / guided_completion / CLOSURE_DEMO (fraction_demo) / handDemoActive:
 *     dashed partition highlights and data-testid="fraction-l2-hint".
 */

import { t } from "../i18n.js";

function esc(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function polarToXY(cx, cy, r, degFromTop) {
  const rad = ((degFromTop - 90) * Math.PI) / 180;
  return {
    x: cx + r * Math.cos(rad),
    y: cy + r * Math.sin(rad),
  };
}

function drawPieShape({
  cx,
  cy,
  r = 68,
  numerator,
  denominator,
  fillColor = "#FF8C42",
  strokeColor = "#D96922",
  showDashedPartitions = false,
}) {
  const den = Math.max(2, Number(denominator) || 2);
  const num = Math.max(0, Math.min(den, Number(numerator) || 0));
  const stepDeg = 360 / den;
  let sectors = "";
  let dividers = "";

  for (let i = 0; i < den; i += 1) {
    const startDeg = i * stepDeg;
    const endDeg = (i + 1) * stepDeg;
    const p1 = polarToXY(cx, cy, r, startDeg);
    const p2 = polarToXY(cx, cy, r, endDeg);
    const largeArc = stepDeg > 180 ? 1 : 0;
    const isShaded = i < num;
    const fill = isShaded ? fillColor : "#FFFDF7";
    const d = `M ${cx} ${cy} L ${p1.x.toFixed(1)} ${p1.y.toFixed(1)} A ${r} ${r} 0 ${largeArc} 1 ${p2.x.toFixed(1)} ${p2.y.toFixed(1)} Z`;

    sectors += `
      <path
        data-testid="fraction-part"
        data-shaded="${isShaded ? "true" : "false"}"
        d="${d}"
        fill="${esc(fill)}"
        stroke="${esc(strokeColor)}"
        stroke-width="2.5"
        stroke-linejoin="round"
      />
    `;

    if (showDashedPartitions) {
      dividers += `<line x1="${cx}" y1="${cy}" x2="${p1.x.toFixed(1)}" y2="${p1.y.toFixed(1)}" stroke="#C9981B" stroke-width="3" stroke-dasharray="5 3" />`;
    }
  }

  return `
    <g>
      <circle cx="${cx}" cy="${cy}" r="${r + 4}" fill="none" stroke="#E3C9A2" stroke-width="3" />
      ${sectors}
      ${dividers}
    </g>
  `;
}

function drawBarShape({
  x,
  y,
  w = 240,
  h = 54,
  numerator,
  denominator,
  fillColor = "#FF8C42",
  strokeColor = "#D96922",
  showDashedPartitions = false,
}) {
  const den = Math.max(2, Number(denominator) || 2);
  const num = Math.max(0, Math.min(den, Number(numerator) || 0));
  const segW = w / den;
  let segments = "";
  let dividers = "";

  for (let i = 0; i < den; i += 1) {
    const sx = x + i * segW;
    const isShaded = i < num;
    segments += `
      <rect
        data-testid="fraction-part"
        data-shaded="${isShaded ? "true" : "false"}"
        x="${sx.toFixed(1)}"
        y="${y}"
        width="${segW.toFixed(1)}"
        height="${h}"
        rx="4"
        fill="${isShaded ? esc(fillColor) : "#FFFDF7"}"
        stroke="${esc(strokeColor)}"
        stroke-width="2.5"
      />
    `;
    if (showDashedPartitions && i > 0) {
      dividers += `<line x1="${sx.toFixed(1)}" y1="${y - 6}" x2="${sx.toFixed(1)}" y2="${y + h + 6}" stroke="#C9981B" stroke-width="3" stroke-dasharray="5 3" />`;
    }
  }

  return `
    <g>
      <rect x="${x - 3}" y="${y - 3}" width="${w + 6}" height="${h + 6}" rx="8" fill="none" stroke="#E3C9A2" stroke-width="2" />
      ${segments}
      ${dividers}
    </g>
  `;
}

export function renderFractionPieSvg(
  containerEl,
  {
    layoutFrame = "fraction_pie_v1",
    payload = {},
    lock1Passed = false,
    scaffoldLevel = "L0",
    closureSpec = null,
    handDemoActive = false,
  } = {}
) {
  if (!containerEl) return;

  const numerator = Math.max(1, Number(payload?.numerator ?? payload?.visual_groups?.[0] ?? 1));
  const denominator = Math.max(2, Math.min(6, Number(payload?.denominator ?? payload?.visual_groups?.[1] ?? 2)));
  const mode =
    payload?.mode || (payload?.op === "fraction_compare" || payload?.compare_numerator ? "compare" : "identify");
  const compareNumerator =
    payload?.compare_numerator !== undefined && payload?.compare_numerator !== null
      ? Math.max(1, Number(payload.compare_numerator))
      : null;
  const compareGoal = payload?.compare_goal || "bigger";

  const isDemo =
    scaffoldLevel === "L2" ||
    scaffoldLevel === "guided_completion" ||
    Boolean(closureSpec) ||
    handDemoActive;

  const isBar = layoutFrame === "fraction_bar_v1";
  const isCompare = mode === "compare" && compareNumerator !== null;

  let svgContent = "";
  let svgH = isBar ? 132 : 176;

  if (isCompare) {
    if (isBar) {
      svgContent = `
        <text x="152" y="28" text-anchor="middle" font-size="14" font-weight="900" fill="#D96922">${esc(t("encounter.math_helpers.fraction_left_bar"))}</text>
        ${drawBarShape({
          x: 32,
          y: 42,
          w: 240,
          h: 52,
          numerator,
          denominator,
          fillColor: "#FF8C42",
          strokeColor: "#D96922",
          showDashedPartitions: isDemo,
        })}
        <text x="448" y="28" text-anchor="middle" font-size="14" font-weight="900" fill="#2C6CB5">${esc(t("encounter.math_helpers.fraction_right_bar"))}</text>
        ${drawBarShape({
          x: 328,
          y: 42,
          w: 240,
          h: 52,
          numerator: compareNumerator,
          denominator,
          fillColor: "#4A90E2",
          strokeColor: "#2C6CB5",
          showDashedPartitions: isDemo,
        })}
      `;
      svgH = 118;
    } else {
      svgContent = `
        <text x="170" y="22" text-anchor="middle" font-size="14" font-weight="900" fill="#D96922">${esc(t("encounter.math_helpers.fraction_left_pie"))}</text>
        ${drawPieShape({
          cx: 170,
          cy: 102,
          r: 64,
          numerator,
          denominator,
          fillColor: "#FF8C42",
          strokeColor: "#D96922",
          showDashedPartitions: isDemo,
        })}
        <text x="430" y="22" text-anchor="middle" font-size="14" font-weight="900" fill="#2C6CB5">${esc(t("encounter.math_helpers.fraction_right_pie"))}</text>
        ${drawPieShape({
          cx: 430,
          cy: 102,
          r: 64,
          numerator: compareNumerator,
          denominator,
          fillColor: "#4A90E2",
          strokeColor: "#2C6CB5",
          showDashedPartitions: isDemo,
        })}
      `;
      svgH = 182;
    }
  } else if (isBar) {
    svgContent = drawBarShape({
      x: 130,
      y: 36,
      w: 340,
      h: 62,
      numerator,
      denominator,
      fillColor: "#FF8C42",
      strokeColor: "#D96922",
      showDashedPartitions: isDemo,
    });
    svgH = 130;
  } else {
    svgContent = drawPieShape({
      cx: 300,
      cy: 92,
      r: 72,
      numerator,
      denominator,
      fillColor: "#FF8C42",
      strokeColor: "#D96922",
      showDashedPartitions: isDemo,
    });
    svgH = 180;
  }

  let l2HintHtml = "";
  if (isDemo) {
    const hintText = isCompare
      ? t("encounter.math_helpers.fraction_compare_hint", {
          den: denominator,
          num: numerator,
          cmpNum: compareNumerator,
        })
      : t("encounter.math_helpers.fraction_identify_hint", {
          den: denominator,
          num: numerator,
        });
    l2HintHtml = `
      <div
        class="mq-pill"
        style="background:#FFF1B8;border-color:#C9981B;color:#7D5900;"
        data-testid="fraction-l2-hint"
      >
        ${esc(hintText)}
      </div>
    `;
  }

  const caption = !lock1Passed
    ? t("encounter.math_helpers.fraction_lock1_caption")
    : isCompare
    ? compareGoal === "smaller"
      ? t("encounter.math_helpers.fraction_compare_smaller_caption")
      : t("encounter.math_helpers.fraction_compare_bigger_caption")
    : t("encounter.math_helpers.fraction_identify_caption");

  containerEl.innerHTML = `
    <div
      class="mq-visual-board"
      data-testid="fraction-board"
      data-layout="${esc(layoutFrame)}"
      data-op="${esc(payload?.op || (isCompare ? "fraction_compare" : "fraction_identify"))}"
      data-scaffold="${esc(scaffoldLevel)}"
    >
      <svg viewBox="0 0 600 ${svgH}" width="100%" style="max-width:600px;" role="img" aria-label="${esc(t("encounter.math_helpers.fraction_aria"))}">
        ${svgContent}
      </svg>
      ${l2HintHtml}
      <div style="font-weight:800;color:var(--ink-muted);font-size:0.98rem;">
        ${esc(caption)}
      </div>
    </div>
  `;
}
