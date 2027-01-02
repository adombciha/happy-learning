/**
 * Meow Quest V1.2 — Two-Lock Math, Clock & Fraction Component
 *
 * Strict pedagogical invariants:
 *   - Lock 2 numeric/time/fraction options remain hidden until Lock 1 passes (lock1_passed === true).
 *   - Handles CLOSURE_DEMO (2.0s non-punitive walkthrough on wrong answer) and CARD_FLIP_SWAP.
 *   - Shows L2 dashed hints and guided_completion highlight without red X popups.
 */

import { getLanguageMeta, t } from "../i18n.js";
import { renderTenFrameSvg } from "./ten_frame_svg.js";
import { renderBarCompareSvg } from "./bar_compare_svg.js";
import { renderPlaceValueBlocksSvg } from "./place_value_blocks_svg.js";
import { renderGroupArraySvg } from "./group_array_svg.js";
import { renderClockSvg } from "./clock_svg.js";
import { renderCoinPurseSvg } from "./coin_purse_svg.js";
import { renderRulerMeasureSvg } from "./ruler_measure_svg.js";
import { renderFractionPieSvg } from "./fraction_pie_svg.js";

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

const OP_SYMBOLS = {
  add: "+",
  sub: "−",
  cmp_diff: "↔",
  mul: "×",
  div: "÷",
  m_to_cm: "m→cm",
  missing_mul: "?×",
  mul_add: "×,+",
  mul_sub: "×,−",
  div_rem: "÷…",
};

const FRAC_LOCK1_SYMBOLS = {
  equal_2: "½",
  equal_3: "⅓",
  equal_4: "¼",
  unequal: "≠",
};

function resolveLock1OptionMeta(opKey, { layoutFrame, isFraction }) {
  if (isFraction) {
    const titleKey = `encounter.two_lock_math.frac_lock1_labels.${opKey}`;
    const title = t(titleKey);
    return {
      symbol: FRAC_LOCK1_SYMBOLS[opKey] || opKey,
      title: title !== titleKey ? title : opKey,
    };
  }
  if (layoutFrame === "coin_purse_v1" && (opKey === "add" || opKey === "sub")) {
    return {
      symbol: OP_SYMBOLS[opKey] || opKey,
      title: t(`encounter.two_lock_math.coin_lock1.${opKey}`),
    };
  }
  if (layoutFrame === "ruler_measure_v1" && opKey === "sub") {
    return {
      symbol: "−",
      title: t("encounter.two_lock_math.ruler_lock1.sub"),
    };
  }
  const opKeyPath = `encounter.two_lock_math.op_labels.${opKey}`;
  const opTitle = t(opKeyPath);
  return {
    symbol: OP_SYMBOLS[opKey] || opKey,
    title: opTitle !== opKeyPath ? opTitle : opKey,
  };
}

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

  const langMeta = getLanguageMeta();
  const hideZhHints = Boolean(langMeta.hide_zh_hints);
  const showEnSubtitle = Boolean(langMeta.show_en_subtitle);

  const payload = variant.payload || {};
  const lock1Passed = Boolean(variant.lock1_passed) || Number(variant.current_lock_step) === 2;
  const scaffoldLevel = variant.scaffold_level || "L0";
  const layoutFrame = variant.layout_frame || "ten_frame_merge_v1";
  const isClock =
    variant.interaction_type === "clock_face_v1" ||
    layoutFrame === "clock_face_v1" ||
    payload.op === "clock_read";
  const isFraction =
    variant.interaction_type === "fraction_v1" ||
    layoutFrame === "fraction_pie_v1" ||
    layoutFrame === "fraction_bar_v1" ||
    payload.op === "fraction_identify" ||
    payload.op === "fraction_compare";
  const isCoinPurse = layoutFrame === "coin_purse_v1";
  const isRuler = layoutFrame === "ruler_measure_v1";
  const elapsedMinutes = Number(payload.elapsed_minutes || 0);
  const lock1Options = payload.lock1_options || ["add", "sub"];
  const lock2Options = payload.lock2_options || [];
  const isClosure = subPhase === "CLOSURE_DEMO";
  const isDisabled = isClosure || Boolean(inputsDisabled);
  const isHandDemo = subPhase === "HAND_DEMO";

  const l2Banner =
    scaffoldLevel === "L2"
      ? `<div class="mq-pill" style="background:#FFF1B8;border-color:#C9981B;" data-testid="l2-scaffold-badge">${esc(t("encounter.two_lock_math.l2_badge"))}</div>`
      : scaffoldLevel === "guided_completion"
      ? `<div class="mq-pill" style="background:#FFE49A;border-color:#C9981B;" data-testid="guided-badge">${esc(t("encounter.two_lock_math.guided_badge"))}</div>`
      : "";

  const closureBanner = isClosure
    ? `<div class="mq-closure-banner" data-testid="closure-demo-banner">
        ${esc(t("encounter.two_lock_math.closure_banner"))}
      </div>`
    : "";

  const questionEn = payload.en_text || "";
  const questionZh = payload.zh_tw || "";
  const primaryQuestion = hideZhHints ? questionEn || questionZh : questionZh || questionEn;

  const lock1BadgeText = lock1Passed
    ? t("encounter.two_lock_math.lock1_passed")
    : isClock
    ? t("encounter.two_lock_math.lock1_clock_badge")
    : isFraction
    ? t("encounter.two_lock_math.lock1_fraction_badge")
    : t("encounter.two_lock_math.lock1_default_badge");

  const lock1Prompt = isClock
    ? t("encounter.two_lock_math.lock1_prompt_clock")
    : isFraction
    ? t("encounter.two_lock_math.lock1_prompt_fraction")
    : isCoinPurse
    ? t("encounter.two_lock_math.lock1_prompt_coin")
    : isRuler
    ? t("encounter.two_lock_math.lock1_prompt_ruler")
    : t("encounter.two_lock_math.lock1_prompt_default");

  const isFracCompare =
    payload.mode === "compare" || payload.op === "fraction_compare";
  const lock2Prompt = isClock
    ? elapsedMinutes > 0
      ? t("encounter.two_lock_math.lock2_prompt_clock_elapsed", { mins: elapsedMinutes })
      : t("encounter.two_lock_math.lock2_prompt_clock")
    : isFraction
    ? isFracCompare
      ? payload.compare_goal === "smaller"
        ? t("encounter.two_lock_math.lock2_prompt_fraction_smaller")
        : t("encounter.two_lock_math.lock2_prompt_fraction_bigger")
      : t("encounter.two_lock_math.lock2_prompt_fraction_identify")
    : isCoinPurse
    ? t("encounter.two_lock_math.lock2_prompt_coin")
    : isRuler
    ? payload.op === "m_to_cm"
      ? t("encounter.two_lock_math.lock2_prompt_ruler_m_to_cm")
      : t("encounter.two_lock_math.lock2_prompt_ruler")
    : t("encounter.two_lock_math.lock2_prompt_default");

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
          ${esc(t("encounter.two_lock_math.replay_demo"))}
        </button>
      </div>

      ${closureBanner}

      <div style="text-align:center;padding:4px 8px;">
        <div style="font-size:1.35rem;font-weight:900;color:var(--ink-primary);" data-testid="two-lock-question-primary">${esc(primaryQuestion)}</div>
        ${
          !hideZhHints && showEnSubtitle && questionEn
            ? `<div style="font-size:1.05rem;font-weight:700;color:var(--accent-blue-dark);margin-top:4px;" data-testid="two-lock-question-en">${esc(questionEn)}</div>`
            : ""
        }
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
                    <span style="font-size:1.55rem;">${esc(t("encounter.two_lock_math.clock_units.hour_unit", { hour: opKey }))}</span>
                    <span style="font-size:0.8rem;opacity:0.9;">[${idx + 1}]</span>
                  </button>
                `;
                }
                const meta = resolveLock1OptionMeta(opKey, { layoutFrame, isFraction });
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
                    : t("encounter.two_lock_math.clock_units.minute_unit", {
                        minute: String(val).padStart(2, "0"),
                      })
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
  } else if (isFraction) {
    renderFractionPieSvg(visualSlot, {
      layoutFrame: layoutFrame === "fraction_bar_v1" ? "fraction_bar_v1" : "fraction_pie_v1",
      payload,
      lock1Passed,
      scaffoldLevel,
      closureSpec,
      handDemoActive: isHandDemo,
    });
  } else if (layoutFrame === "coin_purse_v1") {
    renderCoinPurseSvg(visualSlot, {
      visualGroups: payload.visual_groups || payload.operands || [],
      op: payload.op || "add",
      scaffoldLevel,
      closureSpec,
      handDemoActive: isHandDemo,
    });
  } else if (layoutFrame === "ruler_measure_v1") {
    renderRulerMeasureSvg(visualSlot, {
      visualGroups: payload.visual_groups || payload.operands || [],
      op: payload.op || "add",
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
    layoutFrame === "group_basket_div_v1" ||
    layoutFrame === "group_array_missing_v1" ||
    layoutFrame === "group_array_2step_v1" ||
    layoutFrame === "group_basket_rem_v1"
  ) {
    const defaultGroupOp =
      layoutFrame === "group_basket_div_v1"
        ? "div"
        : layoutFrame === "group_basket_rem_v1"
        ? "div_rem"
        : layoutFrame === "group_array_missing_v1"
        ? "missing_mul"
        : "mul";
    renderGroupArraySvg(visualSlot, {
      layoutFrame,
      visualGroups: payload.visual_groups || payload.operands || [],
      op: payload.op || defaultGroupOp,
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
