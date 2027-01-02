/**
 * Meow Quest V1 — Child Workspace Coordinator (ui_workspace.js)
 *
 * Manages:
 *   - document.fonts.load('1em BpmfSubset')
 *   - Device pairing prompt if unpaired
 *   - Login scanner + fallback twin cards
 *   - Heartbeat (15s) & 0.5 FPS M2 vision frame loop
 *   - Stage Map (S1-S5) + Gear Locker (<= 60s)
 *   - Encounter lifecycle (DISPATCH -> EN_AUDIO_WIN -> SUBTITLE_REVEAL -> Two-Lock / Eco -> REWARD_EQUIP)
 *   - Pointer Events, keyboard 1-4 (answer phases only) & Space (replay audio phases only)
 *   - beforeunload guard during ENCOUNTER
 */

import { ApiClient, ApiError, createApiClient } from "./api_client.js";
import {
  getOfflineConfig,
  isOfflineMode,
  parentPageUrl,
  worldAssetUrl,
} from "./asset_urls.js";
import { MediaController } from "./media_controller.js";
import {
  getAvailableLanguages,
  getAvailableVoices,
  getLanguageMeta,
  getVoiceMeta,
  loadLocales,
  pickCueText,
  pickLocalized,
  setLanguage,
  setVoice,
  t,
  formatNumber,
} from "./i18n.js";
import {
  CLOSURE_DEMO_MS,
  SUB_PHASES,
  TOP_PHASES,
  TwoLayerStateMachine,
} from "./state_machine.js";
import { renderLoginScanner } from "./components/login_scanner.js";
import { renderMissionDispatch } from "./components/mission_dispatch.js";
import { renderPaperDollSvg } from "./components/paper_doll_svg.js";
import { renderGearLocker } from "./components/gear_locker.js";
import { renderSecretBaseMiniPreview } from "./components/secret_base.js";
import { renderStoryPanels, formatVerticalZhHtml } from "./components/story_panels.js";
import { renderTwoLockMath, normalizeLock2Value } from "./components/two_lock_math.js";
import { renderBossArena } from "./components/boss_arena.js";
import { renderEcoComic } from "./components/eco_comic.js";
import { renderEnglishQuest } from "./components/english_quest.js";
import { clearChineseDraft, renderChineseQuest } from "./components/chinese_quest.js";
import { RulePuzzleController } from "./components/rule_puzzle.js";
import {
  renderLockedOverlay,
  renderNudgeBubble,
  renderQuotaBanner,
} from "./components/twilight_overlay.js";

const STATEFUL_PUZZLE_TYPES = new Set(["tower_hanoi_v1", "rule_grid_v1", "math_path_v1"]);

const DEMO_LANGUAGE_STORAGE_KEY = "mq_ui_language_override";
const DEMO_VOICE_STORAGE_KEY = "mq_voice_locale_override";

function safeLocalGet(key) {
  try {
    return globalThis.localStorage?.getItem(key) || null;
  } catch (_) {
    return null;
  }
}

function safeLocalSet(key, value) {
  try {
    if (value === null || value === undefined) {
      globalThis.localStorage?.removeItem(key);
    } else {
      globalThis.localStorage?.setItem(key, String(value));
    }
  } catch (_) {}
}

const DEFAULT_CHAPTER_TITLES = [
  "第 1 章・20以內加減",
  "第 2 章・100以內加減",
  "第 3 章・九九乘法",
  "第 4 章・時鐘與平分",
  "第 5 章・千以內加減",
  "第 6 章・錢幣與找零",
  "第 7 章・長度與公分",
  "第 8 章・乘法兩步驟",
  "第 9 章・跨整點餘數",
  "第 10 章・分數與總挑戰",
];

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

class WorkspaceApp {
  constructor(rootEl) {
    this.rootEl = rootEl;
    this.api = new ApiClient();
    this.sm = new TwoLayerStateMachine();
    this.media = new MediaController({
      onHealthIssue: (kind, details) => {
        this.api.reportClientHealth(kind, details, {
          profile_id: this.activeProfile?.profile_id || null,
          stage_id: this.currentStage?.stage_id || null,
          slot_id: this.currentVariant?.slot_id || null,
          variant_id: this.currentVariant?.variant_id || null,
        });
      },
    });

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
    this.zhSpeechMode = "off";
    this.questionReadyTs = performance.now();
    this.pendingResumeStageId = null;
    this.pendingOverwriteStage = null;

    if (typeof window !== "undefined" && typeof window.addEventListener === "function") {
      const cleanup = () => {
        this._stopSessionLoops();
        this.media.releaseAll?.();
      };
      window.addEventListener("pagehide", cleanup);
    }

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
        getLatencyMs: () => Math.max(0, Math.round(performance.now() - this.questionReadyTs)),
      }),
      onRenderNeeded: () => {
        if (this.checkpoint?.boss_frame?.puzzle_state && this.puzzleController) {
          this.checkpoint.boss_frame.puzzle_state.board_step_seq =
            this.puzzleController.boardStepSeq;
          this.checkpoint.boss_frame.puzzle_state.board_state =
            this.puzzleController.boardState;
        }
        this.render();
      },
      onQuotaLocked: (res) => this._handleLockedFromResponse(res),
      onStageCleared: (res) => this._handleStageClearedVictory(res),
      onAdvanceVariant: (nextVariant) => this._handlePuzzleSlotAdvance(nextVariant),
      onHealthIssue: (kind, details) => {
        this.api.reportClientHealth(kind, details, {
          profile_id: this.activeProfile?.profile_id || null,
          stage_id: this.currentStage?.stage_id || null,
          slot_id: this.currentVariant?.slot_id || null,
          variant_id: this.currentVariant?.variant_id || null,
        });
      },
    });

    this.lastDiscreteTouchTs = Date.now();
    this._heartbeatTimer = null;
    this._visionTimer = null;
    this._lockerTimer = null;
    this._lockerRemainingSec = 60;
    this._dispatchTimer = null;
    this._closureTimer = null;
    this._handDemoTimer = null;
    this._actionPollTimer = null;
    this._actionFallbackTimer = null;
    this._actionLiveState = null;
    this._showActionTouchFallback = false;
    this._actionPollInFlight = false;
    this._scanAbort = false;

    this._bindGlobalInputGuards();
  }

  _bindGlobalInputGuards() {
    const markTouch = () => {
      this.lastDiscreteTouchTs = Date.now();
    };
    window.addEventListener("pointerup", markTouch, { passive: true });
    window.addEventListener("keydown", (e) => {
      markTouch();
      this._handleKeyDown(e);
    });

    window.addEventListener("beforeunload", (e) => {
      if (this.sm.topPhase === TOP_PHASES.ENCOUNTER) {
        e.preventDefault();
        e.returnValue = "";
      }
    });
  }

  _getLastTouchAgeSec() {
    return Math.max(0, (Date.now() - this.lastDiscreteTouchTs) / 1000);
  }

  async init() {
    this.api = await createApiClient();
    await loadLocales(this.api);
    if (this.puzzleController) {
      this.puzzleController.api = this.api;
    }

    if (isOfflineMode() && window.isSecureContext && "serviceWorker" in navigator) {
      try {
        await navigator.serviceWorker.register("./sw.js", { scope: "./" });
      } catch (_) {
        // Service worker registration is best-effort
      }
    }

    const videoEl = document.getElementById("vision-capture-video");
    const canvasEl = document.getElementById("vision-capture-canvas");
    this.media.attachElements(videoEl, canvasEl);

    try {
      await document.fonts.load('1em BpmfSubset', '這數還');
    } catch (_) {}

    try {
      this.health = await this.api.getHealth();
    } catch (_) {}

    await this._loadProfilesOrPair();
  }

  async _applyDisplayPrefs(prefs = null, { profile = null, isLoginScreen = false } = {}) {
    const offCfg = getOfflineConfig();
    const isDemo = Boolean(offCfg?.showDemoBanner);
    const langs = getAvailableLanguages();
    const voices = getAvailableVoices();
    const validLang = (code) => Boolean(code && langs.some((l) => l.code === code));
    const validVoice = (code) => Boolean(code && voices.some((v) => v.code === code));

    let nextLang = prefs?.ui_language || null;
    if (!nextLang && prefs && typeof prefs.show_zhuyin === "boolean") {
      nextLang = prefs.show_zhuyin ? "zh-TW-bpmf" : "zh-TW";
    }
    let nextVoice = prefs?.voice_locale || null;
    if (!nextVoice && prefs && prefs.zh_speech_mode) {
      if (prefs.zh_speech_mode === "on_tap") nextVoice = "en-US+cmn-TW-tap";
      else if (prefs.zh_speech_mode === "auto") nextVoice = "en-US+cmn-TW-auto";
      else nextVoice = "en-US";
    }

    if (isLoginScreen) {
      if (isDemo) {
        const storedLang = safeLocalGet(DEMO_LANGUAGE_STORAGE_KEY);
        const storedVoice = safeLocalGet(DEMO_VOICE_STORAGE_KEY);
        if (validLang(storedLang)) nextLang = storedLang;
        if (validVoice(storedVoice)) nextVoice = storedVoice;
      } else {
        if (validLang(this._loginQuickLanguage)) nextLang = this._loginQuickLanguage;
        if (validVoice(this._loginQuickVoice)) nextVoice = this._loginQuickVoice;
      }
    } else if (isDemo) {
      const storedLang = safeLocalGet(DEMO_LANGUAGE_STORAGE_KEY);
      const storedVoice = safeLocalGet(DEMO_VOICE_STORAGE_KEY);
      const profLangOv = profile?.ui_language_override ?? prefs?.ui_language_override ?? null;
      const profVoiceOv = profile?.voice_locale_override ?? prefs?.voice_locale_override ?? null;
      if (profLangOv == null && validLang(storedLang)) nextLang = storedLang;
      if (profVoiceOv == null && validVoice(storedVoice)) nextVoice = storedVoice;
    }

    await setLanguage(validLang(nextLang) ? nextLang : getLanguageMeta().code, { applyDom: true });
    setVoice(validVoice(nextVoice) ? nextVoice : getVoiceMeta().code);

    const mode = prefs?.zh_speech_mode;
    this.zhSpeechMode =
      mode === "on_tap" || mode === "auto" || mode === "off" ? mode : "off";
  }

  _renderQuickSwitcherHtml({ scope = "login" } = {}) {
    const langs = getAvailableLanguages();
    const voices = getAvailableVoices();
    const curLang = getLanguageMeta().code;
    const curVoice = getVoiceMeta().code;
    return `
      <div class="mq-locale-switcher" data-testid="quick-locale-switcher">
        <label class="mq-row" style="gap:6px;">
          <span style="font-size:0.82rem;font-weight:800;">${esc(t("common.language_label"))}</span>
          <select
            class="mq-locale-select"
            data-quick-language="${esc(scope)}"
            data-testid="quick-select-language"
            aria-label="${esc(t("common.language_label"))}"
          >
            ${langs
              .map(
                (l) =>
                  `<option value="${esc(l.code)}" ${l.code === curLang ? "selected" : ""}>${esc(l.native_label || l.label || l.code)}</option>`
              )
              .join("")}
          </select>
        </label>
        <label class="mq-row" style="gap:6px;">
          <span style="font-size:0.82rem;font-weight:800;">${esc(t("common.voice_label"))}</span>
          <select
            class="mq-locale-select"
            data-quick-voice="${esc(scope)}"
            data-testid="quick-select-voice"
            aria-label="${esc(t("common.voice_label"))}"
          >
            ${voices
              .map(
                (v) =>
                  `<option value="${esc(v.code)}" ${v.code === curVoice ? "selected" : ""}>${esc(pickLocalized(v, "label") || v.label || v.code)}</option>`
              )
              .join("")}
          </select>
        </label>
      </div>
    `;
  }

  _bindQuickSwitcherEvents(container) {
    if (!container) return;
    const offCfg = getOfflineConfig();
    const isDemo = Boolean(offCfg?.showDemoBanner);
    container.querySelectorAll("[data-quick-language]").forEach((sel) => {
      sel.addEventListener("change", async (e) => {
        const nextLang = e.target.value;
        if (isDemo) {
          safeLocalSet(DEMO_LANGUAGE_STORAGE_KEY, nextLang);
        } else {
          this._loginQuickLanguage = nextLang;
        }
        await setLanguage(nextLang, { applyDom: true });
        this.render();
      });
    });
    container.querySelectorAll("[data-quick-voice]").forEach((sel) => {
      sel.addEventListener("change", (e) => {
        const nextVoice = e.target.value;
        if (isDemo) {
          safeLocalSet(DEMO_VOICE_STORAGE_KEY, nextVoice);
        } else {
          this._loginQuickVoice = nextVoice;
        }
        setVoice(nextVoice);
        this.render();
      });
    });
  }

  async _loadProfilesOrPair() {
    await this._applyDisplayPrefs(null, { isLoginScreen: true });
    try {
      const data = await this.api.getProfiles();
      this.profiles = data.profiles || [];
      await this._applyDisplayPrefs(this.profiles[0]?.display_prefs || null, { isLoginScreen: true });
      const visionActive = !isOfflineMode() && Boolean(this.health?.vision_ready);
      this.sm.setPhase(
        TOP_PHASES.LOGIN,
        visionActive ? SUB_PHASES.SCAN : SUB_PHASES.FALLBACK_TAP
      );
      this._loginStatusMsg = visionActive
        ? t("login.scan_prompt")
        : t("login.fallback_prompt");
      this._matchedProfile = null;
      this.render();
    } catch (err) {
      if (!isOfflineMode() && err instanceof ApiError && (err.status === 401 || err.status === 403)) {
        this._renderDevicePairPrompt();
        return;
      }
      this._renderFatalNotice(err?.message || t("common.fatal_default_msg"));
    }
  }

  _renderFatalNotice(msg) {
    this.rootEl.innerHTML = `
      <div class="mq-card mq-pair-modal" data-testid="fatal-notice">
        <h2 style="margin:0;">${esc(t("common.fatal_title"))}</h2>
        <p style="margin:0;color:var(--ink-muted);">${esc(msg)}</p>
        <button type="button" id="btn-retry-boot" class="mq-btn mq-btn-primary">${esc(t("common.retry"))}</button>
      </div>
    `;
    this.rootEl.querySelector("#btn-retry-boot")?.addEventListener("pointerup", () => {
      this._loadProfilesOrPair();
    });
  }

  _renderDevicePairPrompt(errorText = "") {
    this.rootEl.dataset.phase = "PAIR_DEVICE";
    this.rootEl.innerHTML = `
      <section class="mq-card mq-pair-modal" data-testid="pair-device-view">
        <div class="mq-pill">${esc(t("common.pair_pill"))}</div>
        <h1 style="margin:0;">${esc(t("common.pair_title"))}</h1>
        <p style="margin:0;color:var(--ink-muted);">
          ${esc(t("common.pair_desc"))}
        </p>
        ${
          errorText
            ? `<div class="mq-pill" style="background:#FFE4E1;border-color:#C44A4A;" data-testid="pair-error">${esc(errorText)}</div>`
            : ""
        }
        <input
          id="input-pair-code"
          class="mq-input"
          type="text"
          inputmode="numeric"
          maxlength="16"
          placeholder="${esc(t("common.pair_placeholder"))}"
          data-testid="input-pair-code"
        />
        <button type="button" id="btn-submit-pair" class="mq-btn mq-btn-primary" data-testid="btn-submit-pair">
          ${esc(t("common.pair_submit"))}
        </button>
      </section>
    `;

    const submitPair = async () => {
      const code = this.rootEl.querySelector("#input-pair-code")?.value?.trim() || "";
      if (!code) {
        this._renderDevicePairPrompt(t("common.pair_empty_error"));
        return;
      }
      try {
        await this.api.pairDevice(code);
        await this._loadProfilesOrPair();
      } catch (err) {
        this._renderDevicePairPrompt(err?.detail || t("common.pair_invalid_error"));
      }
    };

    this.rootEl.querySelector("#btn-submit-pair")?.addEventListener("pointerup", submitPair);
  }

  async _handleCreateStarterProfile() {
    if (typeof this.api?.createStarterProfile !== "function") return;
    try {
      await this.api.createStarterProfile();
      await this._loadProfilesOrPair();
    } catch (err) {
      this._loginStatusMsg = err?.detail || t("login.offline_empty.starter_failed");
      this.render();
    }
  }

  async _handleResetDemo() {
    if (typeof this.api?.resetDemo !== "function") return;
    try {
      this._stopSessionLoops();
      this.media.releaseStageAudio();
      await this.api.resetDemo();
      this.sessionId = null;
      this.activeProfile = null;
      this.activeChapter = null;
      this.checkpoint = null;
      this.currentStage = null;
      this.currentVariant = null;
      this.giftUnboxModal = null;
      await this._loadProfilesOrPair();
    } catch (err) {
      this._loginStatusMsg = err?.detail || t("offline_demo.reset_demo_failed");
      this.render();
    }
  }

  _renderOfflineBannerHtml(offCfg, { includeCompactLink = true } = {}) {
    if (!offCfg) return "";
    if (offCfg.showDemoBanner) {
      return `
        <div
          class="mq-card mq-row"
          style="justify-content:space-between;padding:12px 18px;background:#FFF3CF;border-color:#C9981B;"
          data-testid="demo-banner"
        >
          <div class="mq-row" style="gap:10px;">
            <span class="mq-pill" style="background:#FFFFFF;">${esc(t("offline_demo.demo_badge"))}</span>
            <span style="font-weight:800;">${esc(t("offline_demo.demo_desc"))}</span>
          </div>
          <div class="mq-row" style="gap:12px;">
            ${this._renderQuickSwitcherHtml({ scope: "demo-banner" })}
            <button type="button" id="btn-reset-demo" class="mq-btn mq-btn-secondary" data-testid="btn-reset-demo">
              ${esc(t("offline_demo.reset_demo_btn"))}
            </button>
            <a href="${esc(parentPageUrl())}" class="mq-btn mq-btn-blue" data-testid="btn-open-parent">
              ${esc(t("offline_demo.parent_link"))}
            </a>
          </div>
        </div>
      `;
    }
    if (!includeCompactLink) return "";
    return `
      <div class="mq-row" style="justify-content:flex-end;" data-testid="offline-full-topbar">
        <a href="${esc(parentPageUrl())}" class="mq-btn mq-btn-secondary" data-testid="btn-open-parent">
          ${esc(t("common.offline_parent_link"))}
        </a>
      </div>
    `;
  }

  // ---- Login Flows ----
  async _handleStartFaceScan() {
    const visionActive = !isOfflineMode() && Boolean(this.health?.vision_ready);
    await this.media.initMedia({ useCamera: visionActive });
    if (!visionActive || !this.media.mediaStream) {
      this.sm.setPhase(TOP_PHASES.LOGIN, SUB_PHASES.FALLBACK_TAP);
      this._loginStatusMsg = t("login.scan_camera_unavailable");
      this.render();
      return;
    }

    this._scanAbort = false;
    this._loginStatusMsg = t("login.scan_starting");
    this.render();

    const deadline = Date.now() + 3500;
    let voteProfile = null;
    let voteCount = 0;

    while (!this._scanAbort && Date.now() < deadline) {
      const blob = await this.media.captureJpegFrame();
      if (!blob) {
        await new Promise((r) => setTimeout(r, 300));
        continue;
      }
      try {
        const res = await this.api.faceScan(blob);
        if (res.decision === "unavailable") {
          break;
        }
        if (res.decision === "multi_face") {
          this._loginStatusMsg = t("login.scan_multi_face");
          this.render();
        } else if (res.decision === "dark") {
          this._loginStatusMsg = t("login.scan_dark");
          this.render();
        } else if (res.decision === "match" && res.matched_profile_id) {
          if (voteProfile === res.matched_profile_id) {
            voteCount += 1;
          } else {
            voteProfile = res.matched_profile_id;
            voteCount = 1;
          }
          if (voteCount >= 2) {
            const prof = this.profiles.find((p) => p.profile_id === voteProfile);
            if (prof && prof.status !== "turn_cooldown" && prof.status !== "single_rest" && prof.status !== "daily_locked") {
              this._matchedProfile = {
                ...prof,
                _baselineYaw: res.baseline_yaw ?? null,
                _baselinePitch: res.baseline_pitch ?? null,
              };
              this.sm.setPhase(TOP_PHASES.LOGIN, SUB_PHASES.CONFIRM);
              this.render();
              return;
            }
          }
        }
      } catch (_) {
        break;
      }
      await new Promise((r) => setTimeout(r, 450));
    }

    // Timeout or unavailable -> non-blocking fallback tap buttons
    this.sm.setPhase(TOP_PHASES.LOGIN, SUB_PHASES.FALLBACK_TAP);
    this._loginStatusMsg = t("login.scan_fallback_hint");
    this.render();
  }

  async _startProfileSession(profile, loginMethod = "fallback_tap") {
    const visionActive = Boolean(this.health?.vision_ready);
    if (visionActive) {
      await this.media.initMedia({ useCamera: true });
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
        this.sm.setPhase(TOP_PHASES.STAGE_MAP, null);
        this.render();
      }

      // Initialize audio context & preload world SFX after stage map / encounter renders
      // so Web Audio setup never delays first paint after profile login.
      setTimeout(() => {
        if (!this.sessionId) return;
        Promise.resolve()
          .then(() => (!visionActive ? this.media.initMedia({ useCamera: false }) : null))
          .then(() => this.media.preloadSfx(this.worldManifest))
          .then(() => {
            if (retro.length > 0) {
              this._playSfx("sfx_gift_open");
            }
          })
          .catch(() => {});
      }, 0);
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        this._loginStatusMsg = err.detail || t("login.session_conflict");
        await this._loadProfilesOrPair();
        return;
      }
      this._loginStatusMsg = err?.detail || t("login.session_start_failed");
      this.sm.setPhase(TOP_PHASES.LOGIN, SUB_PHASES.FALLBACK_TAP);
      this.render();
    }
  }

  _startSessionLoops() {
    this._stopSessionLoops();

    // 15s server-authoritative heartbeat
    this._heartbeatTimer = setInterval(async () => {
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
        this._refreshChromeOnly();
      } catch (err) {
        if (err instanceof ApiError && err.status === 401) {
          this._stopSessionLoops();
          await this._loadProfilesOrPair();
        }
      }
    }, 15000);

    // 0.5 FPS M2 vision upload loop (only when vision_ready)
    if (this.health?.vision_ready) {
      this._visionTimer = setInterval(async () => {
        if (!this.sessionId || !this.media.mediaStream) return;
        const blob = await this.media.captureJpegFrame();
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
                    (performance.now() - this.questionReadyTs) / 1000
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
      clearInterval(this._heartbeatTimer);
      this._heartbeatTimer = null;
    }
    if (this._visionTimer) {
      clearInterval(this._visionTimer);
      this._visionTimer = null;
    }
    this._stopLockerTimer();
    this._clearEncounterTimers();
  }

  _stopLockerTimer() {
    if (this._lockerTimer) {
      clearInterval(this._lockerTimer);
      this._lockerTimer = null;
    }
  }

  _clearEncounterTimers() {
    if (this._dispatchTimer) {
      clearTimeout(this._dispatchTimer);
      this._dispatchTimer = null;
    }
    if (this._closureTimer) {
      clearTimeout(this._closureTimer);
      this._closureTimer = null;
    }
    if (this._handDemoTimer) {
      clearTimeout(this._handDemoTimer);
      this._handDemoTimer = null;
    }
    this._stopActionLoops();
    this.puzzleController?.disposeTimers();
  }

  _stopActionLoops() {
    if (this._actionPollTimer) {
      clearInterval(this._actionPollTimer);
      this._actionPollTimer = null;
    }
    if (this._actionFallbackTimer) {
      clearTimeout(this._actionFallbackTimer);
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
    this._actionLiveState = null;
    this._showActionTouchFallback = !this.health?.vision_ready;
    if (!this.health?.vision_ready) {
      return;
    }
    const expectedAction = v.payload.expected_action;
    this._actionFallbackTimer = setTimeout(() => {
      if (this.sm.subPhase === SUB_PHASES.CHINESE_QUEST && !this._showActionTouchFallback) {
        this._showActionTouchFallback = true;
        this.render();
      }
    }, 8000);

    const ensureAndPoll = async () => {
      if (this._actionPollInFlight || this.sm.subPhase !== SUB_PHASES.CHINESE_QUEST) return;
      if (!this.media.mediaStream) {
        await this.media.initMedia({ useCamera: true }).catch(() => {});
      }
      if (!this.media.mediaStream) {
        this._showActionTouchFallback = true;
        this._stopActionLoops();
        this.render();
        return;
      }
      this._actionPollInFlight = true;
      try {
        const blob = await this.media.captureJpegFrame();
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
          this._submitAnswer(null, { action: expectedAction, via: "camera" }, 0);
          return;
        }
        this.render();
      } catch (_) {
        this._showActionTouchFallback = true;
        this.render();
      } finally {
        this._actionPollInFlight = false;
      }
    };
    this._actionPollTimer = setInterval(ensureAndPoll, 550);
  }

  _transitionToLocked(ledgerStatus, restRemainingSec = 0) {
    this._stopSessionLoops();
    this.media.releaseStageAudio();
    this.quota.rest_remaining_sec = restRemainingSec;
    const sub = this.sm.resolveLockedSubPhase(ledgerStatus);
    this.sm.setPhase(TOP_PHASES.LOCKED, sub);
    this.render();

    if (sub === SUB_PHASES.SINGLE_REST && restRemainingSec > 0) {
      this._lockerTimer = setInterval(() => {
        this.quota.rest_remaining_sec = Math.max(0, (this.quota.rest_remaining_sec || 0) - 1);
        if (this.quota.rest_remaining_sec <= 0) {
          this._stopLockerTimer();
        }
        this.render();
      }, 1000);
    }
  }

  async _endCurrentSessionAndLogout() {
    const sid = this.sessionId;
    this.sessionId = null;
    this.activeProfile = null;
    this.activeChapter = null;
    this._stopSessionLoops();
    this.media.releaseStageAudio();
    if (sid) {
      try {
        await this.api.endSession(sid);
      } catch (_) {}
    }
    await this._loadProfilesOrPair();
  }

  _playSfx(sfxId) {
    this.media.playSfx(sfxId, { enabled: this.sfxEnabled });
  }

  // ---- Gear Locker ----
  async _openGearLocker() {
    if (!this.sessionId) return;
    try {
      const res = await this.api.enterLocker(this.sessionId);
      this.quota.locker_visits_this_turn = res.locker_visits_this_turn;
      this._lockerRemainingSec = res.locker_remaining_sec ?? 60;
      this.lockerModeTab = "outfit";
      this.lockerLayerFilter = "all";
      this.animateEquipLayer = null;
      this.sm.setPhase(TOP_PHASES.GEAR_LOCKER, null);
      this.render();

      this._stopLockerTimer();
      this._lockerTimer = setInterval(() => {
        this._lockerRemainingSec = Math.max(0, this._lockerRemainingSec - 1);
        const cd = this.rootEl.querySelector('[data-testid="locker-countdown"]');
        if (cd) {
          cd.textContent = t("gear_locker.timer", { sec: formatNumber(this._lockerRemainingSec) });
        }
        if (this._lockerRemainingSec <= 0) {
          this._exitGearLocker();
        }
      }, 1000);
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        this.quota.locker_visits_this_turn = 1;
        this.render();
      }
    }
  }

  async _exitGearLocker() {
    this._stopLockerTimer();
    this.animateEquipLayer = null;
    if (this.sessionId) {
      try {
        await this.api.exitLocker(this.sessionId);
      } catch (_) {}
    }
    this.sm.setPhase(TOP_PHASES.STAGE_MAP, null);
    this.render();
  }

  async _handleEquipChange(nextEquipped, source, tappedLayer = null) {
    if (!this.activeProfile) return;
    try {
      const res = await this.api.updateEquipment(
        this.activeProfile.profile_id,
        nextEquipped,
        source
      );
      this.activeProfile.equipped_parts = res.equipped_parts || nextEquipped;
      this.animateEquipLayer = tappedLayer || "uniform_body";
      this.render();
      this.animateEquipLayer = null;
    } catch (err) {
      if (err instanceof ApiError && err.status === 409 && source === "gear_locker") {
        await this._exitGearLocker();
      }
    }
  }

  async _handlePartnerChange(nextPartnerId) {
    if (!this.activeProfile || !nextPartnerId) return;
    try {
      const res = await this.api.updateProfilePartner(
        this.activeProfile.profile_id,
        nextPartnerId
      );
      this.activeProfile.partner_id = res.partner_id || nextPartnerId;
      this.animateEquipLayer = "face_portrait";
      this.render();
      this.animateEquipLayer = null;
    } catch (_) {
      // Non-fatal; keep previous partner visible
    }
  }

  async _applyFavoriteOutfit(slotIndex) {
    if (!this.activeProfile) return;
    const idx = Number(slotIndex);
    if (![1, 2, 3].includes(idx)) return;
    this.selectedOutfitSlot = idx;

    const saved = (this.outfits || []).find((o) => Number(o.slot_index) === idx);
    if (!saved) {
      this.render();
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
      this.render();
      this.animateEquipLayer = null;
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        await this._exitGearLocker();
      }
    }
  }

  async _saveFavoriteOutfit(slotIndex) {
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
      this.render();
      this.animateEquipLayer = null;
    } catch (_) {
      // Ignore transient save error cleanly
    }
  }

  async _handleSecretBaseChange(nextBase) {
    if (!this.activeProfile || !nextBase) return;
    try {
      const saved = await this.api.saveSecretBase(this.activeProfile.profile_id, nextBase);
      this.secretBase = saved || nextBase;
      this.render();
    } catch (_) {
      // Keep prior secretBase on error
    }
  }

  async _openDailyGiftModal() {
    if (!this.sessionId || this.giftUnboxModal?.loading) return;
    this._playSfx("sfx_click");
    this.giftUnboxModal = {
      loading: true,
      claimedPartId: null,
      alreadyClaimed: false,
      alreadyCollectedAll: false,
      equipped: false,
      error: null,
    };
    this.render();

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
      this._playSfx("sfx_gift_open");
      this.render();
    } catch (err) {
      this.giftUnboxModal = {
        loading: false,
        claimedPartId: null,
        alreadyClaimed: false,
        alreadyCollectedAll: false,
        equipped: false,
        error: err?.detail || t("rewards.gift_modal.default_error"),
      };
      this.render();
    }
  }

  async _equipDailyGiftPart(partId) {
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
      this._playSfx("sfx_equip_pop");
      if (this.giftUnboxModal) {
        this.giftUnboxModal.equipped = true;
      }
      this.render();
    } catch (_) {}
  }

  // ---- Encounter Lifecycle ----
  _collectStageAudioAssetIds(stage, variant = null) {
    const ids = [];
    const beat = this.worldManifest?.mission_dispatch?.[stage?.dispatch_beat_id];
    if (beat?.dispatch_cue?.audio?.asset_id) ids.push(beat.dispatch_cue.audio.asset_id);
    if (beat?.victory_cue?.audio?.asset_id) ids.push(beat.victory_cue.audio.asset_id);

    const pushVariantCues = (v) => {
      if (!v) return;
      for (const p of v.story_panels || []) {
        if (p?.cue?.audio?.asset_id) ids.push(p.cue.audio.asset_id);
      }
      if (v.payload?.prompt_cue?.audio?.asset_id) ids.push(v.payload.prompt_cue.audio.asset_id);
      if (v.payload?.question_cue?.audio?.asset_id) ids.push(v.payload.question_cue.audio.asset_id);
      if (v.payload?.closure_cue?.audio?.asset_id) ids.push(v.payload.closure_cue.audio.asset_id);
      for (const ob of v.payload?.onboarding_cues || []) {
        if (ob?.audio?.asset_id) ids.push(ob.audio.asset_id);
      }
      for (const rc of v.payload?.rule_check_templates || []) {
        if (rc?.prompt_cue?.audio?.asset_id) ids.push(rc.prompt_cue.audio.asset_id);
      }
    };
    pushVariantCues(variant);

    const isStatefulPuzzle =
      STATEFUL_PUZZLE_TYPES.has(variant?.interaction_type) ||
      stage?.stage_track === "logic_challenge";
    if (isStatefulPuzzle && this.stageManifest?.rule_feedback_catalog) {
      for (const entry of Object.values(this.stageManifest.rule_feedback_catalog)) {
        if (entry?.cue?.audio?.asset_id) {
          ids.push(entry.cue.audio.asset_id);
        }
      }
    }
    return ids;
  }

  async _startStageEncounter(stage, { resume = true } = {}) {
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
        this._refreshSessionStatusOnConflict();
      }
    }
  }

  _enterPuzzleBoardDirect() {
    this._clearEncounterTimers();
    this.sm.setPhase(TOP_PHASES.ENCOUNTER, SUB_PHASES.LOGIC_BOARD);
    this.puzzleController.mount(this.currentStage, this.checkpoint, this.currentVariant);
    this.questionReadyTs = performance.now();
    this.render();
  }

  async _resumeFromCheckpoint(checkpoint) {
    const stage = (this.stageManifest?.stages || []).find(
      (s) => s.stage_id === checkpoint.stage_id
    );
    if (!stage) {
      this.sm.setPhase(TOP_PHASES.STAGE_MAP, null);
      this.render();
      return;
    }
    this.currentStage = stage;
    this.currentVariant = checkpoint.active_variant || null;
    this.turnSeq = Number(checkpoint.last_turn_seq || 0);
    if (!this.currentVariant) {
      await this._startStageEncounter(stage, { resume: true });
      return;
    }
    await this._preloadVariantAudio(stage, this.currentVariant);
    if (STATEFUL_PUZZLE_TYPES.has(this.currentVariant?.interaction_type)) {
      this._enterPuzzleBoardDirect();
    } else {
      this._enterQuestionPhase({ flip: false });
    }
  }

  _collectStageZhAudioKeys(stage, variant = null) {
    const keys = this._collectStageAudioAssetIds(stage, variant);
    if (variant?.interaction_type === "chinese_quest_v1" && variant.variant_id) {
      keys.push(`zh_story_${variant.variant_id}`);
      keys.push(`zh_evidence_${variant.variant_id}`);
    }
    return keys;
  }

  async _preloadVariantAudio(stage, variant) {
    const ids = this._collectStageAudioAssetIds(stage, variant);
    const voiceMeta = getVoiceMeta();
    const langMeta = getLanguageMeta();
    const needsZhKeys =
      voiceMeta?.primary_audio_locale === "cmn-TW" ||
      voiceMeta?.secondary_audio_locale === "cmn-TW";
    const zhKeys = needsZhKeys ? this._collectStageZhAudioKeys(stage, variant) : [];
    await this.media.preloadStageAudio(
      this.stageManifest?.pack_version,
      this.stageManifest?.audio_manifest,
      ids,
      zhKeys,
      { voiceMeta, langMeta }
    );
  }

  _beginDispatchPhase() {
    this._clearEncounterTimers();
    this.subtitleLit = false;
    this.sm.setPhase(TOP_PHASES.ENCOUNTER, SUB_PHASES.DISPATCH);
    this.render();

    const beat = this.worldManifest?.mission_dispatch?.[this.currentStage?.dispatch_beat_id];
    const cue = beat?.dispatch_cue;
    const timings = this.sm.getAdaptiveTimings({
      isFirstStageEntryToday: Boolean(this.currentVariant?.is_first_stage_entry_today),
      scaffoldLevel: this.currentVariant?.scaffold_level || "L0",
    });

    this.media.playCueForVoice(cue, getVoiceMeta(), {
      langMeta: getLanguageMeta(),
      audioManifest: this.stageManifest?.audio_manifest || null,
      onAudioStart: () => {
        this.subtitleLit = false;
      },
      onSubtitleReveal: () => {
        if (this.sm.subPhase === SUB_PHASES.DISPATCH) {
          this.subtitleLit = true;
          this.render();
        }
      },
    });

    this._dispatchTimer = setTimeout(() => {
      if (this.sm.topPhase === TOP_PHASES.ENCOUNTER && this.sm.subPhase === SUB_PHASES.DISPATCH) {
        this._enterQuestionPhase({ flip: false });
      }
    }, timings.dispatchMs);
  }

  async _enterQuestionPhase({ flip = false } = {}) {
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
    this.render();

    // Preload new variant's cues if not yet cached
    await this._preloadVariantAudio(this.currentStage, this.currentVariant);

    const panels = this.currentVariant?.story_panels || [];
    const primaryCue =
      panels[0]?.cue ||
      this.currentVariant?.payload?.prompt_cue ||
      this.currentVariant?.payload?.question_cue ||
      null;

    this.media.playCueForVoice(primaryCue, getVoiceMeta(), {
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
    this.sm.armSwapGuard();
    this.questionReadyTs = performance.now();
    this.render();
  }

  _replayActiveCue(explicitCue = null) {
    if (!this.sm.canReplayAudio() && this.sm.subPhase !== SUB_PHASES.DISPATCH) {
      return;
    }
    if (
      [
        SUB_PHASES.LOGIC_ONBOARDING,
        SUB_PHASES.LOGIC_BOARD,
        SUB_PHASES.LOGIC_RULE_CHECK,
      ].includes(this.sm.subPhase)
    ) {
      this.puzzleController?.replayActiveAudio();
      return;
    }
    const isDispatch = this.sm.subPhase === SUB_PHASES.DISPATCH;
    const cue =
      explicitCue ||
      (isDispatch
        ? this.worldManifest?.mission_dispatch?.[this.currentStage?.dispatch_beat_id]?.dispatch_cue
        : this.currentVariant?.story_panels?.[0]?.cue ||
          this.currentVariant?.payload?.prompt_cue ||
          this.currentVariant?.payload?.question_cue);

    if (!cue?.audio?.asset_id) return;
    this.subtitleLit = false;
    this.render();
    this.media.playCueForVoice(cue, getVoiceMeta(), {
      langMeta: getLanguageMeta(),
      interactionType: isDispatch ? null : this.currentVariant?.interaction_type || null,
      variantId: isDispatch ? null : this.currentVariant?.variant_id || null,
      audioManifest: this.stageManifest?.audio_manifest || null,
      onSubtitleReveal: () => {
        this.subtitleLit = true;
        this.render();
      },
    });
  }

  _triggerHandDemo() {
    if (this.sm.topPhase !== TOP_PHASES.ENCOUNTER) return;
    const prevSub = this.sm.subPhase;
    this.sm.setSubPhase(SUB_PHASES.HAND_DEMO);
    this.render();
    this._handDemoTimer = setTimeout(() => {
      if (this.sm.topPhase === TOP_PHASES.ENCOUNTER && this.sm.subPhase === SUB_PHASES.HAND_DEMO) {
        this.sm.setSubPhase(prevSub === SUB_PHASES.HAND_DEMO ? SUB_PHASES.LOCK1_RELATION : prevSub);
        this.render();
      }
    }, 1400);
  }

  async _submitAnswer(lockStep, answerValue, optionIndex) {
    if (!this.sm.canAcceptAnswerTap()) {
      return;
    }
    this.sm.armTapCooldown();

    // Record rapid tap / position bias telemetry
    const behaviorEvents = this.sm.recordAnswerTap(optionIndex);
    for (const evt of behaviorEvents) {
      this.api.reportBehaviorTelemetry(evt.event_type, evt.payload, {
        profile_id: this.activeProfile?.profile_id,
        stage_id: this.currentStage?.stage_id,
        slot_id: this.currentVariant?.slot_id,
        variant_id: this.currentVariant?.variant_id,
      });
    }

    const latencyMs = Math.max(0, Math.round(performance.now() - this.questionReadyTs));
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
        this._handleStageClearedVictory(res);
        return;
      }

      if (res.is_correct) {
        this.closureSpec = null;
        this.closureMessage = null;

        if ((res.boss_hp_max || 0) > 0 && res.boss_hp_current < prevBossHp) {
          this._playSfx("sfx_boss_hit");
        } else {
          this._playSfx("sfx_correct");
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
            this.sm.armSwapGuard();
            this.questionReadyTs = performance.now();
            this.render();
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
              this.render();
              this._dispatchTimer = setTimeout(() => {
                this.bossPayoffMsg = null;
                this._enterQuestionPhase({ flip: true });
              }, 1200);
            } else {
              this._enterQuestionPhase({ flip: true });
            }
          }
        } else {
          this.guidedAnswer = null;
        }
        return;
      }

      // Wrong answer -> 2.0s CLOSURE_DEMO -> CARD_FLIP_SWAP to isomorphic next_variant
      this._playSfx("sfx_wrong_soft");
      this.closureSpec = res.closure_spec || {
        mode: "merge_demo",
        highlight_groups: this.currentVariant?.payload?.visual_groups || [],
        duration_ms: CLOSURE_DEMO_MS,
      };
      this.closureMessage =
        pickCueText(this.currentVariant?.payload?.closure_cue) ||
        t("encounter.two_lock_math.default_closure_msg");
      this.sm.setSubPhase(SUB_PHASES.CLOSURE_DEMO);
      this.render();
      if (
        this.currentVariant?.interaction_type === "english_quest_v1" ||
        this.currentVariant?.interaction_type === "chinese_quest_v1"
      ) {
        const cCue = this.currentVariant?.payload?.closure_cue;
        if (cCue?.audio?.asset_id) {
          this.media.playCueForVoice(cCue, getVoiceMeta(), {
            langMeta: getLanguageMeta(),
            interactionType: this.currentVariant?.interaction_type || null,
            variantId: this.currentVariant?.variant_id || null,
            isClosure: true,
            audioManifest: this.stageManifest?.audio_manifest || null,
          });
        }
      }

      const duration = Math.max(1200, Number(this.closureSpec?.duration_ms || CLOSURE_DEMO_MS));
      this._closureTimer = setTimeout(() => {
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
        this._enterQuestionPhase({ flip: true });
      }, duration);
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        this._refreshSessionStatusOnConflict();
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

  _handleStageClearedVictory(res) {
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

    this._playSfx("sfx_stage_clear");
    this.bossPayoffMsg = t("encounter.boss_arena.payoff_victory");
    this.bossPayoffIsVictory = true;
    this.sm.setPhase(TOP_PHASES.ENCOUNTER, SUB_PHASES.BOSS_PAYOFF);
    this.render();

    const beat = this.worldManifest?.mission_dispatch?.[this.currentStage?.dispatch_beat_id];
    if (beat?.victory_cue?.audio?.asset_id) {
      this.media.playCueForVoice(beat.victory_cue, getVoiceMeta(), {
        langMeta: getLanguageMeta(),
        audioManifest: this.stageManifest?.audio_manifest || null,
      });
    }

    this._dispatchTimer = setTimeout(() => {
      this.media.releaseStageAudio();
      this.bossPayoffMsg = null;
      this.bossPayoffIsVictory = false;
      this.lockerLayerFilter = "all";
      this.animateEquipLayer = null;
      this.sm.setPhase(TOP_PHASES.REWARD_EQUIP, null);
      this.render();
    }, 1600);
  }

  async _handlePuzzleSlotAdvance(nextVariant) {
    this._playSfx("sfx_correct");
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
    this.questionReadyTs = performance.now();
    this.render();
  }

  async _refreshSessionStatusOnConflict() {
    if (!this.sessionId) return;
    try {
      const hb = await this.api.heartbeat(this.sessionId, this._getLastTouchAgeSec(), "conflict");
      this.sm.setQuotaBanner(hb.ledger_status);
      if (hb.ui_phase === TOP_PHASES.LOCKED) {
        this._transitionToLocked(hb.ledger_status, hb.rest_remaining_sec);
      } else {
        this.sm.setPhase(TOP_PHASES.STAGE_MAP, null);
        this.render();
      }
    } catch (_) {}
  }

  // ---- Keyboard Shortcuts ----
  _handleKeyDown(e) {
    if (e.target && (e.target.tagName === "INPUT" || e.target.tagName === "TEXTAREA")) {
      return;
    }

    if (e.code === "Space") {
      if (this.sm.canReplayAudio()) {
        e.preventDefault();
        this._replayActiveCue();
      }
      return;
    }

    if (["1", "2", "3", "4"].includes(e.key)) {
      if (!this.sm.canAcceptAnswerTap()) return;
      const idx = Number(e.key) - 1;
      const v = this.currentVariant;
      if (!v) return;
      if (this.sm.subPhase === SUB_PHASES.LOCK1_RELATION) {
        const opts = v.payload?.lock1_options || [];
        if (opts[idx] !== undefined) {
          e.preventDefault();
          this._submitAnswer(1, opts[idx], idx);
        }
      } else if (this.sm.subPhase === SUB_PHASES.LOCK2_TENFRAME) {
        const opts = v.payload?.lock2_options || [];
        if (opts[idx] !== undefined) {
          e.preventDefault();
          this._submitAnswer(2, normalizeLock2Value(opts[idx]), idx);
        }
      } else if (
        this.sm.subPhase === SUB_PHASES.ECO_COMIC ||
        this.sm.subPhase === SUB_PHASES.ENGLISH_QUEST
      ) {
        const opts = v.payload?.options || [];
        if (opts[idx]) {
          e.preventDefault();
          this._submitAnswer(null, opts[idx].option_id, idx);
        }
      }
    }
  }

  // ---- Rendering ----
  _refreshChromeOnly() {
    const quotaSlot = this.rootEl.querySelector("#quota-banner-slot");
    if (quotaSlot) {
      renderQuotaBanner(quotaSlot, { quotaBanner: this.sm.quotaBanner, quota: this.quota });
    }
    const nudgeSlot = this.rootEl.querySelector("#nudge-bubble-slot");
    if (nudgeSlot) {
      renderNudgeBubble(nudgeSlot, {
        visible: this.nudgeVisible,
        onAcceptNudge: () => {
          this.nudgeVisible = false;
          this._replayActiveCue();
          this.render();
        },
      });
    }
  }

  render() {
    this.rootEl.dataset.phase = this.sm.topPhase;
    this.rootEl.dataset.subPhase = this.sm.subPhase || "";

    const offCfg = getOfflineConfig();
    if (this.sm.topPhase === TOP_PHASES.LOGIN) {
      let loginSlot = this.rootEl;
      if (offCfg) {
        const bannerHtml = this._renderOfflineBannerHtml(offCfg, {
          includeCompactLink: this.profiles.length > 0,
        });
        const preLoginSwitcher = offCfg.showDemoBanner
          ? ""
          : `<div class="mq-row" style="justify-content:flex-end;margin-bottom:8px;">${this._renderQuickSwitcherHtml({ scope: "login" })}</div>`;
        this.rootEl.innerHTML = `${bannerHtml}${preLoginSwitcher}<div id="login-scanner-slot"></div>`;
        this.rootEl.querySelector("#btn-reset-demo")?.addEventListener("pointerup", () => {
          this._handleResetDemo();
        });
        loginSlot = this.rootEl.querySelector("#login-scanner-slot");
      } else {
        this.rootEl.innerHTML = `
          <div class="mq-row" style="justify-content:flex-end;margin-bottom:8px;">
            ${this._renderQuickSwitcherHtml({ scope: "login" })}
          </div>
          <div id="login-scanner-slot"></div>
        `;
        loginSlot = this.rootEl.querySelector("#login-scanner-slot");
      }
      renderLoginScanner(loginSlot, {
        subPhase: this.sm.subPhase,
        profiles: this.profiles,
        matchedProfile: this._matchedProfile,
        statusMessage: this._loginStatusMsg,
        visionEnabled: !offCfg && Boolean(this.health?.vision_ready),
        worldManifest: this.worldManifest,
        isOffline: Boolean(offCfg),
        offlineMode: offCfg?.mode || null,
        parentHref: parentPageUrl(),
        onStartScan: () => this._handleStartFaceScan(),
        onConfirmProfile: (p) => this._startProfileSession(p, "face_scan"),
        onFallbackTap: (p) => this._startProfileSession(p, "fallback_tap"),
        onCreateStarterProfile: () => this._handleCreateStarterProfile(),
        onShowFallback: () => {
          this._scanAbort = true;
          this.sm.setPhase(TOP_PHASES.LOGIN, SUB_PHASES.FALLBACK_TAP);
          this._loginStatusMsg = t("login.scan_fallback_hint");
          this.render();
        },
      });
      this._bindQuickSwitcherEvents(this.rootEl);
      return;
    }

    if (this.sm.topPhase === TOP_PHASES.LOCKED) {
      this.rootEl.innerHTML = `<div id="locked-slot"></div>`;
      renderLockedOverlay(this.rootEl.querySelector("#locked-slot"), {
        subPhase: this.sm.subPhase,
        restRemainingSec: this.quota?.rest_remaining_sec || 0,
        profile: this.activeProfile || {},
        onSwitchSibling: () => this._endCurrentSessionAndLogout(),
        onResumeAfterRest: async () => {
          if (this.activeProfile) {
            await this._startProfileSession(this.activeProfile, "fallback_tap");
          }
        },
      });
      return;
    }

    const turnMins = Math.max(0, Math.ceil((this.quota?.turn_remaining_sec || 0) / 60));
    const dailyMins = Math.max(0, Math.ceil((this.quota?.active_remaining_sec || 0) / 60));
    const stageMapBannerHtml =
      offCfg && this.sm.topPhase === TOP_PHASES.STAGE_MAP && offCfg.showDemoBanner
        ? this._renderOfflineBannerHtml(offCfg, { includeCompactLink: false })
        : "";
    const compactParentBtnHtml =
      offCfg && this.sm.topPhase === TOP_PHASES.STAGE_MAP && !offCfg.showDemoBanner
        ? `<a href="${esc(parentPageUrl())}" class="mq-btn mq-btn-secondary" data-testid="btn-open-parent">${esc(t("common.offline_parent_link"))}</a>`
        : "";

    this.rootEl.innerHTML = `
      ${stageMapBannerHtml}
      <header class="mq-topbar">
        <div class="mq-topbar-left">
          <div class="mq-topbar-avatar" id="topbar-mini-doll"></div>
          <div>
            <div style="font-weight:900;font-size:1.15rem;">
              ${esc(this.activeProfile?.display_name || t("common.default_captain_label"))}
            </div>
            <div style="font-size:0.85rem;color:var(--ink-muted);font-weight:700;">
              ${esc(t("common.quota_summary", { turnMins: formatNumber(turnMins), dailyMins: formatNumber(dailyMins) }))}
            </div>
          </div>
        </div>
        <div class="mq-topbar-actions">
          ${compactParentBtnHtml}
          ${
            this.sm.topPhase === TOP_PHASES.ENCOUNTER
              ? `<button type="button" id="btn-back-map" class="mq-btn mq-btn-secondary">${esc(t("common.back_map"))}</button>`
              : `<button type="button" id="btn-switch-player" class="mq-btn mq-btn-secondary">${esc(t("common.switch_player"))}</button>`
          }
        </div>
      </header>
      <div id="quota-banner-slot"></div>
      <div id="nudge-bubble-slot"></div>
      <main id="workspace-main" style="display:flex;flex-direction:column;gap:16px;"></main>
    `;

    this.rootEl.querySelector("#btn-reset-demo")?.addEventListener("pointerup", () => {
      this._handleResetDemo();
    });
    if (stageMapBannerHtml) {
      this._bindQuickSwitcherEvents(this.rootEl);
    }

    renderPaperDollSvg(this.rootEl.querySelector("#topbar-mini-doll"), {
      profile: this.activeProfile || {},
      equippedParts: this.activeProfile?.equipped_parts || {},
      avatarPartsCatalog: this.worldManifest?.avatar_parts || {},
      charactersCatalog: this.worldManifest?.characters || {},
      worldSha8: this.worldManifest?.world_assets_sha8 || "",
      size: 56,
    });
    this._refreshChromeOnly();

    this.rootEl.querySelector("#btn-switch-player")?.addEventListener("pointerup", () => {
      this._playSfx("sfx_click");
      this._endCurrentSessionAndLogout();
    });
    this.rootEl.querySelector("#btn-back-map")?.addEventListener("pointerup", () => {
      this._playSfx("sfx_click");
      this._clearEncounterTimers();
      this.media.releaseStageAudio();
      this.pendingResumeStageId = null;
      this.pendingOverwriteStage = null;
      this.sm.setPhase(TOP_PHASES.STAGE_MAP, null);
      this.render();
    });

    const mainEl = this.rootEl.querySelector("#workspace-main");

    if (this.sm.topPhase === TOP_PHASES.STAGE_MAP) {
      this._renderStageMap(mainEl);
    } else if (this.sm.topPhase === TOP_PHASES.GEAR_LOCKER) {
      renderGearLocker(mainEl, {
        mode: "GEAR_LOCKER",
        profile: this.activeProfile || {},
        worldManifest: this.worldManifest || {},
        lockerRemainingSec: this._lockerRemainingSec,
        totalStars: this.totalStars,
        activeModeTab: this.lockerModeTab,
        activeLayerFilter: this.lockerLayerFilter,
        animateEquipLayer: this.animateEquipLayer,
        outfits: this.outfits,
        selectedOutfitSlot: this.selectedOutfitSlot,
        secretBase: this.secretBase,
        rewardDaysCompleted: this.rewardDaysCompleted,
        selectedSecretBaseSlot: this.selectedSecretBaseSlot,
        onModeTabChange: (nextMode) => {
          this.lockerModeTab = nextMode === "secret_base" ? "secret_base" : "outfit";
          this.render();
        },
        onLayerFilterChange: (nextLayer) => {
          this.lockerLayerFilter = nextLayer;
          this.render();
        },
        onEquipChange: (nextEq, src, layer) => this._handleEquipChange(nextEq, src, layer),
        onPartnerChange: (nextPartnerId) => this._handlePartnerChange(nextPartnerId),
        onApplyOutfit: (slotIdx) => this._applyFavoriteOutfit(slotIdx),
        onSaveOutfit: (slotIdx) => this._saveFavoriteOutfit(slotIdx),
        onSelectSecretBaseSlot: (slotIdx) => {
          this.selectedSecretBaseSlot = slotIdx;
          this.render();
        },
        onSecretBaseChange: (nextBase) => this._handleSecretBaseChange(nextBase),
        onPlaySfx: (sfxId) => this._playSfx(sfxId),
        onDone: () => this._exitGearLocker(),
      });
      this.animateEquipLayer = null;
    } else if (this.sm.topPhase === TOP_PHASES.REWARD_EQUIP) {
      renderGearLocker(mainEl, {
        mode: "REWARD_EQUIP",
        profile: this.activeProfile || {},
        worldManifest: this.worldManifest || {},
        newlyUnlockedParts: this.newlyUnlockedParts,
        totalStars: this.totalStars,
        activeLayerFilter: this.lockerLayerFilter,
        animateEquipLayer: this.animateEquipLayer,
        onLayerFilterChange: (nextLayer) => {
          this.lockerLayerFilter = nextLayer;
          this.render();
        },
        onEquipChange: (nextEq, src, layer) => this._handleEquipChange(nextEq, src, layer),
        onPartnerChange: (nextPartnerId) => this._handlePartnerChange(nextPartnerId),
        onPlaySfx: (sfxId) => this._playSfx(sfxId),
        onDone: () => {
          this.animateEquipLayer = null;
          this.sm.setPhase(TOP_PHASES.STAGE_MAP, null);
          this.render();
        },
      });
      this.animateEquipLayer = null;
    } else if (this.sm.topPhase === TOP_PHASES.ENCOUNTER) {
      this._renderEncounter(mainEl);
    }
  }

  _resolveBossMeta() {
    const bosses = this.worldManifest?.bosses || {};
    return (
      (this.currentStage?.boss_id && bosses[this.currentStage.boss_id]) ||
      Object.values(bosses).find((b) => b?.stage_id === this.currentStage?.stage_id) ||
      Object.values(bosses)[0] ||
      {}
    );
  }

  _renderRetroactiveStarToastHtml() {
    if (!Array.isArray(this.retroactiveStarParts) || this.retroactiveStarParts.length === 0) {
      return "";
    }
    const langMeta = getLanguageMeta();
    const catalog = this.worldManifest?.avatar_parts || {};
    const names = this.retroactiveStarParts
      .map((pid) => (catalog[pid] ? pickLocalized(catalog[pid], "name") : pid))
      .slice(0, 4)
      .join(langMeta.hide_zh_hints ? ", " : "、");
    const extraCount =
      this.retroactiveStarParts.length > 4
        ? t("stage_map.daily_missions.retro_extra", {
            count: formatNumber(this.retroactiveStarParts.length - 4),
          })
        : "";
    return `
      <div class="mq-retro-toast" data-testid="retroactive-star-toast" role="status">
        <div class="mq-row" style="gap:12px;">
          <span class="mq-pill" style="background:#FFF1B8;border-color:#C9981B;">${esc(t("stage_map.daily_missions.retro_badge"))}</span>
          <span style="font-weight:800;">
            ${esc(
              t("stage_map.daily_missions.retro_toast", {
                stars: formatNumber(this.totalStars),
                names,
                extra: extraCount,
              })
            )}
          </span>
        </div>
        <button type="button" id="btn-dismiss-retro-toast" class="mq-btn mq-btn-secondary" style="padding:10px 18px;">
          ${esc(t("stage_map.daily_missions.retro_dismiss_btn"))}
        </button>
      </div>
    `;
  }

  _renderDailyMissionsBarHtml(stages, { isTwilightOrGrace = false, parkedStageId = null } = {}) {
    const snap = this.dailyMissions;
    if (!snap || !Array.isArray(snap.missions)) {
      return "";
    }
    const langMeta = getLanguageMeta();
    const giftCount = Number(this.unclaimedGiftCount || 0);
    const completedCount = Number(snap.completed_count || 0);
    const missionsCopy = this.worldManifest?.rewards_copy?.missions || {};

    const chipsHtml = snap.missions
      .map((m) => {
        const done = Boolean(m.completed);
        const missionCopy = missionsCopy[m.kind];
        const missionTitle =
          (missionCopy && pickLocalized(missionCopy, "title")) ||
          pickLocalized(m, "title") ||
          m.kind;
        if (m.kind === "animal_helper_review") {
          const targetSid = m.target_stage_id || "";
          const targetStg = stages.find((s) => s.stage_id === targetSid);
          const helperDisabled = isTwilightOrGrace && targetSid !== parkedStageId;
          const stageTitle = targetStg ? pickLocalized(targetStg, "title") : "";
          const stageLabel = stageTitle
            ? langMeta.hide_zh_hints
              ? `(${stageTitle})`
              : `（${stageTitle}）`
            : "";
          return `
            <div class="mq-mission-chip" data-kind="animal_helper_review" data-completed="${done ? "true" : "false"}" data-testid="mission-chip-animal_helper_review">
              <div class="mq-mission-chip-text">
                <div class="mq-mission-title">🐾 ${esc(missionTitle)}</div>
                <div class="mq-mission-sub">${esc(stageLabel || t("stage_map.daily_missions.helper_default_sub"))}</div>
              </div>
              ${
                done
                  ? `<span class="mq-mission-done-pill">${esc(t("stage_map.daily_missions.done_pill"))}</span>`
                  : `<button
                      type="button"
                      id="btn-mission-helper"
                      class="mq-btn mq-btn-primary mq-mission-helper-btn"
                      data-target-stage="${esc(targetSid)}"
                      data-testid="btn-mission-helper"
                      ${helperDisabled ? "disabled" : ""}
                    >${esc(t("stage_map.daily_missions.helper_go_btn"))}</button>`
              }
            </div>
          `;
        }

        const icon = m.kind === "explore_new" ? "🗺️" : "⭐";
        const progressLabel = done
          ? t("stage_map.daily_missions.done_pill")
          : `${formatNumber(Number(m.current_count || 0))} / ${formatNumber(Number(m.target_count || 1))}`;
        return `
          <div class="mq-mission-chip" data-kind="${esc(m.kind)}" data-completed="${done ? "true" : "false"}" data-testid="mission-chip-${esc(m.kind)}">
            <div class="mq-mission-chip-text">
              <div class="mq-mission-title">${icon} ${esc(missionTitle)}</div>
            </div>
            <span class="${done ? "mq-mission-done-pill" : "mq-mission-progress-pill"}">${esc(progressLabel)}</span>
          </div>
        `;
      })
      .join("");

    const giftBtnText =
      giftCount > 1
        ? t("stage_map.daily_missions.open_gift_multi", { count: formatNumber(giftCount) })
        : t("stage_map.daily_missions.open_gift_btn");

    return `
      <section class="mq-card mq-mission-bar" data-testid="daily-missions-bar">
        <div class="mq-mission-bar-header">
          <div class="mq-row" style="gap:10px;">
            <span class="mq-pill" style="background:#FFF1B8;border-color:#C9981B;">${esc(t("stage_map.daily_missions.title", { done: formatNumber(completedCount), total: formatNumber(3) }))}</span>
            <span class="mq-pill">${esc(t("stage_map.daily_missions.days_pill", { days: formatNumber(Math.max(0, Number(this.rewardDaysCompleted) || 0)) }))}</span>
            <span class="mq-pill">${esc(t("stage_map.daily_missions.stars_pill", { stars: formatNumber(Math.max(0, Number(this.totalStars) || 0)) }))}</span>
          </div>
          ${
            giftCount > 0
              ? `
                <button
                  type="button"
                  id="btn-open-daily-gift"
                  class="mq-btn mq-btn-gold mq-gift-cta"
                  data-testid="btn-open-daily-gift"
                >
                  ${esc(giftBtnText)}
                </button>
              `
              : ""
          }
        </div>
        <div class="mq-mission-chips">
          ${chipsHtml}
        </div>
      </section>
    `;
  }

  _renderDailyGiftUnboxModalHtml() {
    const modal = this.giftUnboxModal;
    if (!modal) return "";

    const confettiColors = ["#FF8C42", "#F7C948", "#F47C98", "#58B970", "#4A90E2"];
    const confettiHtml =
      !modal.loading && !modal.error
        ? `<div class="mq-confetti-layer" aria-hidden="true">${Array.from(
            { length: 12 },
            (_, idx) =>
              `<span class="mq-confetti-piece" style="--c:${confettiColors[idx % confettiColors.length]};--x:${8 + idx * 7.5}%;--d:${(idx % 5) * 90}ms;"></span>`
          ).join("")}</div>`
        : "";

    let bodyHtml = "";
    if (modal.loading) {
      bodyHtml = `
        <div class="mq-pill">${esc(t("rewards.gift_modal.badge"))}</div>
        <h2 style="margin:8px 0;">${esc(t("rewards.gift_modal.loading_title"))}</h2>
      `;
    } else if (modal.error) {
      bodyHtml = `
        <div class="mq-pill">${esc(t("rewards.gift_modal.error_title"))}</div>
        <h2 style="margin:8px 0;">${esc(modal.error)}</h2>
        <button type="button" id="btn-close-daily-gift" class="mq-btn mq-btn-secondary" data-testid="btn-close-daily-gift">
          ${esc(t("rewards.gift_modal.done_btn"))}
        </button>
      `;
    } else if (modal.claimedPartId) {
      const part = this.worldManifest?.avatar_parts?.[modal.claimedPartId] || null;
      const imgUrl = part?.asset_path
        ? worldAssetUrl(part.asset_path, this.worldManifest?.world_assets_sha8 || "")
        : "";
      const partName = (part && pickLocalized(part, "name")) || modal.claimedPartId;
      bodyHtml = `
        <div class="mq-pill" style="background:#FFF1B8;border-color:#C9981B;">${esc(t("rewards.gift_modal.badge"))}</div>
        <h2 style="margin:6px 0 4px;">${esc(t("rewards.gift_modal.unbox_title"))}</h2>
        ${
          imgUrl
            ? `
              <div class="mq-gift-artwork-frame">
                <img src="${esc(imgUrl)}" alt="${esc(partName)}" width="136" height="136" />
              </div>
            `
            : ""
        }
        <div class="mq-gift-part-name" data-testid="gift-claimed-part-name">${esc(partName)}</div>
        <p style="margin:0;color:var(--ink-muted);font-weight:700;">
          ${esc(t("rewards.gift_modal.unbox_sub"))}
        </p>
        <div class="mq-row" style="justify-content:center;margin-top:8px;">
          <button
            type="button"
            id="btn-equip-daily-gift"
            class="mq-btn mq-btn-green"
            data-testid="btn-equip-daily-gift"
            ${modal.equipped ? "disabled" : ""}
          >
            ${esc(modal.equipped ? t("rewards.gift_modal.equipped_btn") : t("rewards.gift_modal.equip_btn"))}
          </button>
          <button
            type="button"
            id="btn-close-daily-gift"
            class="mq-btn mq-btn-secondary"
            data-testid="btn-close-daily-gift"
          >
            ${esc(t("rewards.gift_modal.stash_btn"))}
          </button>
        </div>
      `;
    } else {
      const msg = modal.alreadyCollectedAll
        ? t("rewards.gift_modal.all_collected_msg")
        : t("rewards.gift_modal.already_claimed_msg");
      bodyHtml = `
        <div class="mq-pill" style="background:#FFF1B8;border-color:#C9981B;">${esc(t("rewards.gift_modal.celebrate_badge"))}</div>
        <h2 style="margin:8px 0 4px;">${esc(t("rewards.gift_modal.celebrate_title"))}</h2>
        <div class="mq-gift-sticker-celebrate" aria-hidden="true">🌟🎖️🌟</div>
        <p style="margin:0;color:var(--ink-muted);font-weight:700;">${esc(msg)}</p>
        <div class="mq-row" style="justify-content:center;margin-top:8px;">
          <button
            type="button"
            id="btn-close-daily-gift"
            class="mq-btn mq-btn-primary"
            data-testid="btn-close-daily-gift"
          >
            ${esc(t("rewards.gift_modal.done_all_btn"))}
          </button>
        </div>
      `;
    }

    return `
      <div class="mq-modal-backdrop" data-testid="daily-gift-unbox-modal" role="dialog" aria-modal="true">
        <div class="mq-card mq-gift-modal">
          ${confettiHtml}
          ${bodyHtml}
        </div>
      </div>
    `;
  }

  _renderStageMap(mainEl) {
    const stages = [...(this.stageManifest?.stages || [])].sort((a, b) => a.order - b.order);
    const manifestChapters = Array.isArray(this.stageManifest?.chapters)
      ? [...this.stageManifest.chapters].sort((a, b) => a.chapter_index - b.chapter_index)
      : [];

    const chapterOf = (stg) => {
      const explicit = Number(stg?.chapter);
      if (Number.isInteger(explicit) && explicit >= 1) return explicit;
      return Math.max(1, Math.ceil((Number(stg?.order) || 1) / 5));
    };

    const chaptersByIdx = new Map();
    const chapterMetaByIdx = new Map();

    const langMeta = getLanguageMeta();
    const showVerticalZh = !langMeta.hide_zh_hints;

    if (manifestChapters.length > 0) {
      for (const ch of manifestChapters) {
        const idx = Number(ch.chapter_index);
        if (idx >= 1) {
          chaptersByIdx.set(idx, []);
          chapterMetaByIdx.set(idx, ch);
        }
      }
    } else {
      for (let i = 1; i <= DEFAULT_CHAPTER_TITLES.length; i += 1) {
        chaptersByIdx.set(i, []);
        chapterMetaByIdx.set(i, {
          chapter_index: i,
          title_zh: DEFAULT_CHAPTER_TITLES[i - 1],
          title_ivs: DEFAULT_CHAPTER_TITLES[i - 1],
          title_en: t("stage_map.chapter_num", { num: formatNumber(i) }),
        });
      }
    }

    for (const stg of stages) {
      const chIdx = chapterOf(stg);
      if (!chaptersByIdx.has(chIdx)) {
        chaptersByIdx.set(chIdx, []);
        chapterMetaByIdx.set(chIdx, {
          chapter_index: chIdx,
          title_zh: `第 ${chIdx} 章`,
          title_ivs: `第 ${chIdx} 章`,
          title_en: t("stage_map.chapter_num", { num: formatNumber(chIdx) }),
        });
      }
      chaptersByIdx.get(chIdx).push(stg);
    }

    const sortedChapterIndices = [...chaptersByIdx.keys()].sort((a, b) => a - b);

    const isCoreTrack = (s) => !s.stage_track || s.stage_track === "core";

    if (this.activeChapter === null) {
      const cpStage = this.checkpoint
        ? stages.find((s) => s.stage_id === this.checkpoint.stage_id)
        : null;
      const coreStagesAll = stages.filter(isCoreTrack);
      const frontierCore = coreStagesAll.find((s) => {
        const st = s.progress?.status || "available";
        return st === "available" || st === "in_progress";
      });
      if (cpStage) {
        this.activeChapter = chapterOf(cpStage);
      } else if (frontierCore) {
        this.activeChapter = chapterOf(frontierCore);
      } else if (coreStagesAll.length > 0 && coreStagesAll.every((s) => s.progress?.status === "cleared")) {
        this.activeChapter = chapterOf(coreStagesAll[coreStagesAll.length - 1]);
      } else {
        this.activeChapter = sortedChapterIndices[0] || 1;
      }
    }

    const CHAPTERS_PER_PAGE = 10;
    const totalPages = Math.max(1, Math.ceil(sortedChapterIndices.length / CHAPTERS_PER_PAGE));
    const activePos = Math.max(0, sortedChapterIndices.indexOf(this.activeChapter));
    const currentPage = Math.floor(activePos / CHAPTERS_PER_PAGE);
    const pageChapterIndices = sortedChapterIndices.slice(
      currentPage * CHAPTERS_PER_PAGE,
      (currentPage + 1) * CHAPTERS_PER_PAGE
    );

    const chapterPagerHtml =
      totalPages > 1
        ? `
          <div class="mq-chapter-pager" role="group" aria-label="${esc(t("stage_map.chapter_pager_label"))}" data-testid="chapter-pager">
            ${Array.from({ length: totalPages }, (_, pIdx) => {
              const slice = sortedChapterIndices.slice(
                pIdx * CHAPTERS_PER_PAGE,
                (pIdx + 1) * CHAPTERS_PER_PAGE
              );
              const firstCh = slice[0];
              const lastCh = slice[slice.length - 1];
              const pressed = pIdx === currentPage;
              return `
                <button
                  type="button"
                  class="mq-btn mq-chapter-page-btn ${pressed ? "mq-btn-blue" : "mq-btn-secondary"}"
                  data-chapter-page="${pIdx}"
                  data-testid="chapter-page-${pIdx}"
                  aria-pressed="${pressed ? "true" : "false"}"
                >
                  ${esc(t("stage_map.chapter_range", { start: formatNumber(firstCh), end: formatNumber(lastCh) }))}
                </button>
              `;
            }).join("")}
          </div>
        `
        : "";

    const visibleStages = chaptersByIdx.get(this.activeChapter) || [];
    const coreStages = visibleStages.filter(isCoreTrack);
    const logicStages = visibleStages.filter((s) => s.stage_track === "logic_challenge");
    const englishStages = visibleStages.filter((s) => s.stage_track === "english_quest");
    const chineseStages = visibleStages.filter((s) => s.stage_track === "chinese_quest");
    const parallelTrackCount =
      (logicStages.length > 0 ? 1 : 0) +
      (englishStages.length > 0 ? 1 : 0) +
      (chineseStages.length > 0 ? 1 : 0);
    const bandTrackClasses = [
      parallelTrackCount >= 2 ? "has-dual-tracks" : "",
      parallelTrackCount >= 3 ? "has-triple-tracks" : "",
    ]
      .filter(Boolean)
      .join(" ");

    const lockerUsed = Number(this.quota?.locker_visits_this_turn || 0) >= 1;
    const isTwilightOrGrace =
      this.quota?.ledger_status === "twilight" || this.quota?.ledger_status === "grace";
    const parkedStageId = this.checkpoint?.stage_id || null;

    const retroToastHtml = this._renderRetroactiveStarToastHtml();
    const dailyMissionsHtml = this._renderDailyMissionsBarHtml(stages, {
      isTwilightOrGrace,
      parkedStageId,
    });
    const giftModalHtml = this._renderDailyGiftUnboxModalHtml();

    const hqName =
      (this.worldManifest?.hq_name_en ? pickLocalized(this.worldManifest, "hq_name") : null) ||
      t("common.default_hq_name");

    mainEl.innerHTML = `
      ${retroToastHtml}
      <div class="mq-stage-map-top-row">
        ${dailyMissionsHtml}
        <div id="secret-base-mini-slot" class="mq-stage-map-mini-slot"></div>
      </div>
      <section class="mq-card mq-stage-map-card" data-testid="stage-map">
        <div class="mq-row" style="justify-content:space-between;margin-bottom:8px;">
          <div class="mq-row" style="gap:10px;">
            <span class="mq-pill">${esc(hqName)}</span>
            <h1 style="margin:0;font-size:1.3rem;">${esc(t("stage_map.choose_stage"))}</h1>
          </div>
          ${chapterPagerHtml}
          <button
            type="button"
            id="btn-open-locker"
            class="mq-btn mq-btn-gold"
            data-testid="btn-open-locker"
            ${lockerUsed ? "disabled" : ""}
          >
            ${esc(lockerUsed ? t("stage_map.locker_used_btn") : t("stage_map.open_locker_btn"))}
          </button>
        </div>

        <div class="mq-chapter-tabs" role="tablist" aria-label="${esc(t("stage_map.chapter_tabs_label"))}">
          ${pageChapterIndices
            .map((ch) => {
              const chStages = chaptersByIdx.get(ch) || [];
              const chCoreStages = chStages.filter(isCoreTrack);
              const clearedCount = chCoreStages.filter(
                (s) => s.progress?.status === "cleared"
              ).length;
              const selected = this.activeChapter === ch;
              const chMeta = chapterMetaByIdx.get(ch) || {};
              const chTitle =
                pickLocalized(chMeta, "title") ||
                t("stage_map.chapter_num", { num: formatNumber(ch) });
              return `
                <button
                  type="button"
                  role="tab"
                  aria-selected="${selected ? "true" : "false"}"
                  class="mq-chapter-tab"
                  data-chapter-tab="${ch}"
                  data-testid="chapter-tab-${ch}"
                >
                  <span>${esc(chTitle)}</span>
                  <span style="font-size:0.82rem;opacity:0.9;">${esc(t("stage_map.cleared_count", { cleared: formatNumber(clearedCount), total: formatNumber(chCoreStages.length) }))}</span>
                </button>
              `;
            })
            .join("")}
        </div>

        <div class="mq-stage-grid">
          ${coreStages
            .map((stg) => {
              const status = stg.progress?.status || "available";
              const stars = Number(stg.progress?.stars || 0);
              const locked = status === "locked";
              const isParked = parkedStageId === stg.stage_id;
              const disabled = locked || (isTwilightOrGrace && !isParked);
              const starText = "★".repeat(stars) + "☆".repeat(Math.max(0, 3 - stars));
              const stgTitle = pickLocalized(stg, "title") || stg.stage_id;
              return `
                <article
                  class="mq-stage-card ${isParked ? "is-parked" : ""}"
                  data-status="${esc(status)}"
                  data-has-checkpoint="${isParked ? "true" : "false"}"
                  data-stage-id="${esc(stg.stage_id)}"
                  data-testid="stage-card-${esc(stg.stage_id)}"
                >
                  <div>
                    <div class="mq-row" style="justify-content:space-between;">
                      <span class="mq-pill">${esc(t("stage_map.stage_num", { num: formatNumber(stg.order) }))}</span>
                      <span class="mq-stars">${esc(starText)}</span>
                    </div>
                    <div class="mq-stage-title-row">
                      <h2 style="margin:0;font-size:1.02rem;line-height:1.3;min-width:0;overflow-wrap:anywhere;">${esc(stgTitle)}</h2>
                      ${
                        showVerticalZh
                          ? `<div class="mq-stage-zh zh-vertical" data-testid="stage-zh-${esc(stg.stage_id)}">${formatVerticalZhHtml(stg.title_ivs || stg.title_zh)}</div>`
                          : ""
                      }
                    </div>
                  </div>
                  <button
                    type="button"
                    class="mq-btn ${locked ? "mq-btn-secondary" : "mq-btn-primary"}"
                    data-start-stage="${esc(stg.stage_id)}"
                    data-testid="btn-start-${esc(stg.stage_id)}"
                    ${disabled ? "disabled" : ""}
                  >
                    ${esc(
                      locked
                        ? t("stage_map.locked")
                        : isTwilightOrGrace && !isParked
                        ? t("stage_map.twilight_locked")
                        : isParked
                        ? t("stage_map.continue_parked")
                        : status === "cleared"
                        ? t("stage_map.replay_stage")
                        : t("stage_map.start_core")
                    )}
                  </button>
                </article>
              `;
            })
            .join("")}
        </div>

        ${
          parallelTrackCount > 0
            ? `
          <div class="mq-logic-stage-band ${bandTrackClasses}" data-testid="logic-stage-band">
            ${logicStages
              .map((stg) => {
                const status = stg.progress?.status || "available";
                const stars = Number(stg.progress?.stars || 0);
                const locked = status === "locked";
                const isParked = parkedStageId === stg.stage_id;
                const disabled = locked || (isTwilightOrGrace && !isParked);
                const starText = "★".repeat(stars) + "☆".repeat(Math.max(0, 3 - stars));
                const showResumeBar = isParked && this.pendingResumeStageId === stg.stage_id;
                const prereqStage = stg.unlock_after_stage_id
                  ? stages.find((s) => s.stage_id === stg.unlock_after_stage_id)
                  : null;
                const lockedLabel = prereqStage
                  ? t("stage_map.prereq_stage", { num: formatNumber(prereqStage.order) })
                  : t("stage_map.locked");
                const stgTitle = pickLocalized(stg, "title") || stg.stage_id;

                return `
                  <article
                    class="mq-logic-card ${isParked ? "is-parked" : ""}"
                    data-status="${esc(status)}"
                    data-has-checkpoint="${isParked ? "true" : "false"}"
                    data-stage-id="${esc(stg.stage_id)}"
                    data-testid="stage-card-${esc(stg.stage_id)}"
                  >
                    <div class="mq-logic-card-info">
                      <span class="mq-pill" style="background:#E6DDF7;border-color:#B195E2;color:#4B2E83;">
                        ${esc(t("stage_map.logic_badge"))}
                      </span>
                      ${
                        isParked
                          ? `<span class="mq-pill" style="background:#FFF1B8;border-color:#C9981B;" data-testid="parked-checkpoint-badge">${esc(t("stage_map.parked_badge"))}</span>`
                          : ""
                      }
                      <div style="min-width:0;">
                        <div style="font-weight:900;font-size:1.05rem;">${esc(stgTitle)}</div>
                        <div style="font-size:0.85rem;color:var(--ink-muted);font-weight:700;">
                          ${esc(t("stage_map.logic_sub"))} · ${esc(starText)}
                        </div>
                      </div>
                      ${
                        showVerticalZh
                          ? `<div class="mq-logic-zh zh-vertical" data-testid="stage-zh-${esc(stg.stage_id)}">${formatVerticalZhHtml(stg.title_ivs || stg.title_zh)}</div>`
                          : ""
                      }
                    </div>

                    ${
                      showResumeBar
                        ? `
                      <div class="mq-logic-resume-bar" data-testid="logic-resume-bar">
                        <button
                          type="button"
                          class="mq-btn mq-btn-green"
                          data-resume-continue="${esc(stg.stage_id)}"
                          data-testid="btn-resume-continue"
                        >
                          ${esc(t("stage_map.resume_continue_btn"))}
                        </button>
                        <button
                          type="button"
                          class="mq-btn mq-btn-secondary"
                          data-resume-restart="${esc(stg.stage_id)}"
                          data-testid="btn-resume-restart"
                          ${isTwilightOrGrace ? "disabled" : ""}
                        >
                          ${esc(t("stage_map.resume_restart_btn"))}
                        </button>
                      </div>
                    `
                        : `
                      <button
                        type="button"
                        class="mq-btn ${locked ? "mq-btn-secondary" : "mq-btn-blue"}"
                        data-start-stage="${esc(stg.stage_id)}"
                        data-testid="btn-start-${esc(stg.stage_id)}"
                        ${disabled ? "disabled" : ""}
                      >
                        ${esc(
                          locked
                            ? lockedLabel
                            : isTwilightOrGrace && !isParked
                            ? t("stage_map.twilight_locked")
                            : isParked
                            ? t("stage_map.continue_challenge")
                            : status === "cleared"
                            ? t("stage_map.replay_stage")
                            : t("stage_map.start_logic")
                        )}
                      </button>
                    `
                    }
                  </article>
                `;
              })
              .join("")}
            ${englishStages
              .map((stg) => {
                const status = stg.progress?.status || "available";
                const stars = Number(stg.progress?.stars || 0);
                const locked = status === "locked";
                const isParked = parkedStageId === stg.stage_id;
                const disabled = locked || (isTwilightOrGrace && !isParked);
                const starText = "★".repeat(stars) + "☆".repeat(Math.max(0, 3 - stars));
                const prereqStage = stg.unlock_after_stage_id
                  ? stages.find((s) => s.stage_id === stg.unlock_after_stage_id)
                  : null;
                const lockedLabel = prereqStage
                  ? t("stage_map.prereq_english")
                  : t("stage_map.locked");
                const stgTitle = pickLocalized(stg, "title") || stg.stage_id;

                return `
                  <article
                    class="mq-logic-card mq-english-card ${isParked ? "is-parked" : ""}"
                    data-status="${esc(status)}"
                    data-has-checkpoint="${isParked ? "true" : "false"}"
                    data-stage-id="${esc(stg.stage_id)}"
                    data-testid="stage-card-${esc(stg.stage_id)}"
                  >
                    <div class="mq-logic-card-info">
                      <span class="mq-pill mq-eng-badge">
                        ${esc(t("stage_map.english_badge"))}
                      </span>
                      <div style="min-width:0;">
                        <div style="font-weight:900;font-size:1.05rem;">${esc(stgTitle)}</div>
                        <div style="font-size:0.85rem;color:var(--ink-muted);font-weight:700;">
                          ${esc(t("stage_map.english_sub"))} · ${esc(starText)}
                        </div>
                      </div>
                      ${
                        showVerticalZh
                          ? `<div class="mq-logic-zh zh-vertical" data-testid="stage-zh-${esc(stg.stage_id)}">${formatVerticalZhHtml(stg.title_ivs || stg.title_zh)}</div>`
                          : ""
                      }
                    </div>

                    <button
                      type="button"
                      class="mq-btn ${locked ? "mq-btn-secondary" : "mq-btn-green"}"
                      data-start-stage="${esc(stg.stage_id)}"
                      data-testid="btn-start-${esc(stg.stage_id)}"
                      ${disabled ? "disabled" : ""}
                    >
                      ${esc(
                        locked
                          ? lockedLabel
                          : isTwilightOrGrace && !isParked
                          ? t("stage_map.twilight_locked")
                          : isParked
                          ? t("stage_map.continue_challenge")
                          : status === "cleared"
                          ? t("stage_map.replay_stage")
                          : t("stage_map.start_english")
                      )}
                    </button>
                  </article>
                `;
              })
              .join("")}
            ${chineseStages
              .map((stg) => {
                const status = stg.progress?.status || "available";
                const stars = Number(stg.progress?.stars || 0);
                const locked = status === "locked";
                const isParked = parkedStageId === stg.stage_id;
                const disabled = locked || (isTwilightOrGrace && !isParked);
                const starText = "★".repeat(stars) + "☆".repeat(Math.max(0, 3 - stars));
                const prereqStage = stg.unlock_after_stage_id
                  ? stages.find((s) => s.stage_id === stg.unlock_after_stage_id)
                  : null;
                const lockedLabel = prereqStage
                  ? t("stage_map.prereq_prev")
                  : t("stage_map.locked");
                const stgTitle = pickLocalized(stg, "title") || stg.stage_id;

                return `
                  <article
                    class="mq-logic-card mq-chinese-card ${isParked ? "is-parked" : ""}"
                    data-status="${esc(status)}"
                    data-has-checkpoint="${isParked ? "true" : "false"}"
                    data-stage-id="${esc(stg.stage_id)}"
                    data-testid="stage-card-${esc(stg.stage_id)}"
                  >
                    <div class="mq-logic-card-info">
                      <span class="mq-pill mq-zh-badge">${esc(t("stage_map.chinese_badge"))}</span>
                      <div style="min-width:0;">
                        <div style="font-weight:900;font-size:0.95rem;">${esc(stgTitle)}</div>
                        <div style="font-size:0.8rem;color:var(--ink-muted);font-weight:700;">
                          ${esc(t("stage_map.chinese_sub"))} · ${esc(starText)}
                        </div>
                      </div>
                      ${
                        showVerticalZh
                          ? `<div class="mq-logic-zh zh-vertical" data-testid="stage-zh-${esc(stg.stage_id)}">${formatVerticalZhHtml(stg.title_ivs || stg.title_zh)}</div>`
                          : ""
                      }
                    </div>

                    <button
                      type="button"
                      class="mq-btn ${locked ? "mq-btn-secondary" : "mq-btn-primary"}"
                      data-start-stage="${esc(stg.stage_id)}"
                      data-testid="btn-start-${esc(stg.stage_id)}"
                      ${disabled ? "disabled" : ""}
                    >
                      ${esc(
                        locked
                          ? lockedLabel
                          : isTwilightOrGrace && !isParked
                          ? t("stage_map.twilight_locked_short")
                          : isParked
                          ? t("stage_map.continue_challenge")
                          : status === "cleared"
                          ? t("stage_map.replay_short")
                          : t("stage_map.start_chinese")
                      )}
                    </button>
                  </article>
                `;
              })
              .join("")}
          </div>
        `
            : ""
        }
      </section>

      ${
        this.pendingOverwriteStage
          ? `
        <div class="mq-modal-backdrop" data-testid="checkpoint-overwrite-modal" role="dialog" aria-modal="true">
          <div class="mq-card mq-overwrite-modal">
            <div class="mq-pill" style="background:#FFF1B8;border-color:#C9981B;">${esc(t("stage_map.overwrite_modal.pill"))}</div>
            <h2 style="margin:0;">${esc(t("stage_map.overwrite_modal.title"))}</h2>
            <p style="margin:0;color:var(--ink-muted);font-weight:700;">
              ${esc(
                t("stage_map.overwrite_modal.desc", {
                  title: pickLocalized(this.pendingOverwriteStage, "title") || "",
                })
              )}
            </p>
            <div class="mq-row" style="justify-content:flex-end;">
              <button type="button" id="btn-cancel-overwrite" class="mq-btn mq-btn-secondary" data-testid="btn-cancel-overwrite">
                ${esc(t("stage_map.overwrite_modal.cancel_btn"))}
              </button>
              <button type="button" id="btn-confirm-overwrite" class="mq-btn mq-btn-primary" data-testid="btn-confirm-overwrite">
                ${esc(t("stage_map.overwrite_modal.confirm_btn"))}
              </button>
            </div>
          </div>
        </div>
      `
          : ""
      }
      ${giftModalHtml}
    `;

    const miniSlot = mainEl.querySelector("#secret-base-mini-slot");
    if (miniSlot) {
      renderSecretBaseMiniPreview(miniSlot, {
        profile: this.activeProfile || {},
        worldManifest: this.worldManifest || {},
        secretBase: this.secretBase || { scene_bg_part_id: null, placed_items: [] },
        rewardDaysCompleted: this.rewardDaysCompleted,
      });
    }

    mainEl.querySelector("#btn-dismiss-retro-toast")?.addEventListener("pointerup", () => {
      this._playSfx("sfx_click");
      this.retroactiveStarParts = [];
      this.render();
    });

    mainEl.querySelector("#btn-open-daily-gift")?.addEventListener("pointerup", () => {
      this._openDailyGiftModal();
    });

    mainEl.querySelector("#btn-mission-helper")?.addEventListener("pointerup", () => {
      const targetStageId = mainEl.querySelector("#btn-mission-helper")?.dataset.targetStage;
      const targetStage =
        stages.find((s) => s.stage_id === targetStageId) ||
        stages.find((s) => (s.progress?.status || "available") !== "locked");
      if (!targetStage) return;
      const isParkedTarget = parkedStageId === targetStage.stage_id;
      if (isTwilightOrGrace && !isParkedTarget) return;
      this._playSfx("sfx_click");
      if (this.checkpoint && this.checkpoint.stage_id !== targetStage.stage_id) {
        this.pendingOverwriteStage = targetStage;
        this.pendingResumeStageId = null;
        this.render();
        return;
      }
      this._startStageEncounter(targetStage, { resume: isParkedTarget });
    });

    mainEl.querySelector("#btn-equip-daily-gift")?.addEventListener("pointerup", () => {
      const partId = this.giftUnboxModal?.claimedPartId;
      if (partId) {
        this._equipDailyGiftPart(partId);
      }
    });

    mainEl.querySelector("#btn-close-daily-gift")?.addEventListener("pointerup", () => {
      this._playSfx("sfx_click");
      this.giftUnboxModal = null;
      this.render();
    });

    mainEl.querySelector("#btn-open-locker")?.addEventListener("pointerup", () => {
      if (!lockerUsed) {
        this._playSfx("sfx_click");
        this._openGearLocker();
      }
    });

    mainEl.querySelectorAll("[data-chapter-page]").forEach((pageBtn) => {
      pageBtn.addEventListener("pointerup", () => {
        const pIdx = Number(pageBtn.dataset.chapterPage);
        const pageFirstChapter = sortedChapterIndices[pIdx * CHAPTERS_PER_PAGE];
        if (pageFirstChapter !== undefined && pageFirstChapter !== this.activeChapter) {
          this._playSfx("sfx_click");
          this.activeChapter = pageFirstChapter;
          this.pendingResumeStageId = null;
          this.render();
        }
      });
    });

    mainEl.querySelectorAll("[data-chapter-tab]").forEach((tabBtn) => {
      tabBtn.addEventListener("pointerup", () => {
        const nextCh = Number(tabBtn.dataset.chapterTab);
        if (chaptersByIdx.has(nextCh) && nextCh !== this.activeChapter) {
          this._playSfx("sfx_click");
          this.activeChapter = nextCh;
          this.pendingResumeStageId = null;
          this.render();
        }
      });
    });

    mainEl.querySelectorAll("[data-start-stage]").forEach((btn) => {
      btn.addEventListener("pointerup", () => {
        const stgId = btn.dataset.startStage;
        const stage = visibleStages.find((s) => s.stage_id === stgId);
        if (!stage || stage.progress?.status === "locked") return;

        const isParked = parkedStageId === stage.stage_id;
        if (isTwilightOrGrace && !isParked) return;

        this._playSfx("sfx_click");

        if (isParked) {
          if (stage.stage_track === "logic_challenge") {
            this.pendingResumeStageId = stage.stage_id;
            this.pendingOverwriteStage = null;
            this.render();
          } else {
            this._startStageEncounter(stage, { resume: true });
          }
          return;
        }

        if (this.checkpoint && this.checkpoint.stage_id !== stage.stage_id) {
          this.pendingOverwriteStage = stage;
          this.pendingResumeStageId = null;
          this.render();
          return;
        }

        this._startStageEncounter(stage, { resume: false });
      });
    });

    mainEl.querySelectorAll("[data-resume-continue]").forEach((btn) => {
      btn.addEventListener("pointerup", () => {
        const stgId = btn.dataset.resumeContinue;
        const stage = visibleStages.find((s) => s.stage_id === stgId);
        if (stage) {
          this._startStageEncounter(stage, { resume: true });
        }
      });
    });

    mainEl.querySelectorAll("[data-resume-restart]").forEach((btn) => {
      btn.addEventListener("pointerup", () => {
        if (isTwilightOrGrace) return;
        const stgId = btn.dataset.resumeRestart;
        const stage = visibleStages.find((s) => s.stage_id === stgId);
        if (stage) {
          this._startStageEncounter(stage, { resume: false });
        }
      });
    });

    mainEl.querySelector("#btn-cancel-overwrite")?.addEventListener("pointerup", () => {
      this.pendingOverwriteStage = null;
      this.render();
    });

    mainEl.querySelector("#btn-confirm-overwrite")?.addEventListener("pointerup", () => {
      const targetStage = this.pendingOverwriteStage;
      this.pendingOverwriteStage = null;
      if (targetStage) {
        this._startStageEncounter(targetStage, { resume: false });
      }
    });
  }

  _renderEncounter(mainEl) {
    if (this.sm.subPhase === SUB_PHASES.DISPATCH) {
      mainEl.innerHTML = `<div id="dispatch-slot"></div>`;
      const beat = this.worldManifest?.mission_dispatch?.[this.currentStage?.dispatch_beat_id];
      renderMissionDispatch(mainEl.querySelector("#dispatch-slot"), {
        mode: "dispatch",
        stage: this.currentStage || {},
        dispatchBeat: beat,
        worldManifest: this.worldManifest || {},
        subtitleLit: this.subtitleLit,
        zhSpeechMode: this.zhSpeechMode,
        hasZhAudio: (k) => this.media.hasZhAudio(k),
        onReplayAudio: () => this._replayActiveCue(beat?.dispatch_cue),
        onPlayZhAudio: (k) => this.media.playZhCue(k),
        onSkipOrContinue: () => this._enterQuestionPhase({ flip: false }),
      });
      return;
    }

    if (this.sm.subPhase === SUB_PHASES.BOSS_PAYOFF && this.bossPayoffMsg) {
      if (this.bossPayoffIsVictory) {
        mainEl.innerHTML = `<div id="victory-slot"></div>`;
        const beat = this.worldManifest?.mission_dispatch?.[this.currentStage?.dispatch_beat_id];
        renderMissionDispatch(mainEl.querySelector("#victory-slot"), {
          mode: "victory",
          stage: this.currentStage || {},
          dispatchBeat: beat,
          worldManifest: this.worldManifest || {},
          subtitleLit: true,
          stars: this.lastStars,
          zhSpeechMode: this.zhSpeechMode,
          hasZhAudio: (k) => this.media.hasZhAudio(k),
          onReplayAudio: () => this._replayActiveCue(beat?.victory_cue),
          onPlayZhAudio: (k) => this.media.playZhCue(k),
          onSkipOrContinue: () => {
            this._clearEncounterTimers();
            this.media.releaseStageAudio();
            this.bossPayoffMsg = null;
            this.bossPayoffIsVictory = false;
            this.lockerLayerFilter = "all";
            this.animateEquipLayer = null;
            this.sm.setPhase(TOP_PHASES.REWARD_EQUIP, null);
            this.render();
          },
        });
        return;
      }
      if ((this.checkpoint?.boss_hp_max || 0) > 0) {
        mainEl.innerHTML = `<div id="boss-slot"></div>`;
        const bossMeta = this._resolveBossMeta();
        renderBossArena(mainEl.querySelector("#boss-slot"), {
          bossMeta,
          worldSha8: this.worldManifest?.world_assets_sha8 || "",
          bossHpCurrent: this.checkpoint?.boss_hp_current ?? 0,
          bossHpMax: this.checkpoint?.boss_hp_max ?? 0,
          rechargeCharges: this.checkpoint?.recharge_charges ?? 0,
          phase: this.checkpoint?.phase || "boss_frame",
          payoffMessage: this.bossPayoffMsg,
        });
        return;
      }
    }

    if (STATEFUL_PUZZLE_TYPES.has(this.currentVariant?.interaction_type)) {
      mainEl.innerHTML = `<div id="rule-puzzle-slot"></div>`;
      this.puzzleController.render(mainEl.querySelector("#rule-puzzle-slot"), {
        worldManifest: this.worldManifest || {},
      });
      return;
    }

    mainEl.innerHTML = `
      <div id="boss-slot"></div>
      <div id="story-slot"></div>
      <div id="interaction-slot"></div>
    `;

    const bossMeta = this._resolveBossMeta();
    renderBossArena(mainEl.querySelector("#boss-slot"), {
      bossMeta,
      worldSha8: this.worldManifest?.world_assets_sha8 || "",
      bossHpCurrent: this.checkpoint?.boss_hp_current ?? 0,
      bossHpMax: this.checkpoint?.boss_hp_max ?? 0,
      rechargeCharges: this.checkpoint?.recharge_charges ?? 0,
      phase: this.checkpoint?.phase || "boss_frame",
      payoffMessage: this.bossPayoffMsg,
    });

    const panels = this.currentVariant?.story_panels || [];
    if (panels.length > 0) {
      const itype = this.currentVariant?.interaction_type;
      renderStoryPanels(mainEl.querySelector("#story-slot"), {
        panels,
        worldManifest: this.worldManifest || {},
        subtitleLit: this.subtitleLit,
        hideCountPill: itype === "clock_face_v1" || itype === "fraction_v1",
        zhSpeechMode: this.zhSpeechMode,
        hasZhAudio: (k) => this.media.hasZhAudio(k),
        onReplayCue: (cue) => this._replayActiveCue(cue),
        onPlayZhAudio: (k) => this.media.playZhCue(k),
      });
    }

    const interactionSlot = mainEl.querySelector("#interaction-slot");
    const inputsDisabled = ![
      SUB_PHASES.LOCK1_RELATION,
      SUB_PHASES.LOCK2_TENFRAME,
      SUB_PHASES.ECO_COMIC,
      SUB_PHASES.ENGLISH_QUEST,
      SUB_PHASES.CHINESE_QUEST,
    ].includes(this.sm.subPhase);

    if (this.currentVariant?.interaction_type === "micro_comic_v1") {
      renderEcoComic(interactionSlot, {
        variant: this.currentVariant,
        worldManifest: this.worldManifest || {},
        subtitleLit: this.subtitleLit,
        closureMessage: this.closureMessage,
        inputsDisabled,
        zhSpeechMode: this.zhSpeechMode,
        hasZhAudio: (k) => this.media.hasZhAudio(k),
        onReplayCue: (cue) => this._replayActiveCue(cue),
        onPlayZhAudio: (k) => this.media.playZhCue(k),
        onSelectOption: (optId, idx) => this._submitAnswer(null, optId, idx),
      });
    } else if (this.currentVariant?.interaction_type === "english_quest_v1") {
      renderEnglishQuest(interactionSlot, {
        variant: this.currentVariant,
        worldManifest: this.worldManifest || {},
        subPhase: this.sm.subPhase,
        subtitleLit: this.subtitleLit,
        closureMessage: this.closureMessage,
        guidedAnswer: this.guidedAnswer,
        flipAnimate: this.flipAnimate,
        inputsDisabled,
        zhSpeechMode: this.zhSpeechMode,
        hasZhAudio: (k) => this.media.hasZhAudio(k),
        onReplayCue: (cue) => this._replayActiveCue(cue),
        onPlayZhAudio: (k) => this.media.playZhCue(k),
        onSelectOption: (optId, idx) => this._submitAnswer(null, optId, idx),
      });
      this.flipAnimate = false;
    } else if (this.currentVariant?.interaction_type === "chinese_quest_v1") {
      renderChineseQuest(interactionSlot, {
        variant: this.currentVariant,
        worldManifest: this.worldManifest || {},
        subPhase: this.sm.subPhase,
        subtitleLit: this.subtitleLit,
        closureMessage: this.closureMessage,
        guidedAnswer: this.guidedAnswer,
        flipAnimate: this.flipAnimate,
        inputsDisabled,
        visionReady: !isOfflineMode() && Boolean(this.health?.vision_ready),
        actionLiveState: this._actionLiveState,
        showTouchFallback: this._showActionTouchFallback,
        zhSpeechMode: this.zhSpeechMode,
        hasZhAudio: (k) => this.media.hasZhAudio(k),
        onReplayCue: (cue) => this._replayActiveCue(cue),
        onPlayZhAudio: (k) => this.media.playZhCue(k),
        onRequestTouchFallback: () => {
          this._showActionTouchFallback = true;
          this._stopActionLoops();
          this.render();
        },
        onSubmitAnswer: (payloadObj) => {
          this._stopActionLoops();
          clearChineseDraft(this.currentVariant?.variant_id);
          this._submitAnswer(null, payloadObj, 0);
        },
      });
      this.flipAnimate = false;
    } else {
      renderTwoLockMath(interactionSlot, {
        variant: this.currentVariant || {},
        subPhase: this.sm.subPhase,
        closureSpec: this.closureSpec,
        guidedAnswer: this.guidedAnswer,
        flipAnimate: this.flipAnimate,
        inputsDisabled,
        onSelectLock1: (opKey, idx) => this._submitAnswer(1, opKey, idx),
        onSelectLock2: (val, idx) => this._submitAnswer(2, val, idx),
        onReplayDemo: () => this._triggerHandDemo(),
      });
      this.flipAnimate = false;
    }
  }
}

const appRoot = document.getElementById("app-root");
if (appRoot) {
  const app = new WorkspaceApp(appRoot);
  app.init();
}
