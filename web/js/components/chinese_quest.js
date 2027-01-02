/**
 * Meow Quest V1.6 — Mandarin Reading Comprehension Component (chinese_quest_v1)
 *
 * Progressive modes:
 *   - block_build:    Pure-tap spatial block placement (Tap block -> Tap grid cell)
 *   - order_blocks:   Pure-tap 2-3 step sequence ordering (Tap block -> Next slot)
 *   - condition_pick: Pure-tap multi-clue / negation task-box selection
 *   - body_action:    Live camera face/head/hand action detection + M1/8s touch fallback
 */

import { isOfflineMode, worldAssetUrl } from "../asset_urls.js";
import { formatVerticalZhHtml } from "./story_panels.js";

function esc(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function worldImg(path, sha8) {
  return worldAssetUrl(path, sha8);
}

const MODE_LABELS = {
  block_build: "國語理解 · 空間擺積木",
  order_blocks: "國語理解 · 順序排積木",
  condition_pick: "國語理解 · 條件挑積木",
  body_action: "國語理解 · 做動作回答",
};

const _draftByVariant = new Map();

function getDraft(variantId, mode) {
  const key = `${variantId || "v"}:${mode}`;
  if (!_draftByVariant.has(key)) {
    _draftByVariant.set(key, {
      selectedBlockId: null,
      placements: {}, // block_id -> [row, col]
      order: [], // [block_id, ...]
      selectedIds: [], // [block_id, ...]
    });
  }
  return _draftByVariant.get(key);
}

export function clearChineseDraft(variantId = null) {
  if (!variantId) {
    _draftByVariant.clear();
    return;
  }
  for (const k of _draftByVariant.keys()) {
    if (k.startsWith(`${variantId}:`)) {
      _draftByVariant.delete(k);
    }
  }
}

export function renderChineseQuest(
  containerEl,
  {
    variant = {},
    worldManifest = {},
    subPhase = "CHINESE_QUEST",
    subtitleLit = false,
    closureMessage = null,
    guidedAnswer = null,
    flipAnimate = false,
    inputsDisabled = false,
    visionReady = false,
    actionLiveState = null,
    showTouchFallback = false,
    zhSpeechMode = "off",
    hasZhAudio = null,
    onSubmitAnswer = null,
    onReplayCue = null,
    onPlayZhAudio = null,
    onRequestTouchFallback = null,
  } = {}
) {
  if (!containerEl) return;

  const payload = variant.payload || {};
  const mode = payload.mode || "block_build";
  const tier = Number(payload.difficulty_tier || 1);
  const sha8 = worldManifest.world_assets_sha8 || "";
  const scaffoldLevel = variant.scaffold_level || "L0";
  const isClosure = subPhase === "CLOSURE_DEMO";
  const isDisabled = isClosure || Boolean(inputsDisabled);
  const draft = getDraft(variant.variant_id, mode);

  const storyLines = Array.isArray(payload.story_lines_ivs) ? payload.story_lines_ivs : [];
  const questionIvs = payload.question_ivs || payload.question_zh || "";
  const evidenceIvs = payload.evidence_ivs || payload.evidence_zh || "";
  const clueZh = String(payload.clue_label_zh || "");
  const badgeText = MODE_LABELS[mode] || "國語理解";
  const promptCue = payload.prompt_cue || {};

  const l2Banner =
    scaffoldLevel === "L2"
      ? `<div class="mq-pill" style="background:#FFF1B8;border-color:#C9981B;" data-testid="zh-l2-badge">閱讀線索：${esc(clueZh)}</div>`
      : scaffoldLevel === "guided_completion"
      ? `<div class="mq-pill" style="background:#FFE49A;border-color:#C9981B;" data-testid="zh-guided-badge">跟著金色亮框一起完成！${esc(clueZh)}</div>`
      : "";

  const storyHtml = `
    <div class="mq-zh-passage-row">
      ${
        payload.scene_item_id
          ? `<img class="mq-zh-scene-icon" src="${esc(worldImg(`items/${payload.scene_item_id}.svg`, sha8))}" alt="" width="74" height="74" />`
          : ""
      }
      <div class="mq-zh-story-box ${subtitleLit || isClosure ? "zh-subtitle-lit" : ""}" data-testid="zh-story-box">
        ${storyLines
          .map(
            (line) =>
              `<div class="mq-zh-line zh-vertical">${formatVerticalZhHtml(line)}</div>`
          )
          .join("")}
      </div>
      <div class="mq-zh-question-box" data-testid="zh-question-box">
        <span class="mq-pill" style="background:#FFE4E6;border-color:#E11D48;color:#9F1239;font-size:0.78rem;">題目</span>
        <div class="mq-zh-q-line zh-vertical">${formatVerticalZhHtml(questionIvs)}</div>
      </div>
    </div>
  `;

  let workspaceHtml = "";

  if (mode === "block_build") {
    const rows = Number(payload.grid_rows || 2);
    const cols = Number(payload.grid_cols || 3);
    const anchors = Array.isArray(payload.anchor_blocks) ? payload.anchor_blocks : [];
    const blocks = Array.isArray(payload.blocks) ? payload.blocks : [];
    const guidedPlacements =
      scaffoldLevel === "guided_completion" && guidedAnswer?.placements
        ? guidedAnswer.placements
        : {};
    const guidedCells = new Set(
      Object.values(guidedPlacements).map((pos) => `${pos[0]},${pos[1]}`)
    );

    const anchorByCell = new Map();
    for (const ab of anchors) {
      anchorByCell.set(`${ab.row},${ab.col}`, ab);
    }
    const placedByCell = new Map();
    for (const [bid, pos] of Object.entries(draft.placements)) {
      const bObj = blocks.find((b) => b.block_id === bid);
      if (bObj && Array.isArray(pos) && pos.length === 2) {
        placedByCell.set(`${pos[0]},${pos[1]}`, bObj);
      }
    }

    // Auto-select first unplaced block if none selected
    if (!draft.selectedBlockId || draft.placements[draft.selectedBlockId]) {
      const nextFree = blocks.find((b) => !draft.placements[b.block_id]);
      draft.selectedBlockId = nextFree ? nextFree.block_id : null;
    }

    const cells = [];
    for (let r = 0; r < rows; r += 1) {
      for (let c = 0; c < cols; c += 1) {
        const key = `${r},${c}`;
        const ab = anchorByCell.get(key);
        const pb = placedByCell.get(key);
        const isGuided = guidedCells.has(key);
        if (ab) {
          cells.push(`
            <div class="mq-zh-cell is-anchor" data-grid-row="${r}" data-grid-col="${c}" style="background:${esc(ab.color || "#FEF3C7")};">
              ${ab.icon_item_id ? `<img src="${esc(worldImg(`items/${ab.icon_item_id}.svg`, sha8))}" alt="" width="40" height="40" />` : ""}
              <span class="mq-zh-cell-lbl">${esc(ab.label_zh)}</span>
            </div>
          `);
        } else {
          cells.push(`
            <button
              type="button"
              class="mq-btn mq-btn-secondary mq-zh-cell ${pb ? "is-placed" : ""} ${isGuided ? "is-guided" : ""}"
              data-grid-row="${r}"
              data-grid-col="${c}"
              data-guided="${isGuided ? "true" : "false"}"
              data-testid="zh-cell-${r}-${c}"
              ${isDisabled ? 'disabled aria-disabled="true"' : ""}
            >
              ${
                pb
                  ? `${pb.icon_item_id ? `<img src="${esc(worldImg(`items/${pb.icon_item_id}.svg`, sha8))}" alt="" width="40" height="40" />` : ""}<span class="mq-zh-cell-lbl">${esc(pb.label_zh)}</span>`
                  : `<span class="mq-zh-cell-empty">點此放</span>`
              }
            </button>
          `);
        }
      }
    }

    const allPlaced = blocks.length > 0 && blocks.every((b) => Boolean(draft.placements[b.block_id]));
    workspaceHtml = `
      <div class="mq-zh-block-area">
        <div class="mq-zh-block-grid" data-testid="zh-block-grid" style="grid-template-columns:repeat(${cols}, minmax(76px, 112px));">
          ${cells.join("")}
        </div>
        <div class="mq-zh-tray-col">
          <div style="font-size:0.86rem;font-weight:800;color:var(--ink-muted);">先點積木，再點格子（點已放格可收回）</div>
          <div class="mq-zh-tray">
            ${blocks
              .map((b) => {
                const isSel = draft.selectedBlockId === b.block_id;
                const isPlaced = Boolean(draft.placements[b.block_id]);
                return `
                  <button
                    type="button"
                    class="mq-btn mq-btn-secondary mq-zh-block-btn ${isSel ? "is-selected" : ""}"
                    data-zh-block="${esc(b.block_id)}"
                    data-selected="${isSel ? "true" : "false"}"
                    data-placed="${isPlaced ? "true" : "false"}"
                    data-testid="zh-block-${esc(b.block_id)}"
                    style="background:${esc(isPlaced ? "#F1F5F9" : b.color || "#FFF7ED")};"
                    ${isDisabled ? 'disabled aria-disabled="true"' : ""}
                  >
                    ${b.icon_item_id ? `<img src="${esc(worldImg(`items/${b.icon_item_id}.svg`, sha8))}" alt="" width="44" height="44" />` : ""}
                    <span>${esc(b.label_zh)}</span>
                  </button>
                `;
              })
              .join("")}
          </div>
          <button
            type="button"
            class="mq-btn mq-btn-green"
            id="btn-zh-submit"
            data-testid="btn-zh-submit"
            ${isDisabled || !allPlaced ? "disabled" : ""}
          >
            檢查擺放！
          </button>
        </div>
      </div>
    `;
  } else if (mode === "order_blocks") {
    const blocks = Array.isArray(payload.blocks) ? payload.blocks : [];
    const expectedLen = Array.isArray(payload.expected_order) ? payload.expected_order.length : 2;
    const blockById = new Map(blocks.map((b) => [b.block_id, b]));
    const ready = draft.order.length === expectedLen;

    const slotsHtml = [];
    for (let i = 0; i < expectedLen; i += 1) {
      const bid = draft.order[i];
      const bObj = bid ? blockById.get(bid) : null;
      const guidedId =
        scaffoldLevel === "guided_completion" && Array.isArray(guidedAnswer?.order)
          ? guidedAnswer.order[i]
          : null;
      const guidedHint = guidedId ? blockById.get(guidedId)?.label_zh || "" : "";
      slotsHtml.push(`
        <button
          type="button"
          class="mq-btn mq-btn-secondary mq-zh-order-slot ${bObj ? "is-placed" : ""}"
          data-order-slot="${i}"
          data-testid="zh-order-slot-${i}"
          ${isDisabled || !bObj ? "disabled" : ""}
        >
          <span class="mq-zh-step-num">第 ${i + 1} 步</span>
          ${
            bObj
              ? `${bObj.icon_item_id ? `<img src="${esc(worldImg(`items/${bObj.icon_item_id}.svg`, sha8))}" alt="" width="40" height="40" />` : ""}<span>${esc(bObj.label_zh)}</span>`
              : `<span class="mq-zh-cell-empty">${guidedHint ? `提示：${esc(guidedHint)}` : "空"}</span>`
          }
        </button>
      `);
    }

    workspaceHtml = `
      <div class="mq-zh-order-area">
        <div class="mq-zh-order-slots" data-testid="zh-order-slots">
          ${slotsHtml.join('<span class="mq-zh-arrow">→</span>')}
        </div>
        <div class="mq-zh-tray" style="justify-content:center;">
          ${blocks
            .map((b) => {
              const used = draft.order.includes(b.block_id);
              return `
                <button
                  type="button"
                  class="mq-btn mq-btn-secondary mq-zh-block-btn"
                  data-zh-order-block="${esc(b.block_id)}"
                  data-testid="zh-order-block-${esc(b.block_id)}"
                  ${isDisabled || used || ready ? "disabled" : ""}
                >
                  ${b.icon_item_id ? `<img src="${esc(worldImg(`items/${b.icon_item_id}.svg`, sha8))}" alt="" width="44" height="44" />` : ""}
                  <span>${esc(b.label_zh)}</span>
                </button>
              `;
            })
            .join("")}
        </div>
        <div class="mq-row" style="justify-content:center;">
          <button
            type="button"
            class="mq-btn mq-btn-green"
            id="btn-zh-submit"
            data-testid="btn-zh-submit"
            ${isDisabled || !ready ? "disabled" : ""}
          >
            排好了！
          </button>
        </div>
      </div>
    `;
  } else if (mode === "condition_pick") {
    const blocks = Array.isArray(payload.blocks) ? payload.blocks : [];
    const targetCount = Array.isArray(payload.expected_ids) ? payload.expected_ids.length : 1;
    const guidedSet = new Set(
      scaffoldLevel === "guided_completion" && Array.isArray(guidedAnswer?.selected_ids)
        ? guidedAnswer.selected_ids.map(String)
        : []
    );
    const hasSelection = draft.selectedIds.length > 0;
    workspaceHtml = `
      <div class="mq-zh-cond-area">
        <div class="mq-pill" data-testid="zh-condition-box" style="background:#FFF1F2;border-color:#F43F5E;color:#9F1239;">
          已挑選：${draft.selectedIds.length} / ${targetCount} 塊
        </div>
        <div class="mq-zh-cond-grid">
          ${blocks
            .map((b) => {
              const isSel = draft.selectedIds.includes(b.block_id);
              const isGuided = guidedSet.has(String(b.block_id));
              return `
                <button
                  type="button"
                  class="mq-btn mq-btn-secondary mq-zh-cond-btn ${isSel ? "is-selected" : ""}"
                  data-zh-cond-block="${esc(b.block_id)}"
                  data-selected="${isSel ? "true" : "false"}"
                  data-guided="${isGuided ? "true" : "false"}"
                  data-testid="zh-cond-${esc(b.block_id)}"
                  ${isDisabled ? 'disabled aria-disabled="true"' : ""}
                >
                  ${b.icon_item_id ? `<img src="${esc(worldImg(`items/${b.icon_item_id}.svg`, sha8))}" alt="" width="56" height="56" />` : ""}
                  <span style="font-size:1.05rem;font-weight:900;">${esc(b.label_zh)}</span>
                </button>
              `;
            })
            .join("")}
        </div>
        <button
          type="button"
          class="mq-btn mq-btn-green"
          id="btn-zh-submit"
          data-testid="btn-zh-submit"
          ${isDisabled || !hasSelection ? "disabled" : ""}
        >
          裝好了！
        </button>
      </div>
    `;
  } else if (mode === "body_action") {
    const opts = Array.isArray(payload.action_options) ? payload.action_options : [];
    const guidedAct =
      scaffoldLevel === "guided_completion" ? String(guidedAnswer?.action || "") : "";
    const effectiveVisionReady = Boolean(visionReady) && !isOfflineMode();
    const pct = Math.round(Math.max(0, Math.min(1, Number(actionLiveState?.progress || 0))) * 100);
    const liveMsg = actionLiveState?.feedback_zh || "對著鏡頭做動作，或點下方按鈕回答！";
    const mustShowButtons = !effectiveVisionReady || Boolean(showTouchFallback);

    workspaceHtml = `
      <div class="mq-zh-action-area">
        ${
          effectiveVisionReady
            ? `
          <div class="mq-zh-action-meter" data-testid="zh-action-meter">
            <div class="mq-row" style="justify-content:space-between;width:100%;">
              <strong>${esc(liveMsg)}</strong>
              <span class="mq-pill">${pct}%</span>
            </div>
            <div class="mq-zh-meter-track">
              <div class="mq-zh-meter-fill" style="width:${pct}%;"></div>
            </div>
          </div>
          ${
            !mustShowButtons
              ? `<button type="button" class="mq-btn mq-btn-secondary" id="btn-zh-action-fallback" data-testid="btn-zh-action-fallback">改用按鈕做動作</button>`
              : ""
          }
        `
            : `<div class="mq-pill" style="background:#FFF1F2;border-color:#F43F5E;color:#9F1239;">純觸控模式：點選正確的動作卡回答！</div>`
        }
        ${
          mustShowButtons
            ? `
          <div class="mq-zh-action-grid" data-testid="zh-action-options">
            ${opts
              .map((ao) => {
                const isGuided = guidedAct && guidedAct === ao.action_code;
                return `
                  <button
                    type="button"
                    class="mq-btn mq-btn-secondary mq-zh-action-btn"
                    data-zh-action-opt="${esc(ao.action_code)}"
                    data-guided="${isGuided ? "true" : "false"}"
                    data-testid="zh-action-opt-${esc(ao.action_code)}"
                    ${isDisabled ? 'disabled aria-disabled="true"' : ""}
                  >
                    <span class="mq-zh-action-glyph">${esc(ao.icon_glyph || "✨")}</span>
                    <span style="font-size:1.05rem;font-weight:900;">${esc(ao.label_zh)}</span>
                  </button>
                `;
              })
              .join("")}
          </div>
        `
            : ""
        }
      </div>
    `;
  }

  containerEl.innerHTML = `
    <section
      class="mq-card mq-lock-section mq-zh-card ${flipAnimate ? "mq-card-flip-anim" : ""}"
      data-testid="chinese-quest"
      data-mode="${esc(mode)}"
      data-tier="${esc(tier)}"
      data-sub-phase="${esc(subPhase)}"
    >
      <div class="mq-row" style="justify-content:space-between;">
        <div class="mq-row" style="gap:8px;">
          <span class="mq-pill mq-zh-badge" data-testid="zh-mode-badge">${esc(badgeText)} · Lv${tier}</span>
          ${l2Banner}
        </div>
        <div class="mq-row" style="gap:8px;">
          <button
            type="button"
            id="btn-zh-replay"
            class="mq-btn mq-btn-blue"
            data-testid="btn-zh-replay"
          >
            再聽一次 (Space)
          </button>
          ${
            zhSpeechMode !== "off" &&
            typeof hasZhAudio === "function" &&
            hasZhAudio(`zh_story_${variant.variant_id}`)
              ? `<button type="button" id="btn-zh-play-story" class="mq-btn mq-btn-secondary" data-testid="btn-play-zh-audio">🔊 聽中文</button>`
              : ""
          }
        </div>
      </div>

      ${
        closureMessage
          ? `<div class="mq-closure-banner" data-testid="zh-closure-banner">
              ${esc(closureMessage)}${evidenceIvs ? ` · ${esc(payload.evidence_zh || "")}` : ""}
            </div>`
          : ""
      }

      ${storyHtml}
      ${workspaceHtml}
    </section>
  `;

  containerEl.querySelector("#btn-zh-replay")?.addEventListener("pointerup", () => {
    onReplayCue?.(promptCue);
  });
  containerEl.querySelector("#btn-zh-play-story")?.addEventListener("pointerup", () => {
    onPlayZhAudio?.(`zh_story_${variant.variant_id}`);
  });

  if (isDisabled) return;

  const rerender = () =>
    renderChineseQuest(containerEl, {
      variant,
      worldManifest,
      subPhase,
      subtitleLit,
      closureMessage,
      guidedAnswer,
      flipAnimate: false,
      inputsDisabled,
      visionReady,
      actionLiveState,
      showTouchFallback,
      zhSpeechMode,
      hasZhAudio,
      onSubmitAnswer,
      onReplayCue,
      onPlayZhAudio,
      onRequestTouchFallback,
    });

  if (mode === "block_build") {
    containerEl.querySelectorAll("[data-zh-block]").forEach((btn) => {
      btn.addEventListener("pointerup", () => {
        const bid = btn.dataset.zhBlock;
        if (!bid) return;
        if (draft.placements[bid]) {
          delete draft.placements[bid];
        }
        draft.selectedBlockId = bid;
        rerender();
      });
    });
    containerEl.querySelectorAll("button[data-grid-row]").forEach((cell) => {
      cell.addEventListener("pointerup", () => {
        const r = Number(cell.dataset.gridRow);
        const c = Number(cell.dataset.gridCol);
        const existingBid = Object.keys(draft.placements).find(
          (k) => draft.placements[k][0] === r && draft.placements[k][1] === c
        );
        if (existingBid) {
          delete draft.placements[existingBid];
          draft.selectedBlockId = existingBid;
          rerender();
          return;
        }
        if (draft.selectedBlockId) {
          draft.placements[draft.selectedBlockId] = [r, c];
          draft.selectedBlockId = null;
          rerender();
        }
      });
    });
    containerEl.querySelector("#btn-zh-submit")?.addEventListener("pointerup", () => {
      onSubmitAnswer?.({ placements: { ...draft.placements } });
    });
  } else if (mode === "order_blocks") {
    containerEl.querySelectorAll("[data-zh-order-block]").forEach((btn) => {
      btn.addEventListener("pointerup", () => {
        const bid = btn.dataset.zhOrderBlock;
        if (!bid || draft.order.includes(bid)) return;
        draft.order.push(bid);
        rerender();
      });
    });
    containerEl.querySelectorAll("[data-order-slot]").forEach((slot) => {
      slot.addEventListener("pointerup", () => {
        const idx = Number(slot.dataset.orderSlot);
        if (idx >= 0 && idx < draft.order.length) {
          draft.order.splice(idx, 1);
          rerender();
        }
      });
    });
    containerEl.querySelector("#btn-zh-submit")?.addEventListener("pointerup", () => {
      onSubmitAnswer?.({ order: [...draft.order] });
    });
  } else if (mode === "condition_pick") {
    containerEl.querySelectorAll("[data-zh-cond-block]").forEach((btn) => {
      btn.addEventListener("pointerup", () => {
        const bid = btn.dataset.zhCondBlock;
        if (!bid) return;
        const idx = draft.selectedIds.indexOf(bid);
        if (idx >= 0) {
          draft.selectedIds.splice(idx, 1);
        } else {
          draft.selectedIds.push(bid);
        }
        rerender();
      });
    });
    containerEl.querySelector("#btn-zh-submit")?.addEventListener("pointerup", () => {
      onSubmitAnswer?.({ selected_ids: [...draft.selectedIds] });
    });
  } else if (mode === "body_action") {
    containerEl.querySelector("#btn-zh-action-fallback")?.addEventListener("pointerup", () => {
      onRequestTouchFallback?.();
    });
    containerEl.querySelectorAll("[data-zh-action-opt]").forEach((btn) => {
      btn.addEventListener("pointerup", () => {
        const act = btn.dataset.zhActionOpt;
        if (!act) return;
        onSubmitAnswer?.({ action: act, via: "touch" });
      });
    });
  }
}
