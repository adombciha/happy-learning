/**
 * Meow Quest V1 — Two-Layer Finite State Machine
 *
 * Top-level phases (server-authoritative via ui_phase):
 *   LOGIN | STAGE_MAP | GEAR_LOCKER | ENCOUNTER | REWARD_EQUIP | LOCKED
 *
 * Local sub-phases:
 *   LOGIN:     SCAN | CONFIRM | FALLBACK_TAP
 *   ENCOUNTER: DISPATCH | HAND_DEMO | EN_AUDIO_WIN | SUBTITLE_REVEAL |
 *              LOCK1_RELATION | LOCK2_TENFRAME | ECO_COMIC |
 *              LOGIC_ONBOARDING | LOGIC_BOARD | LOGIC_RULE_CHECK |
 *              CLOSURE_DEMO | CARD_FLIP_SWAP | BOSS_PAYOFF
 *   LOCKED:    TWILIGHT_BANNER | GRACE_FINAL_ITEM | TURN_COOLDOWN | SINGLE_REST | DAILY_LOCKED
 */

export const TOP_PHASES = Object.freeze({
  LOGIN: "LOGIN",
  STAGE_MAP: "STAGE_MAP",
  GEAR_LOCKER: "GEAR_LOCKER",
  ENCOUNTER: "ENCOUNTER",
  REWARD_EQUIP: "REWARD_EQUIP",
  LOCKED: "LOCKED",
});

export const SUB_PHASES = Object.freeze({
  // LOGIN
  SCAN: "SCAN",
  CONFIRM: "CONFIRM",
  FALLBACK_TAP: "FALLBACK_TAP",

  // ENCOUNTER
  DISPATCH: "DISPATCH",
  HAND_DEMO: "HAND_DEMO",
  EN_AUDIO_WIN: "EN_AUDIO_WIN",
  SUBTITLE_REVEAL: "SUBTITLE_REVEAL",
  LOCK1_RELATION: "LOCK1_RELATION",
  LOCK2_TENFRAME: "LOCK2_TENFRAME",
  ECO_COMIC: "ECO_COMIC",
  ENGLISH_QUEST: "ENGLISH_QUEST",
  CHINESE_QUEST: "CHINESE_QUEST",
  LOGIC_ONBOARDING: "LOGIC_ONBOARDING",
  LOGIC_BOARD: "LOGIC_BOARD",
  LOGIC_RULE_CHECK: "LOGIC_RULE_CHECK",
  CLOSURE_DEMO: "CLOSURE_DEMO",
  CARD_FLIP_SWAP: "CARD_FLIP_SWAP",
  BOSS_PAYOFF: "BOSS_PAYOFF",

  // LOCKED / QUOTA
  TWILIGHT_BANNER: "TWILIGHT_BANNER",
  GRACE_FINAL_ITEM: "GRACE_FINAL_ITEM",
  TURN_COOLDOWN: "TURN_COOLDOWN",
  SINGLE_REST: "SINGLE_REST",
  DAILY_LOCKED: "DAILY_LOCKED",
});

export const POST_SWAP_GUARD_MS = 400;
export const PUZZLE_STEP_DEBOUNCE_MS = 220;
export const TAP_COOLDOWN_MS = 1200;
export const CLOSURE_DEMO_MS = 2000;

export class TwoLayerStateMachine {
  constructor() {
    this.topPhase = TOP_PHASES.LOGIN;
    this.subPhase = SUB_PHASES.SCAN;
    this.quotaBanner = null; // null | "TWILIGHT_BANNER" | "GRACE_FINAL_ITEM"

    this.guardUntilMs = 0;
    this.cooldownUntilMs = 0;

    // Anti-guess telemetry trackers
    this._tapTimestamps = [];
    this._illegalPuzzleTapTimestamps = [];
    this._firstChoiceHistory = [];
    this._currentQuestionFirstTapRecorded = false;
  }

  setPhase(topPhase, subPhase = null) {
    this.topPhase = topPhase;
    if (subPhase !== null) {
      this.subPhase = subPhase;
    }
  }

  setSubPhase(subPhase) {
    this.subPhase = subPhase;
  }

  setQuotaBanner(ledgerStatus) {
    if (ledgerStatus === "twilight") {
      this.quotaBanner = SUB_PHASES.TWILIGHT_BANNER;
    } else if (ledgerStatus === "grace") {
      this.quotaBanner = SUB_PHASES.GRACE_FINAL_ITEM;
    } else {
      this.quotaBanner = null;
    }
  }

  resolveLockedSubPhase(ledgerStatus) {
    if (ledgerStatus === "turn_cooldown") return SUB_PHASES.TURN_COOLDOWN;
    if (ledgerStatus === "single_rest") return SUB_PHASES.SINGLE_REST;
    return SUB_PHASES.DAILY_LOCKED;
  }

  /**
   * Adaptive demo timing:
   * Full intro (3.5s dispatch, 4.0s hand demo) on first stage visit today or L2 scaffold;
   * compact (1.0s) on subsequent retries/variants.
   */
  getAdaptiveTimings({ isFirstStageEntryToday = false, scaffoldLevel = "L0" } = {}) {
    const full = Boolean(isFirstStageEntryToday) || scaffoldLevel === "L2";
    return {
      isFullDemo: full,
      dispatchMs: full ? 3500 : 1000,
      handDemoMs: full ? 4000 : 1000,
    };
  }

  /**
   * Arm 400ms post-swap tap guard whenever a new card/lock is revealed.
   */
  armSwapGuard(nowMs = performance.now()) {
    this.guardUntilMs = Math.max(this.guardUntilMs, nowMs + POST_SWAP_GUARD_MS);
    this._currentQuestionFirstTapRecorded = false;
  }

  /**
   * Arm 220ms debounce after a legal puzzle step so multi-step actions stay fluid.
   */
  armPuzzleStepDebounce(nowMs = performance.now()) {
    this.cooldownUntilMs = Math.max(this.cooldownUntilMs, nowMs + PUZZLE_STEP_DEBOUNCE_MS);
  }

  /**
   * Arm 1200ms tap cooldown after submitting an answer or an illegal puzzle revert.
   */
  armTapCooldown(nowMs = performance.now()) {
    this.cooldownUntilMs = Math.max(this.cooldownUntilMs, nowMs + TAP_COOLDOWN_MS);
  }

  canAcceptAnswerTap(nowMs = performance.now()) {
    if (this.topPhase !== TOP_PHASES.ENCOUNTER) {
      return false;
    }
    const answerPhases = new Set([
      SUB_PHASES.SUBTITLE_REVEAL,
      SUB_PHASES.LOCK1_RELATION,
      SUB_PHASES.LOCK2_TENFRAME,
      SUB_PHASES.ECO_COMIC,
      SUB_PHASES.ENGLISH_QUEST,
      SUB_PHASES.CHINESE_QUEST,
      SUB_PHASES.LOGIC_BOARD,
      SUB_PHASES.LOGIC_RULE_CHECK,
    ]);
    if (!answerPhases.has(this.subPhase)) {
      return false;
    }
    return nowMs >= this.guardUntilMs && nowMs >= this.cooldownUntilMs;
  }

  canReplayAudio() {
    if (this.topPhase !== TOP_PHASES.ENCOUNTER) {
      return false;
    }
    const replayPhases = new Set([
      SUB_PHASES.EN_AUDIO_WIN,
      SUB_PHASES.SUBTITLE_REVEAL,
      SUB_PHASES.LOCK1_RELATION,
      SUB_PHASES.LOCK2_TENFRAME,
      SUB_PHASES.ECO_COMIC,
      SUB_PHASES.ENGLISH_QUEST,
      SUB_PHASES.CHINESE_QUEST,
      SUB_PHASES.LOGIC_ONBOARDING,
      SUB_PHASES.LOGIC_BOARD,
      SUB_PHASES.LOGIC_RULE_CHECK,
    ]);
    return replayPhases.has(this.subPhase);
  }

  /**
   * Track illegal puzzle taps for rapid_tap_burst (>= 4 illegal taps in 3000ms).
   * Never records attempt_lock1, attempt_lock2, or position_bias.
   */
  recordIllegalPuzzleTap(nowMs = Date.now(), interactionType = null) {
    const events = [];
    this._illegalPuzzleTapTimestamps = this._illegalPuzzleTapTimestamps.filter(
      (ts) => nowMs - ts <= 3000
    );
    this._illegalPuzzleTapTimestamps.push(nowMs);
    if (this._illegalPuzzleTapTimestamps.length >= 4) {
      const payload = {
        taps_in_3s: this._illegalPuzzleTapTimestamps.length,
        source: "illegal_puzzle_tap",
      };
      if (interactionType) {
        payload.interaction_type = interactionType;
      }
      events.push({
        event_type: "rapid_tap_burst",
        payload,
      });
      this._illegalPuzzleTapTimestamps = [];
    }
    return events;
  }

  /**
   * Track discrete taps for rapid_tap_burst (>= 4 taps in 3000ms) and position_bias (5 same index).
   * Returns list of triggered telemetry descriptors.
   */
  recordAnswerTap(optionIndex, nowMs = Date.now()) {
    const events = [];
    this._tapTimestamps = this._tapTimestamps.filter((ts) => nowMs - ts <= 3000);
    this._tapTimestamps.push(nowMs);
    if (this._tapTimestamps.length >= 4) {
      events.push({
        event_type: "rapid_tap_burst",
        payload: { taps_in_3s: this._tapTimestamps.length },
      });
      this._tapTimestamps = [];
    }

    if (!this._currentQuestionFirstTapRecorded && Number.isInteger(optionIndex)) {
      this._currentQuestionFirstTapRecorded = true;
      this._firstChoiceHistory.push(optionIndex);
      if (this._firstChoiceHistory.length > 5) {
        this._firstChoiceHistory.shift();
      }
      if (
        this._firstChoiceHistory.length === 5 &&
        this._firstChoiceHistory.every((idx) => idx === optionIndex)
      ) {
        events.push({
          event_type: "position_bias",
          payload: { repeated_index: optionIndex, streak: 5 },
        });
        this._firstChoiceHistory = [];
      }
    }
    return events;
  }
}
