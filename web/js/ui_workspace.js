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

import { ApiClient, ApiError } from "./api_client.js";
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
import { renderStoryPanels, formatVerticalZhHtml } from "./components/story_panels.js";
import { renderTwoLockMath, normalizeLock2Value } from "./components/two_lock_math.js";
import { renderBossArena } from "./components/boss_arena.js";
import { renderEcoComic } from "./components/eco_comic.js";
import {
  renderLockedOverlay,
  renderNudgeBubble,
  renderQuotaBanner,
} from "./components/twilight_overlay.js";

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
    this.questionReadyTs = performance.now();

    this.lastDiscreteTouchTs = Date.now();
    this._heartbeatTimer = null;
    this._visionTimer = null;
    this._lockerTimer = null;
    this._lockerRemainingSec = 60;
    this._dispatchTimer = null;
    this._closureTimer = null;
    this._handDemoTimer = null;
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

  async _loadProfilesOrPair() {
    try {
      const data = await this.api.getProfiles();
      this.profiles = data.profiles || [];
      const visionActive = Boolean(this.health?.vision_ready);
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
      if (err instanceof ApiError && (err.status === 401 || err.status === 403)) {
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

  // ---- Login Flows ----
  async _handleStartFaceScan() {
    const visionActive = Boolean(this.health?.vision_ready);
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
    await this.media.initMedia({ useCamera: visionActive });

    try {
      const resp = await this.api.startSession(
        profile.profile_id,
        loginMethod,
        profile._baselineYaw ?? null,
        profile._baselinePitch ?? null
      );
      this.sessionId = resp.session_id;
      this.activeProfile = { ...profile };
      this.stageManifest = resp.stage_manifest || {};
      this.worldManifest = resp.world_manifest || {};
      this.quota = resp.quota || {};
      this.checkpoint = resp.checkpoint || null;
      this.activeChapter = null;
      this.nudgeVisible = false;
      this.sm.setQuotaBanner(this.quota.ledger_status);

      this._startSessionLoops();

      if (resp.ui_phase === TOP_PHASES.ENCOUNTER && this.checkpoint) {
        await this._resumeFromCheckpoint(this.checkpoint);
      } else {
        this.sm.setPhase(TOP_PHASES.STAGE_MAP, null);
        this.render();
      }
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
          await this.api.sendVisionFrame(blob, this.sm.topPhase, this._getLastTouchAgeSec());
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

  // ---- Gear Locker ----
  async _openGearLocker() {
    if (!this.sessionId) return;
    try {
      const res = await this.api.enterLocker(this.sessionId);
      this.quota.locker_visits_this_turn = res.locker_visits_this_turn;
      this._lockerRemainingSec = res.locker_remaining_sec ?? 60;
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
    if (this.sessionId) {
      try {
        await this.api.exitLocker(this.sessionId);
      } catch (_) {}
    }
    this.sm.setPhase(TOP_PHASES.STAGE_MAP, null);
    this.render();
  }

  async _handleEquipChange(nextEquipped, source) {
    if (!this.activeProfile) return;
    try {
      const res = await this.api.updateEquipment(
        this.activeProfile.profile_id,
        nextEquipped,
        source
      );
      this.activeProfile.equipped_parts = res.equipped_parts || nextEquipped;
      this.render();
    } catch (err) {
      if (err instanceof ApiError && err.status === 409 && source === "gear_locker") {
        await this._exitGearLocker();
      }
    }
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
      if (v.payload?.question_cue?.audio?.asset_id) ids.push(v.payload.question_cue.audio.asset_id);
      if (v.payload?.closure_cue?.audio?.asset_id) ids.push(v.payload.closure_cue.audio.asset_id);
    };
    pushVariantCues(variant);
    return ids;
  }

  async _startStageEncounter(stage) {
    try {
      const resp = await this.api.startEncounter(stage.stage_id);
      this.currentStage = stage;
      this.checkpoint = resp.checkpoint;
      this.currentVariant = resp.variant;
      this.turnSeq = Number(resp.checkpoint?.last_turn_seq || 0);
      this.closureSpec = null;
      this.closureMessage = null;
      this.guidedAnswer = null;
      this.bossPayoffMsg = null;
      this.bossPayoffIsVictory = false;

      await this._preloadVariantAudio(stage, this.currentVariant);
      this._beginDispatchPhase();
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        this._refreshSessionStatusOnConflict();
      }
    }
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
      await this._startStageEncounter(stage);
      return;
    }
    await this._preloadVariantAudio(stage, this.currentVariant);
    this._enterQuestionPhase({ flip: false });
  }

  async _preloadVariantAudio(stage, variant) {
    const ids = this._collectStageAudioAssetIds(stage, variant);
    await this.media.preloadStageAudio(
      this.stageManifest?.pack_version,
      this.stageManifest?.audio_manifest,
      ids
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

    this.media.playCue(cue?.audio?.asset_id, cue?.audio?.duration_ms || 1200, {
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
      panels[0]?.cue || this.currentVariant?.payload?.question_cue || null;

    this.media.playCue(
      primaryCue?.audio?.asset_id,
      primaryCue?.audio?.duration_ms || 1000,
      {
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
    if (v.interaction_type === "micro_comic_v1") {
      this.sm.setSubPhase(SUB_PHASES.ECO_COMIC);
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
    const cue =
      explicitCue ||
      (this.sm.subPhase === SUB_PHASES.DISPATCH
        ? this.worldManifest?.mission_dispatch?.[this.currentStage?.dispatch_beat_id]?.dispatch_cue
        : this.currentVariant?.story_panels?.[0]?.cue ||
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
        let lockedStatus = res.ledger_status || this.quota?.ledger_status;
        let lockedRestSec = res.rest_remaining_sec ?? this.quota?.rest_remaining_sec ?? 0;
        if (
          this.sessionId &&
          (!lockedStatus || lockedStatus === "active" || lockedStatus === "twilight" || lockedStatus === "grace")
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
        return;
      }

      if (res.stage_cleared) {
        this.lastStars = res.stars || 1;
        this.newlyUnlockedParts = res.newly_unlocked_parts || [];
        const existingUnlocked = new Set(this.activeProfile?.unlocked_parts || []);
        for (const p of this.newlyUnlockedParts) existingUnlocked.add(p);
        if (this.activeProfile) {
          this.activeProfile.unlocked_parts = [...existingUnlocked];
        }
        // Update stage progress locally in stageManifest
        const stgEntry = (this.stageManifest?.stages || []).find(
          (s) => s.stage_id === this.currentStage.stage_id
        );
        if (stgEntry) {
          stgEntry.progress = {
            status: "cleared",
            stars: Math.max(stgEntry.progress?.stars || 0, this.lastStars),
            independent_rate: stgEntry.progress?.independent_rate || 1.0,
          };
        }
        // Also unlock dependent stages in local UI manifest
        for (const s of this.stageManifest?.stages || []) {
          if (s.unlock_after_stage_id === this.currentStage.stage_id && s.progress?.status === "locked") {
            s.progress.status = "available";
          }
        }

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
          this.sm.setPhase(TOP_PHASES.REWARD_EQUIP, null);
          this.render();
        }, 1600);
        return;
      }

      if (res.is_correct) {
        this.closureSpec = null;
        this.closureMessage = null;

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

      const duration = Math.max(1200, Number(this.closureSpec?.duration_ms || CLOSURE_DEMO_MS));
      this._closureTimer = setTimeout(() => {
        if (this.sm.topPhase !== TOP_PHASES.ENCOUNTER) return;
        this.closureSpec = null;
        this.closureMessage = null;
        if (res.next_variant) {
          this.currentVariant = res.next_variant;
          if (res.next_variant.scaffold_level === "guided_completion") {
            const p = res.next_variant.payload || {};
            this.guidedAnswer =
              res.next_variant.lock1_passed || Number(res.next_variant.current_lock_step) === 2
                ? p.lock2_answer
                : p.lock1_answer;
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
      } else if (this.sm.subPhase === SUB_PHASES.ECO_COMIC) {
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

    if (this.sm.topPhase === TOP_PHASES.LOGIN) {
      renderLoginScanner(this.rootEl, {
        subPhase: this.sm.subPhase,
        profiles: this.profiles,
        matchedProfile: this._matchedProfile,
        statusMessage: this._loginStatusMsg,
        visionEnabled: Boolean(this.health?.vision_ready),
        worldManifest: this.worldManifest,
        onStartScan: () => this._handleStartFaceScan(),
        onConfirmProfile: (p) => this._startProfileSession(p, "face_scan"),
        onFallbackTap: (p) => this._startProfileSession(p, "fallback_tap"),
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

    this.rootEl.innerHTML = `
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
      this._endCurrentSessionAndLogout();
    });
    this.rootEl.querySelector("#btn-back-map")?.addEventListener("pointerup", () => {
      this._clearEncounterTimers();
      this.media.releaseStageAudio();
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
        onEquipChange: (nextEq, src) => this._handleEquipChange(nextEq, src),
        onDone: () => this._exitGearLocker(),
      });
    } else if (this.sm.topPhase === TOP_PHASES.REWARD_EQUIP) {
      renderGearLocker(mainEl, {
        mode: "REWARD_EQUIP",
        profile: this.activeProfile || {},
        worldManifest: this.worldManifest || {},
        newlyUnlockedParts: this.newlyUnlockedParts,
        onEquipChange: (nextEq, src) => this._handleEquipChange(nextEq, src),
        onDone: () => {
          this.sm.setPhase(TOP_PHASES.STAGE_MAP, null);
          this.render();
        },
      });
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

  _renderStageMap(mainEl) {
    const CHAPTER_TITLES = [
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
    const stages = [...(this.stageManifest?.stages || [])].sort((a, b) => a.order - b.order);
    const chapterOf = (stg) => {
      const explicit = Number(stg?.chapter);
      if (explicit >= 1 && explicit <= 10) return explicit;
      return Math.max(1, Math.min(10, Math.ceil((Number(stg?.order) || 1) / 5)));
    };
    const chapters = { 1: [], 2: [], 3: [], 4: [], 5: [], 6: [], 7: [], 8: [], 9: [], 10: [] };
    for (const stg of stages) {
      chapters[chapterOf(stg)].push(stg);
    }

    if (this.activeChapter === null) {
      const frontierStage = stages.find((s) => {
        const st = s.progress?.status || "available";
        return st === "available" || st === "in_progress";
      });
      if (frontierStage) {
        this.activeChapter = chapterOf(frontierStage);
      } else if (stages.length > 0 && stages.every((s) => s.progress?.status === "cleared")) {
        this.activeChapter = chapterOf(stages[stages.length - 1]);
      } else {
        this.activeChapter = 1;
      }
    }

    const visibleStages = chapters[this.activeChapter] || [];
    const lockerUsed = Number(this.quota?.locker_visits_this_turn || 0) >= 1;
    const isTwilightOrGrace =
      this.quota?.ledger_status === "twilight" || this.quota?.ledger_status === "grace";

    mainEl.innerHTML = `
      <section class="mq-card" data-testid="stage-map">
        <div class="mq-row" style="justify-content:space-between;margin-bottom:16px;">
          <div>
            <div class="mq-pill">${esc(this.worldManifest?.hq_name || "喵喵樹屋基地")}</div>
            <h1 style="margin:6px 0 0;">選擇救援關卡</h1>
          </div>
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
          ${[1, 2, 3, 4, 5, 6, 7, 8, 9, 10]
            .map((ch) => {
              const chStages = chapters[ch] || [];
              const clearedCount = chStages.filter(
                (s) => s.progress?.status === "cleared"
              ).length;
              const selected = this.activeChapter === ch;
              return `
                <button
                  type="button"
                  role="tab"
                  aria-selected="${selected ? "true" : "false"}"
                  class="mq-chapter-tab"
                  data-chapter-tab="${ch}"
                  data-testid="chapter-tab-${ch}"
                >
                  <span>${esc(CHAPTER_TITLES[ch - 1])}</span>
                  <span style="font-size:0.82rem;opacity:0.9;">${clearedCount}/${chStages.length} 關</span>
                </button>
              `;
            })
            .join("")}
        </div>

        <div class="mq-stage-grid">
          ${visibleStages
            .map((stg) => {
              const status = stg.progress?.status || "available";
              const stars = Number(stg.progress?.stars || 0);
              const locked = status === "locked";
              const disabled = locked || isTwilightOrGrace;
              const starText = "★".repeat(stars) + "☆".repeat(Math.max(0, 3 - stars));
              return `
                <article
                  class="mq-stage-card"
                  data-status="${esc(status)}"
                  data-stage-id="${esc(stg.stage_id)}"
                  data-testid="stage-card-${esc(stg.stage_id)}"
                >
                  <div>
                    <div class="mq-row" style="justify-content:space-between;">
                      <span class="mq-pill">第 ${esc(stg.order)} 關</span>
                      <span class="mq-stars">${esc(starText)}</span>
                    </div>
                    <div class="mq-stage-title-row">
                      <h2 style="margin:0;font-size:1.05rem;line-height:1.35;min-width:0;overflow-wrap:anywhere;">${esc(stg.title_zh)}</h2>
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
                        : isTwilightOrGrace
                        ? "黃昏時間禁止開新關"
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
      </section>
    `;

    mainEl.querySelector("#btn-open-locker")?.addEventListener("pointerup", () => {
      if (!lockerUsed) this._openGearLocker();
    });

    mainEl.querySelectorAll("[data-chapter-tab]").forEach((tabBtn) => {
      tabBtn.addEventListener("pointerup", () => {
        const nextCh = Number(tabBtn.dataset.chapterTab);
        if (nextCh >= 1 && nextCh <= 10 && nextCh !== this.activeChapter) {
          this.activeChapter = nextCh;
          this.render();
        }
      });
    });

    mainEl.querySelectorAll("[data-start-stage]").forEach((btn) => {
      btn.addEventListener("pointerup", () => {
        const stgId = btn.dataset.startStage;
        const stage = visibleStages.find((s) => s.stage_id === stgId);
        if (stage && stage.progress?.status !== "locked" && !isTwilightOrGrace) {
          this._startStageEncounter(stage);
        }
      });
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
        onReplayAudio: () => this._replayActiveCue(beat?.dispatch_cue),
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
          onReplayAudio: () => this._replayActiveCue(beat?.victory_cue),
          onSkipOrContinue: () => {
            this._clearEncounterTimers();
            this.media.releaseStageAudio();
            this.bossPayoffMsg = null;
            this.bossPayoffIsVictory = false;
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
        onReplayCue: (cue) => this._replayActiveCue(cue),
      });
    }

    const interactionSlot = mainEl.querySelector("#interaction-slot");
    const inputsDisabled = ![
      SUB_PHASES.LOCK1_RELATION,
      SUB_PHASES.LOCK2_TENFRAME,
      SUB_PHASES.ECO_COMIC,
    ].includes(this.sm.subPhase);

    if (this.currentVariant?.interaction_type === "micro_comic_v1") {
      renderEcoComic(interactionSlot, {
        variant: this.currentVariant,
        worldManifest: this.worldManifest || {},
        subtitleLit: this.subtitleLit,
        closureMessage: this.closureMessage,
        inputsDisabled,
        onReplayCue: (cue) => this._replayActiveCue(cue),
        onSelectOption: (optId, idx) => this._submitAnswer(null, optId, idx),
      });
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
