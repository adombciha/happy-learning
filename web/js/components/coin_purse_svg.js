/**
 * Meow Quest V1.2 — Taiwanese NTD Coin Purse SVG (S26-S30 & S50)
 *
 * Supports NTD denominations: 100 (bill), 50, 10, 5, 1 (coins).
 *   - op === "add": coin combination / shopping sum + ten-making hint (coin-make10-hint) on L2/demo.
 *   - op === "sub": payment purse minus item price + change hint (coin-change-hint).
 */

import { t } from "../i18n.js";

function esc(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

const DENOMS = [100, 50, 10, 5, 1];

function decomposeNtd(amount) {
  let rem = Math.max(0, Math.round(Number(amount) || 0));
  const tokens = [];
  for (const d of DENOMS) {
    const cnt = Math.floor(rem / d);
    if (cnt > 0) {
      for (let i = 0; i < cnt; i += 1) {
        tokens.push(d);
      }
      rem -= cnt * d;
    }
  }
  return tokens;
}

function drawNtdToken({ denom, x, y, crossed = false, dashed = false }) {
  const dashAttr = dashed ? 'stroke-dasharray="4 3"' : "";
  if (denom === 100) {
    const w = 48;
    const h = 28;
    const slash = crossed
      ? `<line x1="${x + 4}" y1="${y + 4}" x2="${x + w - 4}" y2="${y + h - 4}" stroke="#C44A4A" stroke-width="3.2" stroke-linecap="round" />`
      : "";
    return `
      <g opacity="${crossed ? "0.42" : "1"}">
        <rect x="${x}" y="${y}" width="${w}" height="${h}" rx="6" fill="#FFE2E8" stroke="#C7526E" stroke-width="2.2" ${dashAttr} />
        <rect x="${x + 4}" y="${y + 4}" width="${w - 8}" height="${h - 8}" rx="3" fill="none" stroke="#F47C98" stroke-width="1.2" />
        <text x="${x + w / 2}" y="${y + 19}" text-anchor="middle" font-size="13" font-weight="900" fill="#9E2D49">100</text>
      </g>
      ${slash}
    `;
  }

  const styles = {
    50: { r: 19, fill: "#FFE48A", stroke: "#C9981B", text: "#7D5900", fontSize: 13 },
    10: { r: 17, fill: "#E9EEF5", stroke: "#68778C", text: "#364354", fontSize: 12 },
    5: { r: 15, fill: "#F1DFCE", stroke: "#9C7553", text: "#63462D", fontSize: 12 },
    1: { r: 13, fill: "#F8C299", stroke: "#B8662E", text: "#783B12", fontSize: 11 },
  };
  const st = styles[denom] || styles[1];
  const cx = x + st.r;
  const cy = y + 18;
  const slash = crossed
    ? `<line x1="${cx - st.r + 3}" y1="${cy - st.r + 3}" x2="${cx + st.r - 3}" y2="${cy + st.r - 3}" stroke="#C44A4A" stroke-width="3.2" stroke-linecap="round" />`
    : "";

  return `
    <g opacity="${crossed ? "0.42" : "1"}">
      <circle cx="${cx}" cy="${cy}" r="${st.r}" fill="${st.fill}" stroke="${st.stroke}" stroke-width="2.4" ${dashAttr} />
      <circle cx="${cx}" cy="${cy}" r="${st.r - 3.5}" fill="none" stroke="${st.stroke}" stroke-width="1" opacity="0.45" />
      <text x="${cx}" y="${cy + 4.5}" text-anchor="middle" font-size="${st.fontSize}" font-weight="900" fill="${st.text}">${denom}</text>
    </g>
    ${slash}
  `;
}

function renderPurseTokens({ tokens, startX, startY, boxW, crossedDenomCounts = null }) {
  let html = "";
  let curX = startX;
  let curY = startY;
  const maxX = startX + boxW - 16;
  const remainingCross = { ...(crossedDenomCounts || {}) };

  for (const denom of tokens) {
    const tokenW = denom === 100 ? 52 : denom === 50 ? 42 : denom === 10 ? 38 : denom === 5 ? 34 : 30;
    if (curX + tokenW > maxX) {
      curX = startX;
      curY += 44;
    }
    let crossed = false;
    if ((remainingCross[denom] || 0) > 0) {
      crossed = true;
      remainingCross[denom] -= 1;
    }
    html += drawNtdToken({ denom, x: curX, y: curY, crossed });
    curX += tokenW;
  }
  return { html, rowsHeight: Math.max(46, curY - startY + 46) };
}

export function renderCoinPurseSvg(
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

  let svgContent = "";
  let svgH = 196;
  let caption = "";

  if (op === "sub") {
    const tokensA = decomposeNtd(a);
    const tokensB = decomposeNtd(b);
    const purseA = renderPurseTokens({ tokens: tokensA, startX: 30, startY: 54, boxW: 252 });
    const purseB = renderPurseTokens({ tokens: tokensB, startX: 342, startY: 54, boxW: 242 });
    const purseH = Math.max(82, purseA.rowsHeight + 18, purseB.rowsHeight + 18);

    const changeHintY = 42 + purseH + 14;
    const changeAmt = Math.max(0, a - b);
    const changeTokens = decomposeNtd(changeAmt);
    const changePreview = isDemo
      ? renderPurseTokens({ tokens: changeTokens, startX: 250, startY: changeHintY + 8, boxW: 326 })
      : { html: "", rowsHeight: 44 };
    const hintH = Math.max(52, isDemo ? changePreview.rowsHeight + 14 : 52);

    svgH = changeHintY + hintH + 16;

    svgContent = `
      <!-- Payment Purse (a) -->
      <rect x="18" y="38" width="268" height="${purseH}" rx="16" fill="#FFFDF7" stroke="#FF8C42" stroke-width="3" />
      <text x="30" y="26" font-size="16" font-weight="900" fill="#D96922">${esc(t("encounter.math_helpers.coin_paid_label", { amount: a }))}</text>
      ${purseA.html}

      <text x="308" y="${38 + purseH / 2 + 8}" text-anchor="middle" font-size="28" font-weight="900" fill="#3A2C22">−</text>

      <!-- Price Tag (b) -->
      <rect x="330" y="38" width="256" height="${purseH}" rx="16" fill="#EDF5FF" stroke="#4A90E2" stroke-width="3" />
      <text x="342" y="26" font-size="16" font-weight="900" fill="#2C6CB5">${esc(t("encounter.math_helpers.coin_spent_label", { amount: b }))}</text>
      ${purseB.html}

      <!-- Change Hint -->
      <g data-testid="coin-change-hint">
        <rect x="18" y="${changeHintY}" width="568" height="${hintH}" rx="14" fill="rgba(247, 201, 72, 0.16)" stroke="#C9981B" stroke-width="2.6" stroke-dasharray="6 4" />
        <text x="34" y="${changeHintY + 31}" font-size="15" font-weight="900" fill="#9A6F08">
          ${esc(isDemo ? t("encounter.math_helpers.coin_change_demo_label", { a, b, change: changeAmt }) : t("encounter.math_helpers.coin_change_hint"))}
        </text>
        ${isDemo ? changePreview.html : ""}
      </g>
    `;
    caption = isDemo
      ? t("encounter.math_helpers.coin_change_demo_caption", { a, b, change: changeAmt })
      : t("encounter.math_helpers.coin_change_caption", { a, b });
  } else {
    // op === "add"
    const hasTwoGroups = b > 0;
    const tokensA = decomposeNtd(a);
    const tokensB = decomposeNtd(b);

    let purseH = 92;
    let bodyHtml = "";

    if (hasTwoGroups) {
      const purseA = renderPurseTokens({ tokens: tokensA, startX: 30, startY: 54, boxW: 252 });
      const purseB = renderPurseTokens({ tokens: tokensB, startX: 342, startY: 54, boxW: 242 });
      purseH = Math.max(82, purseA.rowsHeight + 18, purseB.rowsHeight + 18);
      bodyHtml = `
        <rect x="18" y="38" width="268" height="${purseH}" rx="16" fill="#FFFDF7" stroke="#FF8C42" stroke-width="3" />
        <text x="30" y="26" font-size="16" font-weight="900" fill="#D96922">${esc(t("encounter.math_helpers.coin_left_label", { amount: a }))}</text>
        ${purseA.html}

        <text x="308" y="${38 + purseH / 2 + 8}" text-anchor="middle" font-size="28" font-weight="900" fill="#3A2C22">＋</text>

        <rect x="330" y="38" width="256" height="${purseH}" rx="16" fill="#EDF5FF" stroke="#4A90E2" stroke-width="3" />
        <text x="342" y="26" font-size="16" font-weight="900" fill="#2C6CB5">${esc(t("encounter.math_helpers.coin_right_label", { amount: b }))}</text>
        ${purseB.html}
      `;
    } else {
      const purseA = renderPurseTokens({ tokens: tokensA, startX: 40, startY: 54, boxW: 520 });
      purseH = Math.max(82, purseA.rowsHeight + 18);
      bodyHtml = `
        <rect x="24" y="38" width="552" height="${purseH}" rx="16" fill="#FFFDF7" stroke="#FF8C42" stroke-width="3" />
        <text x="34" y="26" font-size="16" font-weight="900" fill="#D96922">${esc(t("encounter.math_helpers.coin_purse_total_label"))}</text>
        ${purseA.html}
      `;
    }

    let make10Html = "";
    const hintY = 42 + purseH + 14;
    if (isDemo) {
      const totalAmt = a + b;
      const bundledTokens = decomposeNtd(totalAmt);
      const bundled = renderPurseTokens({
        tokens: bundledTokens,
        startX: 256,
        startY: hintY + 8,
        boxW: 320,
      });
      const hintH = Math.max(54, bundled.rowsHeight + 14);
      make10Html = `
        <g data-testid="coin-make10-hint">
          <rect x="18" y="${hintY}" width="568" height="${hintH}" rx="14" fill="rgba(247, 201, 72, 0.16)" stroke="#C9981B" stroke-width="2.6" stroke-dasharray="6 4" />
          <text x="34" y="${hintY + 32}" font-size="15" font-weight="900" fill="#9A6F08">
            ${esc(t("encounter.math_helpers.coin_make10_total_label", { total: totalAmt }))}
          </text>
          ${bundled.html}
        </g>
      `;
      svgH = hintY + hintH + 16;
      caption = t("encounter.math_helpers.coin_make10_demo_caption", { total: totalAmt });
    } else {
      svgH = 42 + purseH + 22;
      caption = hasTwoGroups
        ? t("encounter.math_helpers.coin_add_two_caption", { a, b })
        : t("encounter.math_helpers.coin_count_caption");
    }

    svgContent = `${bodyHtml}${make10Html}`;
  }

  containerEl.innerHTML = `
    <div
      class="mq-visual-board"
      data-testid="coin-purse-board"
      data-layout="coin_purse_v1"
      data-op="${esc(op)}"
      data-scaffold="${esc(scaffoldLevel)}"
    >
      <svg viewBox="0 0 600 ${svgH}" width="100%" style="max-width:600px;" role="img" aria-label="${esc(t("encounter.math_helpers.coin_purse_aria"))}">
        ${svgContent}
      </svg>
      <div style="font-weight:800;color:var(--ink-muted);font-size:0.98rem;">
        ${esc(caption)}
      </div>
    </div>
  `;
}
