/**
 * Meow Quest V1 — Two-Lock Math Component
 *
 * Strict pedagogical invariants:
 *   - Lock 2 number options remain hidden until Lock 1 passes (lock1_passed === true).
 *   - Handles CLOSURE_DEMO (2.0s non-punitive walkthrough on wrong answer) and CARD_FLIP_SWAP.
 *   - Shows L2 dashed hints and guided_completion highlight without red X popups.
 */

import { renderTenFrameSvg } from "./ten_frame_svg.js";
import { renderBarCompareSvg } from "./bar_compare_svg.js";
import { renderPlaceValueBlocksSvg } from "./place_value_blocks_svg.js";
import { renderGroupArraySvg } from "./group_array_svg.js";
import { renderClockSvg } from "./clock_svg.js";

function esc(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

export function normalizeLock2Value(raw) {
  const s = String(raw ?? "").trim();
  return /^\d+$/.test(s) ? Number(s) : s;
}

const OP_LABELS = {
  add: { symbol: "+", title: "合起來（加法 ＋）", hint: "越變越多，合起來算總數" },
  sub: { symbol: "−", title: "拿走／剩下（減法 −）", hint: "用掉或拿走，看還剩多少" },
  cmp_diff: { symbol: "↔", title: "比多少（相差 −）", hint: "比誰多、比誰少，算相差" },
  mul: { symbol: "×", title: "每組一樣多（乘法 ×）", hint: "幾組各有幾個，每組數量一樣多" },
  div: { symbol: "÷", title: "平分給大家（除法 ÷）", hint: "全部平分成一樣多的幾份" },
};

export function renderTwoLockMath(
  containerEl,
  {
    variant = {},
    subPhase = "LOCK1_RELATION",
    closureSpec = null,
    guidedAnswer = null,
    flipAnimate = false,
    inputsDisabled = false,
    onSelectLock1 = null,
    onSelectLock2 = null,
    onReplayDemo = null,
  } = {}
) {
  if (!containerEl) return;

  const payload = variant.payload || {};
  const lock1Passed = Boolean(variant.lock1_passed) || Number(variant.current_lock_step) === 2;
  const scaffoldLevel = variant.scaffold_level || "L0";
  const layoutFrame = variant.layout_frame || "ten_frame_merge_v1";
  const isClock =
    variant.interaction_type === "clock_face_v1" ||
    layoutFrame === "clock_face_v1" ||
    payload.op === "clock_read";
  const elapsedMinutes = Number(payload.elapsed_minutes || 0);
  const lock1Options = payload.lock1_options || ["add", "sub"];
  const lock2Options = payload.lock2_options || [];
  const isClosure = subPhase === "CLOSURE_DEMO";
  const isDisabled = isClosure || Boolean(inputsDisabled);
  const isHandDemo = subPhase === "HAND_DEMO";

  const l2Banner =
    scaffoldLevel === "L2"
      ? `<div class="mq-pill" style="background:#FFF1B8;border-color:#C9981B;" data-testid="l2-scaffold-badge">小幫手提示已開啟：看虛線分組推算喔！</div>`
      : scaffoldLevel === "guided_completion"
      ? `<div class="mq-pill" style="background:#FFE49A;border-color:#C9981B;" data-testid="guided-badge">跟著金色亮框一起完成這一步！</div>`
      : "";

  const closureBanner = isClosure
    ? `<div class="mq-closure-banner" data-testid="closure-demo-banner">
        先看看動畫怎麼分組，再試下一題新挑戰喔！
      </div>`
    : "";

  const questionEn = payload.en_text || "";
  const questionZh = payload.zh_tw || "";

  const lock1BadgeText = lock1Passed
    ? "第一鎖已解開 ✓"
    : isClock
    ? "第一鎖：先看短針認幾點"
    : "第一鎖：先選運算關係";

  const lock1Prompt = isClock
    ? "第一鎖：先看橘色短針，現在是幾點？（長針選項已鎖定）"
    : "這題是要怎麼算呢？（數字卡已鎖定，解開第一鎖才會出現）";

  const lock2Prompt = isClock
    ? elapsedMinutes > 0
      ? `第二鎖：過了 ${elapsedMinutes} 分鐘，目標是幾點幾分？`
      : "第二鎖：再看藍色長針，是幾分呢？"
    : "第二鎖：選出正確答案！";

  containerEl.innerHTML = `
    <section
      class="mq-card mq-lock-section ${flipAnimate ? "mq-card-flip-anim" : ""}"
      data-testid="two-lock-math"
      data-lock1-passed="${lock1Passed ? "true" : "false"}"
      data-sub-phase="${esc(subPhase)}"
    >
      <div class="mq-row" style="justify-content:space-between;">
        <div class="mq-row">
          <span class="mq-pill" style="background:${lock1Passed ? "#DDF5E4" : "#FFE6CC"};">
            ${esc(lock1BadgeText)}
          </span>
          ${l2Banner}
        </div>
        <button type="button" id="btn-replay-hand-demo" class="mq-btn mq-btn-secondary" style="padding:8px 16px;font-size:0.95rem;">
          重看示範
        </button>
      </div>

      ${closureBanner}

      <div style="text-align:center;padding:4px 8px;">
        <div style="font-size:1.35rem;font-weight:900;color:var(--ink-primary);">${esc(questionZh)}</div>
        <div style="font-size:1.05rem;font-weight:700;color:var(--accent-blue-dark);margin-top:4px;">${esc(questionEn)}</div>
      </div>

      <div id="math-visual-slot"></div>

      ${
        !lock1Passed
          ? `
        <div class="mq-lock-section" data-testid="lock1-panel">
          <div style="text-align:center;font-weight:800;font-size:1.15rem;">
            ${esc(lock1Prompt)}
          </div>
          <div class="mq-lock-options">
            ${lock1Options
              .map((opKey, idx) => {
                const isGuided =
                  scaffoldLevel === "guided_completion" &&
                  guidedAnswer !== null &&
                  guidedAnswer !== undefined &&
                  String(guidedAnswer) === String(opKey);
                if (isClock) {
                  return `
                  <button
                    type="button"
                    class="mq-btn mq-btn-blue mq-option-btn"
                    data-lock1-op="${esc(opKey)}"
                    data-opt-idx="${idx}"
                    data-guided="${isGuided ? "true" : "false"}"
                    data-testid="lock1-opt-${esc(opKey)}"
                    ${isDisabled ? 'disabled aria-disabled="true"' : ""}
                  >
                    <span style="font-size:1.55rem;">${esc(opKey)} 點</span>
                    <span style="font-size:0.8rem;opacity:0.9;">[${idx + 1}]</span>
                  </button>
                `;
                }
                const meta = OP_LABELS[opKey] || { symbol: opKey, title: opKey, hint: "" };
                return `
                  <button
                    type="button"
                    class="mq-btn mq-btn-blue mq-option-btn"
                    data-lock1-op="${esc(opKey)}"
                    data-opt-idx="${idx}"
                    data-guided="${isGuided ? "true" : "false"}"
                    data-testid="lock1-opt-${esc(opKey)}"
                    ${isDisabled ? 'disabled aria-disabled="true"' : ""}
                  >
                    <span style="font-size:1.8rem;">${esc(meta.symbol)}</span>
                    <span style="font-size:1.05rem;">${esc(meta.title)}</span>
                    <span style="font-size:0.8rem;opacity:0.9;">[${idx + 1}]</span>
                  </button>
                `;
              })
              .join("")}
          </div>
        </div>
      `
          : `
        <div class="mq-lock-section" data-testid="lock2-panel">
          <div style="text-align:center;font-weight:800;font-size:1.15rem;">
            ${esc(lock2Prompt)}
          </div>
          <div class="mq-lock-options">
            ${lock2Options
              .map((val, idx) => {
                const isGuided =
                  scaffoldLevel === "guided_completion" &&
                  guidedAnswer !== null &&
                  guidedAnswer !== undefined &&
                  String(guidedAnswer) === String(val);
                const displayVal = isClock
                  ? elapsedMinutes > 0
                    ? String(val)
                    : `${String(val).padStart(2, "0")} 分`
                  : String(val);
                return `
                  <button
                    type="button"
                    class="mq-btn mq-btn-primary mq-option-btn"
                    data-lock2-val="${esc(val)}"
                    data-opt-idx="${idx}"
                    data-guided="${isGuided ? "true" : "false"}"
                    data-testid="lock2-opt-${idx}"
                    ${isDisabled ? 'disabled aria-disabled="true"' : ""}
                  >
                    <span>${esc(displayVal)}</span>
                    <span style="font-size:0.8rem;opacity:0.9;">[${idx + 1}]</span>
                  </button>
                `;
              })
              .join("")}
          </div>
        </div>
      `
      }
    </section>
  `;

  const visualSlot = containerEl.querySelector("#math-visual-slot");
  if (isClock) {
    renderClockSvg(visualSlot, {
      hour: payload.hour ?? payload.visual_groups?.[0] ?? 12,
      minute: payload.minute ?? payload.visual_groups?.[1] ?? 0,
      elapsedMinutes,
      lock1Passed,
      scaffoldLevel,
      closureSpec,
      handDemoActive: isHandDemo,
    });
  } else if (layoutFrame === "bar_compare_v1") {
    renderBarCompareSvg(visualSlot, {
      visualGroups: payload.visual_groups || payload.operands || [],
      scaffoldLevel,
      closureSpec,
      handDemoActive: isHandDemo,
    });
  } else if (layoutFrame === "place_value_blocks_v1") {
    renderPlaceValueBlocksSvg(visualSlot, {
      visualGroups: payload.visual_groups || payload.operands || [],
      op: payload.op || "add",
      scaffoldLevel,
      closureSpec,
      handDemoActive: isHandDemo,
    });
  } else if (
    layoutFrame === "group_array_v1" ||
    layoutFrame === "group_array_5split_v1" ||
    layoutFrame === "group_basket_div_v1"
  ) {
    renderGroupArraySvg(visualSlot, {
      layoutFrame,
      visualGroups: payload.visual_groups || payload.operands || [],
      op: payload.op || (layoutFrame === "group_basket_div_v1" ? "div" : "mul"),
      scaffoldLevel,
      closureSpec,
      handDemoActive: isHandDemo,
    });
  } else {
    renderTenFrameSvg(visualSlot, {
      layoutFrame,
      visualGroups: payload.visual_groups || payload.operands || [],
      op: payload.op || "add",
      scaffoldLevel,
      closureSpec,
      handDemoActive: isHandDemo,
    });
  }

  containerEl.querySelector("#btn-replay-hand-demo")?.addEventListener("pointerup", () => {
    onReplayDemo?.();
  });

  if (!isDisabled) {
    containerEl.querySelectorAll("[data-lock1-op]").forEach((btn) => {
      btn.addEventListener("pointerup", () => {
        onSelectLock1?.(normalizeLock2Value(btn.dataset.lock1Op), Number(btn.dataset.optIdx));
      });
    });
    containerEl.querySelectorAll("[data-lock2-val]").forEach((btn) => {
      btn.addEventListener("pointerup", () => {
        onSelectLock2?.(normalizeLock2Value(btn.dataset.lock2Val), Number(btn.dataset.optIdx));
      });
    });
  }
}
