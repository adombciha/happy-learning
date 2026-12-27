/**
 * Meow Quest V1.1 — Place-Value Blocks SVG (S6-S10 & S20)
 *
 * Renders vertical 10-unit rods (tens) and 1-unit cubes (ones) for two-digit add/sub.
 * Supports carry (10 ones -> 1 new ten-rod) and borrow (1 ten-rod -> 10 ones cubes) hints.
 */

function esc(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function drawTenRod({ x, y, fill, stroke, crossed = false, dashed = false, opacity = 1 }) {
  const w = 16;
  const h = 110;
  let segments = "";
  for (let i = 1; i < 10; i += 1) {
    const sy = y + i * 11;
    segments += `<line x1="${x + 2}" y1="${sy}" x2="${x + w - 2}" y2="${sy}" stroke="${esc(stroke)}" stroke-width="1.2" opacity="0.55" />`;
  }
  const dashAttr = dashed ? 'stroke-dasharray="5 3"' : "";
  const slash = crossed
    ? `<line x1="${x - 3}" y1="${y + 4}" x2="${x + w + 3}" y2="${y + h - 4}" stroke="#C44A4A" stroke-width="4" stroke-linecap="round" />`
    : "";
  return `
    <g opacity="${crossed ? "0.42" : opacity}">
      <rect x="${x}" y="${y}" width="${w}" height="${h}" rx="4" fill="${esc(fill)}" stroke="${esc(stroke)}" stroke-width="2.2" ${dashAttr} />
      ${segments}
    </g>
    ${slash}
  `;
}

function drawOneCube({ x, y, fill, stroke, crossed = false, dashed = false }) {
  const size = 18;
  const dashAttr = dashed ? 'stroke-dasharray="4 3"' : "";
  const slash = crossed
    ? `<line x1="${x + 2}" y1="${y + 2}" x2="${x + size - 2}" y2="${y + size - 2}" stroke="#C44A4A" stroke-width="3.5" stroke-linecap="round" />`
    : "";
  return `
    <g opacity="${crossed ? "0.4" : "1"}">
      <rect x="${x}" y="${y}" width="${size}" height="${size}" rx="4" fill="${esc(fill)}" stroke="${esc(stroke)}" stroke-width="2" ${dashAttr} />
    </g>
    ${slash}
  `;
}

function drawCubesGrid({ startX, startY, count, crossedCount = 0, fill, stroke, dashed = false }) {
  let out = "";
  for (let i = 0; i < count; i += 1) {
    const col = Math.floor(i / 5);
    const row = i % 5;
    const x = startX + col * 23;
    const y = startY + row * 22;
    const isCrossed = crossedCount > 0 && i >= count - crossedCount;
    out += drawOneCube({ x, y, fill, stroke, crossed: isCrossed, dashed });
  }
  return out;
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
  const tensA = Math.floor(a / 10);
  const onesA = a % 10;
  const tensB = Math.floor(b / 10);
  const onesB = b % 10;

  const isDemo =
    scaffoldLevel === "L2" ||
    scaffoldLevel === "guided_completion" ||
    Boolean(closureSpec) ||
    handDemoActive;

  let svgContent = "";
  let caption = "";

  if (op === "sub") {
    const isBorrow = onesA < onesB;
    let rodsHtml = "";
    let cubesHtml = "";
    let extraHintHtml = "";

    if (isBorrow && isDemo && tensA >= 1) {
      // Break 1 ten-rod into 10 dashed ones cubes before crossing out onesB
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
      // Dashed break-apart ten-rod
      const breakRodX = 24 + remainingTens * 22 + 6;
      rodsHtml += drawTenRod({
        x: breakRodX,
        y: 44,
        fill: "#FFF1B8",
        stroke: "#C9981B",
        dashed: true,
        opacity: 0.9,
      });
      // Arrow to expanded 10 ones cubes
      const onesOriginX = Math.max(248, breakRodX + 46);
      extraHintHtml += `
        <g data-testid="borrow-break-ten">
          <path d="M${breakRodX + 16},66 Q${(breakRodX + onesOriginX) / 2},24 ${onesOriginX + 14},42" fill="none" stroke="#C9981B" stroke-width="3.2" stroke-dasharray="5 3" />
          <polygon points="${onesOriginX + 14},46 ${onesOriginX + 6},36 ${onesOriginX + 19},35" fill="#C9981B" />
          <rect x="${onesOriginX - 6}" y="38" width="112" height="122" rx="12" fill="rgba(247, 201, 72, 0.14)" stroke="#C9981B" stroke-width="2.5" stroke-dasharray="6 4" />
          <text x="${onesOriginX + 50}" y="176" text-anchor="middle" font-size="13" font-weight="800" fill="#9A6F08">拆 1 十條 ＝ 10 個塊</text>
        </g>
      `;

      // Original onesA cubes + 10 borrowed dashed cubes; cross out onesB from the right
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
      caption = "退位提示：個位不夠減，拆 1 條十條變成 10 個小方塊！";
    } else {
      // Standard subtraction (or non-demo borrow prompt)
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
          <text x="466" y="88" text-anchor="middle" font-size="16" font-weight="800" fill="#766150">拿走 ${b}（${tensB} 十 ${onesB} 個）</text>
          <text x="466" y="118" text-anchor="middle" font-size="14" font-weight="700" fill="#C9981B">想一想：個位 ${onesA} 不夠減 ${onesB} 喔！</text>
        `;
        caption = `從 ${a} 裡面拿走 ${b}（提示：個位不夠減時需要拆十）`;
      } else {
        caption = `從 ${a} 裡面拿走 ${b}`;
      }
    }

    svgContent = `
      <text x="24" y="26" font-size="17" font-weight="900" fill="#3A2C22">原本有 ${a}（${tensA} 條十條、${onesA} 個方塊）</text>
      ${rodsHtml}
      ${cubesHtml}
      ${extraHintHtml}
    `;
  } else {
    // Addition (op === "add")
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
          <text x="${newRodX + 8}" y="176" text-anchor="middle" font-size="13" font-weight="900" fill="#9A6F08">+1 十條</text>
        </g>
      `;
      caption = "進位提示：10 個小方塊合成 1 條十條！";
    } else if (isCarry) {
      caption = `${a} ＋ ${b}：把十條合起來，再把個塊湊滿 10 個看看！`;
    } else {
      caption = `${a} ＋ ${b}：十條配十條，個塊配個塊`;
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

  containerEl.innerHTML = `
    <div
      class="mq-visual-board"
      data-testid="place-value-board"
      data-layout="place_value_blocks_v1"
      data-op="${esc(op)}"
      data-scaffold="${esc(scaffoldLevel)}"
    >
      <svg viewBox="0 0 600 192" width="100%" style="max-width:600px;" role="img" aria-label="${esc(caption)}">
        ${svgContent}
      </svg>
      <div style="font-weight:800;color:var(--ink-muted);font-size:0.98rem;">
        ${esc(caption)}
      </div>
    </div>
  `;
}
