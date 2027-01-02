/**
 * Meow Quest V1.2 — Centimeter & Meter Ruler SVG (S31-S35 & S50)
 *
 * Modes:
 *   - add: 0-aligned segments joined end-to-end (0 -> a -> a+b).
 *   - sub: non-0-start measurement bar from tick b to tick a (data-testid="ruler-non0-start").
 *   - cmp_diff: two 0-aligned bars with dashed difference highlight (data-testid="ruler-diff-hint").
 *   - m_to_cm: meter-to-centimeter conversion bar (data-testid="ruler-meter-hint").
 */

import { t } from "../i18n.js";

function esc(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function drawRulerTrack({ x0 = 44, x1 = 596, rulerY = 128, maxTick = 20 }) {
  const span = x1 - x0;
  const safeMax = Math.max(5, maxTick);
  const labelStep = safeMax <= 12 ? 1 : safeMax <= 25 ? 2 : 5;
  const minorStep = safeMax <= 30 ? 1 : 2;

  let ticksHtml = "";
  for (let t = 0; t <= safeMax; t += minorStep) {
    const tx = x0 + (t / safeMax) * span;
    const isMajor = t % labelStep === 0 || t === safeMax;
    const isFive = t % 5 === 0;
    const tickLen = isMajor ? 16 : isFive ? 12 : 7;
    ticksHtml += `<line x1="${tx.toFixed(1)}" y1="${rulerY}" x2="${tx.toFixed(1)}" y2="${rulerY + tickLen}" stroke="#3A2C22" stroke-width="${isMajor ? 2.2 : 1.2}" />`;
    if (isMajor) {
      ticksHtml += `<text x="${tx.toFixed(1)}" y="${rulerY + 32}" text-anchor="middle" font-size="12" font-weight="800" fill="#3A2C22">${t}</text>`;
    }
  }

  return `
    <g>
      <rect x="${x0 - 12}" y="${rulerY}" width="${span + 24}" height="42" rx="8" fill="#FFF1B8" stroke="#C9981B" stroke-width="2.5" />
      ${ticksHtml}
      <text x="${x1 + 14}" y="${rulerY + 26}" font-size="12" font-weight="900" fill="#9A6F08">cm</text>
    </g>
  `;
}

export function renderRulerMeasureSvg(
  containerEl,
  {
    visualGroups = [],
    op = "add",
    scaffoldLevel = "L0",
    closureSpec = null,
    handDemoActive = false,
  } = {}
) {
  if (!containerEl) return;

  const a = Math.max(0, Number(visualGroups?.[0] ?? 0));
  const b = Math.max(0, Number(visualGroups?.[1] ?? 0));
  const isDemo =
    scaffoldLevel === "L2" ||
    scaffoldLevel === "guided_completion" ||
    Boolean(closureSpec) ||
    handDemoActive;

  const x0 = 44;
  const x1 = 592;
  const span = x1 - x0;
  let svgContent = "";
  let svgH = 188;
  let caption = "";

  if (op === "m_to_cm") {
    const meters = Math.max(1, a);
    const extraCm = b;
    const totalCm = meters * 100 + extraCm;
    const meterPx = 330;
    const cmPx = Math.min(180, Math.max(48, Math.round((extraCm / 100) * meterPx)));
    const startX = 44;

    svgContent = `
      <g data-testid="ruler-meter-hint">
        <rect x="${startX}" y="22" width="${meterPx}" height="40" rx="10" fill="#FF8C42" stroke="#D96922" stroke-width="2.8" />
        <text x="${startX + meterPx / 2}" y="47" text-anchor="middle" font-size="15" font-weight="900" fill="#FFFFFF">${esc(t("encounter.math_helpers.ruler_meters_cm_eq", { meters, cm: meters * 100 }))}</text>
        <rect x="${startX + meterPx + 8}" y="22" width="${cmPx}" height="40" rx="10" fill="#4A90E2" stroke="#2C6CB5" stroke-width="2.8" />
        <text x="${startX + meterPx + 8 + cmPx / 2}" y="47" text-anchor="middle" font-size="15" font-weight="900" fill="#FFFFFF">${esc(t("encounter.math_helpers.ruler_plus_cm", { extraCm }))}</text>

        <rect x="${startX}" y="78" width="548" height="44" rx="12" fill="rgba(247, 201, 72, 0.16)" stroke="#C9981B" stroke-width="2.5" stroke-dasharray="6 4" />
        <text x="${startX + 274}" y="105" text-anchor="middle" font-size="15" font-weight="900" fill="#9A6F08">
          ${esc(isDemo ? t("encounter.math_helpers.ruler_meter_demo_box", { meterCm: meters * 100, extraCm, totalCm }) : t("encounter.math_helpers.ruler_meter_hint"))}
        </text>
      </g>
      <rect x="${startX - 8}" y="136" width="564" height="36" rx="8" fill="#FFF1B8" stroke="#C9981B" stroke-width="2.4" />
      <text x="${startX + 12}" y="159" font-size="13" font-weight="900" fill="#7D5900">0 cm</text>
      <text x="${startX + meterPx}" y="159" text-anchor="middle" font-size="13" font-weight="900" fill="#7D5900">${meters * 100} cm</text>
      <text x="${startX + meterPx + cmPx}" y="159" text-anchor="end" font-size="13" font-weight="900" fill="#2C6CB5">${totalCm} cm</text>
    `;
    svgH = 186;
    caption = isDemo
      ? t("encounter.math_helpers.ruler_meter_demo_caption", {
          meters,
          extraCm,
          meterCm: meters * 100,
          totalCm,
        })
      : t("encounter.math_helpers.ruler_meter_caption", { meters, extraCm });
  } else if (op === "sub") {
    // Non-0-start ruler measurement: bar spans from startTick (b) to endTick (a)
    const startTick = Math.min(a, b);
    const endTick = Math.max(a, b);
    const maxTick = Math.max(15, Math.ceil(endTick / 5) * 5);
    const startPx = x0 + (startTick / maxTick) * span;
    const endPx = x0 + (endTick / maxTick) * span;
    const barW = Math.max(18, endPx - startPx);
    const diffLen = endTick - startTick;

    svgContent = `
      <g data-testid="ruler-non0-start">
        <line x1="${startPx.toFixed(1)}" y1="44" x2="${startPx.toFixed(1)}" y2="128" stroke="#C9981B" stroke-width="3" stroke-dasharray="5 4" />
        <line x1="${endPx.toFixed(1)}" y1="44" x2="${endPx.toFixed(1)}" y2="128" stroke="#C9981B" stroke-width="3" stroke-dasharray="5 4" />
        <rect x="${startPx.toFixed(1)}" y="56" width="${barW.toFixed(1)}" height="36" rx="9" fill="#FF8C42" stroke="#D96922" stroke-width="2.8" />
        <text x="${startPx.toFixed(1)}" y="34" text-anchor="middle" font-size="14" font-weight="900" fill="#9A6F08">${esc(t("encounter.math_helpers.ruler_start_tick", { tick: startTick }))}</text>
        <text x="${endPx.toFixed(1)}" y="34" text-anchor="middle" font-size="14" font-weight="900" fill="#2C6CB5">${esc(t("encounter.math_helpers.ruler_end_tick", { tick: endTick }))}</text>
        ${
          isDemo
            ? `<text x="${(startPx + barW / 2).toFixed(1)}" y="79" text-anchor="middle" font-size="14" font-weight="900" fill="#FFFFFF">${endTick} − ${startTick} ＝ ${diffLen} cm</text>`
            : `<text x="${(startPx + barW / 2).toFixed(1)}" y="79" text-anchor="middle" font-size="14" font-weight="900" fill="#FFFFFF">${esc(t("encounter.math_helpers.ruler_how_long_label"))}</text>`
        }
      </g>
      ${drawRulerTrack({ x0, x1, rulerY: 128, maxTick })}
    `;
    caption = isDemo
      ? t("encounter.math_helpers.ruler_non0_demo_caption", {
          start: startTick,
          end: endTick,
          diff: diffLen,
        })
      : t("encounter.math_helpers.ruler_non0_hint");
  } else if (op === "cmp_diff") {
    const maxVal = Math.max(a, b);
    const minVal = Math.min(a, b);
    const maxTick = Math.max(10, Math.ceil(maxVal / 5) * 5);
    const wA = Math.max(14, (a / maxTick) * span);
    const wB = Math.max(14, (b / maxTick) * span);
    const minPx = x0 + (minVal / maxTick) * span;
    const maxPx = x0 + (maxVal / maxTick) * span;
    const diffW = Math.max(12, maxPx - minPx);

    svgContent = `
      <text x="16" y="42" font-size="15" font-weight="900" fill="#D96922">${a}cm</text>
      <rect x="${x0}" y="22" width="${wA.toFixed(1)}" height="30" rx="8" fill="#FF8C42" stroke="#D96922" stroke-width="2.5" />

      <text x="16" y="84" font-size="15" font-weight="900" fill="#2C6CB5">${b}cm</text>
      <rect x="${x0}" y="64" width="${wB.toFixed(1)}" height="30" rx="8" fill="#4A90E2" stroke="#2C6CB5" stroke-width="2.5" />

      <g data-testid="ruler-diff-hint">
        <line x1="${minPx.toFixed(1)}" y1="14" x2="${minPx.toFixed(1)}" y2="128" stroke="#C9981B" stroke-width="2.8" stroke-dasharray="5 4" />
        <rect x="${minPx.toFixed(1)}" y="16" width="${diffW.toFixed(1)}" height="84" rx="8" fill="rgba(247, 201, 72, 0.22)" stroke="#C9981B" stroke-width="2.5" stroke-dasharray="6 4" />
        <text x="${(minPx + diffW / 2).toFixed(1)}" y="116" text-anchor="middle" font-size="13" font-weight="900" fill="#9A6F08">
          ${esc(isDemo ? t("encounter.math_helpers.ruler_diff_cm_badge", { diff: maxVal - minVal }) : t("encounter.math_helpers.ruler_diff_badge"))}
        </text>
      </g>
      ${drawRulerTrack({ x0, x1, rulerY: 128, maxTick })}
    `;
    caption = isDemo
      ? t("encounter.math_helpers.ruler_diff_demo_caption", {
          max: maxVal,
          min: minVal,
          diff: maxVal - minVal,
        })
      : t("encounter.math_helpers.ruler_diff_hint");
  } else {
    // op === "add": 0-aligned segments joined end-to-end
    const total = a + b;
    const maxTick = Math.max(10, Math.ceil(total / 5) * 5);
    const wA = Math.max(14, (a / maxTick) * span);
    const wB = Math.max(14, (b / maxTick) * span);
    const joinX = x0 + wA;

    svgContent = `
      <rect x="${x0}" y="52" width="${wA.toFixed(1)}" height="36" rx="8" fill="#FF8C42" stroke="#D96922" stroke-width="2.8" />
      <text x="${(x0 + wA / 2).toFixed(1)}" y="75" text-anchor="middle" font-size="14" font-weight="900" fill="#FFFFFF">${a} cm</text>

      <rect x="${joinX.toFixed(1)}" y="52" width="${wB.toFixed(1)}" height="36" rx="8" fill="#4A90E2" stroke="#2C6CB5" stroke-width="2.8" />
      <text x="${(joinX + wB / 2).toFixed(1)}" y="75" text-anchor="middle" font-size="14" font-weight="900" fill="#FFFFFF">${b} cm</text>

      <line x1="${x0}" y1="36" x2="${x0}" y2="128" stroke="#D96922" stroke-width="2.5" stroke-dasharray="4 3" />
      <line x1="${(joinX + wB).toFixed(1)}" y1="36" x2="${(joinX + wB).toFixed(1)}" y2="128" stroke="#2C6CB5" stroke-width="2.5" stroke-dasharray="4 3" />
      ${
        isDemo
          ? `<text x="${(x0 + (wA + wB) / 2).toFixed(1)}" y="34" text-anchor="middle" font-size="15" font-weight="900" fill="#9A6F08">${esc(t("encounter.math_helpers.ruler_add_demo_label", { a, b, total }))}</text>`
          : `<text x="${(x0 + (wA + wB) / 2).toFixed(1)}" y="34" text-anchor="middle" font-size="14" font-weight="800" fill="#766150">${esc(t("encounter.math_helpers.ruler_add_prompt_label"))}</text>`
      }
      ${drawRulerTrack({ x0, x1, rulerY: 128, maxTick })}
    `;
    caption = isDemo
      ? t("encounter.math_helpers.ruler_add_demo_caption", { a, b, total })
      : t("encounter.math_helpers.ruler_add_caption", { a, b });
  }

  containerEl.innerHTML = `
    <div
      class="mq-visual-board"
      data-testid="ruler-measure-board"
      data-layout="ruler_measure_v1"
      data-op="${esc(op)}"
      data-scaffold="${esc(scaffoldLevel)}"
    >
      <svg viewBox="0 0 640 ${svgH}" width="100%" style="max-width:640px;" role="img" aria-label="${esc(t("encounter.math_helpers.ruler_aria"))}">
        ${svgContent}
      </svg>
      <div style="font-weight:800;color:var(--ink-muted);font-size:0.98rem;">
        ${esc(caption)}
      </div>
    </div>
  `;
}
