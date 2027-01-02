/**
 * Meow Quest V1 — Thin Browser DOM Shell (ui_workspace.js)
 *
 * Owns rootEl, <video>/<canvas> bindings, window event listeners, and DOM
 * rendering subscribed to headless WorkspaceCoordinator snapshots.
 */

import { createFrameCapturer } from "./capture_jpeg.js";
import { renderBossArena } from "./components/boss_arena.js";
import { renderChineseQuest } from "./components/chinese_quest.js";
import { renderEcoComic } from "./components/eco_comic.js";
import { renderEnglishQuest } from "./components/english_quest.js";
import { renderGearLocker } from "./components/gear_locker.js";
import { renderLoginScanner } from "./components/login_scanner.js";
import { renderMissionDispatch } from "./components/mission_dispatch.js";
import { renderPaperDollSvg } from "./components/paper_doll_svg.js";
import { renderStoryPanels } from "./components/story_panels.js";
import {
  renderLockedOverlay,
  renderNudgeBubble,
  renderQuotaBanner,
} from "./components/twilight_overlay.js";
import { renderTwoLockMath } from "./components/two_lock_math.js";
import {
  formatNumber,
  getAvailableLanguages,
  getAvailableVoices,
  getLanguageMeta,
  getVoiceMeta,
  pickLocalized,
  t,
} from "./i18n.js";
import { MediaController } from "./media_controller.js";
import { SUB_PHASES, TOP_PHASES } from "./state_machine.js";
import { renderStageMapView } from "./views/stage_map_view.js";
import { WorkspaceCoordinator } from "./workspace_coordinator.js";

const STATEFUL_PUZZLE_TYPES = new Set(["tower_hanoi_v1", "rule_grid_v1", "math_path_v1"]);

function esc(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

export class WorkspaceApp {
  constructor(rootEl, options = {}) {
    this.rootEl = rootEl;
    this._frameCapturer = createFrameCapturer({ maxDim: 480 });
    this._isEncounterActive = false;

    this.media =
      options.media ||
      new MediaController({
        onHealthIssue: (kind, details) => {
          const snap = this.coordinator?.getSnapshot();
          this.coordinator?.api?.reportClientHealth?.(kind, details, {
            profile_id: snap?.activeProfile?.profile_id || null,
            stage_id: snap?.currentStage?.stage_id || null,
            slot_id: snap?.currentVariant?.slot_id || null,
            variant_id: snap?.currentVariant?.variant_id || null,
          });
        },
      });

    this.coordinator = new WorkspaceCoordinator({
      api: options.api || null,
      media: this.media,
      captureFrame: () => this._frameCapturer.capture(this.media.getVideoElement()),
      onSnapshot: (snapshot, meta) => this._onSnapshot(snapshot, meta),
      onBeforeUnloadGuard: (active) => {
        this._isEncounterActive = Boolean(active);
      },
    });

    this._bindGlobalInputGuards();
  }

  _bindGlobalInputGuards() {
    if (typeof window === "undefined" || typeof window.addEventListener !== "function") {
      return;
    }
    const markTouch = () => {
      this.coordinator.markDiscreteTouch();
    };
    window.addEventListener("pointerup", markTouch, { passive: true });
    window.addEventListener("keydown", (e) => {
      markTouch();
      this.coordinator.handleKeyDown({
        targetTagName: e.target?.tagName,
        code: e.code,
        key: e.key,
        preventDefault: () => e.preventDefault(),
      });
    });
    window.addEventListener("beforeunload", (e) => {
      if (this._isEncounterActive) {
        e.preventDefault();
        e.returnValue = "";
      }
    });
    window.addEventListener("pagehide", () => {
      this.coordinator.dispose();
    });
  }

  async init() {
    const videoEl = document.getElementById("vision-capture-video");
    const canvasEl = document.getElementById("vision-capture-canvas");
    this.media.attachElements(videoEl, canvasEl);
    this._frameCapturer.setCanvas(canvasEl);

    try {
      await document.fonts.load("1em BpmfSubset", "這數還");
    } catch (_) {}

    await this.coordinator.init();

    const caps = this.coordinator.getSnapshot().capabilities;
    if (
      caps?.supportsPrecache &&
      window.isSecureContext &&
      "serviceWorker" in navigator
    ) {
      try {
        await navigator.serviceWorker.register("./sw.js", { scope: "./" });
      } catch (_) {
        // Service worker registration is best-effort
      }
    }
  }

  _onSnapshot(snapshot, { changeKind }) {
    if (changeKind === "chrome") {
      this._refreshChromeOnly(snapshot);
      return;
    }
    this.render(snapshot);
  }

  _refreshChromeOnly(snapshot) {
    const quotaSlot = this.rootEl.querySelector("#quota-banner-slot");
    if (quotaSlot) {
      renderQuotaBanner(quotaSlot, {
        quotaBanner: snapshot.quotaBanner,
        quota: snapshot.quota,
      });
    }
    const nudgeSlot = this.rootEl.querySelector("#nudge-bubble-slot");
    if (nudgeSlot) {
      renderNudgeBubble(nudgeSlot, {
        visible: snapshot.nudgeVisible,
        onAcceptNudge: () => this.coordinator.acceptNudge(),
      });
    }
    if (snapshot.topPhase === TOP_PHASES.GEAR_LOCKER) {
      const cd = this.rootEl.querySelector('[data-testid="locker-countdown"]');
      if (cd) {
        cd.textContent = t("gear_locker.timer", {
          sec: formatNumber(snapshot.lockerRemainingSec),
        });
      }
    }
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
    container.querySelectorAll("[data-quick-language]").forEach((sel) => {
      sel.addEventListener("change", (e) => {
        this.coordinator.setQuickLanguage(e.target.value);
      });
    });
    container.querySelectorAll("[data-quick-voice]").forEach((sel) => {
      sel.addEventListener("change", (e) => {
        this.coordinator.setQuickVoice(e.target.value);
      });
    });
  }

  _renderOfflineBannerHtml(caps, { includeCompactLink = true } = {}) {
    if (!caps?.isOffline) return "";
    if (caps.showDemoBanner) {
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
            ${
              caps.supportsDemoReset
                ? `<button type="button" id="btn-reset-demo" class="mq-btn mq-btn-secondary" data-testid="btn-reset-demo">${esc(t("offline_demo.reset_demo_btn"))}</button>`
                : ""
            }
            <a href="${esc(caps.parentHref)}" class="mq-btn mq-btn-blue" data-testid="btn-open-parent">
              ${esc(t("offline_demo.parent_link"))}
            </a>
          </div>
        </div>
      `;
    }
    if (!includeCompactLink) return "";
    return `
      <div class="mq-row" style="justify-content:flex-end;" data-testid="offline-full-topbar">
        <a href="${esc(caps.parentHref)}" class="mq-btn mq-btn-secondary" data-testid="btn-open-parent">
          ${esc(t("common.offline_parent_link"))}
        </a>
      </div>
    `;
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
      this.coordinator.loadProfilesOrPair();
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
    this.rootEl.querySelector("#btn-submit-pair")?.addEventListener("pointerup", () => {
      const code = this.rootEl.querySelector("#input-pair-code")?.value || "";
      this.coordinator.pairDevice(code);
    });
  }

  render(snapshot = this.coordinator.getSnapshot()) {
    if (snapshot.fatalNotice) {
      this._renderFatalNotice(snapshot.fatalNotice);
      return;
    }
    if (snapshot.pairPrompt) {
      this._renderDevicePairPrompt(snapshot.pairPrompt.errorText || "");
      return;
    }

    this.rootEl.dataset.phase = snapshot.topPhase;
    this.rootEl.dataset.subPhase = snapshot.subPhase || "";

    const caps = snapshot.capabilities;
    if (snapshot.topPhase === TOP_PHASES.LOGIN) {
      let loginSlot = this.rootEl;
      if (caps.isOffline) {
        const bannerHtml = this._renderOfflineBannerHtml(caps, {
          includeCompactLink: snapshot.profiles.length > 0,
        });
        const preLoginSwitcher = caps.showDemoBanner
          ? ""
          : `<div class="mq-row" style="justify-content:flex-end;margin-bottom:8px;">${this._renderQuickSwitcherHtml({ scope: "login" })}</div>`;
        this.rootEl.innerHTML = `${bannerHtml}${preLoginSwitcher}<div id="login-scanner-slot"></div>`;
        this.rootEl.querySelector("#btn-reset-demo")?.addEventListener("pointerup", () => {
          this.coordinator.resetDemo();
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
        subPhase: snapshot.subPhase,
        profiles: snapshot.profiles,
        matchedProfile: snapshot.matchedProfile,
        statusMessage: snapshot.loginStatusMsg,
        visionEnabled: caps.supportsVision && Boolean(snapshot.health?.vision_ready),
        worldManifest: snapshot.worldManifest,
        isOffline: caps.supportsStarterProfile,
        offlineMode:
          caps.mode === "offline_demo"
            ? "demo"
            : caps.mode === "offline_full"
            ? "full"
            : null,
        parentHref: caps.parentHref,
        onStartScan: () => this.coordinator.startFaceScan(),
        onConfirmProfile: (p) => this.coordinator.startProfileSession(p, "face_scan"),
        onFallbackTap: (p) => this.coordinator.startProfileSession(p, "fallback_tap"),
        onCreateStarterProfile: () => this.coordinator.createStarterProfile(),
        onShowFallback: () => this.coordinator.cancelFaceScan(),
      });
      this._bindQuickSwitcherEvents(this.rootEl);
      return;
    }

    if (snapshot.topPhase === TOP_PHASES.LOCKED) {
      this.rootEl.innerHTML = `<div id="locked-slot"></div>`;
      renderLockedOverlay(this.rootEl.querySelector("#locked-slot"), {
        subPhase: snapshot.subPhase,
        restRemainingSec: snapshot.quota?.rest_remaining_sec || 0,
        profile: snapshot.activeProfile || {},
        onSwitchSibling: () => this.coordinator.endCurrentSessionAndLogout(),
        onResumeAfterRest: () => this.coordinator.resumeAfterRest(),
      });
      return;
    }

    const turnMins = Math.max(0, Math.ceil((snapshot.quota?.turn_remaining_sec || 0) / 60));
    const dailyMins = Math.max(0, Math.ceil((snapshot.quota?.active_remaining_sec || 0) / 60));
    const stageMapBannerHtml =
      caps.isOffline && snapshot.topPhase === TOP_PHASES.STAGE_MAP && caps.showDemoBanner
        ? this._renderOfflineBannerHtml(caps, { includeCompactLink: false })
        : "";
    const compactParentBtnHtml =
      caps.isOffline && snapshot.topPhase === TOP_PHASES.STAGE_MAP && !caps.showDemoBanner
        ? `<a href="${esc(caps.parentHref)}" class="mq-btn mq-btn-secondary" data-testid="btn-open-parent">${esc(t("common.offline_parent_link"))}</a>`
        : "";

    this.rootEl.innerHTML = `
      ${stageMapBannerHtml}
      <header class="mq-topbar">
        <div class="mq-topbar-left">
          <div class="mq-topbar-avatar" id="topbar-mini-doll"></div>
          <div>
            <div style="font-weight:900;font-size:1.15rem;">
              ${esc(snapshot.activeProfile?.display_name || t("common.default_captain_label"))}
            </div>
            <div style="font-size:0.85rem;color:var(--ink-muted);font-weight:700;">
              ${esc(t("common.quota_summary", { turnMins: formatNumber(turnMins), dailyMins: formatNumber(dailyMins) }))}
            </div>
          </div>
        </div>
        <div class="mq-topbar-actions">
          ${compactParentBtnHtml}
          ${
            snapshot.topPhase === TOP_PHASES.ENCOUNTER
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
      this.coordinator.resetDemo();
    });
    if (stageMapBannerHtml) {
      this._bindQuickSwitcherEvents(this.rootEl);
    }

    renderPaperDollSvg(this.rootEl.querySelector("#topbar-mini-doll"), {
      profile: snapshot.activeProfile || {},
      equippedParts: snapshot.activeProfile?.equipped_parts || {},
      avatarPartsCatalog: snapshot.worldManifest?.avatar_parts || {},
      charactersCatalog: snapshot.worldManifest?.characters || {},
      worldSha8: snapshot.worldManifest?.world_assets_sha8 || "",
      size: 56,
    });
    this._refreshChromeOnly(snapshot);

    this.rootEl.querySelector("#btn-switch-player")?.addEventListener("pointerup", () => {
      this.coordinator.playSfx("sfx_click");
      this.coordinator.endCurrentSessionAndLogout();
    });
    this.rootEl.querySelector("#btn-back-map")?.addEventListener("pointerup", () => {
      this.coordinator.backToStageMap();
    });

    const mainEl = this.rootEl.querySelector("#workspace-main");

    if (snapshot.topPhase === TOP_PHASES.STAGE_MAP) {
      renderStageMapView(mainEl, snapshot, {
        onDismissRetroToast: () => this.coordinator.dismissRetroactiveStarToast(),
        onOpenDailyGift: () => this.coordinator.openDailyGiftModal(),
        onStartMissionHelper: (targetStageId) =>
          this.coordinator.startMissionHelper(targetStageId),
        onEquipDailyGiftPart: (partId) => this.coordinator.equipDailyGiftPart(partId),
        onCloseDailyGiftModal: () => this.coordinator.closeDailyGiftModal(),
        onOpenGearLocker: () => {
          this.coordinator.playSfx("sfx_click");
          this.coordinator.openGearLocker();
        },
        onSelectChapter: (chIdx) => this.coordinator.selectChapter(chIdx),
        onRequestStageStart: (stage) => this.coordinator.requestStageStart(stage),
        onSelectResumeChoice: (stgId, continueSaved) =>
          this.coordinator.selectResumeChoice(stgId, continueSaved),
        onCancelOverwrite: () => this.coordinator.cancelOverwriteStage(),
        onConfirmOverwrite: () => this.coordinator.confirmOverwriteStage(),
      });
    } else if (snapshot.topPhase === TOP_PHASES.GEAR_LOCKER) {
      renderGearLocker(mainEl, {
        mode: "GEAR_LOCKER",
        profile: snapshot.activeProfile || {},
        worldManifest: snapshot.worldManifest || {},
        lockerRemainingSec: snapshot.lockerRemainingSec,
        totalStars: snapshot.totalStars,
        activeModeTab: snapshot.lockerModeTab,
        activeLayerFilter: snapshot.lockerLayerFilter,
        animateEquipLayer: snapshot.animateEquipLayer,
        outfits: snapshot.outfits,
        selectedOutfitSlot: snapshot.selectedOutfitSlot,
        secretBase: snapshot.secretBase,
        rewardDaysCompleted: snapshot.rewardDaysCompleted,
        selectedSecretBaseSlot: snapshot.selectedSecretBaseSlot,
        onModeTabChange: (nextMode) => this.coordinator.setLockerModeTab(nextMode),
        onLayerFilterChange: (nextLayer) => this.coordinator.setLockerLayerFilter(nextLayer),
        onEquipChange: (nextEq, src, layer) => this.coordinator.equipChange(nextEq, src, layer),
        onPartnerChange: (nextPartnerId) => this.coordinator.partnerChange(nextPartnerId),
        onApplyOutfit: (slotIdx) => this.coordinator.applyFavoriteOutfit(slotIdx),
        onSaveOutfit: (slotIdx) => this.coordinator.saveFavoriteOutfit(slotIdx),
        onSelectSecretBaseSlot: (slotIdx) =>
          this.coordinator.setSelectedSecretBaseSlot(slotIdx),
        onSecretBaseChange: (nextBase) => this.coordinator.secretBaseChange(nextBase),
        onPlaySfx: (sfxId) => this.coordinator.playSfx(sfxId),
        onDone: () => this.coordinator.exitGearLocker(),
      });
    } else if (snapshot.topPhase === TOP_PHASES.REWARD_EQUIP) {
      renderGearLocker(mainEl, {
        mode: "REWARD_EQUIP",
        profile: snapshot.activeProfile || {},
        worldManifest: snapshot.worldManifest || {},
        newlyUnlockedParts: snapshot.newlyUnlockedParts,
        totalStars: snapshot.totalStars,
        activeLayerFilter: snapshot.lockerLayerFilter,
        animateEquipLayer: snapshot.animateEquipLayer,
        onLayerFilterChange: (nextLayer) => this.coordinator.setLockerLayerFilter(nextLayer),
        onEquipChange: (nextEq, src, layer) => this.coordinator.equipChange(nextEq, src, layer),
        onPartnerChange: (nextPartnerId) => this.coordinator.partnerChange(nextPartnerId),
        onPlaySfx: (sfxId) => this.coordinator.playSfx(sfxId),
        onDone: () => this.coordinator.finishRewardEquip(),
      });
    } else if (snapshot.topPhase === TOP_PHASES.ENCOUNTER) {
      this._renderEncounter(mainEl, snapshot);
    }
  }

  _resolveBossMeta(snapshot) {
    const bosses = snapshot.worldManifest?.bosses || {};
    return (
      (snapshot.currentStage?.boss_id && bosses[snapshot.currentStage.boss_id]) ||
      Object.values(bosses).find((b) => b?.stage_id === snapshot.currentStage?.stage_id) ||
      Object.values(bosses)[0] ||
      {}
    );
  }

  _renderEncounter(mainEl, snapshot) {
    if (snapshot.subPhase === SUB_PHASES.DISPATCH) {
      mainEl.innerHTML = `<div id="dispatch-slot"></div>`;
      const beat =
        snapshot.worldManifest?.mission_dispatch?.[snapshot.currentStage?.dispatch_beat_id];
      renderMissionDispatch(mainEl.querySelector("#dispatch-slot"), {
        mode: "dispatch",
        stage: snapshot.currentStage || {},
        dispatchBeat: beat,
        worldManifest: snapshot.worldManifest || {},
        subtitleLit: snapshot.subtitleLit,
        hasZhAudio: (k) => this.media.hasZhAudio(k),
        onReplayAudio: () => this.coordinator.replayActiveCue(beat?.dispatch_cue),
        onPlayZhAudio: (k) => this.media.playZhCue(k),
        onSkipOrContinue: () => this.coordinator.skipDispatch(),
      });
      return;
    }

    if (snapshot.subPhase === SUB_PHASES.BOSS_PAYOFF && snapshot.bossPayoffMsg) {
      if (snapshot.bossPayoffIsVictory) {
        mainEl.innerHTML = `<div id="victory-slot"></div>`;
        const beat =
          snapshot.worldManifest?.mission_dispatch?.[snapshot.currentStage?.dispatch_beat_id];
        renderMissionDispatch(mainEl.querySelector("#victory-slot"), {
          mode: "victory",
          stage: snapshot.currentStage || {},
          dispatchBeat: beat,
          worldManifest: snapshot.worldManifest || {},
          subtitleLit: true,
          stars: snapshot.lastStars,
          hasZhAudio: (k) => this.media.hasZhAudio(k),
          onReplayAudio: () => this.coordinator.replayActiveCue(beat?.victory_cue),
          onPlayZhAudio: (k) => this.media.playZhCue(k),
          onSkipOrContinue: () => this.coordinator.finishVictoryPayoff(),
        });
        return;
      }
      if ((snapshot.checkpoint?.boss_hp_max || 0) > 0) {
        mainEl.innerHTML = `<div id="boss-slot"></div>`;
        renderBossArena(mainEl.querySelector("#boss-slot"), {
          bossMeta: this._resolveBossMeta(snapshot),
          worldSha8: snapshot.worldManifest?.world_assets_sha8 || "",
          bossHpCurrent: snapshot.checkpoint?.boss_hp_current ?? 0,
          bossHpMax: snapshot.checkpoint?.boss_hp_max ?? 0,
          rechargeCharges: snapshot.checkpoint?.recharge_charges ?? 0,
          phase: snapshot.checkpoint?.phase || "boss_frame",
          payoffMessage: snapshot.bossPayoffMsg,
        });
        return;
      }
    }

    if (STATEFUL_PUZZLE_TYPES.has(snapshot.currentVariant?.interaction_type)) {
      mainEl.innerHTML = `<div id="rule-puzzle-slot"></div>`;
      snapshot.puzzleController.render(mainEl.querySelector("#rule-puzzle-slot"), {
        worldManifest: snapshot.worldManifest || {},
      });
      return;
    }

    mainEl.innerHTML = `
      <div id="boss-slot"></div>
      <div id="story-slot"></div>
      <div id="interaction-slot"></div>
    `;

    renderBossArena(mainEl.querySelector("#boss-slot"), {
      bossMeta: this._resolveBossMeta(snapshot),
      worldSha8: snapshot.worldManifest?.world_assets_sha8 || "",
      bossHpCurrent: snapshot.checkpoint?.boss_hp_current ?? 0,
      bossHpMax: snapshot.checkpoint?.boss_hp_max ?? 0,
      rechargeCharges: snapshot.checkpoint?.recharge_charges ?? 0,
      phase: snapshot.checkpoint?.phase || "boss_frame",
      payoffMessage: snapshot.bossPayoffMsg,
    });

    const panels = snapshot.currentVariant?.story_panels || [];
    if (panels.length > 0) {
      const itype = snapshot.currentVariant?.interaction_type;
      renderStoryPanels(mainEl.querySelector("#story-slot"), {
        panels,
        worldManifest: snapshot.worldManifest || {},
        subtitleLit: snapshot.subtitleLit,
        hideCountPill: itype === "clock_face_v1" || itype === "fraction_v1",
        hasZhAudio: (k) => this.media.hasZhAudio(k),
        onReplayCue: (cue) => this.coordinator.replayActiveCue(cue),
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
    ].includes(snapshot.subPhase);

    if (snapshot.currentVariant?.interaction_type === "micro_comic_v1") {
      renderEcoComic(interactionSlot, {
        variant: snapshot.currentVariant,
        worldManifest: snapshot.worldManifest || {},
        subtitleLit: snapshot.subtitleLit,
        closureMessage: snapshot.closureMessage,
        inputsDisabled,
        hasZhAudio: (k) => this.media.hasZhAudio(k),
        onReplayCue: (cue) => this.coordinator.replayActiveCue(cue),
        onPlayZhAudio: (k) => this.media.playZhCue(k),
        onSelectOption: (optId, idx) => this.coordinator.submitAnswer(null, optId, idx),
      });
    } else if (snapshot.currentVariant?.interaction_type === "english_quest_v1") {
      renderEnglishQuest(interactionSlot, {
        variant: snapshot.currentVariant,
        worldManifest: snapshot.worldManifest || {},
        subPhase: snapshot.subPhase,
        subtitleLit: snapshot.subtitleLit,
        closureMessage: snapshot.closureMessage,
        guidedAnswer: snapshot.guidedAnswer,
        flipAnimate: snapshot.flipAnimate,
        inputsDisabled,
        hasZhAudio: (k) => this.media.hasZhAudio(k),
        onReplayCue: (cue) => this.coordinator.replayActiveCue(cue),
        onPlayZhAudio: (k) => this.media.playZhCue(k),
        onSelectOption: (optId, idx) => this.coordinator.submitAnswer(null, optId, idx),
      });
    } else if (snapshot.currentVariant?.interaction_type === "chinese_quest_v1") {
      renderChineseQuest(interactionSlot, {
        variant: snapshot.currentVariant,
        worldManifest: snapshot.worldManifest || {},
        subPhase: snapshot.subPhase,
        subtitleLit: snapshot.subtitleLit,
        closureMessage: snapshot.closureMessage,
        guidedAnswer: snapshot.guidedAnswer,
        flipAnimate: snapshot.flipAnimate,
        inputsDisabled,
        visionReady:
          snapshot.capabilities.supportsVision && Boolean(snapshot.health?.vision_ready),
        actionLiveState: snapshot.actionLiveState,
        showTouchFallback: snapshot.showActionTouchFallback,
        hasZhAudio: (k) => this.media.hasZhAudio(k),
        onReplayCue: (cue) => this.coordinator.replayActiveCue(cue),
        onPlayZhAudio: (k) => this.media.playZhCue(k),
        onRequestTouchFallback: () => this.coordinator.requestActionTouchFallback(),
        onSubmitAnswer: (payloadObj) => this.coordinator.submitChineseAnswer(payloadObj),
      });
    } else {
      renderTwoLockMath(interactionSlot, {
        variant: snapshot.currentVariant || {},
        subPhase: snapshot.subPhase,
        closureSpec: snapshot.closureSpec,
        guidedAnswer: snapshot.guidedAnswer,
        flipAnimate: snapshot.flipAnimate,
        inputsDisabled,
        onSelectLock1: (opKey, idx) => this.coordinator.submitAnswer(1, opKey, idx),
        onSelectLock2: (val, idx) => this.coordinator.submitAnswer(2, val, idx),
        onReplayDemo: () => this.coordinator.triggerHandDemo(),
      });
    }
  }
}

if (typeof document !== "undefined") {
  const appRoot = document.getElementById("app-root");
  if (appRoot) {
    const app = new WorkspaceApp(appRoot);
    app.init();
  }
}
