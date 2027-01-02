/**
 * Meow Quest V1.2 — Place-Value Blocks SVG (S6-S10, S20, S21-S25 & S50)
 *
 * Renders 10x10 hundreds flats (hundreds), vertical 10-unit rods (tens),
 * and 1-unit cubes (ones) for 2-digit and 3-digit (0..999) add/sub.
 * Supports carry (10 ones -> 1 ten, 10 tens -> 1 hundred) and
 * borrow (1 ten -> 10 ones, 1 hundred -> 10 tens) hints.
 */

import { t } from "../i18n.js";

function esc(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function drawHundredFlat({
  x,
  y,
  size = 36,
  fill,
  stroke,
  crossed = false,
  dashed = false,
  opacity = 1,
}) {
  let grid = "";
  const step = size / 10;
  for (let i = 1; i < 10; i += 1) {
    const offset = (i * step).toFixed(1);
    grid += `<line x1="${(x + Number(offset)).toFixed(1)}" y1="${y + 1}" x2="${(x + Number(offset)).toFixed(1)}" y2="${y + size - 1}" stroke="${esc(stroke)}" stroke-width="0.6" opacity="0.4" />`;
    grid += `<line x1="${x + 1}" y1="${(y + Number(offset)).toFixed(1)}" x2="${x + size - 1}" y2="${(y + Number(offset)).toFixed(1)}" stroke="${esc(stroke)}" stroke-width="0.6" opacity="0.4" />`;
  }
  const dashAttr = dashed ? 'stroke-dasharray="4 3"' : "";
  const slash = crossed
    ? `<line x1="${x + 3}" y1="${y + 3}" x2="${x + size - 3}" y2="${y + size - 3}" stroke="#C44A4A" stroke-width="3.5" stroke-linecap="round" />`
    : "";
  return `
    <g data-testid="hundred-flat" opacity="${crossed ? "0.42" : opacity}">
      <rect x="${x}" y="${y}" width="${size}" height="${size}" rx="4" fill="${esc(fill)}" stroke="${esc(stroke)}" stroke-width="2" ${dashAttr} />
      ${grid}
    </g>
    ${slash}
  `;
}

function drawTenRod({
  x,
  y,
  w = 16,
  h = 110,
  fill,
  stroke,
  crossed = false,
  dashed = false,
  opacity = 1,
}) {
  let segments = "";
  const segH = h / 10;
  for (let i = 1; i < 10; i += 1) {
    const sy = (y + i * segH).toFixed(1);
    segments += `<line x1="${x + 1.5}" y1="${sy}" x2="${x + w - 1.5}" y2="${sy}" stroke="${esc(stroke)}" stroke-width="1" opacity="0.55" />`;
  }
  const dashAttr = dashed ? 'stroke-dasharray="5 3"' : "";
  const slash = crossed
    ? `<line x1="${x - 2}" y1="${y + 4}" x2="${x + w + 2}" y2="${y + h - 4}" stroke="#C44A4A" stroke-width="3.5" stroke-linecap="round" />`
    : "";
  return `
    <g opacity="${crossed ? "0.42" : opacity}">
      <rect x="${x}" y="${y}" width="${w}" height="${h}" rx="4" fill="${esc(fill)}" stroke="${esc(stroke)}" stroke-width="2" ${dashAttr} />
      ${segments}
    </g>
    ${slash}
  `;
}

function drawOneCube({ x, y, size = 18, fill, stroke, crossed = false, dashed = false }) {
  const dashAttr = dashed ? 'stroke-dasharray="4 3"' : "";
  const slash = crossed
    ? `<line x1="${x + 2}" y1="${y + 2}" x2="${x + size - 2}" y2="${y + size - 2}" stroke="#C44A4A" stroke-width="3.2" stroke-linecap="round" />`
    : "";
  return `
    <g opacity="${crossed ? "0.4" : "1"}">
      <rect x="${x}" y="${y}" width="${size}" height="${size}" rx="4" fill="${esc(fill)}" stroke="${esc(stroke)}" stroke-width="1.8" ${dashAttr} />
    </g>
    ${slash}
  `;
}

function drawCubesGrid({
  startX,
  startY,
  count,
  crossedCount = 0,
  size = 18,
  colStep = 23,
  rowStep = 22,
  fill,
  stroke,
  dashed = false,
}) {
  let out = "";
  for (let i = 0; i < count; i += 1) {
    const col = Math.floor(i / 5);
    const row = i % 5;
    const x = startX + col * colStep;
    const y = startY + row * rowStep;
    const isCrossed = crossedCount > 0 && i >= count - crossedCount;
    out += drawOneCube({ x, y, size, fill, stroke, crossed: isCrossed, dashed });
  }
  return out;
}

function drawHundredsGrid({
  startX,
  startY,
  count,
  crossedCount = 0,
  size = 36,
  gap = 3,
  fill,
  stroke,
  dashed = false,
}) {
  let out = "";
  const step = size + gap;
  for (let i = 0; i < count; i += 1) {
    const col = i % 3;
    const row = Math.floor(i / 3);
    const x = startX + col * step;
    const y = startY + row * step;
    const isCrossed = crossedCount > 0 && i >= count - crossedCount;
    out += drawHundredFlat({ x, y, size, fill, stroke, crossed: isCrossed, dashed });
  }
  return out;
}

function renderTwoDigitBlocks(a, b, op, isDemo) {
  const tensA = Math.floor((a % 100) / 10);
  const onesA = a % 10;
  const tensB = Math.floor((b % 100) / 10);
  const onesB = b % 10;

  let svgContent = "";
  let caption = "";

  if (op === "sub") {
    const isBorrow = onesA < onesB;
    let rodsHtml = "";
    let cubesHtml = "";
    let extraHintHtml = "";

    if (isBorrow && isDemo && tensA >= 1) {
      const remainingTens = tensA - 1;
      for (let i = 0; i < remainingTens; i += 1) {
        const crossed = i >= Math.max(0, remainingTens - tensB);
        rodsHtml += drawTenRod({
          x: 24 + i * 22,
          y: 44,
          fill: "#FF8C42",
          stroke: "#D96922",
          crossed,
        });
      }
      const breakRodX = 24 + remainingTens * 22 + 6;
      rodsHtml += drawTenRod({
        x: breakRodX,
        y: 44,
        fill: "#FFF1B8",
        stroke: "#C9981B",
        dashed: true,
        opacity: 0.9,
      });
      const onesOriginX = Math.max(248, breakRodX + 46);
      extraHintHtml += `
        <g data-testid="borrow-break-ten">
          <path d="M${breakRodX + 16},66 Q${(breakRodX + onesOriginX) / 2},24 ${onesOriginX + 14},42" fill="none" stroke="#C9981B" stroke-width="3.2" stroke-dasharray="5 3" />
          <polygon points="${onesOriginX + 14},46 ${onesOriginX + 6},36 ${onesOriginX + 19},35" fill="#C9981B" />
          <rect x="${onesOriginX - 6}" y="38" width="112" height="122" rx="12" fill="rgba(247, 201, 72, 0.14)" stroke="#C9981B" stroke-width="2.5" stroke-dasharray="6 4" />
          <text x="${onesOriginX + 50}" y="176" text-anchor="middle" font-size="13" font-weight="800" fill="#9A6F08">${esc(t("encounter.math_helpers.pv_break_ten_label"))}</text>
        </g>
      `;

      const totalExpandedOnes = onesA + 10;
      for (let i = 0; i < totalExpandedOnes; i += 1) {
        const col = Math.floor(i / 5);
        const row = i % 5;
        const cx = onesOriginX + col * 24;
        const cy = 44 + row * 22;
        const isBorrowed = i >= onesA;
        const isCrossed = i >= totalExpandedOnes - onesB;
        cubesHtml += drawOneCube({
          x: cx,
          y: cy,
          fill: isBorrowed ? "#FFF1B8" : "#FF8C42",
          stroke: isBorrowed ? "#C9981B" : "#D96922",
          crossed: isCrossed,
          dashed: isBorrowed,
        });
      }
      caption = t("encounter.math_helpers.pv_borrow_ten_caption");
    } else {
      for (let i = 0; i < tensA; i += 1) {
        const crossed = i >= Math.max(0, tensA - tensB);
        rodsHtml += drawTenRod({
          x: 24 + i * 22,
          y: 44,
          fill: "#FF8C42",
          stroke: "#D96922",
          crossed,
        });
      }
      const onesStartX = Math.max(248, 24 + tensA * 22 + 16);
      cubesHtml += drawCubesGrid({
        startX: onesStartX,
        startY: 44,
        count: onesA,
        crossedCount: isBorrow ? 0 : Math.min(onesA, onesB),
        fill: "#FF8C42",
        stroke: "#D96922",
      });
      if (isBorrow) {
        extraHintHtml += `
          <rect x="360" y="42" width="212" height="114" rx="14" fill="#FFFDF7" stroke="#E3C9A2" stroke-width="2.5" stroke-dasharray="6 4" />
          <text x="466" y="88" text-anchor="middle" font-size="16" font-weight="800" fill="#766150">${esc(t("encounter.math_helpers.pv_take_2d_label", { b, tensB, onesB }))}</text>
          <text x="466" y="118" text-anchor="middle" font-size="14" font-weight="700" fill="#C9981B">${esc(t("encounter.math_helpers.pv_ones_short_label", { onesA, onesB }))}</text>
        `;
        caption = t("encounter.math_helpers.pv_sub_2d_borrow_caption", { a, b });
      } else {
        caption = t("encounter.math_helpers.pv_sub_2d_caption", { a, b });
      }
    }

    svgContent = `
      <text x="24" y="26" font-size="17" font-weight="900" fill="#3A2C22">${esc(t("encounter.math_helpers.pv_start_2d_label", { a, tensA, onesA }))}</text>
      ${rodsHtml}
      ${cubesHtml}
      ${extraHintHtml}
    `;
  } else {
    const isCarry = onesA + onesB >= 10;
    let groupAHtml = "";
    for (let i = 0; i < tensA; i += 1) {
      groupAHtml += drawTenRod({
        x: 18 + i * 21,
        y: 46,
        fill: "#FF8C42",
        stroke: "#D96922",
      });
    }
    const onesAX = Math.max(106, 18 + tensA * 21 + 10);
    groupAHtml += drawCubesGrid({
      startX: onesAX,
      startY: 46,
      count: onesA,
      fill: "#FF8C42",
      stroke: "#D96922",
    });

    const plusX = Math.max(220, onesAX + (onesA > 5 ? 54 : 32));
    const groupBStartX = plusX + 30;
    let groupBHtml = "";
    for (let i = 0; i < tensB; i += 1) {
      groupBHtml += drawTenRod({
        x: groupBStartX + i * 21,
        y: 46,
        fill: "#4A90E2",
        stroke: "#2C6CB5",
      });
    }
    const onesBX = Math.max(groupBStartX + 46, groupBStartX + tensB * 21 + 10);
    groupBHtml += drawCubesGrid({
      startX: onesBX,
      startY: 46,
      count: onesB,
      fill: "#4A90E2",
      stroke: "#2C6CB5",
    });

    let carryHtml = "";
    if (isCarry && isDemo) {
      const carryBoxX = Math.max(18, onesAX - 8);
      const carryBoxRight = onesBX + (onesB > 5 ? 48 : 26);
      const carryW = Math.max(120, carryBoxRight - carryBoxX);
      const newRodX = Math.min(556, carryBoxRight + 22);
      carryHtml = `
        <g data-testid="carry-bundle-10">
          <rect x="${carryBoxX}" y="38" width="${carryW}" height="122" rx="12" fill="rgba(247, 201, 72, 0.16)" stroke="#C9981B" stroke-width="3" stroke-dasharray="6 4" />
          <path d="M${carryBoxX + carryW},80 Q${carryBoxX + carryW + 14},36 ${newRodX},54" fill="none" stroke="#C9981B" stroke-width="3.2" stroke-dasharray="5 3" />
          ${drawTenRod({
            x: newRodX,
            y: 46,
            fill: "#FFF1B8",
            stroke: "#C9981B",
            dashed: true,
          })}
          <text x="${newRodX + 8}" y="176" text-anchor="middle" font-size="13" font-weight="900" fill="#9A6F08">${esc(t("encounter.math_helpers.pv_plus_one_ten_label"))}</text>
        </g>
      `;
      caption = t("encounter.math_helpers.pv_carry_ones_caption");
    } else if (isCarry) {
      caption = t("encounter.math_helpers.pv_add_2d_carry_caption", { a, b });
    } else {
      caption = t("encounter.math_helpers.pv_add_2d_caption", { a, b });
    }

    svgContent = `
      <text x="18" y="26" font-size="17" font-weight="900" fill="#D96922">${a}</text>
      <text x="${groupBStartX}" y="26" font-size="17" font-weight="900" fill="#2C6CB5">${b}</text>
      ${groupAHtml}
      <text x="${plusX}" y="108" font-size="28" font-weight="900" fill="#3A2C22">＋</text>
      ${groupBHtml}
      ${carryHtml}
    `;
  }

  return {
    viewBox: "0 0 600 192",
    maxWidth: 600,
    svgContent,
    caption,
  };
}

function renderThreeDigitBlocks(a, b, op, isDemo) {
  const hundredsA = Math.min(9, Math.floor(a / 100));
  const tensA = Math.floor((a % 100) / 10);
  const onesA = a % 10;
  const hundredsB = Math.min(9, Math.floor(b / 100));
  const tensB = Math.floor((b % 100) / 10);
  const onesB = b % 10;

  let svgContent = "";
  let caption = "";

  if (op === "sub") {
    const onesBorrow = onesA < onesB;
    const remTensAfterOnes = onesBorrow && tensA > 0 ? tensA - 1 : tensA;
    const tensBorrow =
      hundredsA >= 1 && (remTensAfterOnes < tensB || (onesBorrow && tensA === 0));

    let hundredsHtml = "";
    let rodsHtml = "";
    let cubesHtml = "";
    let extraHintHtml = "";

    const hColsA = Math.min(3, Math.max(1, hundredsA));
    const hZoneW = hColsA * 39;

    if (isDemo && (onesBorrow || tensBorrow)) {
      // Hundreds area
      const remainingHundreds = tensBorrow ? hundredsA - 1 : hundredsA;
      hundredsHtml += drawHundredsGrid({
        startX: 18,
        startY: 46,
        count: remainingHundreds,
        crossedCount: Math.min(remainingHundreds, hundredsB),
        size: 36,
        gap: 3,
        fill: "#FF8C42",
        stroke: "#D96922",
      });

      const tensStartX = 18 + hZoneW + 18;
      let totalTensToRender = tensA;
      let borrowedTenCount = 0;

      if (tensBorrow) {
        const breakSlot = remainingHundreds;
        const bx = 18 + (breakSlot % 3) * 39;
        const by = 46 + Math.floor(breakSlot / 3) * 39;
        hundredsHtml += drawHundredFlat({
          x: bx,
          y: by,
          size: 36,
          fill: "#FFF1B8",
          stroke: "#C9981B",
          dashed: true,
          opacity: 0.92,
        });
        borrowedTenCount = 10;
        totalTensToRender = tensA + 10;
        extraHintHtml += `
          <g data-testid="borrow-break-hundred">
            <path d="M${bx + 38},${by + 16} Q${(bx + 38 + tensStartX) / 2},28 ${tensStartX + 10},44" fill="none" stroke="#C9981B" stroke-width="3" stroke-dasharray="5 3" />
            <rect x="18" y="182" width="232" height="44" rx="10" fill="rgba(247, 201, 72, 0.16)" stroke="#C9981B" stroke-width="2.2" stroke-dasharray="6 4" />
            <text x="134" y="209" text-anchor="middle" font-size="13" font-weight="900" fill="#9A6F08">${esc(t("encounter.math_helpers.pv_break_hundred_label"))}</text>
          </g>
        `;
      }

      // Render tens rods (compact 2-row if > 10 so up to 19 rods fit cleanly)
      const hasBreakTen = onesBorrow && totalTensToRender >= 1;
      const effectiveTens = hasBreakTen ? totalTensToRender - 1 : totalTensToRender;
      const twoRowTens = effectiveTens + (hasBreakTen ? 1 : 0) > 10;
      const rodW = twoRowTens ? 13 : 15;
      const rodH = twoRowTens ? 50 : 108;
      const rodStep = twoRowTens ? 17 : 18;
      const tensCols = twoRowTens ? 10 : Math.max(1, effectiveTens + (hasBreakTen ? 1 : 0));

      for (let i = 0; i < effectiveTens; i += 1) {
        const col = twoRowTens ? i % 10 : i;
        const row = twoRowTens ? Math.floor(i / 10) : 0;
        const rx = tensStartX + col * rodStep;
        const ry = 46 + row * 58;
        const isFromHundred = i >= (hasBreakTen ? Math.max(0, tensA - (tensBorrow && tensA > 0 ? 0 : 1)) : tensA);
        const crossed = i >= Math.max(0, effectiveTens - tensB);
        rodsHtml += drawTenRod({
          x: rx,
          y: ry,
          w: rodW,
          h: rodH,
          fill: isFromHundred && borrowedTenCount > 0 ? "#FFF1B8" : "#FF8C42",
          stroke: isFromHundred && borrowedTenCount > 0 ? "#C9981B" : "#D96922",
          dashed: isFromHundred && borrowedTenCount > 0,
          crossed,
        });
      }

      const onesOriginX = Math.max(430, tensStartX + tensCols * rodStep + 24);
      if (hasBreakTen) {
        const bIdx = effectiveTens;
        const brx = tensStartX + (twoRowTens ? bIdx % 10 : bIdx) * rodStep;
        const bry = 46 + (twoRowTens ? Math.floor(bIdx / 10) : 0) * 58;
        rodsHtml += drawTenRod({
          x: brx,
          y: bry,
          w: rodW,
          h: rodH,
          fill: "#FFF1B8",
          stroke: "#C9981B",
          dashed: true,
          opacity: 0.92,
        });
        extraHintHtml += `
          <g data-testid="borrow-break-ten">
            <path d="M${brx + rodW + 2},${bry + 24} Q${(brx + onesOriginX) / 2},24 ${onesOriginX + 12},42" fill="none" stroke="#C9981B" stroke-width="3" stroke-dasharray="5 3" />
            <rect x="${onesOriginX - 8}" y="38" width="112" height="122" rx="12" fill="rgba(247, 201, 72, 0.14)" stroke="#C9981B" stroke-width="2.5" stroke-dasharray="6 4" />
            <rect x="272" y="182" width="236" height="44" rx="10" fill="rgba(247, 201, 72, 0.16)" stroke="#C9981B" stroke-width="2.2" stroke-dasharray="6 4" />
            <text x="390" y="209" text-anchor="middle" font-size="13" font-weight="900" fill="#9A6F08">${esc(t("encounter.math_helpers.pv_break_ten_label"))}</text>
          </g>
        `;
        const totalExpandedOnes = onesA + 10;
        for (let i = 0; i < totalExpandedOnes; i += 1) {
          const col = Math.floor(i / 5);
          const row = i % 5;
          const cx = onesOriginX + col * 23;
          const cy = 46 + row * 21;
          const isBorrowed = i >= onesA;
          const isCrossed = i >= totalExpandedOnes - onesB;
          cubesHtml += drawOneCube({
            x: cx,
            y: cy,
            size: 17,
            fill: isBorrowed ? "#FFF1B8" : "#FF8C42",
            stroke: isBorrowed ? "#C9981B" : "#D96922",
            crossed: isCrossed,
            dashed: isBorrowed,
          });
        }
      } else {
        cubesHtml += drawCubesGrid({
          startX: onesOriginX,
          startY: 46,
          count: onesA,
          crossedCount: Math.min(onesA, onesB),
          size: 17,
          colStep: 22,
          rowStep: 21,
          fill: "#FF8C42",
          stroke: "#D96922",
        });
      }

      caption = tensBorrow && onesBorrow
        ? t("encounter.math_helpers.pv_double_borrow_caption")
        : tensBorrow
        ? t("encounter.math_helpers.pv_borrow_hundred_caption")
        : t("encounter.math_helpers.pv_borrow_ten_caption");
    } else {
      // Standard 3-digit sub (or L0 borrow prompt)
      hundredsHtml += drawHundredsGrid({
        startX: 20,
        startY: 46,
        count: hundredsA,
        crossedCount: tensBorrow ? 0 : Math.min(hundredsA, hundredsB),
        size: 36,
        gap: 3,
        fill: "#FF8C42",
        stroke: "#D96922",
      });
      const tensStartX = 20 + hZoneW + 18;
      for (let i = 0; i < tensA; i += 1) {
        const crossed = !tensBorrow && !onesBorrow && i >= Math.max(0, tensA - tensB);
        rodsHtml += drawTenRod({
          x: tensStartX + i * 19,
          y: 46,
          w: 15,
          h: 108,
          fill: "#FF8C42",
          stroke: "#D96922",
          crossed,
        });
      }
      const onesStartX = Math.max(tensStartX + Math.max(1, tensA) * 19 + 18, 320);
      cubesHtml += drawCubesGrid({
        startX: onesStartX,
        startY: 46,
        count: onesA,
        crossedCount: onesBorrow ? 0 : Math.min(onesA, onesB),
        size: 17,
        colStep: 22,
        rowStep: 21,
        fill: "#FF8C42",
        stroke: "#D96922",
      });

      if (onesBorrow || tensBorrow) {
        extraHintHtml += `
          <rect x="458" y="46" width="242" height="114" rx="14" fill="#FFFDF7" stroke="#E3C9A2" stroke-width="2.5" stroke-dasharray="6 4" />
          <text x="579" y="92" text-anchor="middle" font-size="15" font-weight="800" fill="#766150">${esc(t("encounter.math_helpers.pv_take_3d_label", { b, hundredsB, tensB, onesB }))}</text>
          <text x="579" y="124" text-anchor="middle" font-size="13" font-weight="700" fill="#C9981B">${esc(t("encounter.math_helpers.pv_borrow_left_label"))}</text>
        `;
        caption = t("encounter.math_helpers.pv_sub_3d_borrow_caption", { a, b });
      } else {
        caption = t("encounter.math_helpers.pv_sub_3d_caption", { a, b });
      }
    }

    svgContent = `
      <text x="20" y="28" font-size="17" font-weight="900" fill="#3A2C22">${esc(t("encounter.math_helpers.pv_start_3d_label", { a, hundredsA, tensA, onesA }))}</text>
      ${hundredsHtml}
      ${rodsHtml}
      ${cubesHtml}
      ${extraHintHtml}
    `;
  } else {
    // 3-digit Addition (op === "add")
    const onesCarry = onesA + onesB >= 10;
    const tensCarry = tensA + tensB + (onesCarry ? 1 : 0) >= 10;

    // Group A (left half: x = 14..298)
    const hColsA = Math.min(3, Math.max(1, hundredsA));
    const hWidthA = hundredsA > 0 ? hColsA * 39 : 0;
    let groupAHtml = "";
    if (hundredsA > 0) {
      groupAHtml += drawHundredsGrid({
        startX: 14,
        startY: 50,
        count: hundredsA,
        size: 36,
        gap: 3,
        fill: "#FF8C42",
        stroke: "#D96922",
      });
    }
    const tensAX = 14 + (hWidthA > 0 ? hWidthA + 10 : 0);
    for (let i = 0; i < tensA; i += 1) {
      groupAHtml += drawTenRod({
        x: tensAX + i * 13,
        y: 50,
        w: 10,
        h: 102,
        fill: "#FF8C42",
        stroke: "#D96922",
      });
    }
    const onesAX = tensAX + (tensA > 0 ? tensA * 13 + 8 : 0);
    groupAHtml += drawCubesGrid({
      startX: onesAX,
      startY: 50,
      count: onesA,
      size: 15,
      colStep: 18,
      rowStep: 19,
      fill: "#FF8C42",
      stroke: "#D96922",
    });

    const aRightEdge = onesAX + (onesA > 5 ? 36 : onesA > 0 ? 18 : 0);
    const plusX = Math.max(306, aRightEdge + 12);
    const groupBStartX = plusX + 26;

    // Group B (right half: x = groupBStartX..632)
    const hColsB = Math.min(3, Math.max(1, hundredsB));
    const hWidthB = hundredsB > 0 ? hColsB * 39 : 0;
    let groupBHtml = "";
    if (hundredsB > 0) {
      groupBHtml += drawHundredsGrid({
        startX: groupBStartX,
        startY: 50,
        count: hundredsB,
        size: 36,
        gap: 3,
        fill: "#4A90E2",
        stroke: "#2C6CB5",
      });
    }
    const tensBX = groupBStartX + (hWidthB > 0 ? hWidthB + 10 : 0);
    for (let i = 0; i < tensB; i += 1) {
      groupBHtml += drawTenRod({
        x: tensBX + i * 13,
        y: 50,
        w: 10,
        h: 102,
        fill: "#4A90E2",
        stroke: "#2C6CB5",
      });
    }
    const onesBX = tensBX + (tensB > 0 ? tensB * 13 + 8 : 0);
    groupBHtml += drawCubesGrid({
      startX: onesBX,
      startY: 50,
      count: onesB,
      size: 15,
      colStep: 18,
      rowStep: 19,
      fill: "#4A90E2",
      stroke: "#2C6CB5",
    });

    let carryHtml = "";
    if (isDemo && onesCarry) {
      carryHtml += `
        <g data-testid="carry-bundle-10">
          <rect x="14" y="180" width="320" height="58" rx="12" fill="rgba(247, 201, 72, 0.16)" stroke="#C9981B" stroke-width="2.5" stroke-dasharray="6 4" />
          ${drawTenRod({
            x: 30,
            y: 190,
            w: 12,
            h: 38,
            fill: "#FFF1B8",
            stroke: "#C9981B",
            dashed: true,
          })}
          <text x="54" y="214" font-size="14" font-weight="900" fill="#9A6F08">${esc(t("encounter.math_helpers.pv_ones_carry_label"))}</text>
        </g>
      `;
    }
    if (isDemo && tensCarry) {
      const boxX = onesCarry ? 354 : 180;
      carryHtml += `
        <g data-testid="carry-bundle-100">
          <rect x="${boxX}" y="180" width="340" height="58" rx="12" fill="rgba(247, 201, 72, 0.16)" stroke="#C9981B" stroke-width="2.5" stroke-dasharray="6 4" />
          ${drawHundredFlat({
            x: boxX + 14,
            y: 191,
            size: 36,
            fill: "#FFF1B8",
            stroke: "#C9981B",
            dashed: true,
          })}
          <text x="${boxX + 62}" y="214" font-size="14" font-weight="900" fill="#9A6F08">${esc(t("encounter.math_helpers.pv_tens_carry_label"))}</text>
        </g>
      `;
    }

    if (isDemo && onesCarry && tensCarry) {
      caption = t("encounter.math_helpers.pv_double_carry_caption");
    } else if (isDemo && tensCarry) {
      caption = t("encounter.math_helpers.pv_carry_tens_caption");
    } else if (isDemo && onesCarry) {
      caption = t("encounter.math_helpers.pv_carry_ones_caption");
    } else if (onesCarry || tensCarry) {
      caption = t("encounter.math_helpers.pv_add_3d_carry_caption", { a, b });
    } else {
      caption = t("encounter.math_helpers.pv_add_3d_caption", { a, b });
    }

    svgContent = `
      <text x="14" y="28" font-size="17" font-weight="900" fill="#D96922">${a}</text>
      <text x="${groupBStartX}" y="28" font-size="17" font-weight="900" fill="#2C6CB5">${b}</text>
      ${groupAHtml}
      <text x="${plusX}" y="108" font-size="26" font-weight="900" fill="#3A2C22">＋</text>
      ${groupBHtml}
      ${carryHtml}
    `;
  }

  return {
    viewBox: "0 0 720 260",
    maxWidth: 720,
    svgContent,
    caption,
  };
}

export function renderPlaceValueBlocksSvg(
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
  const hundredsA = Math.floor(a / 100);
  const hundredsB = Math.floor(b / 100);

  const isDemo =
    scaffoldLevel === "L2" ||
    scaffoldLevel === "guided_completion" ||
    Boolean(closureSpec) ||
    handDemoActive;

  const rendered =
    hundredsA > 0 || hundredsB > 0
      ? renderThreeDigitBlocks(a, b, op, isDemo)
      : renderTwoDigitBlocks(a, b, op, isDemo);

  containerEl.innerHTML = `
    <div
      class="mq-visual-board"
      data-testid="place-value-board"
      data-layout="place_value_blocks_v1"
      data-op="${esc(op)}"
      data-scaffold="${esc(scaffoldLevel)}"
    >
      <svg viewBox="${rendered.viewBox}" width="100%" style="max-width:${rendered.maxWidth}px;" role="img" aria-label="${esc(t("encounter.math_helpers.place_value_aria"))}">
        ${rendered.svgContent}
      </svg>
      <div style="font-weight:800;color:var(--ink-muted);font-size:0.98rem;">
        ${esc(rendered.caption)}
      </div>
    </div>
  `;
}
