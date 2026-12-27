/**
 * Meow Quest V1.1 — Group Array & Fair-Share Basket SVG (S11-S15, S18-S20)
 *
 * Modes:
 *   1. Equal-group multiplication arrays (group_array_v1, group_array_5split_v1)
 *      including S13 6-9 dashed 5-split hint (data-testid="mul-5split-hint").
 *   2. Fair-share basket division (group_basket_div_v1) with baskets (div-basket)
 *      and distributed items on L2 / guided / demo (div-basket-items).
 */

function esc(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function renderDotsInTray({ x, y, w, h, count, splitAtFive = false, dotColor = "#FF8C42", strokeColor = "#D96922" }) {
  const perRow = Math.min(5, Math.max(1, count));
  const rows = Math.ceil(count / 5);
  const dotR = rows > 1 ? 6.5 : 8;
  const colGap = 18;
  const rowGap = splitAtFive && count >= 6 ? 24 : 19;
  const gridW = (perRow - 1) * colGap;
  const startX = x + w / 2 - gridW / 2;
  const startY = y + (rows === 1 ? h / 2 : 22);

  let dots = "";
  for (let i = 0; i < count; i += 1) {
    const col = i % 5;
    const row = Math.floor(i / 5);
    const cx = startX + col * colGap;
    const cy = startY + row * rowGap;
    const fill = splitAtFive && i >= 5 ? "#4A90E2" : dotColor;
    const stroke = splitAtFive && i >= 5 ? "#2C6CB5" : strokeColor;
    dots += `<circle cx="${cx.toFixed(1)}" cy="${cy.toFixed(1)}" r="${dotR}" fill="${esc(fill)}" stroke="${esc(stroke)}" stroke-width="1.8" />`;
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
  const isDemo =
    scaffoldLevel === "L2" ||
    scaffoldLevel === "guided_completion" ||
    Boolean(closureSpec) ||
    handDemoActive;

  // Mode 2: Fair-Share Basket Division
  if (layoutFrame === "group_basket_div_v1") {
    const total = g0;
    const baskets = Math.max(1, Math.min(9, g1));
    const perBasket = Math.floor(total / baskets);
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
    const basketGap = 12;
    const basketW = Math.min(108, Math.floor((560 - (baskets - 1) * basketGap) / baskets));
    const totalBasketsW = baskets * basketW + (baskets - 1) * basketGap;
    const basketStartX = 300 - totalBasketsW / 2;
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
          <text x="${centerX}" y="${basketTopY + basketH + 18}" text-anchor="middle" font-size="13" font-weight="800" fill="#766150">籃子 ${b + 1}</text>
          ${innerItems}
        </g>
      `;
    }

    const svgH = basketTopY + basketH + 30;
    const caption = showDistributed
      ? `每籃平分到 ${perBasket} 個！`
      : `把 ${total} 個平分放進 ${baskets} 個籃子`;

    containerEl.innerHTML = `
      <div
        class="mq-visual-board"
        data-testid="group-array-board"
        data-layout="${esc(layoutFrame)}"
        data-op="${esc(op)}"
        data-scaffold="${esc(scaffoldLevel)}"
      >
        <svg viewBox="0 0 600 ${svgH}" width="100%" style="max-width:600px;" role="img" aria-label="${esc(caption)}">
          <rect x="30" y="10" width="540" height="${supplyH}" rx="14" fill="#FFF6E5" stroke="#E3C9A2" stroke-width="2.5" />
          ${supplyDots}
          ${arrowsHtml}
          ${basketsHtml}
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
    const caption = `${g0} 個和 ${g1} 個合起來（兩堆數量不一樣，用加法）`;
    containerEl.innerHTML = `
      <div
        class="mq-visual-board"
        data-testid="group-array-board"
        data-layout="${esc(layoutFrame)}"
        data-op="add"
        data-scaffold="${esc(scaffoldLevel)}"
      >
        <svg viewBox="0 0 580 156" width="100%" style="max-width:580px;" role="img" aria-label="${esc(caption)}">
          <rect x="24" y="18" width="${pileW}" height="${pileH}" rx="16" fill="#FFF6E5" stroke="#FF8C42" stroke-width="3" />
          ${renderDotsInTray({ x: 24, y: 18, w: pileW, h: pileH, count: Math.min(15, g0), dotColor: "#FF8C42", strokeColor: "#D96922" })}
          <text x="134" y="152" text-anchor="middle" font-size="14" font-weight="800" fill="#D96922">${g0} 個</text>
          <text x="290" y="88" text-anchor="middle" font-size="32" font-weight="900" fill="#3A2C22">＋</text>
          <rect x="336" y="18" width="${pileW}" height="${pileH}" rx="16" fill="#EDF5FF" stroke="#4A90E2" stroke-width="3" />
          ${renderDotsInTray({ x: 336, y: 18, w: pileW, h: pileH, count: Math.min(15, g1), dotColor: "#4A90E2", strokeColor: "#2C6CB5" })}
          <text x="446" y="152" text-anchor="middle" font-size="14" font-weight="800" fill="#2C6CB5">${g1} 個</text>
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
  let caption = `共有 ${groups} 組，每組有 ${perGroup} 個`;

  if (splitByGroups) {
    // Top row: first 5 groups inside dashed 5-split hint box; Bottom row: remaining (groups - 5)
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
          先算上面 5 組（5 × ${perGroup}），再加下面 ${rem} 組！
        </text>
      </g>
    `;
    svgH = botY + trayH + 18;
    caption = `拆成 5 組 ＋ ${rem} 組，先算 5 組再加起來！`;
  } else {
    // 1..5 groups in a single clean row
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
          <text x="${tx + trayW / 2}" y="${ty + trayH + 20}" text-anchor="middle" font-size="13" font-weight="800" fill="#766150">第 ${i + 1} 組</text>
        </g>
      `;
    }

    if (splitByItems) {
      splitHintHtml = `
        <g data-testid="mul-5split-hint">
          <line x1="${startX - 4}" y1="${ty + 33}" x2="${startX + groups * trayW + (groups - 1) * gap + 4}" y2="${ty + 33}" stroke="#C9981B" stroke-width="2.5" stroke-dasharray="6 4" opacity="0.7" />
        </g>
      `;
      caption = `每組拆成 5 個 ＋ ${perGroup - 5} 個一起算！`;
    } else if (isDemo) {
      caption = `${groups} 組，每組 ${perGroup} 個，合起來有 ${groups * perGroup} 個！`;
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
      <svg viewBox="0 0 600 ${svgH}" width="100%" style="max-width:600px;" role="img" aria-label="${esc(caption)}">
        ${splitHintHtml}
        ${traysHtml}
      </svg>
      <div style="font-weight:800;color:var(--ink-muted);font-size:0.98rem;">
        ${esc(caption)}
      </div>
    </div>
  `;
}
