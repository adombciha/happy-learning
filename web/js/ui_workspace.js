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

  _applyDisplayPrefs(prefs = null) {
    const showZhuyin = prefs?.show_zhuyin !== false;
    if (document.body) {
      document.body.dataset.zhuyin = showZhuyin ? "on" : "off";
    }
    const mode = prefs?.zh_speech_mode;
    this.zhSpeechMode =
      mode === "on_tap" || mode === "auto" || mode === "off" ? mode : "off";
  }

  async _loadProfilesOrPair() {
    this._applyDisplayPrefs({ show_zhuyin: true, zh_speech_mode: "off" });
    try {
      const data = await this.api.getProfiles();
      this.profiles = data.profiles || [];
      const visionActive = !isOfflineMode() && Boolean(this.health?.vision_ready);
      this.sm.setPhase(
        TOP_PHASES.LOGIN,
        visionActive ? SUB_PHASES.SCAN : SUB_PHASES.FALLBACK_TAP
      );
      this._loginStatusMsg = visionActive
        ? "對準貓耳小鏡子，點一下「開始救援任務」！"
        : "點選你的救援隊員大頭貼開始冒險！";
      this._matchedProfile = null;
      this.render();
    } catch (err) {
      if (!isOfflineMode() && err instanceof ApiError && (err.status === 401 || err.status === 403)) {
        this._renderDevicePairPrompt();
        return;
      }
      this._renderFatalNotice(err?.message || "無法連線至喵喵樹屋伺服器，請稍後重試。");
    }
  }

  _renderFatalNotice(msg) {
    this.rootEl.innerHTML = `
      <div class="mq-card mq-pair-modal" data-testid="fatal-notice">
        <h2 style="margin:0;">樹屋通訊休息中</h2>
        <p style="margin:0;color:var(--ink-muted);">${esc(msg)}</p>
        <button type="button" id="btn-retry-boot" class="mq-btn mq-btn-primary">重新連線</button>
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
        <div class="mq-pill">首次裝置配對</div>
        <h1 style="margin:0;">請家長輸入 6 位數配對碼</h1>
        <p style="margin:0;color:var(--ink-muted);">
          請於家長控制台（/parent/status）產生一次性配對碼，將此裝置綁定至喵喵樹屋基地。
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
          placeholder="例如 123456"
          data-testid="input-pair-code"
        />
        <button type="button" id="btn-submit-pair" class="mq-btn mq-btn-primary" data-testid="btn-submit-pair">
          完成配對
        </button>
      </section>
    `;

    const submitPair = async () => {
      const code = this.rootEl.querySelector("#input-pair-code")?.value?.trim() || "";
      if (!code) {
        this._renderDevicePairPrompt("請輸入配對碼");
        return;
      }
      try {
        await this.api.pairDevice(code);
        await this._loadProfilesOrPair();
      } catch (err) {
        this._renderDevicePairPrompt(err?.detail || "配對碼無效或已過期");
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
      this._loginStatusMsg = err?.detail || "建立預設角色失敗";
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
      this._loginStatusMsg = err?.detail || "重置體驗失敗";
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
            <span class="mq-pill" style="background:#FFFFFF;">示範體驗模式</span>
            <span style="font-weight:800;">免伺服器離線版・資料僅存於本機瀏覽器</span>
          </div>
          <div class="mq-row" style="gap:16px;">
            <button type="button" id="btn-reset-demo" class="mq-btn mq-btn-secondary" data-testid="btn-reset-demo">
              重置體驗
            </button>
            <a href="${esc(parentPageUrl())}" class="mq-btn mq-btn-blue" data-testid="btn-open-parent">
              家長後台
            </a>
          </div>
        </div>
      `;
    }
    if (!includeCompactLink) return "";
    return `
      <div class="mq-row" style="justify-content:flex-end;" data-testid="offline-full-topbar">
        <a href="${esc(parentPageUrl())}" class="mq-btn mq-btn-secondary" data-testid="btn-open-parent">
          家長後台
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
      this._loginStatusMsg = "請直接點選你的救援隊員頭像出發！";
      this.render();
      return;
    }

    this._scanAbort = false;
    this._loginStatusMsg = "正在掃描隊長臉龐，請看貓耳小鏡子...";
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
          this._loginStatusMsg = "一次掃一位隊長喔！或直接點選下方頭像";
          this.render();
        } else if (res.decision === "dark") {
          this._loginStatusMsg = "光線有點暗喔，也可以直接點頭像登入！";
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
    this._loginStatusMsg = "沒關係！點選你的救援隊員頭像就能出發！";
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

      this._applyDisplayPrefs(
        resp.display_prefs || {
          show_zhuyin: profile.show_zhuyin,
          zh_speech_mode: profile.zh_speech_mode,
        }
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
        this._loginStatusMsg = err.detail || "目前正在休息或另一台裝置遊玩中";
        await this._loadProfilesOrPair();
        return;
      }
      this._loginStatusMsg = err?.detail || "無法開啟冒險回合";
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
          cd.textContent = `裝備時間：${this._lockerRemainingSec} 秒`;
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
        label: `穿搭 ${idx}`,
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
        error: err?.detail || "暫時無法打開禮盒，請稍後再試",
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
    const zhKeys =
      this.zhSpeechMode !== "off" ? this._collectStageZhAudioKeys(stage, variant) : [];
    await this.media.preloadStageAudio(
      this.stageManifest?.pack_version,
      this.stageManifest?.audio_manifest,
      ids,
      zhKeys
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

    this.media.playCueWithOptionalZh(cue?.audio?.asset_id, cue?.audio?.duration_ms || 1200, {
      zhKey: cue?.audio?.asset_id || null,
      zhMode: this.zhSpeechMode,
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

    const primaryZhKey =
      this.currentVariant?.interaction_type === "chinese_quest_v1" &&
      this.currentVariant?.variant_id
        ? `zh_story_${this.currentVariant.variant_id}`
        : primaryCue?.audio?.asset_id || null;

    this.media.playCueWithOptionalZh(
      primaryCue?.audio?.asset_id,
      primaryCue?.audio?.duration_ms || 1000,
      {
        zhKey: primaryZhKey,
        zhMode: this.zhSpeechMode,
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
      }
    );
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
    const cue =
      explicitCue ||
      (this.sm.subPhase === SUB_PHASES.DISPATCH
        ? this.worldManifest?.mission_dispatch?.[this.currentStage?.dispatch_beat_id]?.dispatch_cue
        : this.currentVariant?.story_panels?.[0]?.cue ||
          this.currentVariant?.payload?.prompt_cue ||
          this.currentVariant?.payload?.question_cue);

    if (!cue?.audio?.asset_id) return;
    this.subtitleLit = false;
    this.render();
    this.media.playCue(cue.audio.asset_id, cue.audio.duration_ms || 1000, {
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
                this.bossPayoffMsg = "答對了！成功擊破一塊護甲！";
              } else if ((res.recharge_charges || 0) > prevRechargeCharges) {
                this.bossPayoffMsg = "答對了！幫夥伴充能 +1！";
              } else {
                this.bossPayoffMsg = "答對了！繼續前進！";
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
        this.currentVariant?.payload?.closure_cue?.transcript?.zh_tw?.plain ||
        "沒關係，我們一起看看怎麼分組，再換一題試試！";
      this.sm.setSubPhase(SUB_PHASES.CLOSURE_DEMO);
      this.render();
      if (
        this.currentVariant?.interaction_type === "english_quest_v1" ||
        this.currentVariant?.interaction_type === "chinese_quest_v1"
      ) {
        const cCue = this.currentVariant?.payload?.closure_cue;
        const cZhKey =
          this.currentVariant?.interaction_type === "chinese_quest_v1" &&
          this.currentVariant?.variant_id
            ? `zh_evidence_${this.currentVariant.variant_id}`
            : cCue?.audio?.asset_id || null;
        if (cCue?.audio?.asset_id) {
          this.media.playCueWithOptionalZh(cCue.audio.asset_id, cCue.audio.duration_ms || 1200, {
            zhKey: cZhKey,
            zhMode: this.zhSpeechMode,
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
    this.bossPayoffMsg = "太棒了！所有救援任務都完成囉！";
    this.bossPayoffIsVictory = true;
    this.sm.setPhase(TOP_PHASES.ENCOUNTER, SUB_PHASES.BOSS_PAYOFF);
    this.render();

    const beat = this.worldManifest?.mission_dispatch?.[this.currentStage?.dispatch_beat_id];
    if (beat?.victory_cue?.audio?.asset_id) {
      this.media.playCue(beat.victory_cue.audio.asset_id, beat.victory_cue.audio.duration_ms || 1200);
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
    this.puzzleController.statusBannerMsg = "第一階段試煉通過！繼續完成下一道謎題！";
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
        this.rootEl.innerHTML = `${bannerHtml}<div id="login-scanner-slot"></div>`;
        this.rootEl.querySelector("#btn-reset-demo")?.addEventListener("pointerup", () => {
          this._handleResetDemo();
        });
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
          this._loginStatusMsg = "點選你的救援隊員頭像出發！";
          this.render();
        },
      });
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
        ? `<a href="${esc(parentPageUrl())}" class="mq-btn mq-btn-secondary" data-testid="btn-open-parent">家長後台</a>`
        : "";

    this.rootEl.innerHTML = `
      ${stageMapBannerHtml}
      <header class="mq-topbar">
        <div class="mq-topbar-left">
          <div class="mq-topbar-avatar" id="topbar-mini-doll"></div>
          <div>
            <div style="font-weight:900;font-size:1.15rem;">
              ${esc(this.activeProfile?.display_name || "隊長")}
            </div>
            <div style="font-size:0.85rem;color:var(--ink-muted);font-weight:700;">
              本輪約 ${turnMins} 分 · 今日剩餘 ${dailyMins} 分
            </div>
          </div>
        </div>
        <div class="mq-topbar-actions">
          ${compactParentBtnHtml}
          ${
            this.sm.topPhase === TOP_PHASES.ENCOUNTER
              ? `<button type="button" id="btn-back-map" class="mq-btn mq-btn-secondary">回地圖</button>`
              : `<button type="button" id="btn-switch-player" class="mq-btn mq-btn-secondary">換人登入</button>`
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
    const catalog = this.worldManifest?.avatar_parts || {};
    const names = this.retroactiveStarParts
      .map((pid) => catalog[pid]?.name_zh || pid)
      .slice(0, 4)
      .join("、");
    const extraCount =
      this.retroactiveStarParts.length > 4
        ? ` 等共 ${this.retroactiveStarParts.length} 件`
        : "";
    return `
      <div class="mq-retro-toast" data-testid="retroactive-star-toast" role="status">
        <div class="mq-row" style="gap:12px;">
          <span class="mq-pill" style="background:#FFF1B8;border-color:#C9981B;">⭐ 累積星星驚喜解鎖</span>
          <span style="font-weight:800;">
            太棒了！你累積了 ${this.totalStars} 顆星星，自動解鎖了：${esc(names)}${esc(extraCount)}！
          </span>
        </div>
        <button type="button" id="btn-dismiss-retro-toast" class="mq-btn mq-btn-secondary" style="padding:10px 18px;">
          收下驚喜
        </button>
      </div>
    `;
  }

  _renderDailyMissionsBarHtml(stages, { isTwilightOrGrace = false, parkedStageId = null } = {}) {
    const snap = this.dailyMissions;
    if (!snap || !Array.isArray(snap.missions)) {
      return "";
    }
    const giftCount = Number(this.unclaimedGiftCount || 0);
    const completedCount = Number(snap.completed_count || 0);

    const chipsHtml = snap.missions
      .map((m) => {
        const done = Boolean(m.completed);
        if (m.kind === "animal_helper_review") {
          const targetSid = m.target_stage_id || "";
          const targetStg = stages.find((s) => s.stage_id === targetSid);
          const helperDisabled = isTwilightOrGrace && targetSid !== parkedStageId;
          const stageLabel = targetStg ? `（${targetStg.title_zh}）` : "";
          return `
            <div class="mq-mission-chip" data-kind="animal_helper_review" data-completed="${done ? "true" : "false"}" data-testid="mission-chip-animal_helper_review">
              <div class="mq-mission-chip-text">
                <div class="mq-mission-title">🐾 ${esc(m.title_zh)}</div>
                <div class="mq-mission-sub">${esc(stageLabel || "陪小動物再巡邏一次")}</div>
              </div>
              ${
                done
                  ? `<span class="mq-mission-done-pill">✓ 完成！</span>`
                  : `<button
                      type="button"
                      id="btn-mission-helper"
                      class="mq-btn mq-btn-primary mq-mission-helper-btn"
                      data-target-stage="${esc(targetSid)}"
                      data-testid="btn-mission-helper"
                      ${helperDisabled ? "disabled" : ""}
                    >去幫忙！</button>`
              }
            </div>
          `;
        }

        const icon = m.kind === "explore_new" ? "🗺️" : "⭐";
        const progressLabel = done
          ? "✓ 完成！"
          : `${Number(m.current_count || 0)} / ${Number(m.target_count || 1)}`;
        return `
          <div class="mq-mission-chip" data-kind="${esc(m.kind)}" data-completed="${done ? "true" : "false"}" data-testid="mission-chip-${esc(m.kind)}">
            <div class="mq-mission-chip-text">
              <div class="mq-mission-title">${icon} ${esc(m.title_zh)}</div>
            </div>
            <span class="${done ? "mq-mission-done-pill" : "mq-mission-progress-pill"}">${esc(progressLabel)}</span>
          </div>
        `;
      })
      .join("");

    return `
      <section class="mq-card mq-mission-bar" data-testid="daily-missions-bar">
        <div class="mq-mission-bar-header">
          <div class="mq-row" style="gap:10px;">
            <span class="mq-pill" style="background:#FFF1B8;border-color:#C9981B;">☀️ 今日 3 任務（${completedCount}/3）</span>
            <span class="mq-pill">🎁 已收集 ${Math.max(0, Number(this.rewardDaysCompleted) || 0)} 天禮盒</span>
            <span class="mq-pill">⭐ 累積 ${Math.max(0, Number(this.totalStars) || 0)} 顆星</span>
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
                  🎁 打開今日可愛禮盒！${giftCount > 1 ? ` (×${giftCount})` : ""}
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
        <div class="mq-pill">今日任務達成獎勵</div>
        <h2 style="margin:8px 0;">正在打開今日可愛禮盒...</h2>
      `;
    } else if (modal.error) {
      bodyHtml = `
        <div class="mq-pill">提示</div>
        <h2 style="margin:8px 0;">${esc(modal.error)}</h2>
        <button type="button" id="btn-close-daily-gift" class="mq-btn mq-btn-secondary" data-testid="btn-close-daily-gift">
          完成
        </button>
      `;
    } else if (modal.claimedPartId) {
      const part = this.worldManifest?.avatar_parts?.[modal.claimedPartId] || null;
      const imgUrl = part?.asset_path
        ? worldAssetUrl(part.asset_path, this.worldManifest?.world_assets_sha8 || "")
        : "";
      const partName = part?.name_zh || modal.claimedPartId;
      bodyHtml = `
        <div class="mq-pill" style="background:#FFF1B8;border-color:#C9981B;">今日任務達成獎勵</div>
        <h2 style="margin:6px 0 4px;">驚喜禮盒開箱！</h2>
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
          可愛的新禮物已經放進你的裝備櫃囉！
        </p>
        <div class="mq-row" style="justify-content:center;margin-top:8px;">
          <button
            type="button"
            id="btn-equip-daily-gift"
            class="mq-btn mq-btn-green"
            data-testid="btn-equip-daily-gift"
            ${modal.equipped ? "disabled" : ""}
          >
            ${modal.equipped ? "✓ 已帶在身邊！" : "♡ 馬上帶在身邊！"}
          </button>
          <button
            type="button"
            id="btn-close-daily-gift"
            class="mq-btn mq-btn-secondary"
            data-testid="btn-close-daily-gift"
          >
            收進裝備櫃
          </button>
        </div>
      `;
    } else {
      const msg = modal.alreadyCollectedAll
        ? "全部可愛夥伴都收集齊全了！你是最棒的救援小隊長！"
        : "今日的可愛禮盒已經收進裝備櫃囉！";
      bodyHtml = `
        <div class="mq-pill" style="background:#FFF1B8;border-color:#C9981B;">特別慶祝貼紙</div>
        <h2 style="margin:8px 0 4px;">太厲害了！</h2>
        <div class="mq-gift-sticker-celebrate" aria-hidden="true">🌟🎖️🌟</div>
        <p style="margin:0;color:var(--ink-muted);font-weight:700;">${esc(msg)}</p>
        <div class="mq-row" style="justify-content:center;margin-top:8px;">
          <button
            type="button"
            id="btn-close-daily-gift"
            class="mq-btn mq-btn-primary"
            data-testid="btn-close-daily-gift"
          >
            收進裝備櫃・完成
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
          <div class="mq-chapter-pager" role="group" aria-label="章節冊數切換" data-testid="chapter-pager">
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
                  第 ${firstCh}–${lastCh} 章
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

    mainEl.innerHTML = `
      ${retroToastHtml}
      <div class="mq-stage-map-top-row">
        ${dailyMissionsHtml}
        <div id="secret-base-mini-slot" class="mq-stage-map-mini-slot"></div>
      </div>
      <section class="mq-card mq-stage-map-card" data-testid="stage-map">
        <div class="mq-row" style="justify-content:space-between;margin-bottom:8px;">
          <div class="mq-row" style="gap:10px;">
            <span class="mq-pill">${esc(this.worldManifest?.hq_name || "喵喵樹屋基地")}</span>
            <h1 style="margin:0;font-size:1.3rem;">選擇救援關卡</h1>
          </div>
          ${chapterPagerHtml}
          <button
            type="button"
            id="btn-open-locker"
            class="mq-btn mq-btn-gold"
            data-testid="btn-open-locker"
            ${lockerUsed ? "disabled" : ""}
          >
            ${lockerUsed ? "本輪已使用裝備櫃" : "打開救援裝備櫃"}
          </button>
        </div>

        <div class="mq-chapter-tabs" role="tablist" aria-label="救援章節分頁">
          ${pageChapterIndices
            .map((ch) => {
              const chStages = chaptersByIdx.get(ch) || [];
              const chCoreStages = chStages.filter(isCoreTrack);
              const clearedCount = chCoreStages.filter(
                (s) => s.progress?.status === "cleared"
              ).length;
              const selected = this.activeChapter === ch;
              const chMeta = chapterMetaByIdx.get(ch) || {};
              return `
                <button
                  type="button"
                  role="tab"
                  aria-selected="${selected ? "true" : "false"}"
                  class="mq-chapter-tab"
                  data-chapter-tab="${ch}"
                  data-testid="chapter-tab-${ch}"
                >
                  <span>${esc(chMeta.title_zh || `第 ${ch} 章`)}</span>
                  <span style="font-size:0.82rem;opacity:0.9;">${clearedCount}/${chCoreStages.length} 關</span>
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
                      <span class="mq-pill">第 ${esc(stg.order)} 關</span>
                      <span class="mq-stars">${esc(starText)}</span>
                    </div>
                    <div class="mq-stage-title-row">
                      <h2 style="margin:0;font-size:1.02rem;line-height:1.3;min-width:0;overflow-wrap:anywhere;">${esc(stg.title_zh)}</h2>
                      <div class="mq-stage-zh zh-vertical" data-testid="stage-zh-${esc(stg.stage_id)}">${formatVerticalZhHtml(stg.title_ivs || stg.title_zh)}</div>
                    </div>
                  </div>
                  <button
                    type="button"
                    class="mq-btn ${locked ? "mq-btn-secondary" : "mq-btn-primary"}"
                    data-start-stage="${esc(stg.stage_id)}"
                    data-testid="btn-start-${esc(stg.stage_id)}"
                    ${disabled ? "disabled" : ""}
                  >
                    ${
                      locked
                        ? "尚未解鎖"
                        : isTwilightOrGrace && !isParked
                        ? "黃昏時間禁止開新關"
                        : isParked
                        ? "繼續上次進度"
                        : status === "cleared"
                        ? "再挑戰一次"
                        : "出發救援！"
                    }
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
                  ? `先完成第 ${prereqStage.order} 關解鎖`
                  : "尚未解鎖";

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
                        邏輯挑戰
                      </span>
                      ${
                        isParked
                          ? `<span class="mq-pill" style="background:#FFF1B8;border-color:#C9981B;" data-testid="parked-checkpoint-badge">進行中盤面</span>`
                          : ""
                      }
                      <div style="min-width:0;">
                        <div style="font-weight:900;font-size:1.05rem;">${esc(stg.title_zh)}</div>
                        <div style="font-size:0.85rem;color:var(--ink-muted);font-weight:700;">
                          平行推理挑戰 · ${esc(starText)}
                        </div>
                      </div>
                      <div class="mq-logic-zh zh-vertical" data-testid="stage-zh-${esc(stg.stage_id)}">
                        ${formatVerticalZhHtml(stg.title_ivs || stg.title_zh)}
                      </div>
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
                          繼續上次盤面
                        </button>
                        <button
                          type="button"
                          class="mq-btn mq-btn-secondary"
                          data-resume-restart="${esc(stg.stage_id)}"
                          data-testid="btn-resume-restart"
                          ${isTwilightOrGrace ? "disabled" : ""}
                        >
                          重新開始這盤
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
                        ${
                          locked
                            ? esc(lockedLabel)
                            : isTwilightOrGrace && !isParked
                            ? "黃昏時間禁止開新關"
                            : isParked
                            ? "繼續上次挑戰"
                            : status === "cleared"
                            ? "再挑戰一次"
                            : "開始邏輯挑戰"
                        }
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
                  ? `完成前一關英文解鎖`
                  : "尚未解鎖";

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
                        英文冒險
                      </span>
                      <div style="min-width:0;">
                        <div style="font-weight:900;font-size:1.05rem;">${esc(stg.title_zh)}</div>
                        <div style="font-size:0.85rem;color:var(--ink-muted);font-weight:700;">
                          聽力發音挑戰 · ${esc(starText)}
                        </div>
                      </div>
                      <div class="mq-logic-zh zh-vertical" data-testid="stage-zh-${esc(stg.stage_id)}">
                        ${formatVerticalZhHtml(stg.title_ivs || stg.title_zh)}
                      </div>
                    </div>

                    <button
                      type="button"
                      class="mq-btn ${locked ? "mq-btn-secondary" : "mq-btn-green"}"
                      data-start-stage="${esc(stg.stage_id)}"
                      data-testid="btn-start-${esc(stg.stage_id)}"
                      ${disabled ? "disabled" : ""}
                    >
                      ${
                        locked
                          ? esc(lockedLabel)
                          : isTwilightOrGrace && !isParked
                          ? "黃昏時間禁止開新關"
                          : isParked
                          ? "繼續上次挑戰"
                          : status === "cleared"
                          ? "再挑戰一次"
                          : "開始英文冒險"
                      }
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
                const lockedLabel = prereqStage ? "完成前關解鎖" : "尚未解鎖";

                return `
                  <article
                    class="mq-logic-card mq-chinese-card ${isParked ? "is-parked" : ""}"
                    data-status="${esc(status)}"
                    data-has-checkpoint="${isParked ? "true" : "false"}"
                    data-stage-id="${esc(stg.stage_id)}"
                    data-testid="stage-card-${esc(stg.stage_id)}"
                  >
                    <div class="mq-logic-card-info">
                      <span class="mq-pill mq-zh-badge">國語理解</span>
                      <div style="min-width:0;">
                        <div style="font-weight:900;font-size:0.95rem;">${esc(stg.title_zh)}</div>
                        <div style="font-size:0.8rem;color:var(--ink-muted);font-weight:700;">
                          積木動作挑戰 · ${esc(starText)}
                        </div>
                      </div>
                      <div class="mq-logic-zh zh-vertical" data-testid="stage-zh-${esc(stg.stage_id)}">
                        ${formatVerticalZhHtml(stg.title_ivs || stg.title_zh)}
                      </div>
                    </div>

                    <button
                      type="button"
                      class="mq-btn ${locked ? "mq-btn-secondary" : "mq-btn-primary"}"
                      data-start-stage="${esc(stg.stage_id)}"
                      data-testid="btn-start-${esc(stg.stage_id)}"
                      ${disabled ? "disabled" : ""}
                    >
                      ${
                        locked
                          ? esc(lockedLabel)
                          : isTwilightOrGrace && !isParked
                          ? "黃昏時間禁開"
                          : isParked
                          ? "繼續上次挑戰"
                          : status === "cleared"
                          ? "再玩一次"
                          : "開始國語"
                      }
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
            <div class="mq-pill" style="background:#FFF1B8;border-color:#C9981B;">進度提醒</div>
            <h2 style="margin:0;">目前還有未完的挑戰盤面，開新關卡會蓋掉舊進度喔！</h2>
            <p style="margin:0;color:var(--ink-muted);font-weight:700;">
              確定要改玩「${esc(this.pendingOverwriteStage.title_zh)}」嗎？
            </p>
            <div class="mq-row" style="justify-content:flex-end;">
              <button type="button" id="btn-cancel-overwrite" class="mq-btn mq-btn-secondary" data-testid="btn-cancel-overwrite">
                先不換關
              </button>
              <button type="button" id="btn-confirm-overwrite" class="mq-btn mq-btn-primary" data-testid="btn-confirm-overwrite">
                確定開新關卡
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
