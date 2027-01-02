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

import { worldAssetUrl } from "../asset_urls.js";
import { t } from "../i18n.js";

function esc(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function itemUrl(symbol, sha8) {
  const clean = encodeURIComponent(String(symbol || "star"));
  return worldAssetUrl(`items/${clean}.svg`, sha8);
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

function symbolLabel(sym) {
  const key = `encounter.rule_puzzle.grid.symbols.${sym}`;
  const translated = t(key);
  return translated !== key ? translated : SYMBOL_ZH[sym] || String(sym || "");
}

function computeZones(gridSize, subgridShape) {
  const hasSubgrid = Array.isArray(subgridShape) && subgridShape.length === 2;
  if (hasSubgrid && Number(subgridShape[0]) > 0 && Number(subgridShape[1]) > 0) {
    const bh = Number(subgridShape[0]);
    const bw = Number(subgridShape[1]);
    const zones = [];
    let idx = 1;
    for (let r0 = 0; r0 < gridSize; r0 += bh) {
      for (let c0 = 0; c0 < gridSize; c0 += bw) {
        zones.push({
          id: `z_${r0}_${c0}`,
          label: t("encounter.rule_puzzle.grid.zone_labels.zone_num", { num: idx }),
          r0,
          r1: Math.min(gridSize, r0 + bh),
          c0,
          c1: Math.min(gridSize, c0 + bw),
        });
        idx += 1;
      }
    }
    return zones;
  }
  const mid = Math.ceil(gridSize / 2);
  return [
    { id: "z_0_0", label: t("encounter.rule_puzzle.grid.zone_labels.tl"), r0: 0, r1: mid, c0: 0, c1: mid },
    { id: "z_0_1", label: t("encounter.rule_puzzle.grid.zone_labels.tr"), r0: 0, r1: mid, c0: mid, c1: gridSize },
    { id: "z_1_0", label: t("encounter.rule_puzzle.grid.zone_labels.bl"), r0: mid, r1: gridSize, c0: 0, c1: mid },
    { id: "z_1_1", label: t("encounter.rule_puzzle.grid.zone_labels.br"), r0: mid, r1: gridSize, c0: mid, c1: gridSize },
  ];
}

export function renderGridBoardSvg(
  containerEl,
  {
    gridSize = 3,
    subgridShape = null,
    focusMode = "none",
    selectedZone = null,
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
    onSelectZone = null,
  } = {}
) {
  if (!containerEl) return;

  const viewportWidth = Number(globalThis.innerWidth || 1280);
  const useSplitLayout = gridSize >= 5 && viewportWidth >= 960;
  const useZoneZoom =
    gridSize >= 5 && (focusMode === "zone_zoom" || viewportWidth < 960);
  const zones = useZoneZoom ? computeZones(gridSize, subgridShape) : [];
  const activeZone =
    useZoneZoom && selectedZone
      ? zones.find((z) => z.id === selectedZone) || null
      : null;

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

  const renderCellBtn = (r, c, zoomed = false) => {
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

    const boxRight = !zoomed && hasSubgrid && bw > 0 && (c + 1) % bw === 0 && c + 1 < gridSize;
    const boxBottom = !zoomed && hasSubgrid && bh > 0 && (r + 1) % bh === 0 && r + 1 < gridSize;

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
      const symLbl = symbolLabel(sym);
      innerHtml = `
        <img
          src="${esc(itemUrl(sym, worldSha8))}"
          alt="${esc(symLbl)}"
          width="40"
          height="40"
        />
        ${isGiven ? `<span class="mq-grid-lock-pin" title="${esc(t("encounter.rule_puzzle.grid.locked_pin"))}">${esc(t("encounter.rule_puzzle.grid.locked_pin"))}</span>` : ""}
      `;
    } else if (isHint && hintSpec?.symbol) {
      innerHtml = `
        <img
          src="${esc(itemUrl(hintSpec.symbol, worldSha8))}"
          alt="${esc(t("encounter.rule_puzzle.tools.hint"))}"
          width="34"
          height="34"
          style="opacity:0.42;"
        />
      `;
    }

    const cellAria = isBlocked
      ? t("encounter.rule_puzzle.grid.blocked_cell_aria")
      : isGiven
      ? t("encounter.rule_puzzle.grid.locked_cell_aria", { symbol: symbolLabel(sym) })
      : sym
      ? symbolLabel(sym)
      : t("encounter.rule_puzzle.grid.empty_cell_aria");

    return `
      <button
        type="button"
        class="mq-grid-cell ${zoomed ? "is-zoomed" : ""} ${boxRight ? "mq-box-right" : ""} ${boxBottom ? "mq-box-bottom" : ""}"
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
        aria-label="R${r + 1}C${c + 1} (${esc(cellAria)})"
        ${disabled ? "disabled" : ""}
      >
        ${innerHtml}
      </button>
    `;
  };

  let boardMainHtml = "";
  if (useZoneZoom && !activeZone) {
    const zoneCols = gridSize === 6 ? 2 : 2;
    boardMainHtml = `
      <div class="mq-grid-zones" style="--zone-cols:${zoneCols};" data-testid="grid-zone-selector">
        ${zones
          .map((z) => {
            let emptyCount = 0;
            let totalPlayable = 0;
            for (let r = z.r0; r < z.r1; r += 1) {
              for (let c = z.c0; c < z.c1; c += 1) {
                if (blockedSet.has(`${r}:${c}`)) continue;
                totalPlayable += 1;
                if (!cells[r]?.[c]) emptyCount += 1;
              }
            }
            return `
              <button
                type="button"
                class="mq-btn mq-btn-secondary mq-grid-zone-card"
                data-select-zone="${esc(z.id)}"
                data-testid="grid-zone-${esc(z.id)}"
                ${disabled ? "disabled" : ""}
              >
                <span class="mq-zone-title">${esc(z.label)}</span>
                <span class="mq-zone-meta">${esc(t("encounter.rule_puzzle.grid.remaining_cells", { count: emptyCount }))} (${emptyCount}/${totalPlayable})</span>
              </button>
            `;
          })
          .join("")}
      </div>
    `;
  } else if (useZoneZoom && activeZone) {
    const zoneCells = [];
    for (let r = activeZone.r0; r < activeZone.r1; r += 1) {
      for (let c = activeZone.c0; c < activeZone.c1; c += 1) {
        zoneCells.push(renderCellBtn(r, c, true));
      }
    }
    const miniCells = [];
    for (let r = 0; r < gridSize; r += 1) {
      for (let c = 0; c < gridSize; c += 1) {
        const inZone =
          r >= activeZone.r0 && r < activeZone.r1 && c >= activeZone.c0 && c < activeZone.c1;
        const filled = Boolean(cells[r]?.[c]);
        miniCells.push(
          `<span class="mq-mini-cell ${inZone ? "is-active-zone" : ""} ${filled ? "is-filled" : ""}" aria-hidden="true"></span>`
        );
      }
    }
    boardMainHtml = `
      <div class="mq-grid-zoom-wrap" data-testid="grid-zoom-view">
        <div class="mq-grid-zoom-header">
          <button
            type="button"
            class="mq-btn mq-btn-secondary mq-grid-zoom-back-btn"
            data-select-zone=""
            data-testid="grid-zone-back"
            ${disabled ? "disabled" : ""}
          >
            ${esc(t("encounter.rule_puzzle.grid.view_full_board"))}
          </button>
          <span class="mq-pill">${esc(activeZone.label)} (${activeZone.r0 + 1}–${activeZone.r1})</span>
          <div class="mq-grid-mini-locator" style="--grid-n:${gridSize};" aria-hidden="true" data-testid="grid-mini-locator">
            ${miniCells.join("")}
          </div>
        </div>
        <div class="mq-grid-board-frame is-zoomed" style="--grid-n:${activeZone.c1 - activeZone.c0};" data-grid-size="${gridSize}">
          ${zoneCells.join("")}
        </div>
      </div>
    `;
  } else {
    const cellsHtml = [];
    for (let r = 0; r < gridSize; r += 1) {
      for (let c = 0; c < gridSize; c += 1) {
        cellsHtml.push(renderCellBtn(r, c, false));
      }
    }
    boardMainHtml = `
      <div class="mq-grid-board-frame" style="--grid-n:${gridSize};" data-grid-size="${gridSize}">
        ${cellsHtml.join("")}
      </div>
    `;
  }

  const badgeRowsActive =
    activeBadges.has("badge_row_dup") || revertContext?.ruleId === "RULE_ROW_DUP";
  const badgeColsActive =
    activeBadges.has("badge_col_dup") || revertContext?.ruleId === "RULE_COL_DUP";
  const badgeBoxActive =
    activeBadges.has("badge_box_dup") || revertContext?.ruleId === "RULE_BOX_DUP";
  const badgeDeadEndActive = boardSolvable === false;

  const paletteHtml = `
    <div class="mq-grid-palette" role="group" aria-label="${esc(t("encounter.rule_puzzle.grid.palette_label"))}" data-testid="grid-palette">
      ${symbolSet
        .map((sym) => {
          const active = selectedSymbol === sym;
          const symLbl = symbolLabel(sym);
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
              <img src="${esc(itemUrl(sym, worldSha8))}" alt="${esc(symLbl)}" width="34" height="34" />
              <span style="font-size:0.85rem;">${esc(symLbl)}</span>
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
        <span style="font-size:0.85rem;">${esc(t("encounter.rule_puzzle.grid.palette_clear"))}</span>
      </button>
    </div>
  `;

  containerEl.innerHTML = `
    <div class="mq-grid-wrap ${useSplitLayout ? "is-split" : ""}" data-testid="rule-grid-board" data-focus-mode="${useZoneZoom ? "zone_zoom" : "none"}">
      <div class="mq-rule-badges" data-testid="grid-rule-badges">
        <span class="mq-rule-badge" data-badge-id="badge_row_dup" data-active="${badgeRowsActive ? "true" : "false"}">${esc(t("encounter.rule_puzzle.grid.rule_row_dup"))}</span>
        <span class="mq-rule-badge" data-badge-id="badge_col_dup" data-active="${badgeColsActive ? "true" : "false"}">${esc(t("encounter.rule_puzzle.grid.rule_col_dup"))}</span>
        ${
          hasSubgrid
            ? `<span class="mq-rule-badge" data-badge-id="badge_box_dup" data-active="${badgeBoxActive ? "true" : "false"}">${esc(t("encounter.rule_puzzle.grid.rule_box_dup"))}</span>`
            : ""
        }
        ${
          badgeDeadEndActive
            ? `<span class="mq-rule-badge" data-badge-id="badge_dead_end" data-active="true" data-testid="grid-dead-end-warning">${esc(t("encounter.rule_puzzle.grid.rule_dead_end"))}</span>`
            : ""
        }
      </div>

      <div class="mq-grid-body">
        ${boardMainHtml}
        ${paletteHtml}
      </div>
    </div>
  `;

  if (!disabled) {
    containerEl.querySelectorAll("[data-select-zone]").forEach((btn) => {
      btn.addEventListener("pointerup", () => {
        onSelectZone?.(btn.dataset.selectZone || null);
      });
    });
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
