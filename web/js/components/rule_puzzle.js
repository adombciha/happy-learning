/**
 * Meow Quest V1.3 — Stateful Rule Puzzle Controller & Container (rule_puzzle.js)
 *
 * Manages:
 *   - Single-flight attempt queue with expected_step_seq & stale_seq_sync recovery
 *   - Pure-tap Hanoi (client-only deselect + selected_disk) & 3x3/4x4 Rule Grid
 *   - 3-stage causal revert feedback (0.8-1.2s) without resetting solved progress
 *   - 2-choice visual rule check card (LOGIC_RULE_CHECK) on 2 consecutive violations
 *   - Show-One, Try-One micro-onboarding gated by localStorage + stage.onboarding_demo_id
 *   - Constant >= 64x64px Hint, Undo, Reset, and Audio Replay toolbar
 */

import { worldAssetUrl } from "../asset_urls.js";
import {
  getLanguageMeta,
  getVoiceMeta,
  pickCueText,
  pickLocalized,
  t,
} from "../i18n.js";
import { SUB_PHASES } from "../state_machine.js";
import { renderHanoiBoardSvg } from "./hanoi_board_svg.js";
import { renderGridBoardSvg, SYMBOL_ZH } from "./grid_board_svg.js";
import { renderMathPathSvg } from "./math_path_svg.js";
import { formatVerticalZhHtml } from "./story_panels.js";

function esc(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function makeUuid() {
  if (globalThis.crypto && typeof globalThis.crypto.randomUUID === "function") {
    return globalThis.crypto.randomUUID();
  }
  return `att-${Date.now()}-${Math.random().toString(16).slice(2, 10)}`;
}

function safeLocalGet(key) {
  try {
    return globalThis.localStorage?.getItem(key) ?? null;
  } catch (_) {
    return null;
  }
}

function safeLocalSet(key, val) {
  try {
    globalThis.localStorage?.setItem(key, val);
  } catch (_) {}
}

const RULE_CHECK_DISK_STYLE = {
  1: { fill: "#FF8C42", stroke: "#C95B16", w: 40 },
  2: { fill: "#4A90E2", stroke: "#265EA3", w: 56 },
  3: { fill: "#58B970", stroke: "#2F7D43", w: 72 },
  4: { fill: "#9B72CF", stroke: "#69419E", w: 88 },
};

function ruleCheckItemUrl(sym, sha8) {
  const clean = encodeURIComponent(String(sym || "star"));
  return worldAssetUrl(`items/${clean}.svg`, sha8);
}

function gridSymbolLabel(sym) {
  const key = `encounter.rule_puzzle.grid.symbols.${sym}`;
  const translated = t(key);
  return translated !== key ? translated : SYMBOL_ZH[sym] || String(sym || "");
}

function defaultRuleCheckVisualSvg(opt, sha8 = "") {
  const vk = opt?.visual_kind || "rule_badge";
  const vp = opt?.visual_payload || {};
  const valid = Boolean(opt?.is_correct);
  if (vk === "hanoi_pair") {
    const hasStack = Array.isArray(vp.stack) && vp.stack.length >= 2;
    const botDisk = hasStack
      ? Number(vp.stack[0])
      : Number.isInteger(vp.bottom)
      ? Number(vp.bottom)
      : vp.bottom_disk === "small"
      ? 1
      : 4;
    const topDisk = hasStack
      ? Number(vp.stack[1])
      : Number.isInteger(vp.top)
      ? Number(vp.top)
      : vp.top_disk === "large"
      ? 4
      : 1;
    const botStyle = RULE_CHECK_DISK_STYLE[botDisk] || RULE_CHECK_DISK_STYLE[2];
    const topStyle = RULE_CHECK_DISK_STYLE[topDisk] || RULE_CHECK_DISK_STYLE[1];
    const pick = hasStack ? (vp.pick === "bottom" ? "bottom" : "top") : null;
    const topStroke = pick === "top" ? "#C9981B" : topStyle.stroke;
    const botStroke = pick === "bottom" ? "#C44A4A" : botStyle.stroke;
    const pickIndicator =
      pick === "top"
        ? `<path d="M58,18 L58,5 M52,11 L58,4 L64,11" fill="none" stroke="#2F7D43" stroke-width="3" stroke-linecap="round" stroke-linejoin="round" />`
        : pick === "bottom"
        ? `<path d="M${58 + botStyle.w / 2 + 4},53 L${58 + botStyle.w / 2 + 16},53" fill="none" stroke="#C44A4A" stroke-width="3" stroke-linecap="round" /><text x="${58 + botStyle.w / 2 + 21}" y="57" font-size="12" font-weight="900" fill="#C44A4A">?</text>`
        : "";
    return `
      <svg width="132" height="76" viewBox="0 0 132 76" aria-hidden="true">
        <rect x="12" y="64" width="92" height="8" rx="4" fill="#D4B48C" />
        <rect x="54" y="14" width="8" height="50" rx="4" fill="#E3C9A2" />
        <rect x="${58 - botStyle.w / 2}" y="44" width="${botStyle.w}" height="18" rx="7" fill="${botStyle.fill}" stroke="${botStroke}" stroke-width="${pick === "bottom" ? 3.5 : 2}" ${pick === "bottom" ? 'stroke-dasharray="4 2"' : ""} />
        <text x="58" y="57" text-anchor="middle" font-size="12" font-weight="900" fill="#FFFFFF">${esc(botDisk)}</text>
        <rect x="${58 - topStyle.w / 2}" y="23" width="${topStyle.w}" height="18" rx="7" fill="${topStyle.fill}" stroke="${topStroke}" stroke-width="${pick === "top" ? 3.5 : 2}" />
        <text x="58" y="36" text-anchor="middle" font-size="12" font-weight="900" fill="#FFFFFF">${esc(topDisk)}</text>
        ${pickIndicator}
      </svg>
    `;
  }
  if (vk === "grid_strip") {
    if (vp.cell_kind) {
      const ck = String(vp.cell_kind);
      if (ck === "blocked") {
        return `
          <div class="mq-rc-cell is-blocked" data-cell-kind="blocked" aria-label="${esc(t("encounter.rule_puzzle.grid.blocked_cell_aria"))}">
            <svg width="34" height="34" viewBox="0 0 36 36" aria-hidden="true">
              <polygon points="6,26 11,11 21,8 30,15 29,28 13,30" fill="#8D857B" stroke="#5E564E" stroke-width="2.5" />
              <line x1="12" y1="16" x2="22" y2="23" stroke="#5E564E" stroke-width="2" />
            </svg>
          </div>
        `;
      }
      if (ck === "locked") {
        const sym = String(vp.symbol || "fish");
        const symLabel = gridSymbolLabel(sym);
        return `
          <div class="mq-rc-cell is-locked" data-cell-kind="locked" aria-label="${esc(t("encounter.rule_puzzle.grid.locked_cell_aria", { symbol: symLabel }))}">
            <img src="${esc(ruleCheckItemUrl(sym, sha8))}" alt="${esc(symLabel)}" width="32" height="32" />
            <span class="mq-grid-lock-pin">${esc(t("encounter.rule_puzzle.grid.locked_pin"))}</span>
          </div>
        `;
      }
      return `
        <div class="mq-rc-cell is-empty" data-cell-kind="empty" aria-label="${esc(t("encounter.rule_puzzle.grid.empty_cell_aria"))}">
          <span style="font-size:1.35rem;font-weight:900;color:#4A90E2;">＋</span>
        </div>
      `;
    }

    const items = Array.isArray(vp.items) ? vp.items : valid ? ["fish", "apple", "star"] : ["fish", "fish", "star"];
    const axis = vp.axis === "col" ? "col" : vp.axis === "box" ? "box" : "row";
    return `
      <div class="mq-rc-strip mq-rc-${axis}" data-axis="${axis}" data-item-count="${items.length}">
        ${items
          .map((item) => {
            const sym = String(item);
            const labelTxt = gridSymbolLabel(sym);
            return `
              <div class="mq-rc-tile" data-symbol="${esc(sym)}">
                <img src="${esc(ruleCheckItemUrl(sym, sha8))}" alt="${esc(labelTxt)}" width="24" height="24" />
              </div>
            `;
          })
          .join("")}
      </div>
    `;
  }
  return `
    <svg width="88" height="52" viewBox="0 0 88 52" aria-hidden="true">
      <circle cx="44" cy="26" r="21" fill="${valid ? "#E8F9ED" : "#FFE4E1"}" stroke="${valid ? "#58B970" : "#F26C6C"}" stroke-width="3" />
      <text x="44" y="33" text-anchor="middle" font-size="22" font-weight="900" fill="${valid ? "#2F7D43" : "#C44A4A"}">
        ${valid ? "✓" : "✕"}
      </text>
    </svg>
  `;
}

export class RulePuzzleController {
  constructor({
    api,
    sm,
    media,
    getContext,
    onRenderNeeded,
    onQuotaLocked,
    onStageCleared,
    onAdvanceVariant,
    onHealthIssue,
  }) {
    this.api = api;
    this.sm = sm;
    this.media = media;
    this.getContext = getContext;
    this.onRenderNeeded = onRenderNeeded;
    this.onQuotaLocked = onQuotaLocked;
    this.onStageCleared = onStageCleared;
    this.onAdvanceVariant = onAdvanceVariant;
    this.onHealthIssue = onHealthIssue;

    this.stage = null;
    this.variant = null;
    this.boardState = null;
    this.boardStepSeq = 0;
    this.scaffoldLevel = "L0";
    this.boardSolvable = true;
    this.hintSpec = null;
    this.pendingRuleCheck = null;
    this.ruleFeedbackCue = null;
    this.conflictTargets = [];
    this.statusBannerMsg = "";
    this.milestoneMsg = "";

    this.selectedPeg = null;
    this.selectedSymbol = null;
    this.selectedZone = null;

    this._inFlight = false;
    this._pendingQueue = [];
    this._revertContext = null;
    this._revertTimers = [];
    this._onboardingStep = 0;
    this._onboardingTimer = null;
    this._ruleCheckRetryHint = "";
    this._audioMuted = false;
  }

  mount(stage, checkpoint, variant) {
    this.disposeTimers();
    this.stage = stage;
    this.variant = variant;
    this._inFlight = false;
    this._pendingQueue = [];
    this._revertContext = null;
    this.conflictTargets = [];
    this.hintSpec = null;
    this.statusBannerMsg = "";
    this.milestoneMsg = "";
    this._ruleCheckRetryHint = "";

    const puzzleState = checkpoint?.boss_frame?.puzzle_state || {};
    this.boardStepSeq = Number(puzzleState.board_step_seq ?? 0);
    this.scaffoldLevel = puzzleState.max_scaffold_used || variant?.scaffold_level || "L0";
    this.pendingRuleCheck = puzzleState.pending_rule_check || null;
    this.boardSolvable =
      variant?.interaction_type === "rule_grid_v1" ||
      variant?.interaction_type === "math_path_v1"
        ? true
        : null;

    if (puzzleState.board_state) {
      this.boardState = structuredClone(puzzleState.board_state);
    } else if (variant?.interaction_type === "tower_hanoi_v1") {
      this.boardState = {
        pegs: (variant.payload?.initial_pegs || [[], [], []]).map((p) => [...p]),
      };
    } else if (variant?.interaction_type === "math_path_v1") {
      const startVal = Number(variant.payload?.start_value || 0);
      this.boardState = {
        current_value: startVal,
        chosen_nodes: [],
        layer_values: [startVal],
        boss_target: Number(variant.payload?.boss_target || 1),
      };
    } else {
      const n = Number(variant?.payload?.grid_size || 3);
      const cells = Array.from({ length: n }, () => Array(n).fill(null));
      for (const g of variant?.payload?.given_cells || []) {
        if (cells[g.row]) cells[g.row][g.col] = g.symbol;
      }
      this.boardState = { cells };
    }

    this.selectedPeg = null;
    this.selectedZone = null;
    if (variant?.interaction_type === "rule_grid_v1") {
      this.selectedSymbol = variant.payload?.symbol_set?.[0] || null;
    } else {
      this.selectedSymbol = null;
    }

    const demoId = stage?.onboarding_demo_id || null;
    const demoSeen = demoId ? safeLocalGet(`mq_onboarding_${demoId}`) === "1" : true;

    if (this.pendingRuleCheck) {
      this.sm.setSubPhase(SUB_PHASES.LOGIC_RULE_CHECK);
      this.sm.armSwapGuard();
    } else if (demoId && this.boardStepSeq === 0 && !demoSeen) {
      this._onboardingStep = 0;
      this.sm.setSubPhase(SUB_PHASES.LOGIC_ONBOARDING);
      this._startOnboardingSequence();
    } else {
      this.sm.setSubPhase(SUB_PHASES.LOGIC_BOARD);
      this.sm.armSwapGuard();
    }
  }

  disposeTimers() {
    for (const tid of this._revertTimers) {
      clearTimeout(tid);
    }
    this._revertTimers = [];
    if (this._onboardingTimer) {
      clearTimeout(this._onboardingTimer);
      this._onboardingTimer = null;
    }
  }

  _playRuleCue(cue) {
    if (!cue?.audio?.asset_id || this._audioMuted) return;
    const ctx = this.getContext?.() || {};
    if (typeof this.media.playCueForVoice === "function") {
      this.media.playCueForVoice(cue, getVoiceMeta(), {
        langMeta: getLanguageMeta(),
        interactionType: this.variant?.interaction_type,
        variantId: this.variant?.variant_id,
        audioManifest: ctx.audioManifest || null,
      });
    } else {
      this.media.playCue(cue.audio.asset_id, cue.audio.duration_ms || 1200);
    }
  }

  _startOnboardingSequence() {
    if (this._onboardingTimer) {
      clearTimeout(this._onboardingTimer);
    }
    const cues = this.variant?.payload?.onboarding_cues || [];
    const firstCue = cues[0] || null;
    if (firstCue) {
      this._playRuleCue(firstCue);
    }
    this._onboardingTimer = setTimeout(() => {
      if (this.sm.subPhase === SUB_PHASES.LOGIC_ONBOARDING) {
        this._onboardingStep = 1;
        const secondCue = cues[1] || null;
        if (secondCue) {
          this._playRuleCue(secondCue);
        }
        this.onRenderNeeded?.();
      }
    }, 1100);
  }

  _finishOnboarding() {
    if (this._onboardingTimer) {
      clearTimeout(this._onboardingTimer);
      this._onboardingTimer = null;
    }
    const demoId = this.stage?.onboarding_demo_id;
    if (demoId) {
      safeLocalSet(`mq_onboarding_${demoId}`, "1");
    }
    this.sm.setSubPhase(SUB_PHASES.LOGIC_BOARD);
    this.sm.armSwapGuard();
    this.onRenderNeeded?.();
  }

  replayActiveAudio() {
    if (this._audioMuted) return;
    if (this.sm.subPhase === SUB_PHASES.LOGIC_ONBOARDING) {
      const cues = this.variant?.payload?.onboarding_cues || [];
      const cue = cues[this._onboardingStep] || cues[0];
      if (cue) {
        this._playRuleCue(cue);
      }
      return;
    }
    if (this.sm.subPhase === SUB_PHASES.LOGIC_RULE_CHECK && this.pendingRuleCheck?.prompt_cue) {
      this._playRuleCue(this.pendingRuleCheck.prompt_cue);
      return;
    }
    const cue = this.ruleFeedbackCue?.cue;
    if (cue) {
      this._playRuleCue(cue);
    }
  }

  _emitIllegalTapTelemetry() {
    const events = this.sm.recordIllegalPuzzleTap(Date.now(), this.variant?.interaction_type);
    const ctx = this.getContext?.() || {};
    for (const evt of events) {
      this.api.reportBehaviorTelemetry(evt.event_type, evt.payload, {
        profile_id: ctx.profileId || null,
        stage_id: this.stage?.stage_id || null,
        slot_id: this.variant?.slot_id || null,
        variant_id: this.variant?.variant_id || null,
      });
    }
  }

  _handleHanoiPegTap(pegIdx) {
    if (this._revertContext) {
      // Blocked during causal revert animation; track rapid impatient taps.
      this._emitIllegalTapTelemetry();
      return;
    }
    if (!this.sm.canAcceptAnswerTap()) {
      return;
    }

    const pegs = this.boardState?.pegs || [[], [], []];
    if (this.selectedPeg === null) {
      if (!Array.isArray(pegs[pegIdx]) || pegs[pegIdx].length === 0) {
        return;
      }
      this.selectedPeg = pegIdx;
      this.onRenderNeeded?.();
      return;
    }

    if (this.selectedPeg === pegIdx) {
      // Client-only deselect without sending /attempt
      this.selectedPeg = null;
      this.onRenderNeeded?.();
      return;
    }

    const fromPeg = this.selectedPeg;
    const fromStack = pegs[fromPeg] || [];
    const selectedDisk = fromStack.length > 0 ? fromStack[fromStack.length - 1] : null;
    this.selectedPeg = null;
    this.onRenderNeeded?.();

    this._enqueueAction({
      action: "move",
      from_peg: fromPeg,
      to_peg: pegIdx,
      selected_disk: selectedDisk,
    });
  }

  _handleGridCellTap(row, col) {
    if (this._revertContext) {
      this._emitIllegalTapTelemetry();
      return;
    }
    if (!this.sm.canAcceptAnswerTap()) {
      return;
    }
    const symbolToPlace =
      this.selectedSymbol === "__CLEAR__" ? null : this.selectedSymbol;
    this._enqueueAction({
      action: "place",
      row,
      col,
      symbol: symbolToPlace,
    });
  }

  _handleMathPathNodeTap(layerIndex, nodeId) {
    if (this._revertContext) {
      this._emitIllegalTapTelemetry();
      return;
    }
    if (!this.sm.canAcceptAnswerTap()) {
      return;
    }
    this._enqueueAction({
      action: "choose_node",
      layer_index: layerIndex,
      node_id: nodeId,
    });
  }

  _enqueueAction(actionPayload, { bypassBoardGate = false } = {}) {
    if (
      !bypassBoardGate &&
      this.sm.subPhase === SUB_PHASES.LOGIC_RULE_CHECK &&
      actionPayload.action !== "reset" &&
      actionPayload.action !== "rule_check_answer"
    ) {
      return;
    }
    this._pendingQueue.push(actionPayload);
    if (!this._inFlight) {
      this._drainQueue();
    }
  }

  async _drainQueue() {
    if (this._inFlight || this._pendingQueue.length === 0) {
      return;
    }
    this._inFlight = true;
    const actionPayload = this._pendingQueue.shift();

    try {
      const ctx = this.getContext?.() || {};
      const nextTurnSeq = ctx.nextTurnSeq ? ctx.nextTurnSeq() : 1;
      const latencyMs = ctx.getLatencyMs ? ctx.getLatencyMs() : 0;

      const res = await this.api.submitAttempt({
        attempt_id: makeUuid(),
        turn_seq: nextTurnSeq,
        stage_id: this.stage.stage_id,
        slot_id: this.variant.slot_id,
        variant_id: this.variant.variant_id,
        lock_step: null,
        expected_step_seq: this.boardStepSeq,
        answer_payload: actionPayload,
        latency_ms: latencyMs,
      });

      if (res.ui_phase === "LOCKED") {
        this._pendingQueue = [];
        this.onQuotaLocked?.(res);
        return;
      }

      if (res.step_status === "stale_seq_sync" || res.client_sync_needed) {
        this._pendingQueue = [];
        if (res.board_state) this.boardState = res.board_state;
        if (Number.isInteger(res.board_step_seq)) this.boardStepSeq = res.board_step_seq;
        this.selectedPeg = null;
        this.statusBannerMsg = t("encounter.rule_puzzle.status.stale_sync");
        this.onHealthIssue?.("stale_seq_sync", {
          server_seq: res.board_step_seq,
        });
        this.onRenderNeeded?.();
        return;
      }

      if (res.board_state) {
        this.boardState = res.board_state;
      }
      if (Number.isInteger(res.board_step_seq)) {
        this.boardStepSeq = res.board_step_seq;
      }
      if (res.scaffold_level) {
        this.scaffoldLevel = res.scaffold_level;
      }
      if (typeof res.board_solvable === "boolean") {
        this.boardSolvable = res.board_solvable;
      }

      if (res.step_status === "illegal_reverted") {
        this._pendingQueue = [];
        this.selectedPeg = null;
        this.sm.armTapCooldown();
        this._emitIllegalTapTelemetry();
        this._triggerCausalRevert(res, actionPayload);
        return;
      }

      if (res.step_status === "rule_check_required") {
        this._pendingQueue = [];
        this.selectedPeg = null;
        this.pendingRuleCheck = res.rule_check_prompt || null;
        this.ruleFeedbackCue = res.rule_explanation_cue || null;
        this._ruleCheckRetryHint =
          actionPayload.action === "rule_check_answer"
            ? t("encounter.rule_puzzle.rule_check.retry_hint")
            : "";
        this._emitIllegalTapTelemetry();
        this.sm.setSubPhase(SUB_PHASES.LOGIC_RULE_CHECK);
        this.sm.armSwapGuard();
        if (this.pendingRuleCheck?.prompt_cue) {
          this._playRuleCue(this.pendingRuleCheck.prompt_cue);
        }
        this.onRenderNeeded?.();
        return;
      }

      // Applied / milestone_reached / solved
      this.pendingRuleCheck = null;
      this.ruleFeedbackCue = null;
      this.conflictTargets = [];
      this._ruleCheckRetryHint = "";
      this.hintSpec = res.hint_spec || null;
      this.sm.setSubPhase(SUB_PHASES.LOGIC_BOARD);
      this.sm.armPuzzleStepDebounce();

      if (actionPayload.action === "reset") {
        this.statusBannerMsg = t("encounter.rule_puzzle.status.reset_done");
        this.milestoneMsg = "";
      } else if (res.step_status === "milestone_reached") {
        this.milestoneMsg = t("encounter.rule_puzzle.status.milestone_reached");
        this.statusBannerMsg = t("encounter.rule_puzzle.status.milestone_banner");
      } else if (res.board_solvable === false) {
        this.statusBannerMsg = t("encounter.rule_puzzle.status.dead_end");
      } else if (res.hint_spec?.kind === "hanoi_move") {
        this.statusBannerMsg = t("encounter.rule_puzzle.status.hint_hanoi");
      } else if (res.hint_spec?.kind === "grid_cell") {
        this.statusBannerMsg = t("encounter.rule_puzzle.status.hint_grid");
      } else {
        this.statusBannerMsg = "";
      }

      if (res.stage_cleared) {
        this._pendingQueue = [];
        this.onStageCleared?.(res);
        return;
      }

      if (res.step_status === "solved" && res.next_variant) {
        this._pendingQueue = [];
        this.onAdvanceVariant?.(res.next_variant);
        return;
      }

      this.onRenderNeeded?.();
    } catch (err) {
      this._pendingQueue = [];
      if (err?.status === 409) {
        this.onQuotaLocked?.(null);
      } else {
        this.statusBannerMsg = err?.detail || t("encounter.rule_puzzle.status.busy_retry");
        this.onRenderNeeded?.();
      }
    } finally {
      this._inFlight = false;
      if (
        this._pendingQueue.length > 0 &&
        !this._revertContext &&
        this.sm.subPhase === SUB_PHASES.LOGIC_BOARD
      ) {
        setTimeout(() => this._drainQueue(), 30);
      }
    }
  }

  _triggerCausalRevert(res, actionPayload) {
    this.disposeTimers();
    this.conflictTargets = res.conflict_targets || [];
    this.ruleFeedbackCue = res.rule_explanation_cue || null;
    this.hintSpec = null;

    const fbText =
      pickCueText(this.ruleFeedbackCue?.cue) ||
      t("encounter.rule_puzzle.status.default_revert");
    this.statusBannerMsg = fbText;

    if (this.ruleFeedbackCue?.cue) {
      this._playRuleCue(this.ruleFeedbackCue.cue);
    }

    this._revertContext = {
      stage: 1,
      ruleId: res.violated_rule_id || "",
      fromPeg: actionPayload?.from_peg,
      toPeg: actionPayload?.to_peg,
      disk: actionPayload?.selected_disk,
      row: actionPayload?.row,
      col: actionPayload?.col,
      symbol: actionPayload?.symbol,
    };
    this.onRenderNeeded?.();

    const t1 = setTimeout(() => {
      if (this._revertContext) {
        this._revertContext.stage = 2;
        this.onRenderNeeded?.();
      }
    }, 350);
    const t2 = setTimeout(() => {
      if (this._revertContext) {
        this._revertContext.stage = 3;
        this.onRenderNeeded?.();
      }
    }, 700);
    const t3 = setTimeout(() => {
      this._revertContext = null;
      this.conflictTargets = [];
      this.onRenderNeeded?.();
    }, 1050);
    this._revertTimers.push(t1, t2, t3);
  }

  render(containerEl, { worldManifest = {} } = {}) {
    if (!containerEl || !this.variant) return;

    const payload = this.variant.payload || {};
    const itype = this.variant.interaction_type;
    const isOnboarding = this.sm.subPhase === SUB_PHASES.LOGIC_ONBOARDING;
    const isRuleCheck = this.sm.subPhase === SUB_PHASES.LOGIC_RULE_CHECK && this.pendingRuleCheck;
    const sha8 = worldManifest?.world_assets_sha8 || "";

    if (isOnboarding) {
      this._renderOnboarding(containerEl, itype, payload);
      return;
    }

    const langMeta = getLanguageMeta();
    const hideZhHints = Boolean(langMeta.hide_zh_hints);
    const showEnSubtitle = Boolean(langMeta.show_en_subtitle);
    const stageTitle = pickLocalized(this.stage, "title") || t("encounter.rule_puzzle.default_title");

    const scaffoldPill =
      this.scaffoldLevel === "L2"
        ? `<span class="mq-pill" style="background:#FFF1B8;border-color:#C9981B;" data-testid="puzzle-l2-badge">${esc(t("encounter.rule_puzzle.l2_badge"))}</span>`
        : this.scaffoldLevel === "guided_step"
        ? `<span class="mq-pill" style="background:#FFE49A;border-color:#C9981B;" data-testid="puzzle-guided-badge">${esc(t("encounter.rule_puzzle.guided_badge"))}</span>`
        : "";

    const feedbackPrimary = pickCueText(this.ruleFeedbackCue?.cue);
    const feedbackEn = this.ruleFeedbackCue?.cue?.transcript?.en || "";

    const bannerHtml =
      this._revertContext && feedbackPrimary
        ? hideZhHints
          ? `
        <div class="mq-puzzle-feedback is-revert" data-testid="rule-feedback-banner">
          <div style="font-size:1.15rem;font-weight:900;">${esc(feedbackPrimary)}</div>
        </div>
      `
          : `
        <div class="mq-puzzle-feedback is-revert" data-testid="rule-feedback-banner">
          <div class="zh-inline-bpmf" style="font-size:1.25rem;font-weight:900;">${esc(feedbackPrimary)}</div>
          ${showEnSubtitle && feedbackEn ? `<div style="font-size:0.9rem;color:var(--accent-blue-dark);font-weight:700;">${esc(feedbackEn)}</div>` : ""}
        </div>
      `
        : this.statusBannerMsg
        ? `
        <div class="mq-puzzle-feedback" data-testid="puzzle-status-banner">
          <span>${esc(this.statusBannerMsg)}</span>
        </div>
      `
        : `
        <div class="mq-puzzle-feedback is-calm" data-testid="puzzle-status-banner">
          <span>${esc(
            itype === "tower_hanoi_v1"
              ? this.selectedPeg !== null
                ? t("encounter.rule_puzzle.status.hanoi_selected")
                : t("encounter.rule_puzzle.status.hanoi_prompt")
              : itype === "math_path_v1"
              ? t("encounter.rule_puzzle.status.math_path_prompt")
              : t("encounter.rule_puzzle.status.grid_prompt")
          )}</span>
        </div>
      `;

    containerEl.innerHTML = `
      <section class="mq-card mq-puzzle-card" data-testid="rule-puzzle-view" data-interaction-type="${esc(itype)}">
        <div class="mq-puzzle-header">
          <div class="mq-row" style="gap:10px;">
            <span class="mq-pill">${esc(stageTitle)}</span>
            <span class="mq-pill" data-testid="puzzle-step-seq">${esc(t("encounter.rule_puzzle.step_count", { count: this.boardStepSeq }))}</span>
            ${scaffoldPill}
            ${
              this.milestoneMsg
                ? `<span class="mq-pill" style="background:#E8F9ED;border-color:#58B970;" data-testid="puzzle-milestone-msg">${esc(this.milestoneMsg)}</span>`
                : ""
            }
          </div>

          <div class="mq-puzzle-toolbar" data-testid="puzzle-toolbar">
            <button
              type="button"
              id="btn-puzzle-hint"
              class="mq-btn mq-btn-gold mq-tool-btn"
              data-testid="btn-puzzle-hint"
              ${isRuleCheck ? "disabled" : ""}
            >
              ${esc(t("encounter.rule_puzzle.tools.hint"))}
            </button>
            <button
              type="button"
              id="btn-puzzle-undo"
              class="mq-btn mq-btn-secondary mq-tool-btn"
              data-testid="btn-puzzle-undo"
              ${isRuleCheck ? "disabled" : ""}
            >
              ${esc(t("encounter.rule_puzzle.tools.undo"))}
            </button>
            <button
              type="button"
              id="btn-puzzle-reset"
              class="mq-btn mq-btn-secondary mq-tool-btn"
              data-testid="btn-puzzle-reset"
            >
              ${esc(t("encounter.rule_puzzle.tools.reset"))}
            </button>
            <button
              type="button"
              id="btn-puzzle-mute"
              class="mq-btn mq-btn-secondary mq-tool-btn"
              data-testid="btn-puzzle-mute"
              aria-pressed="${this._audioMuted ? "true" : "false"}"
            >
              ${esc(this._audioMuted ? t("encounter.rule_puzzle.tools.mute_off") : t("encounter.rule_puzzle.tools.mute_on"))}
            </button>
          </div>
        </div>

        ${bannerHtml}

        ${
          isRuleCheck
            ? this._renderRuleCheckCardHtml(this.pendingRuleCheck, sha8)
            : `<div id="puzzle-board-mount"></div>`
        }
      </section>
    `;

    containerEl.querySelector("#btn-puzzle-hint")?.addEventListener("pointerup", () => {
      if (!isRuleCheck && !this._revertContext) {
        this._enqueueAction({ action: "hint" });
      }
    });
    containerEl.querySelector("#btn-puzzle-undo")?.addEventListener("pointerup", () => {
      if (!isRuleCheck && !this._revertContext) {
        this.selectedPeg = null;
        this._enqueueAction({ action: "undo" });
      }
    });
    containerEl.querySelector("#btn-puzzle-reset")?.addEventListener("pointerup", () => {
      if (!this._revertContext) {
        this.selectedPeg = null;
        this._enqueueAction({ action: "reset" }, { bypassBoardGate: true });
      }
    });
    containerEl.querySelector("#btn-puzzle-mute")?.addEventListener("pointerup", () => {
      this._audioMuted = !this._audioMuted;
      if (this._audioMuted) this.media.stopCurrentCue();
      this.onRenderNeeded?.();
    });

    if (isRuleCheck) {
      containerEl.querySelectorAll("[data-rule-check-opt]").forEach((btn) => {
        btn.addEventListener("pointerup", () => {
          if (!this.sm.canAcceptAnswerTap()) return;
          const optionId = btn.dataset.ruleCheckOpt;
          this._enqueueAction(
            {
              action: "rule_check_answer",
              check_id: this.pendingRuleCheck.check_id,
              selected_option_id: optionId,
            },
            { bypassBoardGate: true }
          );
        });
      });
      return;
    }

    const mountEl = containerEl.querySelector("#puzzle-board-mount");
    if (itype === "tower_hanoi_v1") {
      renderHanoiBoardSvg(mountEl, {
        pegs: this.boardState?.pegs || [[], [], []],
        diskCount: Number(payload.disk_count || 2),
        goalPeg: Number(payload.goal_peg ?? 2),
        selectedPeg: this.selectedPeg,
        milestoneThresholds: payload.milestone_thresholds || [],
        hintSpec: this.hintSpec,
        conflictTargets: this.conflictTargets,
        revertContext: this._revertContext,
        disabled: Boolean(this._revertContext),
        onPegTap: (pegIdx) => this._handleHanoiPegTap(pegIdx),
      });
    } else if (itype === "rule_grid_v1") {
      renderGridBoardSvg(mountEl, {
        gridSize: Number(payload.grid_size || 3),
        subgridShape: payload.subgrid_shape || null,
        focusMode: payload.focus_mode || "none",
        selectedZone: this.selectedZone,
        symbolSet: payload.symbol_set || [],
        cells: this.boardState?.cells || [],
        givenCells: payload.given_cells || [],
        blockedCells: payload.blocked_cells || [],
        selectedSymbol: this.selectedSymbol,
        worldSha8: sha8,
        boardSolvable: this.boardSolvable,
        hintSpec: this.hintSpec,
        conflictTargets: this.conflictTargets,
        revertContext: this._revertContext,
        disabled: Boolean(this._revertContext),
        onSelectSymbol: (sym) => {
          this.selectedSymbol = sym;
          this.onRenderNeeded?.();
        },
        onSelectZone: (zoneId) => {
          this.selectedZone = zoneId;
          this.onRenderNeeded?.();
        },
        onTapCell: (r, c) => this._handleGridCellTap(r, c),
      });
    } else if (itype === "math_path_v1") {
      renderMathPathSvg(mountEl, {
        startValue: Number(payload.start_value || 0),
        bossTarget: Number(payload.boss_target || 1),
        layers: payload.layers || [],
        boardState: this.boardState,
        boardSolvable: this.boardSolvable,
        hintSpec: this.hintSpec,
        revertContext: this._revertContext,
        disabled: Boolean(this._revertContext),
        onChooseNode: (layerIdx, nodeId) => this._handleMathPathNodeTap(layerIdx, nodeId),
      });
    }
  }

  _renderRuleCheckCardHtml(prompt, sha8 = "") {
    const langMeta = getLanguageMeta();
    const hideZhHints = Boolean(langMeta.hide_zh_hints);
    const showEnSubtitle = Boolean(langMeta.show_en_subtitle);
    const cue = prompt?.prompt_cue || {};
    const primaryPrompt =
      pickCueText(cue) || t("encounter.rule_puzzle.rule_check.default_prompt");
    const enText = cue?.transcript?.en || "";
    const options = Array.isArray(prompt?.options) ? prompt.options : [];

    return `
      <div class="mq-rule-check-card" data-testid="rule-check-card">
        <div class="mq-pill" style="background:#FFF1B8;border-color:#C9981B;">${esc(t("encounter.rule_puzzle.rule_check.pill"))}</div>
        <div class="mq-row" style="justify-content:center;gap:18px;">
          ${
            hideZhHints
              ? `<div style="text-align:center;">
                  <div style="font-size:1.25rem;font-weight:900;">${esc(primaryPrompt)}</div>
                  ${
                    this._ruleCheckRetryHint
                      ? `<div style="color:#C44A4A;font-weight:800;margin-top:6px;">${esc(this._ruleCheckRetryHint)}</div>`
                      : ""
                  }
                </div>`
              : `<div class="zh-vertical mq-rule-check-zh">${formatVerticalZhHtml(primaryPrompt)}</div>
                <div style="text-align:start;">
                  <div style="font-size:1.25rem;font-weight:900;">${esc(cue?.transcript?.zh_tw?.plain || primaryPrompt)}</div>
                  ${showEnSubtitle && enText ? `<div style="font-size:0.95rem;color:var(--accent-blue-dark);font-weight:700;">${esc(enText)}</div>` : ""}
                  ${
                    this._ruleCheckRetryHint
                      ? `<div style="color:#C44A4A;font-weight:800;margin-top:6px;">${esc(this._ruleCheckRetryHint)}</div>`
                      : ""
                  }
                </div>`
          }
        </div>
        <div class="mq-row" style="justify-content:center;gap:20px;">
          ${options
            .slice(0, 2)
            .map((opt, idx) => {
              const optLabel = pickLocalized(opt, "label");
              return `
            <button
              type="button"
              class="mq-btn mq-btn-secondary mq-rule-check-opt"
              data-rule-check-opt="${esc(opt.option_id)}"
              data-testid="rule-check-opt-${idx}"
            >
              ${defaultRuleCheckVisualSvg(opt, sha8)}
              ${
                optLabel
                  ? `<span class="zh-inline-bpmf">${esc(optLabel)}</span>`
                  : `<span>${esc(t("encounter.rule_puzzle.rule_check.fallback_option", { num: idx + 1 }))}</span>`
              }
            </button>
          `;
            })
            .join("")}
        </div>
      </div>
    `;
  }

  _renderOnboarding(containerEl, itype, payload) {
    const langMeta = getLanguageMeta();
    const hideZhHints = Boolean(langMeta.hide_zh_hints);
    const showEnSubtitle = Boolean(langMeta.show_en_subtitle);
    const isHanoi = itype === "tower_hanoi_v1";
    const cues = Array.isArray(payload.onboarding_cues) ? payload.onboarding_cues : [];
    const stepCue = cues[this._onboardingStep] || cues[0] || null;
    const defaultPrompt = isHanoi
      ? hideZhHints
        ? t("encounter.rule_puzzle.onboarding.hanoi_default_en")
        : t("encounter.rule_puzzle.onboarding.hanoi_default_zh")
      : hideZhHints
      ? t("encounter.rule_puzzle.onboarding.grid_default_en")
      : t("encounter.rule_puzzle.onboarding.grid_default_zh");
    const primaryText = pickCueText(stepCue) || defaultPrompt;
    const enText =
      stepCue?.transcript?.en ||
      t(`encounter.rule_puzzle.onboarding.${isHanoi ? "hanoi_default_en" : "grid_default_en"}`);

    const demoSvg = isHanoi
      ? `
        <svg width="360" height="160" viewBox="0 0 360 160" aria-hidden="true">
          <rect x="20" y="132" width="130" height="10" rx="5" fill="#D4B48C" />
          <rect x="80" y="34" width="10" height="98" rx="5" fill="#E3C9A2" />
          <rect x="40" y="106" width="90" height="24" rx="8" fill="#4A90E2" stroke="#265EA3" stroke-width="2" />
          <rect x="55" y="78" width="60" height="24" rx="8" fill="#FF8C42" stroke="#C95B16" stroke-width="2" />
          <text x="85" y="24" text-anchor="middle" font-size="13" font-weight="900" fill="#2F7D43">${esc(t("encounter.rule_puzzle.onboarding.hanoi_ok"))}</text>

          <rect x="210" y="132" width="130" height="10" rx="5" fill="#D4B48C" />
          <rect x="270" y="34" width="10" height="98" rx="5" fill="#E3C9A2" />
          <rect x="245" y="106" width="60" height="24" rx="8" fill="#FF8C42" stroke="#C95B16" stroke-width="2" />
          <rect x="230" y="78" width="90" height="24" rx="8" fill="#4A90E2" stroke="#C44A4A" stroke-width="3" stroke-dasharray="5 3" />
          <text x="275" y="24" text-anchor="middle" font-size="13" font-weight="900" fill="#C44A4A">${esc(t("encounter.rule_puzzle.onboarding.hanoi_bad"))}</text>
        </svg>
      `
      : `
        <svg width="320" height="150" viewBox="0 0 320 150" aria-hidden="true">
          <rect x="16" y="28" width="42" height="42" rx="8" fill="#FFFDF7" stroke="#58B970" stroke-width="3" />
          <text x="37" y="55" text-anchor="middle" font-size="18" font-weight="900">🐟</text>
          <rect x="64" y="28" width="42" height="42" rx="8" fill="#FFFDF7" stroke="#58B970" stroke-width="3" />
          <text x="85" y="55" text-anchor="middle" font-size="18" font-weight="900">🍎</text>
          <rect x="112" y="28" width="42" height="42" rx="8" fill="#FFFDF7" stroke="#58B970" stroke-width="3" />
          <text x="133" y="55" text-anchor="middle" font-size="18" font-weight="900">⭐</text>
          <text x="85" y="96" text-anchor="middle" font-size="13" font-weight="900" fill="#2F7D43">${esc(t("encounter.rule_puzzle.onboarding.grid_ok"))}</text>

          <rect x="176" y="28" width="42" height="42" rx="8" fill="#FFE4E1" stroke="#F26C6C" stroke-width="3" />
          <text x="197" y="55" text-anchor="middle" font-size="18" font-weight="900">🐟</text>
          <rect x="224" y="28" width="42" height="42" rx="8" fill="#FFE4E1" stroke="#F26C6C" stroke-width="3" />
          <text x="245" y="55" text-anchor="middle" font-size="18" font-weight="900">🐟</text>
          <text x="222" y="96" text-anchor="middle" font-size="13" font-weight="900" fill="#C44A4A">${esc(t("encounter.rule_puzzle.onboarding.grid_bad"))}</text>
        </svg>
      `;

    containerEl.innerHTML = `
      <section class="mq-card mq-puzzle-card" data-testid="logic-onboarding">
        <div class="mq-row" style="justify-content:space-between;">
          <span class="mq-pill" style="background:#FFF1B8;border-color:#C9981B;">
            ${esc(t("encounter.rule_puzzle.onboarding.pill"))}
          </span>
          <button type="button" id="btn-onboarding-replay" class="mq-btn mq-btn-secondary">
            ${esc(t("encounter.rule_puzzle.onboarding.replay_btn"))}
          </button>
        </div>

        <div class="mq-row" style="justify-content:center;gap:24px;padding:8px 0;">
          ${demoSvg}
          ${
            hideZhHints
              ? `<div style="max-width:280px;">
                  <div style="font-size:1.15rem;font-weight:900;">${esc(primaryText)}</div>
                </div>`
              : `<div style="display:flex;align-items:center;gap:14px;">
                  <div class="zh-vertical mq-rule-check-zh">${formatVerticalZhHtml(primaryText)}</div>
                  <div style="max-width:260px;">
                    <div style="font-size:1.15rem;font-weight:900;">${esc(stepCue?.transcript?.zh_tw?.plain || primaryText)}</div>
                    ${showEnSubtitle && enText ? `<div style="font-size:0.95rem;color:var(--accent-blue-dark);font-weight:700;margin-top:4px;">${esc(enText)}</div>` : ""}
                  </div>
                </div>`
          }
        </div>

        <div class="mq-row" style="justify-content:center;">
          <button
            type="button"
            id="btn-onboarding-start"
            class="mq-btn mq-btn-primary"
            data-testid="btn-onboarding-start"
          >
            ${esc(t("encounter.rule_puzzle.onboarding.start_btn"))}
          </button>
        </div>
      </section>
    `;

    containerEl.querySelector("#btn-onboarding-replay")?.addEventListener("pointerup", () => {
      this.replayActiveAudio();
    });
    containerEl.querySelector("#btn-onboarding-start")?.addEventListener("pointerup", () => {
      this._finishOnboarding();
    });
  }
}
