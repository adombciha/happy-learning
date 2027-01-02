/**
 * Meow Quest V1.2 — Group Array & Fair-Share Basket SVG (S11-S15, S18-S20, S36-S40, S43, S45, S50)
 *
 * Modes:
 *   1. Equal-group multiplication arrays (group_array_v1, group_array_5split_v1)
 *      including S13 6-9 dashed 5-split hint (data-testid="mul-5split-hint").
 *   2. Fair-share basket division (group_basket_div_v1) with baskets (div-basket)
 *      and distributed items on L2 / guided / demo (div-basket-items).
 *   3. Missing-factor multiplication (group_array_missing_v1) with mul-missing-hint.
 *   4. Two-step multiplication (group_array_2step_v1) for mul_add (mul-2step-add) and mul_sub (mul-2step-sub).
 *   5. Division with remainder (group_basket_rem_v1) with div-basket-items + div-remainder-tray.
 */

import { t } from "../i18n.js";

function esc(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function renderDotsInTray({
  x,
  y,
  w,
  h,
  count,
  crossedCount = 0,
  splitAtFive = false,
  dotColor = "#FF8C42",
  strokeColor = "#D96922",
}) {
  const perRow = Math.min(5, Math.max(1, count));
  const rows = Math.ceil(count / 5);
  const dotR = rows > 1 ? 6 : 7.5;
  const colGap = Math.min(18, Math.max(12, (w - 16) / Math.max(1, perRow)));
  const rowGap = splitAtFive && count >= 6 ? 24 : 18;
  const gridW = (perRow - 1) * colGap;
  const startX = x + w / 2 - gridW / 2;
  const startY = y + (rows <= 1 ? h / 2 : 20);

  let dots = "";
  for (let i = 0; i < count; i += 1) {
    const col = i % 5;
    const row = Math.floor(i / 5);
    const cx = startX + col * colGap;
    const cy = startY + row * rowGap;
    const isCrossed = crossedCount > 0 && i >= count - crossedCount;
    const fill = splitAtFive && i >= 5 ? "#4A90E2" : dotColor;
    const stroke = splitAtFive && i >= 5 ? "#2C6CB5" : strokeColor;
    dots += `<circle cx="${cx.toFixed(1)}" cy="${cy.toFixed(1)}" r="${dotR}" fill="${esc(fill)}" stroke="${esc(stroke)}" stroke-width="1.8" opacity="${isCrossed ? "0.38" : "1"}" />`;
    if (isCrossed) {
      dots += `<line x1="${(cx - dotR + 1).toFixed(1)}" y1="${(cy - dotR + 1).toFixed(1)}" x2="${(cx + dotR - 1).toFixed(1)}" y2="${(cy + dotR - 1).toFixed(1)}" stroke="#C44A4A" stroke-width="2.8" stroke-linecap="round" />`;
    }
  }

  let divider = "";
  if (splitAtFive && count >= 6) {
    const divY = startY + 11;
    divider = `<line x1="${x + 10}" y1="${divY}" x2="${x + w - 10}" y2="${divY}" stroke="#C9981B" stroke-width="2.5" stroke-dasharray="5 4" />`;
  }

  return `${dots}${divider}`;
}

export function renderGroupArraySvg(
  containerEl,
  {
    layoutFrame = "group_array_v1",
    visualGroups = [],
    op = "mul",
    scaffoldLevel = "L0",
    closureSpec = null,
    handDemoActive = false,
  } = {}
) {
  if (!containerEl) return;

  const g0 = Math.max(1, Number(visualGroups?.[0] ?? 1));
  const g1 = Math.max(1, Number(visualGroups?.[1] ?? 1));
  const g2 = Math.max(0, Number(visualGroups?.[2] ?? 0));
  const isDemo =
    scaffoldLevel === "L2" ||
    scaffoldLevel === "guided_completion" ||
    Boolean(closureSpec) ||
    handDemoActive;

  // Mode 2 & Mode 5: Fair-Share Basket Division (exact or with remainder)
  if (layoutFrame === "group_basket_div_v1" || layoutFrame === "group_basket_rem_v1") {
    const isRemMode = layoutFrame === "group_basket_rem_v1" || op === "div_rem";
    const total = g0;
    const baskets = Math.max(1, Math.min(9, g1));
    const perBasket = Math.floor(total / baskets);
    const remainder = total % baskets;
    const showDistributed = isDemo;

    // Top supply tray
    const supplyCols = Math.min(12, total);
    const supplyRows = Math.ceil(total / supplyCols);
    const supplyDotR = total > 24 ? 5.5 : 7;
    const supplyGapX = total > 24 ? 17 : 22;
    const supplyGapY = 17;
    const supplyStartX = 300 - ((supplyCols - 1) * supplyGapX) / 2;
    const supplyStartY = 26;

    let supplyDots = "";
    for (let i = 0; i < total; i += 1) {
      const col = i % supplyCols;
      const row = Math.floor(i / supplyCols);
      const cx = supplyStartX + col * supplyGapX;
      const cy = supplyStartY + row * supplyGapY;
      supplyDots += `<circle cx="${cx.toFixed(1)}" cy="${cy.toFixed(1)}" r="${supplyDotR}" fill="#FF8C42" stroke="#D96922" stroke-width="1.6" opacity="${showDistributed ? "0.28" : "1"}" />`;
    }

    const supplyH = Math.max(44, supplyRows * supplyGapY + 20);
    const basketTopY = supplyH + 46;
    const basketGap = 10;
    const basketsZoneW = isRemMode ? 430 : 560;
    const basketW = Math.min(108, Math.floor((basketsZoneW - (baskets - 1) * basketGap) / baskets));
    const totalBasketsW = baskets * basketW + (baskets - 1) * basketGap;
    const basketStartX = isRemMode ? 24 + (basketsZoneW - totalBasketsW) / 2 : 300 - totalBasketsW / 2;
    const basketH = 74;

    let arrowsHtml = "";
    let basketsHtml = "";
    for (let b = 0; b < baskets; b += 1) {
      const bx = basketStartX + b * (basketW + basketGap);
      const centerX = bx + basketW / 2;

      arrowsHtml += `
        <path d="M300,${supplyH + 12} Q${(300 + centerX) / 2},${supplyH + 28} ${centerX},${basketTopY - 4}" fill="none" stroke="#4A90E2" stroke-width="2.4" stroke-dasharray="5 3" />
      `;

      let innerItems = "";
      if (showDistributed && perBasket > 0) {
        const cols = Math.min(4, perBasket);
        const rows = Math.ceil(perBasket / 4);
        const dGapX = Math.min(18, (basketW - 18) / Math.max(1, cols));
        const dGapY = rows > 2 ? 14 : 17;
        const dStartX = centerX - ((cols - 1) * dGapX) / 2;
        const dStartY = basketTopY + 24;
        let itemsSvg = "";
        for (let k = 0; k < perBasket; k += 1) {
          const dc = k % cols;
          const dr = Math.floor(k / cols);
          itemsSvg += `<circle cx="${(dStartX + dc * dGapX).toFixed(1)}" cy="${(dStartY + dr * dGapY).toFixed(1)}" r="${perBasket > 8 ? 4.8 : 6.2}" fill="#58B970" stroke="#3B9150" stroke-width="1.5" />`;
        }
        innerItems = `<g data-testid="div-basket-items">${itemsSvg}</g>`;
      }

      basketsHtml += `
        <g data-testid="div-basket">
          <rect x="${bx}" y="${basketTopY}" width="${basketW}" height="${basketH}" rx="16" fill="#FFFDF7" stroke="#C7A472" stroke-width="3" />
          <path d="M${bx + 8},${basketTopY + 8} L${bx + basketW - 8},${basketTopY + 8}" stroke="#E3C9A2" stroke-width="3" stroke-linecap="round" />
          <text x="${centerX}" y="${basketTopY + basketH + 18}" text-anchor="middle" font-size="13" font-weight="800" fill="#766150">${esc(t("encounter.math_helpers.group_basket_label", { num: b + 1 }))}</text>
          ${innerItems}
        </g>
      `;
    }

    let remTrayHtml = "";
    if (isRemMode) {
      const remX = 470;
      const remW = 112;
      let remDots = "";
      if (showDistributed && remainder > 0) {
        remDots = renderDotsInTray({
          x: remX,
          y: basketTopY,
          w: remW,
          h: basketH,
          count: remainder,
          dotColor: "#C9981B",
          strokeColor: "#9A6F08",
        });
      }
      remTrayHtml = `
        <g data-testid="div-remainder-tray">
          <rect x="${remX}" y="${basketTopY}" width="${remW}" height="${basketH}" rx="16" fill="rgba(247, 201, 72, 0.14)" stroke="#C9981B" stroke-width="2.8" stroke-dasharray="6 4" />
          ${remDots}
          <text x="${remX + remW / 2}" y="${basketTopY + basketH + 18}" text-anchor="middle" font-size="13" font-weight="900" fill="#9A6F08">
            ${esc(showDistributed ? t("encounter.math_helpers.group_remainder_left", { count: remainder }) : t("encounter.math_helpers.group_remainder_label"))}
          </text>
        </g>
      `;
    }

    const svgH = basketTopY + basketH + 30;
    const caption = isRemMode
      ? showDistributed
        ? t("encounter.math_helpers.group_div_rem_demo_caption", { perBasket, remainder })
        : t("encounter.math_helpers.group_div_rem_caption", { total, baskets })
      : showDistributed
      ? t("encounter.math_helpers.group_div_demo_caption", { perBasket })
      : t("encounter.math_helpers.group_div_caption", { total, baskets });

    containerEl.innerHTML = `
      <div
        class="mq-visual-board"
        data-testid="group-array-board"
        data-layout="${esc(layoutFrame)}"
        data-op="${esc(op)}"
        data-scaffold="${esc(scaffoldLevel)}"
      >
        <svg viewBox="0 0 600 ${svgH}" width="100%" style="max-width:600px;" role="img" aria-label="${esc(t("encounter.math_helpers.group_basket_aria"))}">
          <rect x="30" y="10" width="540" height="${supplyH}" rx="14" fill="#FFF6E5" stroke="#E3C9A2" stroke-width="2.5" />
          ${supplyDots}
          ${arrowsHtml}
          ${basketsHtml}
          ${remTrayHtml}
        </svg>
        <div style="font-weight:800;color:var(--ink-muted);font-size:0.98rem;">
          ${esc(caption)}
        </div>
      </div>
    `;
    return;
  }

  // Mode 3: Missing-Factor Multiplication (? x b = total)
  if (layoutFrame === "group_array_missing_v1" || op === "missing_mul") {
    const total = g0;
    const perGroup = Math.max(1, g1);
    const groupCount = Math.max(1, Math.floor(total / perGroup));
    const supplyCols = Math.min(12, total);
    const supplyRows = Math.ceil(total / supplyCols);
    const supplyGapX = total > 24 ? 18 : 22;
    const supplyGapY = 17;
    const supplyStartX = 300 - ((supplyCols - 1) * supplyGapX) / 2;
    const supplyStartY = 26;

    let supplyDots = "";
    for (let i = 0; i < total; i += 1) {
      const col = i % supplyCols;
      const row = Math.floor(i / supplyCols);
      const cx = supplyStartX + col * supplyGapX;
      const cy = supplyStartY + row * supplyGapY;
      supplyDots += `<circle cx="${cx.toFixed(1)}" cy="${cy.toFixed(1)}" r="${total > 24 ? 5.5 : 6.8}" fill="#FF8C42" stroke="#D96922" stroke-width="1.6" opacity="${isDemo ? "0.28" : "1"}" />`;
    }

    const supplyH = Math.max(44, supplyRows * supplyGapY + 20);
    const hintY = supplyH + 22;
    let hintContent = "";
    let svgH = hintY + 112;

    if (isDemo) {
      const cols = Math.min(5, groupCount);
      const rows = Math.ceil(groupCount / 5);
      const trayW = Math.min(104, Math.floor((540 - (cols - 1) * 10) / cols));
      const trayH = perGroup > 5 ? 64 : 50;
      const gap = 10;
      for (let g = 0; g < groupCount; g += 1) {
        const col = g % 5;
        const row = Math.floor(g / 5);
        const rowCount = row === rows - 1 ? groupCount - row * 5 : 5;
        const rowStartX = 300 - (rowCount * trayW + (rowCount - 1) * gap) / 2;
        const tx = rowStartX + col * (trayW + gap);
        const ty = hintY + row * (trayH + 12);
        hintContent += `
          <rect x="${tx}" y="${ty}" width="${trayW}" height="${trayH}" rx="12" fill="#FFFDF7" stroke="#58B970" stroke-width="2.5" />
          ${renderDotsInTray({ x: tx, y: ty, w: trayW, h: trayH, count: perGroup, dotColor: "#58B970", strokeColor: "#3B9150" })}
        `;
      }
      svgH = hintY + rows * (trayH + 12) + 28;
    } else {
      hintContent = `
        <rect x="70" y="${hintY}" width="130" height="68" rx="14" fill="#FFFDF7" stroke="#FF8C42" stroke-width="2.8" />
        ${renderDotsInTray({ x: 70, y: hintY, w: 130, h: 68, count: Math.min(9, perGroup), dotColor: "#FF8C42", strokeColor: "#D96922" })}
        <text x="135" y="${hintY + 86}" text-anchor="middle" font-size="13" font-weight="800" fill="#D96922">${esc(t("encounter.math_helpers.group_per_group_label", { perGroup }))}</text>
        <text x="235" y="${hintY + 42}" text-anchor="middle" font-size="24" font-weight="900" fill="#3A2C22">×</text>
        <rect x="270" y="${hintY}" width="130" height="68" rx="14" fill="rgba(247, 201, 72, 0.16)" stroke="#C9981B" stroke-width="3" stroke-dasharray="6 4" />
        <text x="335" y="${hintY + 44}" text-anchor="middle" font-size="26" font-weight="900" fill="#9A6F08">${esc(t("encounter.math_helpers.group_unknown_groups_label"))}</text>
        <text x="435" y="${hintY + 42}" text-anchor="middle" font-size="24" font-weight="900" fill="#3A2C22">＝</text>
        <text x="498" y="${hintY + 44}" text-anchor="middle" font-size="24" font-weight="900" fill="#2C6CB5">${total}</text>
      `;
    }

    const caption = isDemo
      ? t("encounter.math_helpers.group_missing_demo_caption", { total, perGroup, groups: groupCount })
      : t("encounter.math_helpers.group_missing_caption", { total, perGroup });

    containerEl.innerHTML = `
      <div
        class="mq-visual-board"
        data-testid="group-array-board"
        data-layout="${esc(layoutFrame)}"
        data-op="${esc(op)}"
        data-scaffold="${esc(scaffoldLevel)}"
      >
        <svg viewBox="0 0 600 ${svgH}" width="100%" style="max-width:600px;" role="img" aria-label="${esc(t("encounter.math_helpers.group_array_aria"))}">
          <rect x="30" y="10" width="540" height="${supplyH}" rx="14" fill="#FFF6E5" stroke="#E3C9A2" stroke-width="2.5" />
          ${supplyDots}
          <g data-testid="mul-missing-hint">
            ${hintContent}
          </g>
        </svg>
        <div style="font-weight:800;color:var(--ink-muted);font-size:0.98rem;">
          ${esc(caption)}
        </div>
      </div>
    `;
    return;
  }

  // Mode 4: Two-Step Multiplication (mul_add: a*b + c, mul_sub: a*b - c)
  if (layoutFrame === "group_array_2step_v1" || op === "mul_add" || op === "mul_sub") {
    const groups = Math.min(9, g0);
    const perGroup = Math.min(9, g1);
    const extraC = Math.max(0, g2);
    const isSub = op === "mul_sub";

    const cols = Math.min(5, groups);
    const rows = Math.ceil(groups / 5);
    const leftAreaW = isSub ? 556 : 420;
    const gap = 10;
    const trayW = Math.min(96, Math.floor((leftAreaW - (cols - 1) * gap) / cols));
    const trayH = perGroup > 5 ? 64 : 52;
    const startX = isSub ? 300 - (cols * trayW + (cols - 1) * gap) / 2 : 20;

    let remToCross = isSub ? extraC : 0;
    let traysHtml = "";
    for (let idx = groups - 1; idx >= 0; idx -= 1) {
      const col = idx % 5;
      const row = Math.floor(idx / 5);
      const tx = startX + col * (trayW + gap);
      const ty = 22 + row * (trayH + 14);
      const crossHere = isSub ? Math.min(perGroup, remToCross) : 0;
      remToCross = Math.max(0, remToCross - crossHere);
      traysHtml =
        `
        <g data-testid="array-group-item">
          <rect x="${tx}" y="${ty}" width="${trayW}" height="${trayH}" rx="12" fill="#FFFDF7" stroke="#FF8C42" stroke-width="2.5" />
          ${renderDotsInTray({
            x: tx,
            y: ty,
            w: trayW,
            h: trayH,
            count: perGroup,
            crossedCount: crossHere,
            dotColor: "#FF8C42",
            strokeColor: "#D96922",
          })}
        </g>
      ` + traysHtml;
    }

    const arraysBottomY = 22 + rows * (trayH + 14);
    let step2Html = "";
    let svgH = arraysBottomY + 26;

    if (isSub) {
      step2Html = `
        <g data-testid="mul-2step-sub">
          <rect x="160" y="${arraysBottomY + 4}" width="280" height="40" rx="12" fill="rgba(242, 108, 108, 0.14)" stroke="#C44A4A" stroke-width="2.4" stroke-dasharray="6 4" />
          <text x="300" y="${arraysBottomY + 29}" text-anchor="middle" font-size="15" font-weight="900" fill="#C44A4A">
            ${esc(
              isDemo
                ? t("encounter.math_helpers.group_2step_sub_demo_hint", {
                    groups,
                    perGroup,
                    prod: groups * perGroup,
                    extra: extraC,
                    result: groups * perGroup - extraC,
                  })
                : t("encounter.math_helpers.group_2step_sub_hint", { groups, extra: extraC })
            )}
          </text>
        </g>
      `;
      svgH = arraysBottomY + 56;
    } else {
      const addBoxX = 456;
      const addBoxW = 124;
      const addBoxH = Math.max(66, arraysBottomY - 26);
      step2Html = `
        <text x="438" y="${22 + addBoxH / 2 + 8}" text-anchor="middle" font-size="26" font-weight="900" fill="#3A2C22">＋</text>
        <g data-testid="mul-2step-add">
          <rect x="${addBoxX}" y="22" width="${addBoxW}" height="${addBoxH}" rx="14" fill="#EDF5FF" stroke="#4A90E2" stroke-width="2.8" />
          ${renderDotsInTray({
            x: addBoxX,
            y: 22,
            w: addBoxW,
            h: addBoxH,
            count: Math.min(15, extraC),
            dotColor: "#4A90E2",
            strokeColor: "#2C6CB5",
          })}
          <text x="${addBoxX + addBoxW / 2}" y="${22 + addBoxH + 18}" text-anchor="middle" font-size="14" font-weight="900" fill="#2C6CB5">${esc(t("encounter.math_helpers.group_2step_extra_label", { extra: extraC }))}</text>
        </g>
      `;
      svgH = Math.max(svgH, 22 + addBoxH + 30);
    }

    const caption = isSub
      ? isDemo
        ? t("encounter.math_helpers.group_2step_sub_demo_caption", {
            groups,
            perGroup,
            prod: groups * perGroup,
            extra: extraC,
            result: groups * perGroup - extraC,
          })
        : t("encounter.math_helpers.group_2step_sub_caption", {
            groups,
            perGroup,
            extra: extraC,
          })
      : isDemo
      ? t("encounter.math_helpers.group_2step_add_demo_caption", {
          groups,
          perGroup,
          prod: groups * perGroup,
          extra: extraC,
          result: groups * perGroup + extraC,
        })
      : t("encounter.math_helpers.group_2step_add_caption", {
          groups,
          perGroup,
          extra: extraC,
        });

    containerEl.innerHTML = `
      <div
        class="mq-visual-board"
        data-testid="group-array-board"
        data-layout="${esc(layoutFrame)}"
        data-op="${esc(op)}"
        data-scaffold="${esc(scaffoldLevel)}"
      >
        <svg viewBox="0 0 600 ${svgH}" width="100%" style="max-width:600px;" role="img" aria-label="${esc(t("encounter.math_helpers.group_array_aria"))}">
          ${traysHtml}
          ${step2Html}
        </svg>
        <div style="font-weight:800;color:var(--ink-muted);font-size:0.98rem;">
          ${esc(caption)}
        </div>
      </div>
    `;
    return;
  }

  // Contrast case: op === "add" (two unequal piles separated by +)
  if (op === "add") {
    const pileW = 220;
    const pileH = 120;
    const caption = t("encounter.math_helpers.group_add_unequal_caption", { a: g0, b: g1 });
    containerEl.innerHTML = `
      <div
        class="mq-visual-board"
        data-testid="group-array-board"
        data-layout="${esc(layoutFrame)}"
        data-op="add"
        data-scaffold="${esc(scaffoldLevel)}"
      >
        <svg viewBox="0 0 580 156" width="100%" style="max-width:580px;" role="img" aria-label="${esc(t("encounter.math_helpers.group_array_aria"))}">
          <rect x="24" y="18" width="${pileW}" height="${pileH}" rx="16" fill="#FFF6E5" stroke="#FF8C42" stroke-width="3" />
          ${renderDotsInTray({ x: 24, y: 18, w: pileW, h: pileH, count: Math.min(15, g0), dotColor: "#FF8C42", strokeColor: "#D96922" })}
          <text x="134" y="152" text-anchor="middle" font-size="14" font-weight="800" fill="#D96922">${esc(t("encounter.math_helpers.group_count_label", { count: g0 }))}</text>
          <text x="290" y="88" text-anchor="middle" font-size="32" font-weight="900" fill="#3A2C22">＋</text>
          <rect x="336" y="18" width="${pileW}" height="${pileH}" rx="16" fill="#EDF5FF" stroke="#4A90E2" stroke-width="3" />
          ${renderDotsInTray({ x: 336, y: 18, w: pileW, h: pileH, count: Math.min(15, g1), dotColor: "#4A90E2", strokeColor: "#2C6CB5" })}
          <text x="446" y="152" text-anchor="middle" font-size="14" font-weight="800" fill="#2C6CB5">${esc(t("encounter.math_helpers.group_count_label", { count: g1 }))}</text>
        </svg>
        <div style="font-weight:800;color:var(--ink-muted);font-size:0.98rem;">
          ${esc(caption)}
        </div>
      </div>
    `;
    return;
  }

  // Mode 1: Equal-Group Multiplication Array
  const groups = Math.min(9, g0);
  const perGroup = Math.min(9, g1);
  const use5Split = layoutFrame === "group_array_5split_v1" || groups >= 6 || perGroup >= 6;
  const splitByGroups = use5Split && groups >= 6;
  const splitByItems = use5Split && !splitByGroups && perGroup >= 6;

  let traysHtml = "";
  let splitHintHtml = "";
  let svgH = 156;
  let caption = t("encounter.math_helpers.group_equal_caption", { groups, perGroup });

  if (splitByGroups) {
    const trayW = 102;
    const trayH = perGroup > 5 ? 74 : 58;
    const gap = 12;
    const topStartX = 300 - (5 * trayW + 4 * gap) / 2;

    for (let i = 0; i < 5; i += 1) {
      const tx = topStartX + i * (trayW + gap);
      const ty = 22;
      traysHtml += `
        <g data-testid="array-group-item">
          <rect x="${tx}" y="${ty}" width="${trayW}" height="${trayH}" rx="12" fill="#FFFDF7" stroke="#FF8C42" stroke-width="2.5" />
          ${renderDotsInTray({ x: tx, y: ty, w: trayW, h: trayH, count: perGroup, dotColor: "#FF8C42", strokeColor: "#D96922" })}
        </g>
      `;
    }

    const rem = groups - 5;
    const botStartX = 300 - (rem * trayW + (rem - 1) * gap) / 2;
    const botY = 22 + trayH + 34;
    for (let i = 0; i < rem; i += 1) {
      const tx = botStartX + i * (trayW + gap);
      traysHtml += `
        <g data-testid="array-group-item">
          <rect x="${tx}" y="${botY}" width="${trayW}" height="${trayH}" rx="12" fill="#EDF5FF" stroke="#4A90E2" stroke-width="2.5" />
          ${renderDotsInTray({ x: tx, y: botY, w: trayW, h: trayH, count: perGroup, dotColor: "#4A90E2", strokeColor: "#2C6CB5" })}
        </g>
      `;
    }

    splitHintHtml = `
      <g data-testid="mul-5split-hint">
        <rect x="${topStartX - 8}" y="12" width="${5 * trayW + 4 * gap + 16}" height="${trayH + 20}" rx="16" fill="rgba(247, 201, 72, 0.10)" stroke="#C9981B" stroke-width="3" stroke-dasharray="7 5" />
        <text x="300" y="${22 + trayH + 24}" text-anchor="middle" font-size="13" font-weight="900" fill="#9A6F08">
          ${esc(t("encounter.math_helpers.group_5split_group_hint", { perGroup, rem }))}
        </text>
      </g>
    `;
    svgH = botY + trayH + 18;
    caption = t("encounter.math_helpers.group_5split_group_caption", { rem });
  } else {
    const trayW = Math.min(130, Math.floor((560 - (groups - 1) * 14) / groups));
    const trayH = perGroup > 5 ? 88 : 68;
    const gap = 14;
    const startX = 300 - (groups * trayW + (groups - 1) * gap) / 2;
    const ty = 24;

    for (let i = 0; i < groups; i += 1) {
      const tx = startX + i * (trayW + gap);
      traysHtml += `
        <g data-testid="array-group-item">
          <rect x="${tx}" y="${ty}" width="${trayW}" height="${trayH}" rx="14" fill="#FFFDF7" stroke="#FF8C42" stroke-width="2.8" />
          ${renderDotsInTray({
            x: tx,
            y: ty,
            w: trayW,
            h: trayH,
            count: perGroup,
            splitAtFive: splitByItems,
            dotColor: "#FF8C42",
            strokeColor: "#D96922",
          })}
          <text x="${tx + trayW / 2}" y="${ty + trayH + 20}" text-anchor="middle" font-size="13" font-weight="800" fill="#766150">${esc(t("encounter.math_helpers.group_item_label", { num: i + 1 }))}</text>
        </g>
      `;
    }

    if (splitByItems) {
      splitHintHtml = `
        <g data-testid="mul-5split-hint">
          <line x1="${startX - 4}" y1="${ty + 33}" x2="${startX + groups * trayW + (groups - 1) * gap + 4}" y2="${ty + 33}" stroke="#C9981B" stroke-width="2.5" stroke-dasharray="6 4" opacity="0.7" />
        </g>
      `;
      caption = t("encounter.math_helpers.group_5split_item_caption", { rem: perGroup - 5 });
    } else if (isDemo) {
      caption = t("encounter.math_helpers.group_equal_demo_caption", {
        groups,
        perGroup,
        total: groups * perGroup,
      });
    }
    svgH = ty + trayH + 34;
  }

  containerEl.innerHTML = `
    <div
      class="mq-visual-board"
      data-testid="group-array-board"
      data-layout="${esc(layoutFrame)}"
      data-op="${esc(op)}"
      data-scaffold="${esc(scaffoldLevel)}"
    >
      <svg viewBox="0 0 600 ${svgH}" width="100%" style="max-width:600px;" role="img" aria-label="${esc(t("encounter.math_helpers.group_array_aria"))}">
        ${splitHintHtml}
        ${traysHtml}
      </svg>
      <div style="font-weight:800;color:var(--ink-muted);font-size:0.98rem;">
        ${esc(caption)}
      </div>
    </div>
  `;
}
