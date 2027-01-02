/**
 * Meow Quest — Headless Child-Workspace Session & Encounter Coordinator
 *
 * Pure ES module with zero top-level DOM/window/localStorage access on import.
 * Owns TwoLayerStateMachine and RulePuzzleController behind injected adapters
 * (api, media, captureFrame, timers, localePrefs) and emits plain snapshots
 * with changeKind ("chrome" | "full") for thin DOM shells or headless Node tests.
 */

import {
  ApiError,
  createApiClient,
  getTransportCapabilities,
} from "./api_client.js";
import { clearChineseDraft } from "./components/chinese_quest.js";
import { RulePuzzleController } from "./components/rule_puzzle.js";
import { normalizeLock2Value } from "./components/two_lock_math.js";
import {
  formatNumber,
  getAvailableLanguages,
  getAvailableVoices,
  getLanguageMeta,
  getManifest,
  getVoiceMeta,
  loadLocales,
  pickCueText,
  setLanguage,
  setVoice,
  t,
} from "./i18n.js";
import * as defaultLocalePrefs from "./locale_prefs.js";
import {
  CLOSURE_DEMO_MS,
  SUB_PHASES,
  TOP_PHASES,
  TwoLayerStateMachine,
} from "./state_machine.js";

const STATEFUL_PUZZLE_TYPES = new Set(["tower_hanoi_v1", "rule_grid_v1", "math_path_v1"]);

function makeUuid() {
  if (globalThis.crypto && typeof globalThis.crypto.randomUUID === "function") {
    return globalThis.crypto.randomUUID();
  }
  return `att-${Date.now()}-${Math.random().toString(16).slice(2, 10)}`;
}

function resolveTimers(overrides = null) {
  const tmr = overrides && typeof overrides === "object" ? overrides : {};
  return {
    setTimeout:
      typeof tmr.setTimeout === "function"
        ? tmr.setTimeout
        : (...args) => globalThis.setTimeout(...args),
    clearTimeout:
      typeof tmr.clearTimeout === "function"
        ? tmr.clearTimeout
        : (id) => globalThis.clearTimeout(id),
    setInterval:
      typeof tmr.setInterval === "function"
        ? tmr.setInterval
        : (...args) => globalThis.setInterval(...args),
    clearInterval:
      typeof tmr.clearInterval === "function"
        ? tmr.clearInterval
        : (id) => globalThis.clearInterval(id),
    now: typeof tmr.now === "function" ? tmr.now : () => Date.now(),
    perfNow:
      typeof tmr.perfNow === "function"
        ? tmr.perfNow
        : () =>
            typeof globalThis.performance?.now === "function"
              ? globalThis.performance.now()
              : Date.now(),
  };
}

function resolveLocalePrefs(overrides = null) {
  const lp = overrides && typeof overrides === "object" ? overrides : {};
  return {
    resolveWorkspaceDisplayPrefs:
      lp.resolveWorkspaceDisplayPrefs || defaultLocalePrefs.resolveWorkspaceDisplayPrefs,
    writeDemoLanguageOverride:
      lp.writeDemoLanguageOverride || defaultLocalePrefs.writeDemoLanguageOverride,
    writeDemoVoiceOverride:
      lp.writeDemoVoiceOverride || defaultLocalePrefs.writeDemoVoiceOverride,
  };
}

function chapterOfStage(stg) {
  const explicit = Number(stg?.chapter);
  if (Number.isInteger(explicit) && explicit >= 1) return explicit;
  return Math.max(1, Math.ceil((Number(stg?.order) || 1) / 5));
}

function isCoreTrackStage(stg) {
  return !stg?.stage_track || stg.stage_track === "core";
}

export class WorkspaceCoordinator {
  constructor({
    api = null,
    media = null,
    captureFrame = null,
    timers = null,
    localePrefs = null,
    onSnapshot = null,
    onBeforeUnloadGuard = null,
  } = {}) {
    this.api = api;
    this._apiReady = Boolean(api);
    this.media = media || {
      mediaStream: null,
      initMedia: async () => {},
      releaseStageAudio: () => {},
      releaseAll: () => {},
      preloadSfx: async () => {},
      preloadStageAudio: async () => {},
      playCueForVoice: () => {},
      playZhCue: () => {},
      hasZhAudio: () => false,
      playSfx: () => false,
    };
    this.captureFrame = typeof captureFrame === "function" ? captureFrame : async () => null;
    this.timers = resolveTimers(timers);
    this.localePrefs = resolveLocalePrefs(localePrefs);
    this._onSnapshot = typeof onSnapshot === "function" ? onSnapshot : null;
    this._onBeforeUnloadGuard =
      typeof onBeforeUnloadGuard === "function" ? onBeforeUnloadGuard : null;

    this.sm = new TwoLayerStateMachine();
    this._lastChangeKind = "full";

    this.health = { core_ready: false, vision_ready: false };
    this.profiles = [];
    this.activeProfile = null;
    this.sessionId = null;
    this.stageManifest = null;
    this.worldManifest = {};
    this.quota = {};
    this.checkpoint = null;

    this.currentStage = null;
    this.currentVariant = null;
    this.activeChapter = null;
    this.turnSeq = 0;
    this.newlyUnlockedParts = [];
    this.lastStars = 3;
    this.subtitleLit = false;
    this.closureSpec = null;
    this.closureMessage = null;
    this.guidedAnswer = null;
    this.bossPayoffMsg = null;
    this.bossPayoffIsVictory = false;
    this.flipAnimate = false;
    this.nudgeVisible = false;
    this.questionReadyTs = this.timers.perfNow();
    this.pendingResumeStageId = null;
    this.pendingOverwriteStage = null;
    this.pairPrompt = null;
    this.fatalNotice = null;

    this.lockerModeTab = "outfit";
    this.lockerLayerFilter = "all";
    this.animateEquipLayer = null;
    this.selectedOutfitSlot = 1;
    this.selectedSecretBaseSlot = 0;
    this.outfits = [];
    this.secretBase = { scene_bg_part_id: null, placed_items: [], updated_at: 0 };
    this.dailyMissions = null;
    this.unclaimedGiftCount = 0;
    this.totalStars = 0;
    this.rewardDaysCompleted = 0;
    this.sfxEnabled = true;
    this.retroactiveStarParts = [];
    this.giftUnboxModal = null;

    this._loginQuickLanguage = null;
    this._loginQuickVoice = null;
    this._loginStatusMsg = "";
    this._matchedProfile = null;

    this.puzzleController = new RulePuzzleController({
      api: this.api,
      sm: this.sm,
      media: this.media,
      getContext: () => ({
        profileId: this.activeProfile?.profile_id || null,
        audioManifest: this.stageManifest?.audio_manifest || null,
        nextTurnSeq: () => {
          this.turnSeq += 1;
          return this.turnSeq;
        },
        getLatencyMs: () => Math.max(0, Math.round(this.timers.perfNow() - this.questionReadyTs)),
      }),
      onRenderNeeded: () => {
        if (this.checkpoint?.boss_frame?.puzzle_state && this.puzzleController) {
          this.checkpoint.boss_frame.puzzle_state.board_step_seq =
            this.puzzleController.boardStepSeq;
          this.checkpoint.boss_frame.puzzle_state.board_state =
            this.puzzleController.boardState;
        }
        this._emitSnapshot("full");
      },
      onQuotaLocked: (res) => this._handleLockedFromResponse(res),
      onStageCleared: (res) => this.handleStageClearedVictory(res),
      onAdvanceVariant: (nextVariant) => this._handlePuzzleSlotAdvance(nextVariant),
      onHealthIssue: (kind, details) => {
        this.api?.reportClientHealth?.(kind, details, {
          profile_id: this.activeProfile?.profile_id || null,
          stage_id: this.currentStage?.stage_id || null,
          slot_id: this.currentVariant?.slot_id || null,
          variant_id: this.currentVariant?.variant_id || null,
        });
      },
    });

    this.lastDiscreteTouchTs = this.timers.now();
    this._heartbeatTimer = null;
    this._visionTimer = null;
    this._lockerTimer = null;
    this._lockerRemainingSec = 60;
    this._dispatchTimer = null;
    this._closureTimer = null;
    this._handDemoTimer = null;
    this._actionPollTimer = null;
    this._actionFallbackTimer = null;
    this._sfxPreloadTimer = null;
    this._actionLiveState = null;
    this._showActionTouchFallback = false;
    this._actionPollInFlight = false;
    this._scanAbort = false;
  }

  _getCapabilities() {
    if (this._apiReady && typeof this.api?.getCapabilities === "function") {
      return this.api.getCapabilities();
    }
    if (typeof this.api?.getCapabilities === "function") {
      return this.api.getCapabilities();
    }
    return getTransportCapabilities();
  }

  getSnapshot() {
    return {
      changeKind: this._lastChangeKind,
      topPhase: this.sm.topPhase,
      subPhase: this.sm.subPhase,
      quotaBanner: this.sm.quotaBanner,
      capabilities: this._getCapabilities(),
      health: this.health,
      profiles: this.profiles,
      activeProfile: this.activeProfile,
      sessionId: this.sessionId,
      stageManifest: this.stageManifest,
      worldManifest: this.worldManifest,
      quota: this.quota,
      checkpoint: this.checkpoint,
      currentStage: this.currentStage,
      currentVariant: this.currentVariant,
      activeChapter: this.activeChapter,
      lastStars: this.lastStars,
      newlyUnlockedParts: this.newlyUnlockedParts,
      subtitleLit: this.subtitleLit,
      closureSpec: this.closureSpec,
      closureMessage: this.closureMessage,
      guidedAnswer: this.guidedAnswer,
      bossPayoffMsg: this.bossPayoffMsg,
      bossPayoffIsVictory: this.bossPayoffIsVictory,
      flipAnimate: this.flipAnimate,
      nudgeVisible: this.nudgeVisible,
      pendingResumeStageId: this.pendingResumeStageId,
      pendingOverwriteStage: this.pendingOverwriteStage,
      pairPrompt: this.pairPrompt,
      fatalNotice: this.fatalNotice,
      lockerModeTab: this.lockerModeTab,
      lockerLayerFilter: this.lockerLayerFilter,
      animateEquipLayer: this.animateEquipLayer,
      selectedOutfitSlot: this.selectedOutfitSlot,
      selectedSecretBaseSlot: this.selectedSecretBaseSlot,
      outfits: this.outfits,
      secretBase: this.secretBase,
      dailyMissions: this.dailyMissions,
      unclaimedGiftCount: this.unclaimedGiftCount,
      totalStars: this.totalStars,
      rewardDaysCompleted: this.rewardDaysCompleted,
      sfxEnabled: this.sfxEnabled,
      retroactiveStarParts: this.retroactiveStarParts,
      giftUnboxModal: this.giftUnboxModal,
      actionLiveState: this._actionLiveState,
      showActionTouchFallback: this._showActionTouchFallback,
      lockerRemainingSec: this._lockerRemainingSec,
      loginStatusMsg: this._loginStatusMsg,
      matchedProfile: this._matchedProfile,
      puzzleController: this.puzzleController,
    };
  }

  _emitSnapshot(changeKind = "full") {
    const kind = changeKind === "chrome" ? "chrome" : "full";
    this._lastChangeKind = kind;
    this._onBeforeUnloadGuard?.(this.sm.topPhase === TOP_PHASES.ENCOUNTER);
    const snapshot = this.getSnapshot();
    this._onSnapshot?.(snapshot, { changeKind: kind });
    if (kind === "full") {
      this.flipAnimate = false;
      this.animateEquipLayer = null;
    }
    return snapshot;
  }

  _ensureActiveChapter() {
    if (this.activeChapter !== null) return;
    const stages = [...(this.stageManifest?.stages || [])].sort((a, b) => a.order - b.order);
    const manifestChapters = Array.isArray(this.stageManifest?.chapters)
      ? [...this.stageManifest.chapters].sort((a, b) => a.chapter_index - b.chapter_index)
      : [];
    const chapterIndices = new Set(
      manifestChapters
        .map((ch) => Number(ch.chapter_index))
        .filter((idx) => Number.isInteger(idx) && idx >= 1)
    );
    for (const stg of stages) {
      chapterIndices.add(chapterOfStage(stg));
    }
    const sortedChapters = [...chapterIndices].sort((a, b) => a - b);
    const cpStage = this.checkpoint
      ? stages.find((s) => s.stage_id === this.checkpoint.stage_id)
      : null;
    const coreStagesAll = stages.filter(isCoreTrackStage);
    const frontierCore = coreStagesAll.find((s) => {
      const st = s.progress?.status || "available";
      return st === "available" || st === "in_progress";
    });
    if (cpStage) {
      this.activeChapter = chapterOfStage(cpStage);
    } else if (frontierCore) {
      this.activeChapter = chapterOfStage(frontierCore);
    } else if (
      coreStagesAll.length > 0 &&
      coreStagesAll.every((s) => s.progress?.status === "cleared")
    ) {
      this.activeChapter = chapterOfStage(coreStagesAll[coreStagesAll.length - 1]);
    } else {
      this.activeChapter = sortedChapters[0] || 1;
    }
  }

  markDiscreteTouch() {
    this.lastDiscreteTouchTs = this.timers.now();
  }

  _getLastTouchAgeSec() {
    return Math.max(0, (this.timers.now() - this.lastDiscreteTouchTs) / 1000);
  }

  async init() {
    if (!this.api) {
      this.api = await createApiClient();
    }
    this._apiReady = true;
    if (this.puzzleController) {
      this.puzzleController.api = this.api;
    }
    await loadLocales(this.api);

    try {
      this.health = await this.api.getHealth();
    } catch (_) {}

    await this.loadProfilesOrPair();
  }

  async _applyDisplayPrefs(prefs = null, { profile = null, isLoginScreen = false } = {}) {
    const isDemo = Boolean(this._getCapabilities().showDemoBanner);
    const manifest = getManifest() || {
      languages: getAvailableLanguages(),
      voices: getAvailableVoices(),
      default_language: getLanguageMeta().code,
      default_voice: getVoiceMeta().code,
    };
    const resolved = this.localePrefs.resolveWorkspaceDisplayPrefs({
      prefs,
      profile,
      isLoginScreen,
      isDemo,
      quickLang: this._loginQuickLanguage,
      quickVoice: this._loginQuickVoice,
      manifest,
    });
    await setLanguage(resolved.ui_language, { applyDom: true });
    setVoice(resolved.voice_locale);
  }

  async setQuickLanguage(langCode) {
    const isDemo = Boolean(this._getCapabilities().showDemoBanner);
    if (isDemo) {
      this.localePrefs.writeDemoLanguageOverride(langCode);
    } else {
      this._loginQuickLanguage = langCode;
    }
    await setLanguage(langCode, { applyDom: true });
    this._emitSnapshot("full");
  }

  setQuickVoice(voiceCode) {
    const isDemo = Boolean(this._getCapabilities().showDemoBanner);
    if (isDemo) {
      this.localePrefs.writeDemoVoiceOverride(voiceCode);
    } else {
      this._loginQuickVoice = voiceCode;
    }
    setVoice(voiceCode);
    this._emitSnapshot("full");
  }

  async loadProfilesOrPair() {
    this.fatalNotice = null;
    this.pairPrompt = null;
    await this._applyDisplayPrefs(null, { isLoginScreen: true });
    const caps = this._getCapabilities();
    try {
      const data = await this.api.getProfiles();
      this.profiles = data.profiles || [];
      await this._applyDisplayPrefs(this.profiles[0]?.display_prefs || null, {
        isLoginScreen: true,
      });
      const visionActive = caps.supportsVision && Boolean(this.health?.vision_ready);
      this.sm.setPhase(
        TOP_PHASES.LOGIN,
        visionActive ? SUB_PHASES.SCAN : SUB_PHASES.FALLBACK_TAP
      );
      this._loginStatusMsg = visionActive
        ? t("login.scan_prompt")
        : t("login.fallback_prompt");
      this._matchedProfile = null;
      this._emitSnapshot("full");
    } catch (err) {
      if (
        caps.requiresDevicePair &&
        err instanceof ApiError &&
        (err.status === 401 || err.status === 403)
      ) {
        this.pairPrompt = { errorText: "" };
        this._emitSnapshot("full");
        return;
      }
      this.fatalNotice = err?.message || t("common.fatal_default_msg");
      this._emitSnapshot("full");
    }
  }

  async pairDevice(code) {
    const trimmed = String(code ?? "").trim();
    if (!trimmed) {
      this.pairPrompt = { errorText: t("common.pair_empty_error") };
      this._emitSnapshot("full");
      return;
    }
    try {
      await this.api.pairDevice(trimmed);
      this.pairPrompt = null;
      await this.loadProfilesOrPair();
    } catch (err) {
      this.pairPrompt = { errorText: err?.detail || t("common.pair_invalid_error") };
      this._emitSnapshot("full");
    }
  }

  async createStarterProfile() {
    if (typeof this.api?.createStarterProfile !== "function") return;
    try {
      await this.api.createStarterProfile();
      await this.loadProfilesOrPair();
    } catch (err) {
      this._loginStatusMsg = err?.detail || t("login.offline_empty.starter_failed");
      this._emitSnapshot("full");
    }
  }

  async resetDemo() {
    if (typeof this.api?.resetDemo !== "function") return;
    try {
      this._stopSessionLoops();
      this.media.releaseStageAudio?.();
      await this.api.resetDemo();
      this.sessionId = null;
      this.activeProfile = null;
      this.activeChapter = null;
      this.checkpoint = null;
      this.currentStage = null;
      this.currentVariant = null;
      this.giftUnboxModal = null;
      await this.loadProfilesOrPair();
    } catch (err) {
      this._loginStatusMsg = err?.detail || t("offline_demo.reset_demo_failed");
      this._emitSnapshot("full");
    }
  }

  cancelFaceScan() {
    this._scanAbort = true;
    this.sm.setPhase(TOP_PHASES.LOGIN, SUB_PHASES.FALLBACK_TAP);
    this._loginStatusMsg = t("login.scan_fallback_hint");
    this._emitSnapshot("full");
  }

  async startFaceScan() {
    const visionActive =
      this._getCapabilities().supportsVision && Boolean(this.health?.vision_ready);
    await this.media.initMedia?.({ useCamera: visionActive });
    if (!visionActive || !this.media.mediaStream) {
      this.sm.setPhase(TOP_PHASES.LOGIN, SUB_PHASES.FALLBACK_TAP);
      this._loginStatusMsg = t("login.scan_camera_unavailable");
      this._emitSnapshot("full");
      return;
    }

    this._scanAbort = false;
    this._loginStatusMsg = t("login.scan_starting");
    this._emitSnapshot("full");

    const deadline = this.timers.now() + 3500;
    let voteProfile = null;
    let voteCount = 0;

    while (!this._scanAbort && this.timers.now() < deadline) {
      const blob = await this.captureFrame();
      if (!blob) {
        await new Promise((r) => this.timers.setTimeout(r, 300));
        continue;
      }
      try {
        const res = await this.api.faceScan(blob);
        if (res.decision === "unavailable") {
          break;
        }
        if (res.decision === "multi_face") {
          this._loginStatusMsg = t("login.scan_multi_face");
          this._emitSnapshot("full");
        } else if (res.decision === "dark") {
          this._loginStatusMsg = t("login.scan_dark");
          this._emitSnapshot("full");
        } else if (res.decision === "match" && res.matched_profile_id) {
          if (voteProfile === res.matched_profile_id) {
            voteCount += 1;
          } else {
            voteProfile = res.matched_profile_id;
            voteCount = 1;
          }
          if (voteCount >= 2) {
            const prof = this.profiles.find((p) => p.profile_id === voteProfile);
            if (
              prof &&
              prof.status !== "turn_cooldown" &&
              prof.status !== "single_rest" &&
              prof.status !== "daily_locked"
            ) {
              this._matchedProfile = {
                ...prof,
                _baselineYaw: res.baseline_yaw ?? null,
                _baselinePitch: res.baseline_pitch ?? null,
              };
              this.sm.setPhase(TOP_PHASES.LOGIN, SUB_PHASES.CONFIRM);
              this._emitSnapshot("full");
              return;
            }
          }
        }
      } catch (_) {
        break;
      }
      await new Promise((r) => this.timers.setTimeout(r, 450));
    }

    if (!this._scanAbort) {
      this.sm.setPhase(TOP_PHASES.LOGIN, SUB_PHASES.FALLBACK_TAP);
      this._loginStatusMsg = t("login.scan_fallback_hint");
      this._emitSnapshot("full");
    }
  }

  async startProfileSession(profile, loginMethod = "fallback_tap") {
    if (!profile) return;
    const visionActive =
      this._getCapabilities().supportsVision && Boolean(this.health?.vision_ready);
    if (visionActive) {
      await this.media.initMedia?.({ useCamera: true });
    }

    try {
      const resp = await this.api.startSession(
        profile.profile_id,
        loginMethod,
        profile._baselineYaw ?? null,
        profile._baselinePitch ?? null
      );
      this.sessionId = resp.session_id;
      const retro = Array.isArray(resp.retroactive_star_unlocks)
        ? resp.retroactive_star_unlocks
        : [];
      const mergedUnlocked = [
        ...new Set([...(profile.unlocked_parts || []), ...retro]),
      ];
      this.activeProfile = {
        ...profile,
        unlocked_parts: mergedUnlocked,
      };
      this.stageManifest = resp.stage_manifest || {};
      this.worldManifest = resp.world_manifest || {};
      this.quota = resp.quota || {};
      this.checkpoint = resp.checkpoint || null;
      this.dailyMissions = resp.daily_missions || null;
      this.unclaimedGiftCount = Number(resp.unclaimed_gift_count || 0);
      this.totalStars = Number(resp.total_stars || 0);
      this.rewardDaysCompleted = Number(resp.reward_days_completed || 0);
      this.sfxEnabled = resp.sfx_enabled !== false;
      this.retroactiveStarParts = retro;
      this.outfits = Array.isArray(resp.outfits) ? resp.outfits : [];
      this.secretBase = resp.secret_base || {
        scene_bg_part_id: null,
        placed_items: [],
        updated_at: 0,
      };
      this.giftUnboxModal = null;
      this.lockerModeTab = "outfit";
      this.lockerLayerFilter = "all";
      this.selectedOutfitSlot = 1;
      this.selectedSecretBaseSlot = 0;
      this.animateEquipLayer = null;

      await this._applyDisplayPrefs(
        resp.display_prefs || {
          show_zhuyin: profile.show_zhuyin,
          zh_speech_mode: profile.zh_speech_mode,
          ui_language_override: profile.ui_language_override,
          voice_locale_override: profile.voice_locale_override,
        },
        { profile, isLoginScreen: false }
      );
      this.activeChapter = null;
      this.pendingResumeStageId = null;
      this.pendingOverwriteStage = null;
      this.nudgeVisible = false;
      this.sm.setQuotaBanner(this.quota.ledger_status);

      this._startSessionLoops();

      if (resp.ui_phase === TOP_PHASES.ENCOUNTER && this.checkpoint) {
        await this._resumeFromCheckpoint(this.checkpoint);
      } else {
        this._ensureActiveChapter();
        this.sm.setPhase(TOP_PHASES.STAGE_MAP, null);
        this._emitSnapshot("full");
      }

      // Initialize audio context & preload world SFX after stage map / encounter renders
      // so Web Audio setup never delays first paint after profile login.
      this._sfxPreloadTimer = this.timers.setTimeout(() => {
        this._sfxPreloadTimer = null;
        if (!this.sessionId) return;
        Promise.resolve()
          .then(() =>
            !visionActive ? this.media.initMedia?.({ useCamera: false }) : null
          )
          .then(() => this.media.preloadSfx?.(this.worldManifest))
          .then(() => {
            if (retro.length > 0) {
              this.playSfx("sfx_gift_open");
            }
          })
          .catch(() => {});
      }, 0);
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        this._loginStatusMsg = err.detail || t("login.session_conflict");
        await this.loadProfilesOrPair();
        return;
      }
      this._loginStatusMsg = err?.detail || t("login.session_start_failed");
      this.sm.setPhase(TOP_PHASES.LOGIN, SUB_PHASES.FALLBACK_TAP);
      this._emitSnapshot("full");
    }
  }

  _startSessionLoops() {
    this._stopSessionLoops();

    // 15s server-authoritative heartbeat
    this._heartbeatTimer = this.timers.setInterval(async () => {
      if (!this.sessionId) return;
      try {
        const hb = await this.api.heartbeat(
          this.sessionId,
          this._getLastTouchAgeSec(),
          this.sm.topPhase.toLowerCase()
        );
        this.quota = {
          ...this.quota,
          active_remaining_sec: hb.active_remaining_sec,
          turn_remaining_sec: hb.turn_remaining_sec,
          wall_remaining_sec: hb.wall_remaining_sec,
          ledger_status: hb.ledger_status,
          rest_remaining_sec: hb.rest_remaining_sec,
        };
        this.sm.setQuotaBanner(hb.ledger_status);
        if (hb.nudge_ready) {
          this.nudgeVisible = true;
        }
        if (hb.ui_phase === TOP_PHASES.LOCKED) {
          this._transitionToLocked(hb.ledger_status, hb.rest_remaining_sec);
          return;
        }
        this._emitSnapshot("chrome");
      } catch (err) {
        if (err instanceof ApiError && err.status === 401) {
          this._stopSessionLoops();
          await this.loadProfilesOrPair();
        }
      }
    }, 15000);

    // 0.5 FPS M2 vision upload loop (only when vision_ready)
    if (this._getCapabilities().supportsVision && this.health?.vision_ready) {
      this._visionTimer = this.timers.setInterval(async () => {
        if (!this.sessionId || !this.media.mediaStream) return;
        const blob = await this.captureFrame();
        if (!blob) return;
        try {
          const ctx =
            this.sm.topPhase === TOP_PHASES.ENCOUNTER
              ? {
                  stage_id: this.currentStage?.stage_id || null,
                  slot_id: this.currentVariant?.slot_id || null,
                  variant_id: this.currentVariant?.variant_id || null,
                  question_age_sec: Math.max(
                    0,
                    (this.timers.perfNow() - this.questionReadyTs) / 1000
                  ),
                }
              : {};
          await this.api.sendVisionFrame(blob, this.sm.topPhase, this._getLastTouchAgeSec(), ctx);
        } catch (_) {}
      }, 2000);
    }
  }

  _stopSessionLoops() {
    if (this._heartbeatTimer) {
      this.timers.clearInterval(this._heartbeatTimer);
      this._heartbeatTimer = null;
    }
    if (this._visionTimer) {
      this.timers.clearInterval(this._visionTimer);
      this._visionTimer = null;
    }
    if (this._sfxPreloadTimer) {
      this.timers.clearTimeout(this._sfxPreloadTimer);
      this._sfxPreloadTimer = null;
    }
    this._stopLockerTimer();
    this._clearEncounterTimers();
  }

  _stopLockerTimer() {
    if (this._lockerTimer) {
      this.timers.clearInterval(this._lockerTimer);
      this._lockerTimer = null;
    }
  }

  _clearEncounterTimers() {
    if (this._dispatchTimer) {
      this.timers.clearTimeout(this._dispatchTimer);
      this._dispatchTimer = null;
    }
    if (this._closureTimer) {
      this.timers.clearTimeout(this._closureTimer);
      this._closureTimer = null;
    }
    if (this._handDemoTimer) {
      this.timers.clearTimeout(this._handDemoTimer);
      this._handDemoTimer = null;
    }
    this._stopActionLoops();
    this.puzzleController?.disposeTimers();
  }

  _stopActionLoops() {
    if (this._actionPollTimer) {
      this.timers.clearInterval(this._actionPollTimer);
      this._actionPollTimer = null;
    }
    if (this._actionFallbackTimer) {
      this.timers.clearTimeout(this._actionFallbackTimer);
      this._actionFallbackTimer = null;
    }
    this._actionPollInFlight = false;
  }

  _startActionLoopsIfNeeded() {
    this._stopActionLoops();
    const v = this.currentVariant;
    if (
      this.sm.topPhase !== TOP_PHASES.ENCOUNTER ||
      this.sm.subPhase !== SUB_PHASES.CHINESE_QUEST ||
      v?.interaction_type !== "chinese_quest_v1" ||
      v?.payload?.mode !== "body_action"
    ) {
      return;
    }
    const visionReady =
      this._getCapabilities().supportsVision && Boolean(this.health?.vision_ready);
    this._actionLiveState = null;
    this._showActionTouchFallback = !visionReady;
    if (!visionReady) {
      return;
    }
    const expectedAction = v.payload.expected_action;
    this._actionFallbackTimer = this.timers.setTimeout(() => {
      if (this.sm.subPhase === SUB_PHASES.CHINESE_QUEST && !this._showActionTouchFallback) {
        this._showActionTouchFallback = true;
        this._emitSnapshot("full");
      }
    }, 8000);

    const ensureAndPoll = async () => {
      if (this._actionPollInFlight || this.sm.subPhase !== SUB_PHASES.CHINESE_QUEST) return;
      if (!this.media.mediaStream) {
        await this.media.initMedia?.({ useCamera: true }).catch(() => {});
      }
      if (!this.media.mediaStream) {
        this._showActionTouchFallback = true;
        this._stopActionLoops();
        this._emitSnapshot("full");
        return;
      }
      this._actionPollInFlight = true;
      try {
        const blob = await this.captureFrame();
        if (!blob) return;
        const res = await this.api.sendVisionAction(blob, expectedAction);
        if (this.sm.subPhase !== SUB_PHASES.CHINESE_QUEST) return;
        this._actionLiveState = res;
        if (res && res.gesture_available === false) {
          const isHand = [
            "thumb_up",
            "open_palm",
            "victory",
            "point_up",
            "closed_fist",
          ].includes(expectedAction);
          if (isHand) this._showActionTouchFallback = true;
        }
        if (res?.matched) {
          this._stopActionLoops();
          this.submitAnswer(null, { action: expectedAction, via: "camera" }, 0);
          return;
        }
        this._emitSnapshot("full");
      } catch (_) {
        this._showActionTouchFallback = true;
        this._emitSnapshot("full");
      } finally {
        this._actionPollInFlight = false;
      }
    };
    this._actionPollTimer = this.timers.setInterval(ensureAndPoll, 550);
  }

  _transitionToLocked(ledgerStatus, restRemainingSec = 0) {
    this._stopSessionLoops();
    this.media.releaseStageAudio?.();
    this.quota.rest_remaining_sec = restRemainingSec;
    const sub = this.sm.resolveLockedSubPhase(ledgerStatus);
    this.sm.setPhase(TOP_PHASES.LOCKED, sub);
    this._emitSnapshot("full");

    if (sub === SUB_PHASES.SINGLE_REST && restRemainingSec > 0) {
      this._lockerTimer = this.timers.setInterval(() => {
        this.quota.rest_remaining_sec = Math.max(0, (this.quota.rest_remaining_sec || 0) - 1);
        if (this.quota.rest_remaining_sec <= 0) {
          this._stopLockerTimer();
        }
        this._emitSnapshot("full");
      }, 1000);
    }
  }

  async resumeAfterRest() {
    if (this.activeProfile) {
      await this.startProfileSession(this.activeProfile, "fallback_tap");
    }
  }

  async endCurrentSessionAndLogout() {
    const sid = this.sessionId;
    this.sessionId = null;
    this.activeProfile = null;
    this.activeChapter = null;
    this._stopSessionLoops();
    this.media.releaseStageAudio?.();
    if (sid) {
      try {
        await this.api.endSession(sid);
      } catch (_) {}
    }
    await this.loadProfilesOrPair();
  }

  playSfx(sfxId) {
    return this.media.playSfx?.(sfxId, { enabled: this.sfxEnabled });
  }

  // ---- Gear Locker & Reward Equip ----
  async openGearLocker() {
    if (!this.sessionId) return;
    try {
      const res = await this.api.enterLocker(this.sessionId);
      this.quota.locker_visits_this_turn = res.locker_visits_this_turn;
      this._lockerRemainingSec = res.locker_remaining_sec ?? 60;
      this.lockerModeTab = "outfit";
      this.lockerLayerFilter = "all";
      this.animateEquipLayer = null;
      this.sm.setPhase(TOP_PHASES.GEAR_LOCKER, null);
      this._emitSnapshot("full");

      this._stopLockerTimer();
      this._lockerTimer = this.timers.setInterval(() => {
        this._lockerRemainingSec = Math.max(0, this._lockerRemainingSec - 1);
        this._emitSnapshot("chrome");
        if (this._lockerRemainingSec <= 0) {
          this.exitGearLocker();
        }
      }, 1000);
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        this.quota.locker_visits_this_turn = 1;
        this._emitSnapshot("full");
      }
    }
  }

  async exitGearLocker() {
    this._stopLockerTimer();
    this.animateEquipLayer = null;
    if (this.sessionId) {
      try {
        await this.api.exitLocker(this.sessionId);
      } catch (_) {}
    }
    this._ensureActiveChapter();
    this.sm.setPhase(TOP_PHASES.STAGE_MAP, null);
    this._emitSnapshot("full");
  }

  setLockerModeTab(tab) {
    this.lockerModeTab = tab === "secret_base" ? "secret_base" : "outfit";
    this._emitSnapshot("full");
  }

  setLockerLayerFilter(layer) {
    this.lockerLayerFilter = layer || "all";
    this._emitSnapshot("full");
  }

  setSelectedOutfitSlot(slotIdx) {
    const idx = Number(slotIdx);
    if (![1, 2, 3].includes(idx)) return;
    this.selectedOutfitSlot = idx;
    this._emitSnapshot("full");
  }

  setSelectedSecretBaseSlot(slotIdx) {
    this.selectedSecretBaseSlot = Number(slotIdx) || 0;
    this._emitSnapshot("full");
  }

  finishRewardEquip() {
    this.animateEquipLayer = null;
    this._ensureActiveChapter();
    this.sm.setPhase(TOP_PHASES.STAGE_MAP, null);
    this._emitSnapshot("full");
  }

  async equipChange(nextEquipped, source, tappedLayer = null) {
    if (!this.activeProfile) return;
    try {
      const res = await this.api.updateEquipment(
        this.activeProfile.profile_id,
        nextEquipped,
        source
      );
      this.activeProfile.equipped_parts = res.equipped_parts || nextEquipped;
      this.animateEquipLayer = tappedLayer || "uniform_body";
      this._emitSnapshot("full");
    } catch (err) {
      if (err instanceof ApiError && err.status === 409 && source === "gear_locker") {
        await this.exitGearLocker();
      }
    }
  }

  async partnerChange(nextPartnerId) {
    if (!this.activeProfile || !nextPartnerId) return;
    try {
      const res = await this.api.updateProfilePartner(
        this.activeProfile.profile_id,
        nextPartnerId
      );
      this.activeProfile.partner_id = res.partner_id || nextPartnerId;
      this.animateEquipLayer = "face_portrait";
      this._emitSnapshot("full");
    } catch (_) {
      // Non-fatal; keep previous partner visible
    }
  }

  async applyFavoriteOutfit(slotIndex) {
    if (!this.activeProfile) return;
    const idx = Number(slotIndex);
    if (![1, 2, 3].includes(idx)) return;
    this.selectedOutfitSlot = idx;

    const saved = (this.outfits || []).find((o) => Number(o.slot_index) === idx);
    if (!saved) {
      this._emitSnapshot("full");
      return;
    }

    const avatarParts = this.worldManifest?.avatar_parts || {};
    const unlockedSet = new Set(this.activeProfile.unlocked_parts || []);
    const safeEquipped = {};
    for (const [layer, partId] of Object.entries(saved.equipped_parts || {})) {
      const spec = avatarParts[partId];
      if (partId && unlockedSet.has(partId) && spec && !spec.hidden && spec.layer === layer) {
        safeEquipped[layer] = partId;
      }
    }

    try {
      // Always apply equipment before partner so an equip error never partially mutates partner_id
      const eqRes = await this.api.updateEquipment(
        this.activeProfile.profile_id,
        safeEquipped,
        "gear_locker"
      );
      this.activeProfile.equipped_parts = eqRes.equipped_parts || safeEquipped;

      const characters = this.worldManifest?.characters || {};
      if (
        saved.partner_id &&
        characters[saved.partner_id] &&
        saved.partner_id !== this.activeProfile.partner_id
      ) {
        try {
          const pRes = await this.api.updateProfilePartner(
            this.activeProfile.profile_id,
            saved.partner_id
          );
          this.activeProfile.partner_id = pRes.partner_id || saved.partner_id;
        } catch (_) {
          // Non-fatal partner error after valid equip
        }
      }

      this.animateEquipLayer = "uniform_body";
      this._emitSnapshot("full");
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        await this.exitGearLocker();
      }
    }
  }

  async saveFavoriteOutfit(slotIndex) {
    if (!this.activeProfile) return;
    const idx = Number(slotIndex);
    if (![1, 2, 3].includes(idx)) return;
    try {
      const saved = await this.api.saveOutfit(this.activeProfile.profile_id, idx, {
        label: t("gear_locker.outfit_slot", { slot: formatNumber(idx) }),
        partner_id: this.activeProfile.partner_id || "captain_milo",
        equipped_parts: { ...(this.activeProfile.equipped_parts || {}) },
        source: "gear_locker",
      });
      const next = (this.outfits || []).filter((o) => Number(o.slot_index) !== idx);
      next.push(saved);
      next.sort((a, b) => Number(a.slot_index) - Number(b.slot_index));
      this.outfits = next;
      this.selectedOutfitSlot = idx;
      this.animateEquipLayer = "chest_badge";
      this._emitSnapshot("full");
    } catch (_) {
      // Ignore transient save error cleanly
    }
  }

  async secretBaseChange(nextBase) {
    if (!this.activeProfile || !nextBase) return;
    try {
      const saved = await this.api.saveSecretBase(this.activeProfile.profile_id, nextBase);
      this.secretBase = saved || nextBase;
      this._emitSnapshot("full");
    } catch (_) {
      // Keep prior secretBase on error
    }
  }

  // ---- Daily Missions & Gift Modal ----
  async openDailyGiftModal() {
    if (!this.sessionId || this.giftUnboxModal?.loading) return;
    this.playSfx("sfx_click");
    this.giftUnboxModal = {
      loading: true,
      claimedPartId: null,
      alreadyClaimed: false,
      alreadyCollectedAll: false,
      equipped: false,
      error: null,
    };
    this._emitSnapshot("full");

    try {
      const res = await this.api.claimDailyGift(this.sessionId);
      this.unclaimedGiftCount = Number(res.remaining_unclaimed_gifts ?? 0);
      this.rewardDaysCompleted = Number(res.reward_days_completed ?? this.rewardDaysCompleted);
      if (Array.isArray(res.unlocked_parts) && this.activeProfile) {
        this.activeProfile.unlocked_parts = [...new Set(res.unlocked_parts)];
      }
      if (this.dailyMissions) {
        this.dailyMissions.gift_claimed = true;
      }
      this.giftUnboxModal = {
        loading: false,
        claimedPartId: res.claimed_part_id || null,
        alreadyClaimed: Boolean(res.already_claimed),
        alreadyCollectedAll: Boolean(res.already_collected_all),
        equipped: false,
        error: null,
      };
      this.playSfx("sfx_gift_open");
      this._emitSnapshot("full");
    } catch (err) {
      this.giftUnboxModal = {
        loading: false,
        claimedPartId: null,
        alreadyClaimed: false,
        alreadyCollectedAll: false,
        equipped: false,
        error: err?.detail || t("rewards.gift_modal.default_error"),
      };
      this._emitSnapshot("full");
    }
  }

  closeDailyGiftModal() {
    this.playSfx("sfx_click");
    this.giftUnboxModal = null;
    this._emitSnapshot("full");
  }

  async equipDailyGiftPart(partId) {
    if (!this.activeProfile || !partId) return;
    const spec = this.worldManifest?.avatar_parts?.[partId];
    if (!spec || !spec.layer) return;
    const nextEquipped = {
      ...(this.activeProfile.equipped_parts || {}),
      [spec.layer]: partId,
    };
    try {
      const res = await this.api.updateEquipment(
        this.activeProfile.profile_id,
        nextEquipped,
        "daily_gift"
      );
      this.activeProfile.equipped_parts = res.equipped_parts || nextEquipped;
      this.playSfx("sfx_equip_pop");
      if (this.giftUnboxModal) {
        this.giftUnboxModal.equipped = true;
      }
      this._emitSnapshot("full");
    } catch (_) {}
  }

  dismissRetroactiveStarToast() {
    this.playSfx("sfx_click");
    this.retroactiveStarParts = [];
    this._emitSnapshot("full");
  }

  // ---- Stage Map Navigation ----
  selectChapter(chIdx) {
    const nextCh = Number(chIdx);
    if (!Number.isFinite(nextCh) || nextCh === this.activeChapter) return;
    this.playSfx("sfx_click");
    this.activeChapter = nextCh;
    this.pendingResumeStageId = null;
    this._emitSnapshot("full");
  }

  async requestStageStart(stage) {
    if (!stage || stage.progress?.status === "locked") return;
    const isTwilightOrGrace =
      this.quota?.ledger_status === "twilight" || this.quota?.ledger_status === "grace";
    const parkedStageId = this.checkpoint?.stage_id || null;
    const isParked = parkedStageId === stage.stage_id;
    if (isTwilightOrGrace && !isParked) return;

    this.playSfx("sfx_click");

    if (isParked) {
      if (stage.stage_track === "logic_challenge") {
        this.pendingResumeStageId = stage.stage_id;
        this.pendingOverwriteStage = null;
        this._emitSnapshot("full");
      } else {
        await this.startStageEncounter(stage, { resume: true });
      }
      return;
    }

    if (this.checkpoint && this.checkpoint.stage_id !== stage.stage_id) {
      this.pendingOverwriteStage = stage;
      this.pendingResumeStageId = null;
      this._emitSnapshot("full");
      return;
    }

    await this.startStageEncounter(stage, { resume: false });
  }

  async startMissionHelper(targetStageId) {
    const stages = [...(this.stageManifest?.stages || [])].sort((a, b) => a.order - b.order);
    const targetStage =
      stages.find((s) => s.stage_id === targetStageId) ||
      stages.find((s) => (s.progress?.status || "available") !== "locked");
    if (!targetStage) return;
    const isTwilightOrGrace =
      this.quota?.ledger_status === "twilight" || this.quota?.ledger_status === "grace";
    const parkedStageId = this.checkpoint?.stage_id || null;
    const isParkedTarget = parkedStageId === targetStage.stage_id;
    if (isTwilightOrGrace && !isParkedTarget) return;

    this.playSfx("sfx_click");
    if (this.checkpoint && this.checkpoint.stage_id !== targetStage.stage_id) {
      this.pendingOverwriteStage = targetStage;
      this.pendingResumeStageId = null;
      this._emitSnapshot("full");
      return;
    }
    await this.startStageEncounter(targetStage, { resume: isParkedTarget });
  }

  async confirmOverwriteStage() {
    const targetStage = this.pendingOverwriteStage;
    this.pendingOverwriteStage = null;
    if (targetStage) {
      await this.startStageEncounter(targetStage, { resume: false });
    } else {
      this._emitSnapshot("full");
    }
  }

  cancelOverwriteStage() {
    this.pendingOverwriteStage = null;
    this._emitSnapshot("full");
  }

  async selectResumeChoice(stageId, continueSaved) {
    const isTwilightOrGrace =
      this.quota?.ledger_status === "twilight" || this.quota?.ledger_status === "grace";
    if (!continueSaved && isTwilightOrGrace) return;
    const stage = (this.stageManifest?.stages || []).find((s) => s.stage_id === stageId);
    if (stage) {
      await this.startStageEncounter(stage, { resume: Boolean(continueSaved) });
    }
  }

  backToStageMap() {
    this.playSfx("sfx_click");
    this._clearEncounterTimers();
    this.media.releaseStageAudio?.();
    this.pendingResumeStageId = null;
    this.pendingOverwriteStage = null;
    this._ensureActiveChapter();
    this.sm.setPhase(TOP_PHASES.STAGE_MAP, null);
    this._emitSnapshot("full");
  }

  // ---- Encounter Lifecycle ----
  async startStageEncounter(stage, { resume = true } = {}) {
    try {
      const wasParkedResume = Boolean(
        resume && this.checkpoint && this.checkpoint.stage_id === stage.stage_id
      );
      const resp = await this.api.startEncounter(stage.stage_id, { resume });
      this.currentStage = stage;
      this.checkpoint = resp.checkpoint;
      this.currentVariant = resp.variant;
      this.turnSeq = Number(resp.checkpoint?.last_turn_seq || 0);
      this.closureSpec = null;
      this.closureMessage = null;
      this.guidedAnswer = null;
      this.bossPayoffMsg = null;
      this.bossPayoffIsVictory = false;
      this.pendingResumeStageId = null;
      this.pendingOverwriteStage = null;

      await this._preloadVariantAudio(stage, this.currentVariant);
      if (
        wasParkedResume &&
        STATEFUL_PUZZLE_TYPES.has(this.currentVariant?.interaction_type)
      ) {
        // Skip the 3.5s dispatch intro when resuming a parked puzzle checkpoint.
        this._enterPuzzleBoardDirect();
      } else {
        this._beginDispatchPhase();
      }
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        await this._refreshSessionStatusOnConflict();
      }
    }
  }

  _enterPuzzleBoardDirect() {
    this._clearEncounterTimers();
    this.sm.setPhase(TOP_PHASES.ENCOUNTER, SUB_PHASES.LOGIC_BOARD);
    this.puzzleController.mount(this.currentStage, this.checkpoint, this.currentVariant);
    this.questionReadyTs = this.timers.perfNow();
    this._emitSnapshot("full");
  }

  async _resumeFromCheckpoint(checkpoint) {
    const stage = (this.stageManifest?.stages || []).find(
      (s) => s.stage_id === checkpoint.stage_id
    );
    if (!stage) {
      this._ensureActiveChapter();
      this.sm.setPhase(TOP_PHASES.STAGE_MAP, null);
      this._emitSnapshot("full");
      return;
    }
    this.currentStage = stage;
    this.currentVariant = checkpoint.active_variant || null;
    this.turnSeq = Number(checkpoint.last_turn_seq || 0);
    if (!this.currentVariant) {
      await this.startStageEncounter(stage, { resume: true });
      return;
    }
    await this._preloadVariantAudio(stage, this.currentVariant);
    if (STATEFUL_PUZZLE_TYPES.has(this.currentVariant?.interaction_type)) {
      this._enterPuzzleBoardDirect();
    } else {
      await this.enterQuestionPhase({ flip: false });
    }
  }

  async _preloadVariantAudio(stage, variant) {
    const voiceMeta = getVoiceMeta();
    const langMeta = getLanguageMeta();
    const dispatchBeat =
      this.worldManifest?.mission_dispatch?.[stage?.dispatch_beat_id] || null;
    const isStatefulPuzzle =
      STATEFUL_PUZZLE_TYPES.has(variant?.interaction_type) ||
      stage?.stage_track === "logic_challenge";
    await this.media.preloadStageAudio?.(
      {
        ...(stage || {}),
        variant,
        dispatch_beat: dispatchBeat,
        rule_feedback_catalog: isStatefulPuzzle
          ? this.stageManifest?.rule_feedback_catalog || null
          : null,
      },
      this.stageManifest?.audio_manifest,
      {
        packVersion: this.stageManifest?.pack_version || "",
        voiceMeta,
        langMeta,
      }
    );
  }

  _beginDispatchPhase() {
    this._clearEncounterTimers();
    this.subtitleLit = false;
    this.sm.setPhase(TOP_PHASES.ENCOUNTER, SUB_PHASES.DISPATCH);
    this._emitSnapshot("full");

    const beat = this.worldManifest?.mission_dispatch?.[this.currentStage?.dispatch_beat_id];
    const cue = beat?.dispatch_cue;
    const timings = this.sm.getAdaptiveTimings({
      isFirstStageEntryToday: Boolean(this.currentVariant?.is_first_stage_entry_today),
      scaffoldLevel: this.currentVariant?.scaffold_level || "L0",
    });

    this.media.playCueForVoice?.(cue, getVoiceMeta(), {
      langMeta: getLanguageMeta(),
      audioManifest: this.stageManifest?.audio_manifest || null,
      onAudioStart: () => {
        this.subtitleLit = false;
      },
      onSubtitleReveal: () => {
        if (this.sm.subPhase === SUB_PHASES.DISPATCH) {
          this.subtitleLit = true;
          this._emitSnapshot("full");
        }
      },
    });

    this._dispatchTimer = this.timers.setTimeout(() => {
      if (this.sm.topPhase === TOP_PHASES.ENCOUNTER && this.sm.subPhase === SUB_PHASES.DISPATCH) {
        this.enterQuestionPhase({ flip: false });
      }
    }, timings.dispatchMs);
  }

  skipDispatch() {
    return this.enterQuestionPhase({ flip: false });
  }

  async enterQuestionPhase({ flip = false } = {}) {
    this._clearEncounterTimers();
    if (STATEFUL_PUZZLE_TYPES.has(this.currentVariant?.interaction_type)) {
      await this._preloadVariantAudio(this.currentStage, this.currentVariant);
      this._enterPuzzleBoardDirect();
      return;
    }

    this.flipAnimate = flip;
    this.closureSpec = null;
    this.closureMessage = null;
    this.subtitleLit = false;
    this.sm.setPhase(TOP_PHASES.ENCOUNTER, SUB_PHASES.EN_AUDIO_WIN);
    this._emitSnapshot("full");

    // Preload new variant's cues if not yet cached
    await this._preloadVariantAudio(this.currentStage, this.currentVariant);

    const panels = this.currentVariant?.story_panels || [];
    const primaryCue =
      panels[0]?.cue ||
      this.currentVariant?.payload?.prompt_cue ||
      this.currentVariant?.payload?.question_cue ||
      null;

    this.media.playCueForVoice?.(primaryCue, getVoiceMeta(), {
      langMeta: getLanguageMeta(),
      interactionType: this.currentVariant?.interaction_type || null,
      variantId: this.currentVariant?.variant_id || null,
      audioManifest: this.stageManifest?.audio_manifest || null,
      onAudioStart: () => {
        this.subtitleLit = false;
      },
      onSubtitleReveal: () => {
        if (this.sm.topPhase !== TOP_PHASES.ENCOUNTER) return;
        this.subtitleLit = true;
        this.sm.setSubPhase(SUB_PHASES.SUBTITLE_REVEAL);
        // Immediately reveal active interaction lock
        this._activateCurrentLockStep();
      },
    });
  }

  _activateCurrentLockStep() {
    const v = this.currentVariant;
    if (!v) return;
    if (STATEFUL_PUZZLE_TYPES.has(v.interaction_type)) {
      this._enterPuzzleBoardDirect();
      return;
    }
    if (v.interaction_type === "micro_comic_v1") {
      this.sm.setSubPhase(SUB_PHASES.ECO_COMIC);
    } else if (v.interaction_type === "english_quest_v1") {
      this.sm.setSubPhase(SUB_PHASES.ENGLISH_QUEST);
    } else if (v.interaction_type === "chinese_quest_v1") {
      clearChineseDraft(v.variant_id);
      this.sm.setSubPhase(SUB_PHASES.CHINESE_QUEST);
      this._startActionLoopsIfNeeded();
    } else if (v.lock1_passed || Number(v.current_lock_step) === 2) {
      this.sm.setSubPhase(SUB_PHASES.LOCK2_TENFRAME);
    } else {
      this.sm.setSubPhase(SUB_PHASES.LOCK1_RELATION);
    }
    this.sm.armSwapGuard(this.timers.perfNow());
    this.questionReadyTs = this.timers.perfNow();
    this._emitSnapshot("full");
  }

  requestActionTouchFallback() {
    this._showActionTouchFallback = true;
    this._stopActionLoops();
    this._emitSnapshot("full");
  }

  replayActiveCue(explicitCue = null) {
    if (!this.sm.canReplayAudio() && this.sm.subPhase !== SUB_PHASES.DISPATCH) {
      return false;
    }
    if (
      [
        SUB_PHASES.LOGIC_ONBOARDING,
        SUB_PHASES.LOGIC_BOARD,
        SUB_PHASES.LOGIC_RULE_CHECK,
      ].includes(this.sm.subPhase)
    ) {
      this.puzzleController?.replayActiveAudio();
      return false;
    }
    const isDispatch = this.sm.subPhase === SUB_PHASES.DISPATCH;
    const cue =
      explicitCue ||
      (isDispatch
        ? this.worldManifest?.mission_dispatch?.[this.currentStage?.dispatch_beat_id]?.dispatch_cue
        : this.currentVariant?.story_panels?.[0]?.cue ||
          this.currentVariant?.payload?.prompt_cue ||
          this.currentVariant?.payload?.question_cue);

    if (!cue?.audio?.asset_id) return false;
    this.subtitleLit = false;
    this._emitSnapshot("full");
    this.media.playCueForVoice?.(cue, getVoiceMeta(), {
      langMeta: getLanguageMeta(),
      interactionType: isDispatch ? null : this.currentVariant?.interaction_type || null,
      variantId: isDispatch ? null : this.currentVariant?.variant_id || null,
      audioManifest: this.stageManifest?.audio_manifest || null,
      onSubtitleReveal: () => {
        this.subtitleLit = true;
        this._emitSnapshot("full");
      },
    });
    return true;
  }

  acceptNudge() {
    this.nudgeVisible = false;
    const replayed = this.replayActiveCue();
    if (!replayed) {
      this._emitSnapshot("full");
    }
  }

  triggerHandDemo() {
    if (this.sm.topPhase !== TOP_PHASES.ENCOUNTER) return;
    const prevSub = this.sm.subPhase;
    this.sm.setSubPhase(SUB_PHASES.HAND_DEMO);
    this._emitSnapshot("full");
    this._handDemoTimer = this.timers.setTimeout(() => {
      if (this.sm.topPhase === TOP_PHASES.ENCOUNTER && this.sm.subPhase === SUB_PHASES.HAND_DEMO) {
        this.sm.setSubPhase(prevSub === SUB_PHASES.HAND_DEMO ? SUB_PHASES.LOCK1_RELATION : prevSub);
        this._emitSnapshot("full");
      }
    }, 1400);
  }

  submitChineseAnswer(payloadObj) {
    this._stopActionLoops();
    clearChineseDraft(this.currentVariant?.variant_id);
    return this.submitAnswer(null, payloadObj, 0);
  }

  async submitAnswer(lockStep, answerValue, optionIndex) {
    const nowPerf = this.timers.perfNow();
    if (!this.sm.canAcceptAnswerTap(nowPerf)) {
      return;
    }
    this.sm.armTapCooldown(nowPerf);

    // Record rapid tap / position bias telemetry
    const behaviorEvents = this.sm.recordAnswerTap(optionIndex, this.timers.now());
    for (const evt of behaviorEvents) {
      this.api.reportBehaviorTelemetry?.(evt.event_type, evt.payload, {
        profile_id: this.activeProfile?.profile_id,
        stage_id: this.currentStage?.stage_id,
        slot_id: this.currentVariant?.slot_id,
        variant_id: this.currentVariant?.variant_id,
      });
    }

    const latencyMs = Math.max(0, Math.round(this.timers.perfNow() - this.questionReadyTs));
    this.turnSeq += 1;

    try {
      const res = await this.api.submitAttempt({
        attempt_id: makeUuid(),
        turn_seq: this.turnSeq,
        stage_id: this.currentStage.stage_id,
        slot_id: this.currentVariant.slot_id,
        variant_id: this.currentVariant.variant_id,
        lock_step: lockStep,
        answer_payload: answerValue,
        latency_ms: latencyMs,
      });

      const prevBossHp = this.checkpoint?.boss_hp_current ?? res.boss_hp_current;
      const prevRechargeCharges = this.checkpoint?.recharge_charges ?? 0;

      if (this.checkpoint) {
        this.checkpoint.boss_hp_current = res.boss_hp_current;
        this.checkpoint.boss_hp_max = res.boss_hp_max;
        this.checkpoint.recharge_charges = res.recharge_charges;
        if (res.next_variant?.slot_kind === "diagnostic_recharge") {
          this.checkpoint.phase = "recharge_subround";
        } else {
          this.checkpoint.phase = "boss_frame";
        }
      }

      if (res.ui_phase === TOP_PHASES.LOCKED) {
        await this._handleLockedFromResponse(res);
        return;
      }

      if (res.stage_cleared) {
        this.handleStageClearedVictory(res);
        return;
      }

      if (res.is_correct) {
        this.closureSpec = null;
        this.closureMessage = null;

        if ((res.boss_hp_max || 0) > 0 && res.boss_hp_current < prevBossHp) {
          this.playSfx("sfx_boss_hit");
        } else {
          this.playSfx("sfx_correct");
        }

        if (res.next_variant) {
          const sameVariantLock2 =
            res.next_variant.variant_id === this.currentVariant.variant_id &&
            res.next_variant.lock1_passed;

          this.currentVariant = res.next_variant;

          if (sameVariantLock2) {
            if (res.next_variant.scaffold_level === "guided_completion") {
              this.guidedAnswer = res.next_variant.payload?.lock2_answer ?? null;
            } else {
              this.guidedAnswer = null;
            }
            this.sm.setSubPhase(SUB_PHASES.LOCK2_TENFRAME);
            this.sm.armSwapGuard(this.timers.perfNow());
            this.questionReadyTs = this.timers.perfNow();
            this._emitSnapshot("full");
          } else {
            this.guidedAnswer = null;
            // Slot completed -> optional boss payoff then next variant
            if ((res.boss_hp_max || 0) > 0) {
              if (res.boss_hp_current < prevBossHp) {
                this.bossPayoffMsg = t("encounter.boss_arena.payoff_armor_hit");
              } else if ((res.recharge_charges || 0) > prevRechargeCharges) {
                this.bossPayoffMsg = t("encounter.boss_arena.payoff_recharge");
              } else {
                this.bossPayoffMsg = t("encounter.boss_arena.payoff_continue");
              }
              this.sm.setSubPhase(SUB_PHASES.BOSS_PAYOFF);
              this._emitSnapshot("full");
              this._dispatchTimer = this.timers.setTimeout(() => {
                this.bossPayoffMsg = null;
                this.enterQuestionPhase({ flip: true });
              }, 1200);
            } else {
              await this.enterQuestionPhase({ flip: true });
            }
          }
        } else {
          this.guidedAnswer = null;
        }
        return;
      }

      // Wrong answer -> 2.0s CLOSURE_DEMO -> CARD_FLIP_SWAP to isomorphic next_variant
      this.playSfx("sfx_wrong_soft");
      this.closureSpec = res.closure_spec || {
        mode: "merge_demo",
        highlight_groups: this.currentVariant?.payload?.visual_groups || [],
        duration_ms: CLOSURE_DEMO_MS,
      };
      this.closureMessage =
        pickCueText(this.currentVariant?.payload?.closure_cue) ||
        t("encounter.two_lock_math.default_closure_msg");
      this.sm.setSubPhase(SUB_PHASES.CLOSURE_DEMO);
      this._emitSnapshot("full");
      if (
        this.currentVariant?.interaction_type === "english_quest_v1" ||
        this.currentVariant?.interaction_type === "chinese_quest_v1"
      ) {
        const cCue = this.currentVariant?.payload?.closure_cue;
        if (cCue?.audio?.asset_id) {
          this.media.playCueForVoice?.(cCue, getVoiceMeta(), {
            langMeta: getLanguageMeta(),
            interactionType: this.currentVariant?.interaction_type || null,
            variantId: this.currentVariant?.variant_id || null,
            isClosure: true,
            audioManifest: this.stageManifest?.audio_manifest || null,
          });
        }
      }

      const duration = Math.max(1200, Number(this.closureSpec?.duration_ms || CLOSURE_DEMO_MS));
      this._closureTimer = this.timers.setTimeout(() => {
        if (this.sm.topPhase !== TOP_PHASES.ENCOUNTER) return;
        this.closureSpec = null;
        this.closureMessage = null;
        if (res.next_variant) {
          this.currentVariant = res.next_variant;
          if (res.next_variant.scaffold_level === "guided_completion") {
            const p = res.next_variant.payload || {};
            if (res.next_variant.interaction_type === "english_quest_v1") {
              this.guidedAnswer = p.correct_option_id ?? null;
            } else if (res.next_variant.interaction_type === "chinese_quest_v1") {
              this.guidedAnswer = {
                placements: p.expected_placements || {},
                order: p.expected_order || [],
                selected_ids: p.expected_ids || [],
                action: p.expected_action || null,
              };
            } else {
              this.guidedAnswer =
                res.next_variant.lock1_passed || Number(res.next_variant.current_lock_step) === 2
                  ? p.lock2_answer
                  : p.lock1_answer;
            }
          } else {
            this.guidedAnswer = null;
          }
        }
        this.sm.setSubPhase(SUB_PHASES.CARD_FLIP_SWAP);
        this.enterQuestionPhase({ flip: true });
      }, duration);
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        await this._refreshSessionStatusOnConflict();
      }
    }
  }

  async _handleLockedFromResponse(res = null) {
    let lockedStatus = res?.ledger_status || this.quota?.ledger_status;
    let lockedRestSec = res?.rest_remaining_sec ?? this.quota?.rest_remaining_sec ?? 0;
    if (
      this.sessionId &&
      (!lockedStatus ||
        lockedStatus === "active" ||
        lockedStatus === "twilight" ||
        lockedStatus === "grace")
    ) {
      try {
        const hb = await this.api.heartbeat(
          this.sessionId,
          this._getLastTouchAgeSec(),
          "locked_sync"
        );
        lockedStatus = hb.ledger_status;
        lockedRestSec = hb.rest_remaining_sec ?? lockedRestSec;
      } catch (_) {}
    }
    this._transitionToLocked(lockedStatus || "daily_locked", lockedRestSec);
  }

  handleStageClearedVictory(res) {
    // Clear active checkpoint once stage completes.
    this.checkpoint = null;
    this.pendingResumeStageId = null;
    this.pendingOverwriteStage = null;
    this.animateEquipLayer = null;
    this.giftUnboxModal = null;

    this.lastStars = res.stars || 1;
    this.newlyUnlockedParts = res.newly_unlocked_parts || [];
    const existingUnlocked = new Set(this.activeProfile?.unlocked_parts || []);
    for (const p of this.newlyUnlockedParts) existingUnlocked.add(p);
    if (this.activeProfile) {
      this.activeProfile.unlocked_parts = [...existingUnlocked];
    }
    if (res.daily_missions) {
      this.dailyMissions = res.daily_missions;
    }
    if (typeof res.unclaimed_gift_count === "number") {
      this.unclaimedGiftCount = res.unclaimed_gift_count;
    }
    if (typeof res.reward_days_completed === "number") {
      this.rewardDaysCompleted = res.reward_days_completed;
    }

    // Update stage progress locally in stageManifest and add only best-star delta to totalStars
    const stgEntry = (this.stageManifest?.stages || []).find(
      (s) => s.stage_id === this.currentStage.stage_id
    );
    const prevStars = Number(stgEntry?.progress?.stars || 0);
    const nextBest = Math.max(prevStars, Number(this.lastStars || 0));
    this.totalStars = Number(this.totalStars || 0) + Math.max(0, nextBest - prevStars);
    if (stgEntry) {
      stgEntry.progress = {
        status: "cleared",
        stars: nextBest,
        independent_rate: stgEntry.progress?.independent_rate || 1.0,
      };
    }
    // Also unlock dependent stages in local UI manifest
    for (const s of this.stageManifest?.stages || []) {
      if (s.unlock_after_stage_id === this.currentStage.stage_id && s.progress?.status === "locked") {
        s.progress.status = "available";
      }
    }

    this.playSfx("sfx_stage_clear");
    this.bossPayoffMsg = t("encounter.boss_arena.payoff_victory");
    this.bossPayoffIsVictory = true;
    this.sm.setPhase(TOP_PHASES.ENCOUNTER, SUB_PHASES.BOSS_PAYOFF);
    this._emitSnapshot("full");

    const beat = this.worldManifest?.mission_dispatch?.[this.currentStage?.dispatch_beat_id];
    if (beat?.victory_cue?.audio?.asset_id) {
      this.media.playCueForVoice?.(beat.victory_cue, getVoiceMeta(), {
        langMeta: getLanguageMeta(),
        audioManifest: this.stageManifest?.audio_manifest || null,
      });
    }

    this._dispatchTimer = this.timers.setTimeout(() => {
      this.finishVictoryPayoff();
    }, 1600);
  }

  finishVictoryPayoff() {
    this._clearEncounterTimers();
    this.media.releaseStageAudio?.();
    this.bossPayoffMsg = null;
    this.bossPayoffIsVictory = false;
    this.lockerLayerFilter = "all";
    this.animateEquipLayer = null;
    this.sm.setPhase(TOP_PHASES.REWARD_EQUIP, null);
    this._emitSnapshot("full");
  }

  async _handlePuzzleSlotAdvance(nextVariant) {
    this.playSfx("sfx_correct");
    this.currentVariant = nextVariant;
    await this._preloadVariantAudio(this.currentStage, nextVariant);
    if (this.checkpoint) {
      this.checkpoint.boss_frame = {
        ...(this.checkpoint.boss_frame || {}),
        slot_id: nextVariant.slot_id,
        active_variant_id: nextVariant.variant_id,
        puzzle_state: { board_step_seq: 0 },
      };
    }
    this.puzzleController.mount(
      this.currentStage,
      { boss_frame: { puzzle_state: { board_step_seq: 0 } } },
      nextVariant
    );
    this.puzzleController.statusBannerMsg = t("encounter.rule_puzzle.slot_advance_banner");
    this.questionReadyTs = this.timers.perfNow();
    this._emitSnapshot("full");
  }

  async _refreshSessionStatusOnConflict() {
    if (!this.sessionId) return;
    try {
      const hb = await this.api.heartbeat(
        this.sessionId,
        this._getLastTouchAgeSec(),
        "conflict"
      );
      this.sm.setQuotaBanner(hb.ledger_status);
      if (hb.ui_phase === TOP_PHASES.LOCKED) {
        this._transitionToLocked(hb.ledger_status, hb.rest_remaining_sec);
      } else {
        this._ensureActiveChapter();
        this.sm.setPhase(TOP_PHASES.STAGE_MAP, null);
        this._emitSnapshot("full");
      }
    } catch (_) {}
  }

  handleKeyDown(keyInfo) {
    if (!keyInfo) return;
    const tag = String(keyInfo.targetTagName || keyInfo.target?.tagName || "").toUpperCase();
    if (tag === "INPUT" || tag === "TEXTAREA") {
      return;
    }

    if (keyInfo.code === "Space") {
      if (this.sm.canReplayAudio()) {
        keyInfo.preventDefault?.();
        this.replayActiveCue();
      }
      return;
    }

    if (["1", "2", "3", "4"].includes(keyInfo.key)) {
      if (!this.sm.canAcceptAnswerTap(this.timers.perfNow())) return;
      const idx = Number(keyInfo.key) - 1;
      const v = this.currentVariant;
      if (!v) return;
      if (this.sm.subPhase === SUB_PHASES.LOCK1_RELATION) {
        const opts = v.payload?.lock1_options || [];
        if (opts[idx] !== undefined) {
          keyInfo.preventDefault?.();
          this.submitAnswer(1, opts[idx], idx);
        }
      } else if (this.sm.subPhase === SUB_PHASES.LOCK2_TENFRAME) {
        const opts = v.payload?.lock2_options || [];
        if (opts[idx] !== undefined) {
          keyInfo.preventDefault?.();
          this.submitAnswer(2, normalizeLock2Value(opts[idx]), idx);
        }
      } else if (
        this.sm.subPhase === SUB_PHASES.ECO_COMIC ||
        this.sm.subPhase === SUB_PHASES.ENGLISH_QUEST
      ) {
        const opts = v.payload?.options || [];
        if (opts[idx]) {
          keyInfo.preventDefault?.();
          this.submitAnswer(null, opts[idx].option_id, idx);
        }
      }
    }
  }

  dispose() {
    this._scanAbort = true;
    this._stopSessionLoops();
    this.media.releaseStageAudio?.();
    this.media.releaseAll?.();
  }
}
