/**
 * Meow Quest Phase 2 — 3-Layer Arithmetic Path vs. Boss Target (math_path_v1)
 *
 * Pure-tap horizontal 2- or 3-layer card board:
 *   - Nodes >= 88x88px with high-contrast labels
 *   - Live running total vs. boss target (> boss_target wins)
 *   - Zero Game Over: losing final path prompts Undo to try another branch
 */

import { t } from "../i18n.js";

function esc(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

const OP_SYMBOL = Object.freeze({
  add: "＋",
  sub: "－",
  mul: "×",
  div: "÷",
});

export function renderMathPathSvg(
  containerEl,
  {
    startValue = 0,
    bossTarget = 1,
    layers = [],
    boardState = null,
    boardSolvable = true,
    hintSpec = null,
    revertContext = null,
    disabled = false,
    onChooseNode = null,
  } = {}
) {
  if (!containerEl) return;

  const chosenNodes = Array.isArray(boardState?.chosen_nodes) ? boardState.chosen_nodes : [];
  const layerValues = Array.isArray(boardState?.layer_values)
    ? boardState.layer_values
    : [startValue];
  const currentValue =
    boardState?.current_value !== undefined ? Number(boardState.current_value) : Number(startValue);
  const activeLayerIdx = chosenNodes.length;
  const reachedEnd = activeLayerIdx >= layers.length;
  const isWinning = reachedEnd && currentValue > Number(bossTarget);
  const isLosingEnd = reachedEnd && currentValue <= Number(bossTarget);

  const hintLayer =
    hintSpec?.kind === "path_node" && Number.isInteger(hintSpec.layer_index)
      ? Number(hintSpec.layer_index)
      : null;
  const hintNodeId = hintSpec?.kind === "path_node" ? String(hintSpec.node_id || "") : null;

  const trailParts = [String(startValue)];
  for (let i = 0; i < chosenNodes.length; i += 1) {
    const nid = chosenNodes[i];
    const nodeObj = (layers[i] || []).find((n) => n.node_id === nid);
    const label = nodeObj ? nodeObj.label : nid;
    const afterVal = layerValues[i + 1];
    trailParts.push(`${label} = ${afterVal}`);
  }

  const layersHtml = layers
    .map((layer, lIdx) => {
      const isCurrent = lIdx === activeLayerIdx;
      const isDone = lIdx < activeLayerIdx;
      const chosenId = isDone ? chosenNodes[lIdx] : null;
      const stateLabel = isDone
        ? t("encounter.rule_puzzle.math_path.state_done")
        : isCurrent
        ? t("encounter.rule_puzzle.math_path.state_current")
        : t("encounter.rule_puzzle.math_path.state_locked");

      const nodesHtml = (layer || [])
        .map((node) => {
          const nid = String(node.node_id);
          const isChosen = chosenId === nid;
          const isHint = hintLayer === lIdx && hintNodeId === nid;
          const isConflict =
            revertContext &&
            revertContext.layerIndex === lIdx &&
            revertContext.nodeId === nid;
          const opSym = OP_SYMBOL[node.op] || "";
          const displayLabel = node.label || `${opSym}${node.operand}`;
          return `
            <button
              type="button"
              class="mq-btn mq-btn-secondary mq-math-path-node"
              data-path-layer="${lIdx}"
              data-path-node="${esc(nid)}"
              data-chosen="${isChosen ? "true" : "false"}"
              data-current-layer="${isCurrent ? "true" : "false"}"
              data-hint="${isHint ? "true" : "false"}"
              data-conflict="${isConflict ? "true" : "false"}"
              data-testid="math-path-node-${lIdx}-${esc(nid)}"
              aria-pressed="${isChosen ? "true" : "false"}"
              ${disabled ? "disabled" : ""}
            >
              <span class="mq-mp-op">${esc(displayLabel)}</span>
              ${isChosen ? `<span class="mq-mp-tag">✓</span>` : ""}
              ${isHint ? `<span class="mq-mp-tag is-hint">${esc(t("encounter.rule_puzzle.math_path.hint_tag"))}</span>` : ""}
            </button>
          `;
        })
        .join("");

      return `
        <div class="mq-math-path-col ${isCurrent ? "is-active" : ""} ${isDone ? "is-done" : ""}" data-layer-col="${lIdx}">
          <div class="mq-mp-col-header">
            <strong>${esc(t("encounter.rule_puzzle.math_path.layer_num", { num: lIdx + 1 }))}</strong>
            <span class="mq-mp-col-state">${esc(stateLabel)}</span>
          </div>
          <div class="mq-mp-col-nodes">
            ${nodesHtml}
          </div>
        </div>
      `;
    })
    .join("");

  let statusCallout = "";
  if (isWinning) {
    statusCallout = `<div class="mq-mp-callout is-win" data-testid="math-path-win">${esc(t("encounter.rule_puzzle.math_path.win_callout"))} (${currentValue} &gt; ${bossTarget})</div>`;
  } else if (isLosingEnd) {
    statusCallout = `<div class="mq-mp-callout is-dead-end" data-testid="math-path-dead-end">${esc(t("encounter.rule_puzzle.math_path.lose_callout"))}</div>`;
  } else if (boardSolvable === false) {
    statusCallout = `<div class="mq-mp-callout is-dead-end" data-testid="math-path-dead-end">${esc(t("encounter.rule_puzzle.math_path.dead_end_callout"))}</div>`;
  }

  containerEl.innerHTML = `
    <div class="mq-math-path-wrap" data-testid="math-path-board">
      <div class="mq-math-path-banner">
        <div class="mq-mp-stat">
          <span class="mq-mp-stat-label">${esc(t("encounter.rule_puzzle.math_path.start_label"))}</span>
          <strong class="mq-mp-stat-val">${esc(startValue)}</strong>
        </div>
        <div class="mq-mp-stat is-current">
          <span class="mq-mp-stat-label">${esc(t("encounter.rule_puzzle.math_path.current_label"))}</span>
          <strong class="mq-mp-stat-val" data-testid="math-path-current">${esc(currentValue)}</strong>
        </div>
        <div class="mq-mp-vs">VS</div>
        <div class="mq-mp-stat is-boss">
          <span class="mq-mp-stat-label">${esc(t("encounter.rule_puzzle.math_path.boss_label"))}</span>
          <strong class="mq-mp-stat-val" data-testid="math-path-boss">＞ ${esc(bossTarget)}</strong>
        </div>
      </div>

      <div class="mq-mp-trail" data-testid="math-path-trail">
        ${trailParts.map((p) => `<span class="mq-pill">${esc(p)}</span>`).join(`<span class="mq-mp-arrow">→</span>`)}
      </div>

      ${statusCallout}

      <div class="mq-math-path-layers" style="--mp-layers:${Math.max(2, layers.length)};">
        ${layersHtml}
      </div>
    </div>
  `;

  if (!disabled) {
    containerEl.querySelectorAll("[data-path-node]").forEach((btn) => {
      btn.addEventListener("pointerup", () => {
        const lIdx = Number(btn.dataset.pathLayer);
        const nid = btn.dataset.pathNode;
        if (Number.isInteger(lIdx) && nid) {
          onChooseNode?.(lIdx, nid);
        }
      });
    });
  }
}
