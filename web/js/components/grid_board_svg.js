/**
 * Meow Quest V1.3 — Rule Grid Pure-Tap Board (rule_grid_v1)
 *
 * Supports 3x3 and 4x4 (2x2 subgrid boxes) with:
 *   - Pure Tap-Symbol -> Tap-Cell interaction (>= 64x64px cells & palette buttons)
 *   - Clear tool button (>= 64x64px)
 *   - Given clue locks & blocked rock cells
 *   - Dead-end solvability warning (board_solvable === false -> RULE_DEAD_END)
 *   - 3-stage causal conflict highlights (row, col, 2x2 box, cell, rule badge)
 */

function esc(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function itemUrl(symbol, sha8) {
  const clean = encodeURIComponent(String(symbol || "star"));
  return `/world-assets/items/${clean}.svg${sha8 ? `?v=${encodeURIComponent(sha8)}` : ""}`;
}

export const SYMBOL_ZH = Object.freeze({
  apple: "蘋果",
  bell: "鈴鐺",
  berry: "莓果",
  block: "積木",
  book: "書本",
  bottle: "水壺",
  cake: "蛋糕",
  carrot: "紅蘿蔔",
  clock: "時鐘",
  coin: "金幣",
  cone: "三角錐",
  cookie: "餅乾",
  cupcake: "杯子蛋糕",
  eraser: "橡皮擦",
  fish: "小魚",
  helmet: "安全帽",
  leaf: "葉子",
  notebook: "筆記本",
  orange: "橘子",
  pencil: "鉛筆",
  pizza: "披薩",
  ribbon: "緞帶",
  ruler: "直尺",
  star: "星星",
  sticker: "貼紙",
  ticket: "車票",
  treat: "小點心",
  waterdrop: "水滴",
  yarn: "毛線球",
});

export function renderGridBoardSvg(
  containerEl,
  {
    gridSize = 3,
    subgridShape = null,
    symbolSet = [],
    cells = [],
    givenCells = [],
    blockedCells = [],
    selectedSymbol = null,
    worldSha8 = "",
    boardSolvable = true,
    hintSpec = null,
    conflictTargets = [],
    revertContext = null, // { stage: 1|2|3, ruleId, row, col, symbol }
    disabled = false,
    onSelectSymbol = null,
    onTapCell = null,
  } = {}
) {
  if (!containerEl) return;

  const givenSet = new Set(givenCells.map((g) => `${g.row}:${g.col}`));
  const blockedSet = new Set(blockedCells.map((b) => `${b.row}:${b.col}`));

  const conflictCells = new Set();
  const conflictRows = new Set();
  const conflictCols = new Set();
  const conflictBoxes = [];
  const activeBadges = new Set();

  for (const t of conflictTargets || []) {
    if (!t || typeof t !== "object") continue;
    if (t.kind === "cell" && Number.isInteger(t.row) && Number.isInteger(t.col)) {
      conflictCells.add(`${t.row}:${t.col}`);
    } else if (t.kind === "row" && Number.isInteger(t.row)) {
      conflictRows.add(t.row);
    } else if (t.kind === "col" && Number.isInteger(t.col)) {
      conflictCols.add(t.col);
    } else if (t.kind === "box") {
      conflictBoxes.push(t);
    } else if (t.kind === "badge" && t.rule_badge_id) {
      activeBadges.add(String(t.rule_badge_id));
    }
  }

  const deadEndSet = new Set();
  if (boardSolvable === false && Array.isArray(hintSpec?.dead_end_cells)) {
    for (const c of hintSpec.dead_end_cells) {
      deadEndSet.add(`${c.row}:${c.col}`);
    }
  }

  const hintCellKey =
    hintSpec?.kind === "grid_cell" && Number.isInteger(hintSpec.row) && Number.isInteger(hintSpec.col)
      ? `${hintSpec.row}:${hintSpec.col}`
      : null;

  const isInConflictBox = (r, c) =>
    conflictBoxes.some((b) => r >= b.r0 && r < b.r1 && c >= b.c0 && c < b.c1);

  const hasSubgrid = Array.isArray(subgridShape) && subgridShape.length === 2;
  const bh = hasSubgrid ? Number(subgridShape[0]) : 0;
  const bw = hasSubgrid ? Number(subgridShape[1]) : 0;

  const cellsHtml = [];
  for (let r = 0; r < gridSize; r += 1) {
    for (let c = 0; c < gridSize; c += 1) {
      const key = `${r}:${c}`;
      const isGiven = givenSet.has(key);
      const isBlocked = blockedSet.has(key);
      const sym = Array.isArray(cells[r]) ? cells[r][c] : null;
      const isRevertAttemptCell =
        revertContext && revertContext.row === r && revertContext.col === c;
      const showGhost = isRevertAttemptCell && revertContext.symbol && revertContext.stage < 3;

      const isConflict =
        conflictCells.has(key) ||
        conflictRows.has(r) ||
        conflictCols.has(c) ||
        isInConflictBox(r, c) ||
        isRevertAttemptCell;
      const isDeadEnd = deadEndSet.has(key);
      const isHint = hintCellKey === key;

      const boxRight = hasSubgrid && bw > 0 && (c + 1) % bw === 0 && c + 1 < gridSize;
      const boxBottom = hasSubgrid && bh > 0 && (r + 1) % bh === 0 && r + 1 < gridSize;

      let innerHtml = "";
      if (isBlocked) {
        innerHtml = `
          <svg width="36" height="36" viewBox="0 0 36 36" aria-hidden="true">
            <polygon points="6,26 11,11 21,8 30,15 29,28 13,30" fill="#8D857B" stroke="#5E564E" stroke-width="2.5" />
            <line x1="12" y1="16" x2="22" y2="23" stroke="#5E564E" stroke-width="2" />
          </svg>
        `;
      } else if (showGhost) {
        innerHtml = `
          <img
            src="${esc(itemUrl(revertContext.symbol, worldSha8))}"
            alt="${esc(revertContext.symbol)}"
            width="40"
            height="40"
            style="opacity:0.78;filter:drop-shadow(0 0 4px #F26C6C);"
          />
        `;
      } else if (sym) {
        innerHtml = `
          <img
            src="${esc(itemUrl(sym, worldSha8))}"
            alt="${esc(SYMBOL_ZH[sym] || sym)}"
            width="40"
            height="40"
          />
          ${isGiven ? `<span class="mq-grid-lock-pin" title="固定線索">鎖</span>` : ""}
        `;
      } else if (isHint && hintSpec?.symbol) {
        innerHtml = `
          <img
            src="${esc(itemUrl(hintSpec.symbol, worldSha8))}"
            alt="提示"
            width="34"
            height="34"
            style="opacity:0.42;"
          />
        `;
      }

      cellsHtml.push(`
        <button
          type="button"
          class="mq-grid-cell ${boxRight ? "mq-box-right" : ""} ${boxBottom ? "mq-box-bottom" : ""}"
          data-grid-cell="true"
          data-row="${r}"
          data-col="${c}"
          data-given="${isGiven ? "true" : "false"}"
          data-blocked="${isBlocked ? "true" : "false"}"
          data-symbol="${esc(sym || "")}"
          data-conflict="${isConflict ? "true" : "false"}"
          data-dead-end="${isDeadEnd ? "true" : "false"}"
          data-hint="${isHint ? "true" : "false"}"
          data-testid="grid-cell-${r}-${c}"
          aria-label="第 ${r + 1} 橫行第 ${c + 1} 格${isBlocked ? "（石頭障礙）" : isGiven ? "（固定線索）" : sym ? `（${SYMBOL_ZH[sym] || sym}）` : "（空格）"}"
          ${disabled ? "disabled" : ""}
        >
          ${innerHtml}
        </button>
      `);
    }
  }

  const badgeRowsActive =
    activeBadges.has("badge_row_dup") || revertContext?.ruleId === "RULE_ROW_DUP";
  const badgeColsActive =
    activeBadges.has("badge_col_dup") || revertContext?.ruleId === "RULE_COL_DUP";
  const badgeBoxActive =
    activeBadges.has("badge_box_dup") || revertContext?.ruleId === "RULE_BOX_DUP";
  const badgeDeadEndActive = boardSolvable === false;

  containerEl.innerHTML = `
    <div class="mq-grid-wrap" data-testid="rule-grid-board">
      <div class="mq-rule-badges" data-testid="grid-rule-badges">
        <span class="mq-rule-badge" data-badge-id="badge_row_dup" data-active="${badgeRowsActive ? "true" : "false"}">橫行不重複</span>
        <span class="mq-rule-badge" data-badge-id="badge_col_dup" data-active="${badgeColsActive ? "true" : "false"}">直行不重複</span>
        ${
          hasSubgrid
            ? `<span class="mq-rule-badge" data-badge-id="badge_box_dup" data-active="${badgeBoxActive ? "true" : "false"}">小宮格不重複</span>`
            : ""
        }
        ${
          badgeDeadEndActive
            ? `<span class="mq-rule-badge" data-badge-id="badge_dead_end" data-active="true" data-testid="grid-dead-end-warning">卡住了！建議按「退一步」</span>`
            : ""
        }
      </div>

      <div class="mq-grid-board-frame" style="--grid-n:${gridSize};" data-grid-size="${gridSize}">
        ${cellsHtml.join("")}
      </div>

      <div class="mq-grid-palette" role="group" aria-label="圖示選擇盤" data-testid="grid-palette">
        ${symbolSet
          .map((sym) => {
            const active = selectedSymbol === sym;
            return `
              <button
                type="button"
                class="mq-btn mq-btn-secondary mq-grid-palette-btn"
                data-palette-symbol="${esc(sym)}"
                data-selected="${active ? "true" : "false"}"
                data-testid="grid-symbol-${esc(sym)}"
                aria-pressed="${active ? "true" : "false"}"
                ${disabled ? "disabled" : ""}
              >
                <img src="${esc(itemUrl(sym, worldSha8))}" alt="${esc(SYMBOL_ZH[sym] || sym)}" width="34" height="34" />
                <span style="font-size:0.85rem;">${esc(SYMBOL_ZH[sym] || sym)}</span>
              </button>
            `;
          })
          .join("")}
        <button
          type="button"
          class="mq-btn mq-btn-secondary mq-grid-palette-btn mq-grid-clear-btn"
          data-palette-symbol="__CLEAR__"
          data-selected="${selectedSymbol === "__CLEAR__" ? "true" : "false"}"
          data-testid="grid-symbol-clear"
          aria-pressed="${selectedSymbol === "__CLEAR__" ? "true" : "false"}"
          ${disabled ? "disabled" : ""}
        >
          <span style="font-size:1.1rem;">✕</span>
          <span style="font-size:0.85rem;">清除</span>
        </button>
      </div>
    </div>
  `;

  if (!disabled) {
    containerEl.querySelectorAll("[data-palette-symbol]").forEach((btn) => {
      btn.addEventListener("pointerup", () => {
        onSelectSymbol?.(btn.dataset.paletteSymbol);
      });
    });
    containerEl.querySelectorAll("[data-grid-cell]").forEach((btn) => {
      btn.addEventListener("pointerup", () => {
        const r = Number(btn.dataset.row);
        const c = Number(btn.dataset.col);
        if (Number.isInteger(r) && Number.isInteger(c)) {
          onTapCell?.(r, c);
        }
      });
    });
  }
}
