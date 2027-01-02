/**
 * Meow Quest V1 — Parent Dashboard (History API: /parent/status & /parent/enroll)
 *
 * Features:
 *   - PIN login (15-min HttpOnly cookie)
 *   - Separate twin diagnostic tabs (no side-by-side comparison)
 *   - System health lights (TLS cert days, audio, vision worker, font_source/ivs_verified)
 *   - VISION_ENABLED toggle, turn_soft_cap_seconds (10/30m), unlock_today, 5-min pair code
 *   - /parent/enroll: 60s calibration preview, SVG helmet/goggles alignment frame,
 *     5-10 enrollment photos, 1-photo paper-doll avatar (cartoon/original + anchor sliders)
 *   - Separate DELETE biometrics, DELETE avatar, and combined wipe with confirmation
 *   - Redacted CSV / JSON export
 */

import { ApiClient, ApiError, createApiClient, MAX_BINARY_BYTES } from "./api_client.js";
import {
  childPageUrl,
  getOfflineConfig,
  isOfflineMode,
  resolveAvatarUrl,
  worldAssetUrl,
} from "./asset_urls.js";
import { renderPaperDollSvg } from "./components/paper_doll_svg.js";
import {
  formatNumber,
  getAvailableLanguages,
  getAvailableVoices,
  getLanguageMeta,
  getVoiceMeta,
  loadLocales,
  pickLocalized,
  setLanguage,
  t,
} from "./i18n.js";

const PARENT_LANGUAGE_STORAGE_KEY = "mq_parent_ui_language";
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

function esc(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function healthDotClass(ok, warn = false) {
  if (!ok) return "mq-health-bad";
  return warn ? "mq-health-warn" : "mq-health-ok";
}

async function fileOrCanvasToJpegBlob(sourceEl, maxDim = 480) {
  const canvas = document.createElement("canvas");
  let w = 0;
  let h = 0;

  if (sourceEl instanceof HTMLVideoElement) {
    w = sourceEl.videoWidth || 480;
    h = sourceEl.videoHeight || 360;
  } else if (sourceEl instanceof HTMLImageElement) {
    w = sourceEl.naturalWidth || 480;
    h = sourceEl.naturalHeight || 480;
  } else {
    return null;
  }

  const scale = Math.min(1, maxDim / Math.max(w, h));
  canvas.width = Math.max(1, Math.round(w * scale));
  canvas.height = Math.max(1, Math.round(h * scale));
  const ctx = canvas.getContext("2d");
  if (!ctx) return null;
  ctx.drawImage(sourceEl, 0, 0, canvas.width, canvas.height);

  for (const q of [0.8, 0.65, 0.5, 0.35]) {
    const blob = await new Promise((resolve) =>
      canvas.toBlob((b) => resolve(b), "image/jpeg", q)
    );
    if (blob && blob.size <= MAX_BINARY_BYTES) {
      return blob;
    }
  }
  return null;
}

function readFileAsImage(file) {
  return new Promise((resolve, reject) => {
    const url = URL.createObjectURL(file);
    const img = new Image();
    img.onload = () => {
      URL.revokeObjectURL(url);
      resolve(img);
    };
    img.onerror = (err) => {
      URL.revokeObjectURL(url);
      reject(err);
    };
    img.src = url;
  });
}

export class ParentDashboard {
  constructor(rootEl) {
    this.rootEl = rootEl;
    this.api = new ApiClient();
    this.offline = isOfflineMode();
    this.offlineConfig = getOfflineConfig();
    this.pinConfigured = !this.offline;
    this.pendingRecoveryCode = null;
    this.showForgotPin = false;
    this.precacheGroups = [];
    this.precacheState = {};
    this._swMessageBound = false;

    this.authenticated = false;
    this.route = this._resolveRoute(window.location.pathname, window.location.hash);

    this.overview = null;
    this.settings = {};
    this.selectedTwinId = null;
    this.selectedChapterByTwin = {};
    this.enrollTwinId = null;
    this.statusNotice = "";
    this.pairCodeInfo = null;
    this.pinError = "";

    // Enroll camera & avatar preview state
    this.enrollStream = null;
    this.avatarStyle = "cartoon";
    this.avatarAnchor = { cx: 0.5, cy: 0.48, scale: 1.0, rot_deg: 0.0 };
    this.avatarPreviewBlob = null;
    this.avatarPreviewDataUrl = null;
    this.savedAvatarProfiles = {};
    this.selectedPartnerByTwin = {};
    this.confirmDeleteMode = null; // null | "biometrics" | "avatar" | "all"
    this._calibrationTimer = null;
    this._calibrationDeviceId = "";

    if (this.offline) {
      window.addEventListener("hashchange", () => {
        if (!this.authenticated) return;
        const nextRoute = this._resolveRoute(window.location.pathname, window.location.hash);
        if (nextRoute === this.route) return;
        this.route = nextRoute;
        this.render();
      });
    } else {
      window.addEventListener("popstate", () => {
        this.route = this._resolveRoute(window.location.pathname, window.location.hash);
        this.render();
      });
    }
  }

  _resolveRoute(pathname = window.location.pathname, hash = window.location.hash) {
    if (this.offline) {
      return String(hash || "").includes("enroll") ? "enroll" : "status";
    }
    if (String(pathname || "").startsWith("/parent/enroll")) return "enroll";
    return "status";
  }

  _navigate(subRoute) {
    const nextRoute = subRoute === "enroll" ? "enroll" : "status";
    if (this.offline) {
      const targetHash = nextRoute === "enroll" ? "#/enroll" : "#/status";
      this.route = nextRoute;
      this.statusNotice = "";
      if (window.location.hash !== targetHash) {
        window.location.hash = targetHash;
      }
      this.render();
      return;
    }
    const target = nextRoute === "enroll" ? "/parent/enroll" : "/parent/status";
    if (window.location.pathname !== target) {
      history.pushState({}, "", target);
    }
    this.route = nextRoute;
    this.statusNotice = "";
    this.render();
  }

  _bindServiceWorkerMessages() {
    if (!this.offline || this._swMessageBound || !("serviceWorker" in navigator)) {
      return;
    }
    this._swMessageBound = true;
    navigator.serviceWorker.addEventListener("message", (event) => {
      const data = event?.data;
      if (!data || typeof data !== "object") return;
      const gid = String(data.groupId || "");
      if (!gid) return;
      if (data.type === "PRECACHE_PROGRESS") {
        const done = Number(data.done || 0);
        const total = Number(data.total || 0);
        this.precacheState[gid] = {
          status: total > 0 && done >= total ? "done" : "running",
          done,
          total,
          reason: "",
        };
        this.render();
      } else if (data.type === "PRECACHE_ERROR") {
        this.precacheState[gid] = {
          status: "error",
          done: 0,
          total: 0,
          reason: String(data.reason || "precache_failed"),
        };
        this.statusNotice =
          data.reason === "quota_exceeded"
            ? t("parent.offline_precache.quota_exceeded")
            : t("parent.offline_precache.error", { reason: data.reason || "unknown" });
        this.render();
      }
    });
  }

  async init() {
    this.api = await createApiClient();
    await loadLocales(this.api);
    const storedLang = safeLocalGet(PARENT_LANGUAGE_STORAGE_KEY);
    if (storedLang && getAvailableLanguages().some((l) => l.code === storedLang)) {
      await setLanguage(storedLang, { applyDom: true });
    }
    this.pinConfigured = this.offline ? await this.api.isPinConfigured() : true;
    this._bindServiceWorkerMessages();
    await this._loadDashboardData();
  }

  async _loadDashboardData() {
    if (this.offline) {
      this.pinConfigured = await this.api.isPinConfigured();
    } else {
      this.pinConfigured = true;
    }
    try {
      const [overview, settingsResp] = await Promise.all([
        this.api.getParentOverview(),
        this.api.getParentSettings(),
      ]);
      this.authenticated = true;
      this.overview = overview;
      this.settings = settingsResp?.settings || {};
      const storedParentLang = safeLocalGet(PARENT_LANGUAGE_STORAGE_KEY);
      const langs = getAvailableLanguages();
      if (
        (!storedParentLang || !langs.some((l) => l.code === storedParentLang)) &&
        this.settings?.ui_language &&
        langs.some((l) => l.code === this.settings.ui_language)
      ) {
        await setLanguage(this.settings.ui_language, { applyDom: true });
      }
      if (this.offline && typeof this.api.getPrecacheGroups === "function") {
        this.precacheGroups = await this.api.getPrecacheGroups().catch(() => []);
      }
      const partnerIds = Object.keys(this.overview?.available_partners || {});
      const fallbackPartnerId = partnerIds[0] || "patrol_blue";
      if (!this.overview?.twins?.some((t) => t.profile_id === this.selectedTwinId)) {
        this.selectedTwinId = this.overview?.twins?.[0]?.profile_id || null;
      }
      if (!this.overview?.twins?.some((t) => t.profile_id === this.enrollTwinId)) {
        this.enrollTwinId = this.overview?.twins?.[0]?.profile_id || null;
      }
      for (const t of this.overview?.twins || []) {
        this.selectedPartnerByTwin[t.profile_id] = t.partner_id || fallbackPartnerId;
        if (t.avatar_url) {
          this.savedAvatarProfiles[t.profile_id] = {
            avatar_url: resolveAvatarUrl(t.avatar_url, Date.now()),
            avatar_style: t.avatar_style || "cartoon",
            anchor: t.avatar_anchor || { cx: 0.5, cy: 0.48, scale: 1.0, rot_deg: 0.0 },
          };
        } else {
          delete this.savedAvatarProfiles[t.profile_id];
        }
      }
      this._syncEnrollStateFromTwin(this.enrollTwinId);
      this.pinError = "";
    } catch (err) {
      if (err instanceof ApiError && (err.status === 401 || err.status === 403)) {
        this.authenticated = false;
      } else {
        this.statusNotice = err?.detail || t("parent.nav.load_failed");
      }
    }
    this.render();
  }

  _renderParentQuickLanguageSwitcherHtml() {
    const langs = getAvailableLanguages();
    const curLang = getLanguageMeta().code;
    return `
      <label class="mq-locale-switcher" style="gap:6px;" data-testid="parent-quick-switcher">
        <span style="font-size:0.82rem;font-weight:800;">${esc(t("common.language_label"))}</span>
        <select
          id="parent-quick-select-language"
          class="mq-locale-select"
          data-testid="parent-quick-select-language"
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
    `;
  }

  _bindParentQuickLanguageSwitcher() {
    this.rootEl
      .querySelector("#parent-quick-select-language")
      ?.addEventListener("change", async (e) => {
        const nextLang = e.target.value;
        safeLocalSet(PARENT_LANGUAGE_STORAGE_KEY, nextLang);
        await setLanguage(nextLang, { applyDom: true });
        this.render();
      });
  }

  _syncEnrollStateFromTwin(twinId) {
    const saved = this.savedAvatarProfiles[twinId];
    if (saved) {
      this.avatarStyle =
        saved.avatar_style && saved.avatar_style !== "default_partner"
          ? saved.avatar_style
          : "cartoon";
      if (saved.anchor) {
        this.avatarAnchor = {
          cx: Number.isFinite(Number(saved.anchor.cx)) ? Number(saved.anchor.cx) : 0.5,
          cy: Number.isFinite(Number(saved.anchor.cy)) ? Number(saved.anchor.cy) : 0.48,
          scale: Number.isFinite(Number(saved.anchor.scale)) ? Number(saved.anchor.scale) : 1.0,
          rot_deg: Number.isFinite(Number(saved.anchor.rot_deg)) ? Number(saved.anchor.rot_deg) : 0.0,
        };
      } else {
        this.avatarAnchor = { cx: 0.5, cy: 0.48, scale: 1.0, rot_deg: 0.0 };
      }
    } else {
      this.avatarStyle = "cartoon";
      this.avatarAnchor = { cx: 0.5, cy: 0.48, scale: 1.0, rot_deg: 0.0 };
    }
  }

  render() {
    if (!this.authenticated) {
      this._renderPinLogin();
      return;
    }

    const health = this.overview?.system_health || {};
    const twins = this.overview?.twins || [];

    const enrollLabel = this.offline ? t("parent.nav.enroll_btn_offline") : t("parent.nav.enroll_btn");
    const statusLabel = this.offline ? t("parent.nav.status_btn_offline") : t("parent.nav.status_btn");
    const pageHeading =
      this.route === "enroll"
        ? this.offline
          ? t("parent.nav.offline_enroll_title")
          : t("parent.nav.enroll_title")
        : t("parent.nav.status_title");

    this.rootEl.innerHTML = `
      <header class="mq-card mq-parent-nav">
        <div>
          <div class="mq-pill">${esc(t("parent.nav.pill"))}</div>
          <h1 style="margin:6px 0 0;">${esc(pageHeading)}</h1>
        </div>
        <div class="mq-row">
          ${this._renderParentQuickLanguageSwitcherHtml()}
          ${
            this.offline
              ? `<a href="${esc(childPageUrl())}" class="mq-btn mq-btn-secondary" data-testid="link-back-child">${esc(t("parent.nav.back_child"))}</a>`
              : ""
          }
          <button
            type="button"
            id="nav-status"
            class="mq-btn ${this.route === "status" ? "mq-btn-blue" : "mq-btn-secondary"}"
            data-testid="nav-parent-status"
          >
            ${esc(statusLabel)}
          </button>
          <button
            type="button"
            id="nav-enroll"
            class="mq-btn ${this.route === "enroll" ? "mq-btn-blue" : "mq-btn-secondary"}"
            data-testid="nav-parent-enroll"
          >
            ${esc(enrollLabel)}
          </button>
          ${
            this.offline
              ? ""
              : `<a href="/dev/font-audit" class="mq-btn mq-btn-secondary" data-testid="link-font-audit">${esc(t("parent.nav.font_audit_link"))}</a>`
          }
          <button type="button" id="btn-parent-logout" class="mq-btn mq-btn-secondary" data-testid="btn-parent-logout">
            ${esc(t("parent.nav.logout"))}
          </button>
        </div>
      </header>

      ${
        this.statusNotice
          ? `<div class="mq-card" style="background:#FFF3CF;border-color:#C9981B;" data-testid="parent-notice">${esc(this.statusNotice)}</div>`
          : ""
      }

      <div id="parent-view-body" style="display:flex;flex-direction:column;gap:20px;"></div>
    `;

    this._bindParentQuickLanguageSwitcher();
    this.rootEl.querySelector("#nav-status")?.addEventListener("click", () => this._navigate("status"));
    this.rootEl.querySelector("#nav-enroll")?.addEventListener("click", () => this._navigate("enroll"));
    this.rootEl.querySelector("#btn-parent-logout")?.addEventListener("click", async () => {
      await this.api.parentLogout().catch(() => {});
      this._stopEnrollCamera();
      if (this.offline) {
        this.pinConfigured = await this.api.isPinConfigured();
      }
      this.pendingRecoveryCode = null;
      this.showForgotPin = false;
      this.authenticated = false;
      this.render();
    });

    const bodyEl = this.rootEl.querySelector("#parent-view-body");
    if (this.route === "enroll") {
      this._renderEnrollView(bodyEl, twins, health);
    } else {
      this._renderStatusView(bodyEl, twins, health);
    }
  }

  _renderPinLogin() {
    const backLinkHtml = `
      <div class="mq-row" style="justify-content:space-between;margin-bottom:12px;">
        ${
          this.offline
            ? `<a href="${esc(childPageUrl())}" class="mq-btn mq-btn-secondary" data-testid="link-back-child">${esc(t("parent.nav.back_child"))}</a>`
            : `<span></span>`
        }
        ${this._renderParentQuickLanguageSwitcherHtml()}
      </div>
    `;

    if (this.offline && this.pendingRecoveryCode) {
      this.rootEl.innerHTML = `
        <section class="mq-card" style="max-width:480px;margin:48px auto;">
          ${backLinkHtml}
          <div class="mq-pill" style="background:#FFF1B8;border-color:#C9981B;">${esc(t("parent.pin.recovery_pill"))}</div>
          <h1 style="margin:8px 0;">${esc(t("parent.pin.recovery_title"))}</h1>
          <p style="margin:0 0 14px;color:var(--ink-muted);">
            ${esc(t("parent.pin.recovery_desc"))}
          </p>
          <div
            class="mq-card"
            style="text-align:center;font-size:1.7rem;font-weight:900;letter-spacing:3px;background:#FFFDF7;margin-bottom:16px;"
            data-testid="recovery-code-display"
          >
            ${esc(this.pendingRecoveryCode)}
          </div>
          <button
            type="button"
            id="btn-ack-recovery-code"
            class="mq-btn mq-btn-primary"
            style="width:100%;"
            data-testid="btn-ack-recovery-code"
          >
            ${esc(t("parent.pin.recovery_ack_btn"))}
          </button>
        </section>
      `;
      this._bindParentQuickLanguageSwitcher();
      this.rootEl.querySelector("#btn-ack-recovery-code")?.addEventListener("click", async () => {
        this.pendingRecoveryCode = null;
        await this._loadDashboardData();
      });
      return;
    }

    if (this.offline && this.offlineConfig?.mode === "full" && !this.pinConfigured) {
      this.rootEl.innerHTML = `
        <section class="mq-card" style="max-width:460px;margin:48px auto;">
          ${backLinkHtml}
          <div class="mq-pill">${esc(t("parent.pin.first_run_pill"))}</div>
          <h1 style="margin:8px 0;">${esc(t("parent.pin.first_run_title"))}</h1>
          <p style="margin:0 0 14px;color:var(--ink-muted);">
            ${esc(t("parent.pin.first_run_desc"))}
          </p>
          ${
            this.pinError
              ? `<div class="mq-pill" style="background:#FFE4E1;border-color:#C44A4A;margin-bottom:12px;" data-testid="pin-error">${esc(this.pinError)}</div>`
              : ""
          }
          <form id="first-run-pin-form" class="mq-form-row" data-testid="first-run-pin-form">
            <input
              id="input-setup-pin"
              class="mq-input"
              type="password"
              inputmode="numeric"
              minlength="4"
              autocomplete="new-password"
              placeholder="${esc(t("parent.pin.first_run_placeholder"))}"
              data-testid="input-setup-pin"
              required
            />
            <button type="submit" class="mq-btn mq-btn-primary" data-testid="btn-setup-pin">
              ${esc(t("parent.pin.first_run_btn"))}
            </button>
          </form>
        </section>
      `;
      this._bindParentQuickLanguageSwitcher();
      this.rootEl.querySelector("#first-run-pin-form")?.addEventListener("submit", async (e) => {
        e.preventDefault();
        const pin = this.rootEl.querySelector("#input-setup-pin")?.value || "";
        try {
          const res = await this.api.setupInitialPin(pin);
          this.pinConfigured = true;
          this.pendingRecoveryCode = res.recovery_code;
          this.pinError = "";
          this.render();
        } catch (err) {
          this.pinError = err?.detail || t("parent.pin.first_run_error");
          this.render();
        }
      });
      return;
    }

    const isDemoOffline = this.offline && this.offlineConfig?.mode === "demo";
    const isFullOffline = this.offline && this.offlineConfig?.mode === "full";

    this.rootEl.innerHTML = `
      <section class="mq-card" style="max-width:440px;margin:48px auto;">
        ${backLinkHtml}
        <div class="mq-pill">${esc(t("parent.pin.auth_pill"))}</div>
        <h1 style="margin:8px 0;">${esc(t("parent.pin.auth_title"))}</h1>
        <p style="margin:0 0 14px;color:var(--ink-muted);">
          ${esc(t("parent.pin.auth_desc"))}${this.offline ? "" : esc(t("parent.pin.auth_desc_enroll_suffix"))}
        </p>
        ${
          isDemoOffline
            ? `<div class="mq-pill" style="background:#FFF3CF;border-color:#C9981B;margin-bottom:12px;" data-testid="demo-pin-hint">${esc(t("parent.pin.demo_hint"))}</div>`
            : ""
        }
        ${
          this.pinError
            ? `<div class="mq-pill" style="background:#FFE4E1;border-color:#C44A4A;margin-bottom:12px;" data-testid="pin-error">${esc(this.pinError)}</div>`
            : ""
        }
        <form id="parent-login-form" class="mq-form-row">
          <input
            id="input-parent-pin"
            class="mq-input"
            type="password"
            inputmode="numeric"
            autocomplete="current-password"
            placeholder="${esc(t("parent.pin.pin_placeholder"))}"
            data-testid="input-parent-pin"
            required
          />
          <button type="submit" class="mq-btn mq-btn-primary" data-testid="btn-parent-login">
            ${esc(t("parent.pin.login_btn"))}
          </button>
        </form>
        ${
          isFullOffline
            ? `
          <div style="margin-top:14px;">
            <button type="button" id="btn-forgot-pin" class="mq-btn mq-btn-secondary" data-testid="btn-forgot-pin">
              ${esc(t("parent.pin.forgot_btn"))}
            </button>
          </div>
          ${
            this.showForgotPin
              ? `
            <form id="forgot-pin-form" class="mq-form-row" style="margin-top:14px;padding-top:14px;border-top:2px dashed var(--border-warm);" data-testid="forgot-pin-form">
              <input
                id="input-recovery-code"
                class="mq-input"
                type="text"
                placeholder="${esc(t("parent.pin.recovery_placeholder"))}"
                data-testid="input-recovery-code"
                required
              />
              <input
                id="input-reset-new-pin"
                class="mq-input"
                type="password"
                inputmode="numeric"
                minlength="4"
                placeholder="${esc(t("parent.pin.new_pin_placeholder"))}"
                data-testid="input-reset-new-pin"
                required
              />
              <button type="submit" class="mq-btn mq-btn-blue" data-testid="btn-submit-reset-pin">
                ${esc(t("parent.pin.reset_btn"))}
              </button>
            </form>
          `
              : ""
          }
        `
            : ""
        }
      </section>
    `;

    this._bindParentQuickLanguageSwitcher();
    this.rootEl.querySelector("#parent-login-form")?.addEventListener("submit", async (e) => {
      e.preventDefault();
      const pin = this.rootEl.querySelector("#input-parent-pin")?.value || "";
      try {
        await this.api.parentLogin(pin);
        await this._loadDashboardData();
      } catch (err) {
        this.pinError = err?.detail || t("parent.pin.login_error");
        this.render();
      }
    });

    this.rootEl.querySelector("#btn-forgot-pin")?.addEventListener("click", () => {
      this.showForgotPin = !this.showForgotPin;
      this.pinError = "";
      this.render();
    });

    this.rootEl.querySelector("#forgot-pin-form")?.addEventListener("submit", async (e) => {
      e.preventDefault();
      const code = this.rootEl.querySelector("#input-recovery-code")?.value || "";
      const newPin = this.rootEl.querySelector("#input-reset-new-pin")?.value || "";
      try {
        await this.api.resetPinWithRecoveryCode(code, newPin);
        this.showForgotPin = false;
        this.pinError = "";
        await this._loadDashboardData();
      } catch (err) {
        this.pinError = err?.detail || t("parent.pin.reset_error");
        this.render();
      }
    });
  }

  _renderStatusView(bodyEl, twins, health) {
    const activeTwin = twins.find((t) => t.profile_id === this.selectedTwinId) || twins[0] || null;
    const certDays = health.tls_cert_days_remaining;
    const certWarn = typeof certDays === "number" && certDays < 30;
    const turnSoftCap = Number(this.settings?.turn_soft_cap_seconds || 600);
    const visionEnabled = Boolean(this.settings?.vision_enabled);
    const showZhuyin = this.settings?.show_zhuyin !== false;
    const sfxEnabled = this.settings?.sfx_enabled !== false;
    const zhAudioCount = Number(health.zh_audio_assets_count ?? 0);
    const langs = getAvailableLanguages();
    const voices = getAvailableVoices();
    const currentUiLanguage =
      this.settings?.ui_language || (showZhuyin ? "zh-TW-bpmf" : "zh-TW");
    const currentVoiceLocale =
      this.settings?.voice_locale ||
      (String(this.settings?.zh_speech_mode || "off") === "off" ? "en-US" : "zh-TW+en-US");
    const turnCapMins = Math.round(turnSoftCap / 60);

    bodyEl.innerHTML = `
      <!-- Profile Independent Tabs (never side-by-side comparison) -->
      <section class="mq-card" data-testid="twin-diagnostics-section">
        <div class="mq-row" style="justify-content:space-between;margin-bottom:16px;">
          <div class="mq-tab-bar" role="tablist" aria-label="${esc(t("parent.tabs.tablist_label"))}">
            ${twins
              .map(
                (tItem) => `
              <button
                type="button"
                role="tab"
                aria-selected="${tItem.profile_id === activeTwin?.profile_id ? "true" : "false"}"
                class="mq-tab-btn"
                data-twin-tab="${esc(tItem.profile_id)}"
                data-testid="twin-tab-${esc(tItem.profile_id)}"
              >
                ${esc(t("parent.tabs.twin_tab", { name: tItem.display_name }))}
              </button>
            `
              )
              .join("")}
          </div>
          <div class="mq-row">
            <a href="${esc(this.api.getExportUrl("json"))}" class="mq-btn mq-btn-secondary" data-testid="btn-export-json">${esc(t("parent.tabs.export_json"))}</a>
            <a href="${esc(this.api.getExportUrl("csv"))}" class="mq-btn mq-btn-secondary" data-testid="btn-export-csv">${esc(t("parent.tabs.export_csv"))}</a>
          </div>
        </div>

        ${
          activeTwin
            ? this._renderSingleTwinMetricsHtml(activeTwin)
            : `<p>${esc(t("parent.tabs.no_twins"))}</p>`
        }
      </section>

      <!-- Controls & System Health -->
      <section class="mq-card" data-testid="parent-controls-section">
        <h2 style="margin-top:0;">${esc(t("parent.health.title"))}</h2>
        <div class="mq-health-row" style="margin-bottom:16px;">
          <span class="mq-pill">
            <span class="mq-health-dot ${healthDotClass(Boolean(health.core_ready))}"></span>
            ${esc(t("parent.health.core_label"))}${esc(health.core_ready ? t("parent.health.core_ready") : t("parent.health.core_not_ready"))}
          </span>
          <span class="mq-pill">
            <span class="mq-health-dot ${healthDotClass(!visionEnabled || Boolean(health.vision_ready))}"></span>
            ${esc(t("parent.health.vision_label"))}${esc(health.vision_ready ? t("parent.health.vision_running") : t("parent.health.vision_stopped"))}
          </span>
          <span class="mq-pill">
            <span class="mq-health-dot ${healthDotClass(certDays === null || certDays >= 7, certWarn)}"></span>
            ${esc(t("parent.health.tls_label"))}${esc(certDays === null || certDays === undefined ? t("parent.health.tls_localhost") : t("parent.health.tls_days", { days: formatNumber(certDays) }))}
          </span>
          <span class="mq-pill">
            ${esc(t("parent.health.font_label", { source: health.font_source || "-", ivs: String(Boolean(health.ivs_verified)) }))}
          </span>
          <span class="mq-pill">
            ${esc(t("parent.health.pack_label", { version: health.active_pack_version || "-", count: formatNumber(health.audio_assets_count ?? 0) }))}
          </span>
          <span class="mq-pill" data-testid="zh-audio-health-pill">
            <span class="mq-health-dot ${healthDotClass(true, zhAudioCount === 0)}"></span>
            ${esc(t("parent.health.zh_audio_label", { count: formatNumber(zhAudioCount) }))}
          </span>
          <span class="mq-pill">
            ${esc(t("parent.health.backup_label", { count: formatNumber(health.backup_count ?? 0) }))}
          </span>
        </div>

        <div class="mq-metrics-grid">
          ${
            this.offline
              ? ""
              : `
          <div class="mq-metric-card">
            <span class="mq-metric-label">${esc(t("parent.controls.vision_label"))}</span>
            <div style="font-weight:800;">${esc(visionEnabled ? t("parent.controls.vision_on") : t("parent.controls.vision_off"))}</div>
            <button type="button" id="btn-toggle-vision" class="mq-btn mq-btn-secondary" data-testid="btn-toggle-vision">
              ${esc(t("parent.controls.vision_toggle_btn", { target: visionEnabled ? t("parent.controls.vision_target_off") : t("parent.controls.vision_target_on") }))}
            </button>
          </div>
          `
          }

          <div class="mq-metric-card">
            <span class="mq-metric-label">${esc(t("parent.controls.turn_cap_label"))}</span>
            <div style="font-weight:800;">${esc(t("parent.controls.turn_cap_current", { mins: formatNumber(turnCapMins) }))}</div>
            <div class="mq-row">
              <button type="button" id="btn-cap-600" class="mq-btn ${turnSoftCap === 600 ? "mq-btn-blue" : "mq-btn-secondary"}" data-testid="btn-cap-600">
                ${esc(t("parent.controls.turn_cap_opt", { mins: formatNumber(10) }))}
              </button>
              <button type="button" id="btn-cap-1800" class="mq-btn ${turnSoftCap === 1800 ? "mq-btn-blue" : "mq-btn-secondary"}" data-testid="btn-cap-1800">
                ${esc(t("parent.controls.turn_cap_opt", { mins: formatNumber(30) }))}
              </button>
            </div>
          </div>

          ${
            this.offline
              ? ""
              : `
          <div class="mq-metric-card">
            <span class="mq-metric-label">${esc(t("parent.controls.pair_code_label"))}</span>
            <div style="font-size:1.5rem;font-weight:900;letter-spacing:3px;" data-testid="pair-code-display">
              ${this.pairCodeInfo ? esc(this.pairCodeInfo.pair_code) : esc(t("parent.controls.pair_code_none"))}
            </div>
            <button type="button" id="btn-gen-pair-code" class="mq-btn mq-btn-primary" data-testid="btn-gen-pair-code">
              ${esc(t("parent.controls.pair_code_btn"))}
            </button>
          </div>
          `
          }

          <div class="mq-metric-card">
            <span class="mq-metric-label">${esc(t("parent.controls.ui_language_label"))}</span>
            <select
              id="select-global-ui-language"
              class="mq-input"
              data-testid="select-global-ui-language"
              aria-label="${esc(t("parent.controls.ui_language_label"))}"
            >
              ${langs
                .map(
                  (l) =>
                    `<option value="${esc(l.code)}" ${l.code === currentUiLanguage ? "selected" : ""}>${esc(l.native_label || l.label || l.code)}</option>`
                )
                .join("")}
            </select>
            <div style="font-size:0.85rem;color:var(--ink-muted);font-weight:700;" data-testid="zhuyin-global-status">
              ${esc(showZhuyin ? t("parent.controls.zhuyin_on") : t("parent.controls.zhuyin_off"))}
            </div>
          </div>

          <div class="mq-metric-card">
            <span class="mq-metric-label">${esc(t("parent.controls.sfx_label"))}</span>
            <div style="font-weight:800;" data-testid="sfx-global-status">${esc(sfxEnabled ? t("parent.controls.sfx_status_on") : t("parent.controls.sfx_status_off"))}</div>
            <button type="button" id="btn-toggle-sfx" class="mq-btn ${sfxEnabled ? "mq-btn-blue" : "mq-btn-secondary"}" data-testid="toggle-sfx-enabled">
              ${esc(sfxEnabled ? t("parent.controls.sfx_toggle_to_off") : t("parent.controls.sfx_toggle_to_on"))}
            </button>
          </div>

          <div class="mq-metric-card">
            <span class="mq-metric-label">${esc(t("parent.controls.voice_locale_label"))}</span>
            <select
              id="select-global-voice-locale"
              class="mq-input"
              data-testid="select-global-voice-locale"
              aria-label="${esc(t("parent.controls.voice_locale_label"))}"
            >
              ${voices
                .map(
                  (v) =>
                    `<option value="${esc(v.code)}" ${v.code === currentVoiceLocale ? "selected" : ""}>${esc(pickLocalized(v, "label") || v.label || v.code)}</option>`
                )
                .join("")}
            </select>
            ${
              zhAudioCount === 0
                ? `<div style="font-size:0.8rem;color:var(--ink-muted);">${esc(t("parent.controls.zh_speech_missing_hint"))}</div>`
                : ""
            }
          </div>
        </div>
      </section>

      ${this._renderProfileManagementSectionHtml(twins)}

      ${this.offline ? this._renderOfflineBackupAndPrecacheHtml() : ""}
    `;

    const downloadBlobText = (filename, mimeType, content) => {
      const blob = new Blob([content], { type: mimeType });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    };

    if (this.offline) {
      bodyEl.querySelector('[data-testid="btn-export-json"]')?.addEventListener("click", async (e) => {
        e.preventDefault();
        try {
          const res = await this.api.exportReportData("json");
          downloadBlobText(res.filename, res.mimeType, res.content);
        } catch (err) {
          this.statusNotice = err?.detail || t("parent.tabs.export_json_failed");
          this.render();
        }
      });

      bodyEl.querySelector('[data-testid="btn-export-csv"]')?.addEventListener("click", async (e) => {
        e.preventDefault();
        try {
          const res = await this.api.exportReportData("csv");
          downloadBlobText(res.filename, res.mimeType, res.content);
        } catch (err) {
          this.statusNotice = err?.detail || t("parent.tabs.export_csv_failed");
          this.render();
        }
      });

      bodyEl.querySelector("#btn-export-backup")?.addEventListener("click", async () => {
        try {
          const backupObj = await this.api.exportBackup();
          downloadBlobText(
            "meow_quest_offline_backup.json",
            "application/json;charset=utf-8",
            JSON.stringify(backupObj, null, 2)
          );
          this.statusNotice = t("parent.offline_backup.export_notice");
          this.render();
        } catch (err) {
          this.statusNotice = err?.detail || t("parent.offline_backup.export_failed");
          this.render();
        }
      });

      bodyEl.querySelector("#input-import-backup")?.addEventListener("change", async (e) => {
        const file = e.target.files?.[0];
        if (!file) return;
        try {
          const text = await file.text();
          const parsed = JSON.parse(text);
          await this.api.importBackup(parsed);
          this.statusNotice = t("parent.offline_backup.import_notice");
          await this._loadDashboardData();
        } catch (err) {
          this.statusNotice = err?.detail || err?.message || t("parent.offline_backup.import_failed");
          this.render();
        }
      });

      bodyEl.querySelectorAll("[data-precache-group]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          const groupId = btn.dataset.precacheGroup;
          const group = (this.precacheGroups || []).find((g) => g.group_id === groupId);
          if (!group) return;
          if (!("serviceWorker" in navigator) || !window.isSecureContext) {
            this.statusNotice = t("parent.offline_precache.sw_unsupported");
            this.render();
            return;
          }
          try {
            const reg = await navigator.serviceWorker.ready.catch(() => null);
            const sw = navigator.serviceWorker.controller || reg?.active;
            if (!sw) {
              this.statusNotice = t("parent.offline_precache.sw_not_ready");
              this.render();
              return;
            }
            this.precacheState[groupId] = {
              status: "running",
              done: 0,
              total: (group.urls || []).length,
              reason: "",
            };
            this.render();
            sw.postMessage({
              type: "PRECACHE_GROUP",
              groupId,
              urls: group.urls || [],
            });
          } catch (err) {
            this.statusNotice = err?.message || t("parent.offline_precache.sw_start_failed");
            this.render();
          }
        });
      });
    }

    bodyEl.querySelectorAll("[data-twin-tab]").forEach((btn) => {
      btn.addEventListener("click", () => {
        this.selectedTwinId = btn.dataset.twinTab;
        this.render();
      });
    });

    bodyEl.querySelectorAll("[data-parent-chapter-tab]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const chIdx = Number(btn.dataset.parentChapterTab);
        if (activeTwin && chIdx >= 1) {
          this.selectedChapterByTwin[activeTwin.profile_id] = chIdx;
          this.render();
        }
      });
    });

    bodyEl.querySelector("#btn-unlock-today")?.addEventListener("click", async () => {
      if (!activeTwin) return;
      try {
        await this.api.updateParentSettings({
          unlock_today: {
            profile_id: activeTwin.profile_id,
            extra_active_seconds: 600,
            reset_cooldown: true,
          },
        });
        this.statusNotice = t("parent.metrics.unlock_today_notice", { name: activeTwin.display_name });
        await this._loadDashboardData();
      } catch (err) {
        this.statusNotice = err?.detail || t("parent.metrics.unlock_failed");
        this.render();
      }
    });

    bodyEl.querySelector("#btn-toggle-vision")?.addEventListener("click", async () => {
      try {
        await this.api.updateParentSettings({ vision_enabled: !visionEnabled });
        this.statusNotice = t("parent.controls.vision_toggle_notice", { val: String(!visionEnabled) });
        await this._loadDashboardData();
      } catch (err) {
        this.statusNotice = t("parent.controls.vision_toggle_failed", {
          detail: err?.detail || t("parent.controls.vision_missing_deps"),
        });
        this.render();
      }
    });

    bodyEl.querySelector("#btn-cap-600")?.addEventListener("click", async () => {
      await this.api.updateParentSettings({ turn_soft_cap_seconds: 600 });
      this.statusNotice = t("parent.controls.turn_cap_notice", { mins: formatNumber(10) });
      await this._loadDashboardData();
    });

    bodyEl.querySelector("#btn-cap-1800")?.addEventListener("click", async () => {
      await this.api.updateParentSettings({ turn_soft_cap_seconds: 1800 });
      this.statusNotice = t("parent.controls.turn_cap_notice", { mins: formatNumber(30) });
      await this._loadDashboardData();
    });

    bodyEl.querySelector("#btn-gen-pair-code")?.addEventListener("click", async () => {
      try {
        this.pairCodeInfo = await this.api.createPairCode();
        this.statusNotice = t("parent.controls.pair_code_notice", { code: this.pairCodeInfo.pair_code });
        this.render();
      } catch (err) {
        this.statusNotice = err?.detail || t("parent.controls.pair_code_failed");
        this.render();
      }
    });

    bodyEl.querySelector("#select-global-ui-language")?.addEventListener("change", async (e) => {
      const nextLang = e.target.value;
      if (!nextLang) return;
      try {
        await this.api.updateParentSettings({ ui_language: nextLang });
        safeLocalSet(DEMO_LANGUAGE_STORAGE_KEY, null);
        safeLocalSet(PARENT_LANGUAGE_STORAGE_KEY, null);
        await setLanguage(nextLang, { applyDom: true });
        const meta = langs.find((l) => l.code === nextLang);
        this.statusNotice = t("parent.controls.ui_language_notice", {
          label: meta?.native_label || meta?.label || nextLang,
        });
        await this._loadDashboardData();
      } catch (err) {
        this.statusNotice = err?.detail || t("parent.controls.locale_update_failed");
        this.render();
      }
    });

    bodyEl.querySelector("#btn-toggle-sfx")?.addEventListener("click", async () => {
      try {
        await this.api.updateParentSettings({ sfx_enabled: !sfxEnabled });
        this.statusNotice = !sfxEnabled
          ? t("parent.controls.sfx_notice_on")
          : t("parent.controls.sfx_notice_off");
        await this._loadDashboardData();
      } catch (err) {
        this.statusNotice = err?.detail || t("parent.controls.sfx_toggle_failed");
        this.render();
      }
    });

    bodyEl.querySelector("#select-global-voice-locale")?.addEventListener("change", async (e) => {
      const nextVoice = e.target.value;
      if (!nextVoice) return;
      try {
        await this.api.updateParentSettings({ voice_locale: nextVoice });
        safeLocalSet(DEMO_VOICE_STORAGE_KEY, null);
        const meta = voices.find((v) => v.code === nextVoice);
        this.statusNotice = t("parent.controls.voice_locale_notice", {
          label: (meta && pickLocalized(meta, "label")) || meta?.label || nextVoice,
        });
        await this._loadDashboardData();
      } catch (err) {
        this.statusNotice = err?.detail || t("parent.controls.locale_update_failed");
        this.render();
      }
    });

    this._bindProfileManagementEvents(bodyEl);
  }

  _renderOfflineBackupAndPrecacheHtml() {
    const swAvailable =
      typeof navigator !== "undefined" &&
      "serviceWorker" in navigator &&
      Boolean(window.isSecureContext);
    const groups = Array.isArray(this.precacheGroups) ? this.precacheGroups : [];

    return `
      <section class="mq-card" data-testid="offline-backup-card">
        <h2 style="margin-top:0;">${esc(t("parent.offline_backup.title"))}</h2>
        <p style="margin:0 0 14px;color:var(--ink-muted);">
          ${esc(t("parent.offline_backup.desc"))}
        </p>
        <div class="mq-row">
          <button type="button" id="btn-export-backup" class="mq-btn mq-btn-blue" data-testid="btn-export-backup">
            ${esc(t("parent.offline_backup.export_btn"))}
          </button>
          <label class="mq-btn mq-btn-secondary">
            ${esc(t("parent.offline_backup.import_btn"))}
            <input
              id="input-import-backup"
              type="file"
              accept=".json,application/json"
              style="display:none;"
              data-testid="input-import-backup"
            />
          </label>
        </div>
      </section>

      <section class="mq-card" data-testid="offline-precache-card">
        <div class="mq-row" style="justify-content:space-between;margin-bottom:12px;">
          <h2 style="margin:0;">${esc(t("parent.offline_precache.title"))}</h2>
          <span class="mq-pill">${esc(swAvailable ? t("parent.offline_precache.sw_ok") : t("parent.offline_precache.sw_need_https"))}</span>
        </div>
        ${
          !swAvailable
            ? `<p style="margin:0;color:var(--ink-muted);">${esc(t("parent.offline_precache.sw_unsupported"))}</p>`
            : groups.length === 0
            ? `<p style="margin:0;color:var(--ink-muted);">${esc(t("parent.offline_precache.empty"))}</p>`
            : `
          <div class="mq-metrics-grid">
            ${groups
              .map((g) => {
                const gid = String(g.group_id || "");
                const st = this.precacheState[gid] || { status: "idle", done: 0, total: 0 };
                const bytes = Number(g.total_bytes || 0);
                const sizeLabel =
                  bytes >= 1024 * 1024
                    ? `${(bytes / (1024 * 1024)).toFixed(1)} MB`
                    : `${Math.max(1, Math.round(bytes / 1024))} KB`;
                const btnLabel =
                  st.status === "running"
                    ? t("parent.offline_precache.btn_running", {
                        done: formatNumber(st.done),
                        total: formatNumber(st.total),
                      })
                    : st.status === "done"
                    ? t("parent.offline_precache.btn_done")
                    : t("parent.offline_precache.btn_idle");
                const groupLabel = pickLocalized(g, "label") || gid;
                return `
                  <div class="mq-metric-card" data-testid="precache-group-${esc(gid)}">
                    <div class="mq-row" style="justify-content:space-between;">
                      <strong>${esc(groupLabel)}</strong>
                      <span class="mq-pill" style="font-size:0.78rem;">${esc(g.locale || "")} · ${esc(sizeLabel)}</span>
                    </div>
                    <button
                      type="button"
                      class="mq-btn ${st.status === "done" ? "mq-btn-green" : "mq-btn-secondary"}"
                      data-precache-group="${esc(gid)}"
                      data-testid="btn-precache-${esc(gid)}"
                      ${st.status === "running" ? "disabled" : ""}
                    >
                      ${esc(btnLabel)}
                    </button>
                  </div>
                `;
              })
              .join("")}
          </div>
        `
        }
      </section>
    `;
  }

  _renderProfileManagementSectionHtml(twins) {
    const partners = Object.values(this.overview?.available_partners || {});
    const partnerOptions = (selectedId) =>
      partners
        .map(
          (ch) =>
            `<option value="${esc(ch.character_id)}" ${ch.character_id === selectedId ? "selected" : ""}>${esc(pickLocalized(ch, "display_name") || ch.display_name || ch.character_id)}</option>`
        )
        .join("");
    const archived = Array.isArray(this.overview?.archived_profiles)
      ? this.overview.archived_profiles
      : [];
    const defaultPartnerId = partners[0]?.character_id || "patrol_blue";
    const langs = getAvailableLanguages();
    const voices = getAvailableVoices();

    return `
      <section class="mq-card" data-testid="parent-profiles-section">
        <div class="mq-row" style="justify-content:space-between;margin-bottom:12px;">
          <h2 style="margin:0;">${esc(t("parent.profiles.title"))}</h2>
          <span class="mq-pill">${esc(t("parent.profiles.active_count", { count: formatNumber(twins.length) }))}</span>
        </div>

        <form id="create-profile-form" class="mq-profile-row-card" style="margin-bottom:14px;background:#FFF6DF;" data-testid="create-profile-form">
          <strong style="margin-right:4px;">${esc(t("parent.profiles.create_prefix"))}</strong>
          <input
            type="text"
            id="input-new-profile-name"
            class="mq-input"
            maxlength="24"
            placeholder="${esc(t("parent.profiles.name_placeholder"))}"
            data-testid="input-new-profile-name"
            required
          />
          <input
            type="color"
            id="input-new-profile-color"
            class="mq-profile-color-input"
            value="#10B981"
            aria-label="${esc(t("parent.profiles.color_aria"))}"
            data-testid="input-new-profile-color"
          />
          <select
            id="select-new-profile-partner"
            class="mq-input"
            aria-label="${esc(t("parent.profiles.partner_aria"))}"
            data-testid="select-new-profile-partner"
          >
            ${partnerOptions(defaultPartnerId)}
          </select>
          <button type="submit" class="mq-btn mq-btn-green" data-testid="btn-create-profile">
            ${esc(t("parent.profiles.create_btn"))}
          </button>
        </form>

        <div class="mq-profile-mgmt-grid" data-testid="active-profiles-list">
          ${twins
            .map((tItem) => {
              const canArchive = twins.length > 1;
              const uiLangOvr = tItem.ui_language_override || "inherit";
              const voiceLocOvr = tItem.voice_locale_override || "inherit";
              return `
              <div class="mq-profile-row-card" data-profile-row="${esc(tItem.profile_id)}" data-testid="profile-row-${esc(tItem.profile_id)}">
                <span class="mq-pill" style="font-size:0.8rem;">${esc(tItem.profile_id)}</span>
                <input
                  type="text"
                  class="mq-input"
                  maxlength="24"
                  value="${esc(tItem.display_name)}"
                  data-edit-name="${esc(tItem.profile_id)}"
                  data-testid="input-edit-name-${esc(tItem.profile_id)}"
                  aria-label="${esc(t("parent.profiles.name_aria", { name: tItem.display_name }))}"
                />
                <input
                  type="color"
                  class="mq-profile-color-input"
                  value="${esc(tItem.theme_color || "#3B82F6")}"
                  data-edit-color="${esc(tItem.profile_id)}"
                  data-testid="input-edit-color-${esc(tItem.profile_id)}"
                  aria-label="${esc(t("parent.profiles.color_aria_for", { name: tItem.display_name }))}"
                />
                <select
                  class="mq-input"
                  data-edit-partner="${esc(tItem.profile_id)}"
                  data-testid="select-edit-partner-${esc(tItem.profile_id)}"
                  aria-label="${esc(t("parent.profiles.partner_aria_for", { name: tItem.display_name }))}"
                >
                  ${partnerOptions(tItem.partner_id || defaultPartnerId)}
                </select>
                <select
                  class="mq-input"
                  data-edit-ui-language="${esc(tItem.profile_id)}"
                  data-testid="select-ui-language-${esc(tItem.profile_id)}"
                  aria-label="${esc(t("parent.profiles.ui_language_override_aria", { name: tItem.display_name }))}"
                >
                  <option value="inherit" ${uiLangOvr === "inherit" ? "selected" : ""}>${esc(t("parent.profiles.inherit_option"))}</option>
                  ${langs
                    .map(
                      (l) =>
                        `<option value="${esc(l.code)}" ${uiLangOvr === l.code ? "selected" : ""}>${esc(l.native_label || l.label || l.code)}</option>`
                    )
                    .join("")}
                </select>
                <select
                  class="mq-input"
                  data-edit-voice-locale="${esc(tItem.profile_id)}"
                  data-testid="select-voice-locale-${esc(tItem.profile_id)}"
                  aria-label="${esc(t("parent.profiles.voice_locale_override_aria", { name: tItem.display_name }))}"
                >
                  <option value="inherit" ${voiceLocOvr === "inherit" ? "selected" : ""}>${esc(t("parent.profiles.inherit_option"))}</option>
                  ${voices
                    .map(
                      (v) =>
                        `<option value="${esc(v.code)}" ${voiceLocOvr === v.code ? "selected" : ""}>${esc(pickLocalized(v, "label") || v.label || v.code)}</option>`
                    )
                    .join("")}
                </select>
                <button
                  type="button"
                  class="mq-btn mq-btn-blue"
                  data-save-profile="${esc(tItem.profile_id)}"
                  data-testid="btn-save-profile-${esc(tItem.profile_id)}"
                >
                  ${esc(t("parent.profiles.save_btn"))}
                </button>
                <button
                  type="button"
                  class="mq-btn mq-btn-danger"
                  data-archive-profile="${esc(tItem.profile_id)}"
                  data-testid="btn-archive-profile-${esc(tItem.profile_id)}"
                  ${canArchive ? "" : "disabled"}
                  title="${esc(canArchive ? t("parent.profiles.archive_title") : t("parent.profiles.archive_min_title"))}"
                >
                  ${esc(t("parent.profiles.archive_btn"))}
                </button>
              </div>
            `;
            })
            .join("")}
        </div>

        ${
          archived.length > 0
            ? `
          <div style="margin-top:16px;" data-testid="archived-profiles-list">
            <div class="mq-metric-label" style="margin-bottom:8px;">${esc(t("parent.profiles.archived_title"))}</div>
            <div class="mq-profile-mgmt-grid">
              ${archived
                .map(
                  (ap) => `
                <div class="mq-archived-row" data-testid="archived-row-${esc(ap.profile_id)}">
                  <span>
                    <strong>${esc(ap.display_name)}</strong>
                    <span class="mq-pill" style="margin-left:8px;font-size:0.78rem;">${esc(ap.profile_id)}</span>
                  </span>
                  <button
                    type="button"
                    class="mq-btn mq-btn-secondary"
                    data-restore-profile="${esc(ap.profile_id)}"
                    data-testid="btn-restore-profile-${esc(ap.profile_id)}"
                  >
                    ${esc(t("parent.profiles.restore_btn"))}
                  </button>
                </div>
              `
                )
                .join("")}
            </div>
          </div>
        `
            : ""
        }
      </section>
    `;
  }

  _renderExpressionCalibrationCardHtml(twins) {
    const twin = twins.find((tItem) => tItem.profile_id === this.enrollTwinId) || twins[0] || null;
    const calCounts = twin?.expression_diagnostics?.calibrated_counts || {};
    const items = [
      ["FOCUSED", t("parent.expression.labels.FOCUSED"), "👀"],
      ["HAPPY", t("parent.expression.labels.HAPPY"), "😊"],
      ["PUZZLED", t("parent.expression.labels.PUZZLED"), "🤔"],
      ["DISCOURAGED", t("parent.expression.labels.DISCOURAGED"), "😔"],
    ];
    return `
      <section class="mq-card" data-testid="expression-calibration-card">
        <div class="mq-row" style="justify-content:space-between;margin-bottom:12px;">
          <div>
            <h2 style="margin:0;">${esc(t("parent.enroll.expr_title"))}</h2>
            <div class="mq-metric-label">${esc(t("parent.enroll.expr_subtitle", { name: twin?.display_name || this.enrollTwinId || "-" }))}</div>
          </div>
          <button type="button" id="btn-reset-expressions" class="mq-btn mq-btn-secondary" data-testid="btn-reset-expressions">
            ${esc(t("parent.enroll.expr_reset_btn"))}
          </button>
        </div>
        <div class="mq-metrics-grid">
          ${items
            .map(([code, label, emoji]) => {
              const cnt = Number(calCounts[code] || 0);
              return `
                <div class="mq-metric-card" data-testid="expr-cal-tile-${code}">
                  <div class="mq-row" style="justify-content:space-between;">
                    <strong style="font-size:1.1rem;">${emoji} ${esc(label)}</strong>
                    <span class="mq-pill" style="font-size:0.8rem;" data-testid="expr-cal-count-${code}">${esc(t("parent.enroll.expr_count", { count: formatNumber(cnt) }))}</span>
                  </div>
                  <div class="mq-row" style="gap:8px;margin-top:6px;">
                    <button
                      type="button"
                      class="mq-btn mq-btn-blue"
                      data-expr-capture="${code}"
                      data-testid="btn-expr-capture-${code}"
                      style="padding:8px 12px;font-size:0.88rem;"
                      ${this.enrollStream ? "" : "disabled"}
                    >
                      ${esc(t("parent.enroll.expr_capture_btn"))}
                    </button>
                    <label class="mq-btn mq-btn-secondary" style="padding:8px 12px;font-size:0.88rem;">
                      ${esc(t("parent.enroll.expr_upload_btn"))}
                      <input type="file" accept="image/*" style="display:none;" data-expr-upload="${code}" data-testid="input-expr-upload-${code}" />
                    </label>
                  </div>
                </div>
              `;
            })
            .join("")}
        </div>
      </section>
    `;
  }

  _bindExpressionCalibrationEvents(bodyEl) {
    const submitSample = async (label, blob) => {
      if (!this.enrollTwinId || !blob) return;
      try {
        const res = await this.api.enrollExpressionSample(this.enrollTwinId, label, blob);
        this.statusNotice = t("parent.enroll.expr_added_notice", {
          label,
          count: formatNumber(res.label_count),
        });
        await this._loadDashboardData();
      } catch (err) {
        this.statusNotice = err?.detail || t("parent.enroll.expr_failed_notice");
        this.render();
      }
    };

    bodyEl.querySelectorAll("[data-expr-capture]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const videoEl = bodyEl.querySelector("#enroll-video");
        if (!videoEl || !this.enrollStream) return;
        const blob = await fileOrCanvasToJpegBlob(videoEl, 480);
        await submitSample(btn.dataset.exprCapture, blob);
      });
    });

    bodyEl.querySelectorAll("[data-expr-upload]").forEach((input) => {
      input.addEventListener("change", async (e) => {
        const file = e.target.files?.[0];
        if (!file) return;
        const img = await readFileAsImage(file);
        const blob = await fileOrCanvasToJpegBlob(img, 480);
        await submitSample(input.dataset.exprUpload, blob);
      });
    });

    bodyEl.querySelector("#btn-reset-expressions")?.addEventListener("click", async () => {
      if (!this.enrollTwinId) return;
      try {
        await this.api.deleteExpressionSamples(this.enrollTwinId);
        this.statusNotice = t("parent.enroll.expr_reset_notice", { id: this.enrollTwinId });
        await this._loadDashboardData();
      } catch (err) {
        this.statusNotice = err?.detail || t("parent.enroll.expr_reset_failed");
        this.render();
      }
    });
  }

  _bindProfileManagementEvents(bodyEl) {
    bodyEl.querySelector("#create-profile-form")?.addEventListener("submit", async (e) => {
      e.preventDefault();
      const nameEl = bodyEl.querySelector("#input-new-profile-name");
      const colorEl = bodyEl.querySelector("#input-new-profile-color");
      const partnerEl = bodyEl.querySelector("#select-new-profile-partner");
      const displayName = (nameEl?.value || "").trim();
      if (!displayName) return;
      try {
        const created = await this.api.createParentProfile({
          display_name: displayName,
          theme_color: colorEl?.value || "#10B981",
          partner_id: partnerEl?.value || "patrol_blue",
        });
        this.selectedTwinId = created.profile_id;
        this.statusNotice = t("parent.profiles.create_notice", {
          name: created.display_name,
          id: created.profile_id,
        });
        await this._loadDashboardData();
      } catch (err) {
        this.statusNotice = err?.detail || t("parent.profiles.create_failed");
        this.render();
      }
    });

    bodyEl.querySelectorAll("[data-save-profile]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const pid = btn.dataset.saveProfile;
        if (!pid) return;
        const nameVal = (
          bodyEl.querySelector(`[data-edit-name="${CSS.escape(pid)}"]`)?.value || ""
        ).trim();
        const colorVal =
          bodyEl.querySelector(`[data-edit-color="${CSS.escape(pid)}"]`)?.value || "#3B82F6";
        const partnerVal =
          bodyEl.querySelector(`[data-edit-partner="${CSS.escape(pid)}"]`)?.value || "patrol_blue";
        const uiLangOvr =
          bodyEl.querySelector(`[data-edit-ui-language="${CSS.escape(pid)}"]`)?.value || "inherit";
        const voiceLocOvr =
          bodyEl.querySelector(`[data-edit-voice-locale="${CSS.escape(pid)}"]`)?.value || "inherit";
        const patch = {
          display_name: nameVal,
          theme_color: colorVal,
          partner_id: partnerVal,
          ui_language_override: uiLangOvr,
          voice_locale_override: voiceLocOvr,
        };
        try {
          const updated = await this.api.updateParentProfile(pid, patch);
          safeLocalSet(DEMO_LANGUAGE_STORAGE_KEY, null);
          safeLocalSet(DEMO_VOICE_STORAGE_KEY, null);
          this.statusNotice = t("parent.profiles.save_notice", { name: updated.display_name });
          await this._loadDashboardData();
        } catch (err) {
          this.statusNotice = err?.detail || t("parent.profiles.save_failed");
          this.render();
        }
      });
    });

    bodyEl.querySelectorAll("[data-archive-profile]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const pid = btn.dataset.archiveProfile;
        if (!pid) return;
        try {
          const archived = await this.api.archiveParentProfile(pid);
          this.statusNotice = t("parent.profiles.archive_notice", { name: archived.display_name });
          await this._loadDashboardData();
        } catch (err) {
          this.statusNotice = err?.detail || t("parent.profiles.archive_failed");
          this.render();
        }
      });
    });

    bodyEl.querySelectorAll("[data-restore-profile]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const pid = btn.dataset.restoreProfile;
        if (!pid) return;
        try {
          const restored = await this.api.updateParentProfile(pid, { is_active: true });
          this.statusNotice = t("parent.profiles.restore_notice", { name: restored.display_name });
          await this._loadDashboardData();
        } catch (err) {
          this.statusNotice = err?.detail || t("parent.profiles.restore_failed");
          this.render();
        }
      });
    });
  }

  _renderSingleTwinMetricsHtml(twin) {
    const q = twin.quota || {};
    const fsa = twin.face_scan_audit || {};
    const lock1Pct = Math.round((Number(twin.lock1_first_attempt_rate || 0)) * 100);
    const lock2Mean = Number(twin.lock2_mean_sec || 0).toFixed(1);
    const lock2Median = Number(twin.lock2_median_sec || 0).toFixed(1);
    const attnScore = Math.round(Number(twin.attention_score ?? 100));
    const breakdown = twin.attention_breakdown || {};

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
    const rawChapters = Array.isArray(twin.chapter_progress) ? twin.chapter_progress : [];
    const chapters =
      rawChapters.length > 0
        ? [...rawChapters].sort((a, b) => Number(a.chapter_index) - Number(b.chapter_index))
        : DEFAULT_CHAPTER_TITLES.map((title, idx) => ({
            chapter_index: idx + 1,
            title_zh: title,
            title_en: t("parent.chapter_progress.chapter_pill", { num: formatNumber(idx + 1) }),
            stages_total: 0,
            stages_cleared: 0,
            stars_earned: 0,
            stars_max: 0,
            mean_independent_rate: 0.0,
            stages: [],
          }));

    const activeChapterIdx = Number(
      this.selectedChapterByTwin[twin.profile_id] || chapters[0]?.chapter_index || 1
    );
    const activeChapter =
      chapters.find((c) => Number(c.chapter_index) === activeChapterIdx) || chapters[0];
    const statusLabels = {
      cleared: t("parent.chapter_progress.statuses.cleared"),
      in_progress: t("parent.chapter_progress.statuses.in_progress"),
      available: t("parent.chapter_progress.statuses.available"),
      locked: t("parent.chapter_progress.statuses.locked"),
    };
    const activeChapterTitle =
      pickLocalized(activeChapter, "title") ||
      t("parent.chapter_progress.chapter_pill", { num: formatNumber(activeChapterIdx) });

    const chapterProgressHtml = `
      <div class="mq-chapter-progress-card" data-testid="parent-chapter-progress">
        <div class="mq-row" style="justify-content:space-between;">
          <h4 style="margin:0;font-size:1.08rem;">${esc(t("parent.chapter_progress.title"))}</h4>
          <span class="mq-metric-label">${esc(t("parent.chapter_progress.subtitle"))}</span>
        </div>

        <div class="mq-tab-bar mq-parent-chapter-tabs" role="tablist" aria-label="${esc(t("parent.chapter_progress.tablist_label"))}">
          ${chapters
            .map((ch) => {
              const chIdx = Number(ch.chapter_index);
              const selected = chIdx === activeChapterIdx;
              const ratePct = Math.round(Number(ch.mean_independent_rate || 0) * 100);
              return `
                <button
                  type="button"
                  role="tab"
                  aria-selected="${selected ? "true" : "false"}"
                  class="mq-tab-btn"
                  data-parent-chapter-tab="${chIdx}"
                  data-testid="parent-chapter-tab-${chIdx}"
                >
                  <div>${esc(t("parent.chapter_progress.tab_title", { num: formatNumber(chIdx), cleared: formatNumber(ch.stages_cleared ?? 0), total: formatNumber(ch.stages_total ?? 0) }))}</div>
                  <div style="font-size:0.78rem;opacity:0.9;">
                    ${esc(t("parent.chapter_progress.tab_meta", { earned: formatNumber(ch.stars_earned ?? 0), max: formatNumber(ch.stars_max ?? 0), rate: formatNumber(ratePct) }))}
                  </div>
                </button>
              `;
            })
            .join("")}
        </div>

        <div class="mq-chapter-summary-strip">
          <span class="mq-pill">${esc(activeChapterTitle)}</span>
          <span class="mq-pill">${esc(t("parent.chapter_progress.cleared_pill", { cleared: formatNumber(activeChapter.stages_cleared ?? 0), total: formatNumber(activeChapter.stages_total ?? 0) }))}</span>
          <span class="mq-pill">${esc(t("parent.chapter_progress.stars_pill", { earned: formatNumber(activeChapter.stars_earned ?? 0), max: formatNumber(activeChapter.stars_max ?? 0) }))}</span>
          <span class="mq-pill">${esc(t("parent.chapter_progress.rate_pill", { rate: formatNumber(Math.round(Number(activeChapter.mean_independent_rate || 0) * 100)) }))}</span>
        </div>

        ${
          (activeChapter.stages || []).length === 0
            ? `<div style="color:var(--ink-muted);font-weight:700;">${esc(t("parent.chapter_progress.empty"))}</div>`
            : `
          <div class="mq-stage-table-wrap">
            <table class="mq-stage-table">
              <thead>
                <tr>
                  <th>${esc(t("parent.chapter_progress.col_stage"))}</th>
                  <th>${esc(t("parent.chapter_progress.col_status"))}</th>
                  <th>${esc(t("parent.chapter_progress.col_stars"))}</th>
                  <th>${esc(t("parent.chapter_progress.col_rate"))}</th>
                </tr>
              </thead>
              <tbody>
                ${(activeChapter.stages || [])
                  .map((stg) => {
                    const stars = Number(stg.stars || 0);
                    const starStr = "★".repeat(stars) + "☆".repeat(Math.max(0, 3 - stars));
                    const ratePct = Math.round(Number(stg.independent_rate || 0) * 100);
                    const st = stg.status || "locked";
                    const isLogic = stg.stage_track === "logic_challenge";
                    const isEnglish = stg.stage_track === "english_quest";
                    const isChinese = stg.stage_track === "chinese_quest";
                    const stgTitle = pickLocalized(stg, "title") || stg.stage_id;
                    return `
                      <tr data-testid="parent-stage-row-${esc(stg.stage_id)}" data-stage-status="${esc(st)}" data-stage-track="${esc(stg.stage_track || "core")}">
                        <td>
                          <strong>${esc(stgTitle)}</strong>
                          ${
                            isLogic
                              ? `<span class="mq-logic-badge" data-testid="logic-badge-${esc(stg.stage_id)}">${esc(t("parent.chapter_progress.tracks.logic_challenge"))}</span>`
                              : isEnglish
                              ? `<span class="mq-english-badge" data-testid="english-badge-${esc(stg.stage_id)}">${esc(t("parent.chapter_progress.tracks.english_quest"))}</span>`
                              : isChinese
                              ? `<span class="mq-chinese-badge" data-testid="chinese-badge-${esc(stg.stage_id)}">${esc(t("parent.chapter_progress.tracks.chinese_quest"))}</span>`
                              : ""
                          }
                        </td>
                        <td>
                          <span class="mq-status-badge" data-status="${esc(st)}">
                            ${esc(statusLabels[st] || st)}
                          </span>
                        </td>
                        <td style="color:var(--accent-gold-dark);font-weight:800;">${esc(starStr)} (${formatNumber(stars)}/3)</td>
                        <td><strong>${formatNumber(ratePct)}%</strong></td>
                      </tr>
                    `;
                  })
                  .join("")}
              </tbody>
            </table>
          </div>
        `
        }
      </div>
    `;

    return `
      <div data-testid="twin-metrics-${esc(twin.profile_id)}">
        <div class="mq-row" style="justify-content:space-between;margin-bottom:14px;">
          <h3 style="margin:0;">${esc(t("parent.metrics.twin_heading", { name: twin.display_name }))}</h3>
          <button type="button" id="btn-unlock-today" class="mq-btn mq-btn-green" data-testid="btn-unlock-today">
            ${esc(t("parent.metrics.unlock_today_btn"))}
          </button>
        </div>

        <div class="mq-metrics-grid">
          <div class="mq-metric-card">
            <span class="mq-metric-label">${esc(t("parent.metrics.lock1_rate"))}</span>
            <span class="mq-metric-val">${formatNumber(lock1Pct)}%</span>
          </div>
          <div class="mq-metric-card">
            <span class="mq-metric-label">${esc(t("parent.metrics.lock2_time"))}</span>
            <span class="mq-metric-val">${lock2Mean}s / ${lock2Median}s</span>
          </div>
          <div class="mq-metric-card">
            <span class="mq-metric-label">${esc(t("parent.metrics.attention_score"))}</span>
            <span class="mq-metric-val">${formatNumber(attnScore)}</span>
            <span style="font-size:0.8rem;color:var(--ink-muted);">
              ${Object.entries(breakdown).map(([k, v]) => `${k}: ${Math.round(Number(v) * 100)}%`).join(" · ") || esc(t("parent.metrics.discrete_mode"))}
            </span>
          </div>
          <div class="mq-metric-card">
            <span class="mq-metric-label">${esc(t("parent.metrics.blind_guess"))}</span>
            <span class="mq-metric-val">${formatNumber(twin.rapid_tap_burst_count ?? 0)} / ${formatNumber(twin.position_bias_count ?? 0)}</span>
          </div>
          <div class="mq-metric-card">
            <span class="mq-metric-label">${esc(t("parent.metrics.daily_quota_label"))}</span>
            <span style="font-weight:800;font-size:1.1rem;">
              ${formatNumber(q.active_seconds_used ?? 0)}s / ${formatNumber(q.wall_seconds_used ?? 0)}s (${esc(q.status || "active")})
            </span>
            <span style="font-size:0.85rem;color:var(--ink-muted);">
              ${esc(t("parent.metrics.quota_remaining", { active: formatNumber(q.active_remaining_sec ?? 0), turn: formatNumber(q.turn_remaining_sec ?? 0) }))}
            </span>
          </div>
          <div class="mq-metric-card">
            <span class="mq-metric-label">${esc(t("parent.metrics.face_audit"))}</span>
            <span style="font-weight:800;font-size:1.1rem;">
              ${Number(fsa.mean_top1_cosine || 0).toFixed(3)} / ${Number(fsa.mean_margin || 0).toFixed(3)}
            </span>
            <span style="font-size:0.85rem;color:var(--ink-muted);">
              ${esc(t("parent.metrics.total_scans", { count: formatNumber(fsa.total_scans ?? 0) }))}
            </span>
          </div>
        </div>

        ${chapterProgressHtml}

        ${this._renderDailyMissionsSummaryHtml(twin)}

        ${this._renderReasoningDiagnosticsHtml(twin)}

        ${this._renderExpressionDiagnosticsHtml(twin)}
      </div>
    `;
  }

  _renderDailyMissionsSummaryHtml(twin) {
    const summary = twin.daily_missions_summary || null;
    if (!summary || !Array.isArray(summary.missions)) {
      return "";
    }
    const missionsCopy = this.overview?.rewards_copy?.missions || {};
    const reasonCodes = ["expression_puzzled", "low_mastery", "spaced_review", "track_variety"];

    return `
      <div class="mq-reasoning-diag-card" data-testid="parent-daily-missions-card">
        <div class="mq-row" style="justify-content:space-between;">
          <h4 style="margin:0;font-size:1.08rem;">${esc(t("parent.daily_missions.title"))}</h4>
          <div class="mq-row" style="gap:8px;">
            <span class="mq-pill" style="font-size:0.8rem;">${esc(t("parent.daily_missions.completed_pill", { done: formatNumber(summary.completed_count ?? 0) }))}</span>
            <span class="mq-pill" style="font-size:0.8rem;">${esc(t("parent.daily_missions.days_pill", { days: formatNumber(summary.reward_days_completed ?? 0) }))}</span>
            <span class="mq-pill" style="font-size:0.8rem;">${esc(t("parent.daily_missions.gifts_pill", { count: formatNumber(summary.unclaimed_gift_count ?? 0) }))}</span>
          </div>
        </div>
        <div class="mq-metrics-grid" style="margin-top:10px;">
          ${summary.missions
            .map((m) => {
              const done = Boolean(m.completed);
              const rc = m.reason_code || "";
              const rcText = reasonCodes.includes(rc)
                ? t(`parent.daily_missions.reason_codes.${rc}`)
                : "";
              const mCopy = missionsCopy[m.kind];
              const mTitle =
                (mCopy && pickLocalized(mCopy, "title")) ||
                pickLocalized(m, "title") ||
                m.kind;
              return `
                <div class="mq-metric-card" data-testid="parent-mission-${esc(m.kind)}">
                  <div class="mq-row" style="justify-content:space-between;">
                    <span class="mq-metric-label">${esc(mTitle)}</span>
                    <span class="mq-status-badge" data-status="${done ? "cleared" : "available"}">
                      ${esc(done ? t("parent.daily_missions.status_done") : `${formatNumber(Number(m.current_count || 0))} / ${formatNumber(Number(m.target_count || 1))}`)}
                    </span>
                  </div>
                  ${
                    m.target_stage_id
                      ? `<div style="font-size:0.85rem;font-weight:800;">${esc(t("parent.daily_missions.target_stage", { stageId: m.target_stage_id }))}</div>`
                      : ""
                  }
                  ${
                    rc
                      ? `
                        <div style="margin-top:4px;font-size:0.82rem;color:var(--ink-muted);" data-testid="parent-mission-reason-code" data-reason-code="${esc(rc)}">
                          <strong>${esc(t("parent.daily_missions.reason_prefix", { code: rc }))}</strong>${esc(rcText)}
                        </div>
                      `
                      : ""
                  }
                </div>
              `;
            })
            .join("")}
        </div>
      </div>
    `;
  }

  _renderExpressionDiagnosticsHtml(twin) {
    const ed = twin.expression_diagnostics || {};
    const total = Number(ed.total_samples || 0);
    const dist = ed.distribution || {};
    const calCounts = ed.calibrated_counts || {};
    const calTotal = Object.values(calCounts).reduce((a, b) => a + Number(b || 0), 0);
    const hotspots = Array.isArray(ed.top_challenging_stages) ? ed.top_challenging_stages : [];
    const LABELS = [
      ["FOCUSED", t("parent.expression.labels.FOCUSED"), "#4A90E2"],
      ["HAPPY", t("parent.expression.labels.HAPPY"), "#58B970"],
      ["PUZZLED", t("parent.expression.labels.PUZZLED"), "#F59E0B"],
      ["DISCOURAGED", t("parent.expression.labels.DISCOURAGED"), "#F26C6C"],
    ];
    const badgeText = calTotal > 0
      ? t("parent.expression.calibrated_badge", { count: formatNumber(calTotal) })
      : t("parent.expression.builtin_badge");

    return `
      <div class="mq-reasoning-diag-card" data-testid="expression-diagnostics-card">
        <div class="mq-row" style="justify-content:space-between;">
          <h4 style="margin:0;font-size:1.08rem;">${esc(t("parent.expression.title"))}</h4>
          <span class="mq-pill" style="font-size:0.8rem;" data-testid="expr-cal-badge">
            ${esc(badgeText)} · ${esc(t("parent.expression.total_samples", { count: formatNumber(total) }))}
          </span>
        </div>
        <div class="mq-expr-bars-grid">
          ${LABELS.map(([code, label, color]) => {
            const pct = Math.round(Number(dist[code] || 0) * 100);
            return `
              <div class="mq-expr-bar-row" data-testid="expr-bar-${code}">
                <div class="mq-row" style="justify-content:space-between;">
                  <strong>${esc(label)}</strong>
                  <span>${formatNumber(pct)}%</span>
                </div>
                <div class="mq-expr-bar-track">
                  <div class="mq-expr-bar-fill" style="width:${pct}%;background:${color};"></div>
                </div>
              </div>
            `;
          }).join("")}
        </div>
        ${
          hotspots.length > 0
            ? `
          <div style="margin-top:12px;" data-testid="expr-hotspots">
            <div class="mq-metric-label" style="margin-bottom:6px;">${esc(t("parent.expression.hotspots_title"))}</div>
            <div class="mq-reasoning-rule-pills">
              ${hotspots
                .map((h) => {
                  const hTitle = pickLocalized(h, "title") || h.stage_id;
                  return `<span class="mq-pill" data-testid="expr-hotspot-${esc(h.stage_id)}">${esc(
                    t("parent.expression.hotspot_pill", {
                      title: hTitle,
                      puzzled: formatNumber(Number(h.puzzled_count || 0)),
                      discouraged: formatNumber(Number(h.discouraged_count || 0)),
                    })
                  )}</span>`;
                })
                .join("")}
            </div>
          </div>
        `
            : `<div class="mq-metric-label" style="margin-top:10px;">${esc(t("parent.expression.no_hotspots"))}</div>`
        }
      </div>
    `;
  }

  _renderReasoningDiagnosticsHtml(twin) {
    const rd = twin.reasoning_diagnostics || {};
    const knownRules = new Set([
      "RULE_BIG_ON_SMALL",
      "RULE_TOP_ONLY",
      "RULE_ROW_DUP",
      "RULE_COL_DUP",
      "RULE_BOX_DUP",
      "RULE_CELL_BLOCKED",
      "RULE_GIVEN_LOCKED",
      "RULE_DEAD_END",
    ]);
    const byRule = rd.violation_by_rule || {};
    const entries = Object.entries(byRule).sort((a, b) => Number(b[1]) - Number(a[1]));
    const accPct = Math.round(Number(rd.rule_check_accuracy || 0) * 100);
    return `
      <div class="mq-reasoning-diag-card" data-testid="parent-reasoning-diagnostics">
        <div class="mq-row" style="justify-content:space-between;">
          <h4 style="margin:0;font-size:1.08rem;">${esc(t("parent.reasoning.title"))}</h4>
          <span class="mq-metric-label">${esc(t("parent.reasoning.subtitle"))}</span>
        </div>
        <div class="mq-metrics-grid" style="margin-top:10px;">
          <div class="mq-metric-card">
            <span class="mq-metric-label">${esc(t("parent.reasoning.total_violations"))}</span>
            <span class="mq-metric-val" data-testid="rd-total-violations">${formatNumber(rd.total_violations ?? 0)}</span>
          </div>
          <div class="mq-metric-card">
            <span class="mq-metric-label">${esc(t("parent.reasoning.rule_check_acc"))}</span>
            <span class="mq-metric-val" data-testid="rd-rule-check-acc">${formatNumber(accPct)}%</span>
            <span style="font-size:0.8rem;color:var(--ink-muted);">${esc(t("parent.reasoning.rule_check_counts", { correct: formatNumber(rd.rule_check_first_try_correct ?? 0), total: formatNumber(rd.rule_check_total ?? 0) }))}</span>
          </div>
          <div class="mq-metric-card">
            <span class="mq-metric-label">${esc(t("parent.reasoning.rescue_deadend"))}</span>
            <span class="mq-metric-val" data-testid="rd-rescue-deadend">${formatNumber(rd.loop_rescue_count ?? 0)} / ${formatNumber(rd.dead_end_count ?? 0)}</span>
          </div>
        </div>
        ${
          entries.length === 0
            ? `<div style="margin-top:10px;color:var(--ink-muted);font-weight:700;">${esc(t("parent.reasoning.no_violations"))}</div>`
            : `<div class="mq-reasoning-rule-pills" data-testid="rd-rule-breakdown">${entries
                .map(([rid, cnt]) => {
                  const ruleLabel = knownRules.has(rid) ? t(`parent.reasoning.rules.${rid}`) : rid;
                  return `<span class="mq-pill">${esc(t("parent.reasoning.rule_count", { label: ruleLabel, count: formatNumber(Number(cnt)) }))}</span>`;
                })
                .join("")}</div>`
        }
      </div>
    `;
  }

  // ---- /parent/enroll View ----
  _renderEnrollView(bodyEl, twins, health) {
    if (this.offline && (!this.enrollTwinId || twins.length === 0)) {
      bodyEl.innerHTML = `
        <section class="mq-card" data-testid="enroll-empty-prompt">
          <h2 style="margin-top:0;">${esc(t("parent.nav.offline_enroll_title"))}</h2>
          <p style="margin:0;color:var(--ink-muted);font-weight:700;">
            ${esc(t("parent.enroll.empty_prompt"))}
          </p>
        </section>
      `;
      return;
    }

    const activeCal = Boolean(health.calibration_mode_active);
    const calSec = Number(health.calibration_remaining_sec || 0);

    bodyEl.innerHTML = `
      <section class="mq-card">
        <div class="mq-row" style="justify-content:space-between;margin-bottom:14px;">
          <div class="mq-tab-bar">
            ${twins
              .map(
                (tItem) => `
              <button
                type="button"
                aria-selected="${tItem.profile_id === this.enrollTwinId ? "true" : "false"}"
                class="mq-tab-btn"
                data-enroll-twin="${esc(tItem.profile_id)}"
              >
                ${esc(
                  this.offline
                    ? t("parent.enroll.target_offline", { name: tItem.display_name })
                    : t("parent.enroll.target_server", { name: tItem.display_name })
                )}
              </button>
            `
              )
              .join("")}
          </div>
          ${
            this.offline
              ? ""
              : `
          <div class="mq-row">
            <button type="button" id="btn-toggle-cam" class="mq-btn mq-btn-secondary">
              ${esc(this.enrollStream ? t("parent.enroll.cam_off") : t("parent.enroll.cam_on"))}
            </button>
            <button type="button" id="btn-toggle-calibration" class="mq-btn ${activeCal ? "mq-btn-gold" : "mq-btn-secondary"}" data-testid="btn-toggle-calibration">
              ${esc(activeCal ? t("parent.enroll.cal_off", { sec: formatNumber(calSec) }) : t("parent.enroll.cal_on"))}
            </button>
          </div>
          `
          }
        </div>

        <div class="${this.offline ? "" : "mq-enroll-grid"}">
          ${
            this.offline
              ? ""
              : `
          <!-- Left: SVG Helmet/Goggles Alignment Frame & Capture/Upload -->
          <div class="mq-card" style="background:var(--bg-card-soft);">
            <h2 style="margin-top:0;">${esc(t("parent.enroll.face_section_title"))}</h2>
            <div class="mq-align-frame-wrap" style="margin:0 auto 14px;" data-testid="svg-alignment-frame">
              <video id="enroll-video" class="mq-align-video" autoplay muted playsinline></video>
              <svg class="mq-align-svg" viewBox="0 0 300 300" aria-label="${esc(t("parent.enroll.align_frame_aria"))}">
                <!-- Semi-transparent helmet & goggles SVG guide -->
                <path d="M55,150 A95,95 0 0,1 245,150" fill="none" stroke="#FF8C42" stroke-width="5" stroke-dasharray="8 6" />
                <ellipse cx="150" cy="162" rx="74" ry="88" fill="none" stroke="#4A90E2" stroke-width="4" stroke-dasharray="6 4" />
                <rect x="86" y="122" width="54" height="34" rx="14" fill="rgba(74,144,226,0.12)" stroke="#4A90E2" stroke-width="3" />
                <rect x="160" y="122" width="54" height="34" rx="14" fill="rgba(74,144,226,0.12)" stroke="#4A90E2" stroke-width="3" />
                <line x1="140" y1="139" x2="160" y2="139" stroke="#4A90E2" stroke-width="3" />
              </svg>
            </div>

            <div class="mq-form-row">
              <label for="enroll-lighting-tag">${esc(t("parent.enroll.lighting_label"))}</label>
              <select id="enroll-lighting-tag" class="mq-input">
                <option value="normal">${esc(t("parent.enroll.lighting_normal"))}</option>
                <option value="bright">${esc(t("parent.enroll.lighting_bright"))}</option>
                <option value="dim">${esc(t("parent.enroll.lighting_dim"))}</option>
              </select>
            </div>

            <div class="mq-row" style="margin-bottom:10px;">
              <button type="button" id="btn-capture-enroll" class="mq-btn mq-btn-blue" ${this.enrollStream ? "" : "disabled"}>
                ${esc(t("parent.enroll.capture_enroll_btn"))}
              </button>
              <label class="mq-btn mq-btn-secondary">
                ${esc(t("parent.enroll.upload_enroll_btn"))}
                <input id="input-enroll-files" type="file" accept="image/*" multiple style="display:none;" data-testid="input-enroll-files" />
              </label>
            </div>

            ${
              activeCal
                ? `
              <div style="margin-top:12px;padding-top:12px;border-top:2px dashed var(--border-warm);">
                <div class="mq-row">
                  <input id="input-cal-device" class="mq-input" placeholder="${esc(t("parent.enroll.cal_device_placeholder"))}" value="${esc(this._calibrationDeviceId)}" />
                  <button type="button" id="btn-fetch-cal-frame" class="mq-btn mq-btn-secondary">${esc(t("parent.enroll.cal_fetch_btn"))}</button>
                </div>
                <img id="cal-frame-img" alt="${esc(t("parent.enroll.cal_img_alt"))}" style="max-width:100%;margin-top:8px;border-radius:12px;display:none;" />
              </div>
            `
                : ""
            }
          </div>
          `
          }

          <!-- Right: 1-Photo Paper Doll Avatar Upload & Anchor Preview -->
          <div class="mq-card" style="background:var(--bg-card-soft);">
            <h2 style="margin-top:0;">${esc(this.offline ? t("parent.enroll.avatar_section_offline") : t("parent.enroll.avatar_section_server"))}</h2>
            <div id="avatar-doll-preview" style="display:flex;justify-content:center;margin-bottom:12px;"></div>

            <div style="margin-bottom:12px;">
              <div style="font-size:0.9rem;font-weight:800;margin-bottom:6px;">${esc(t("parent.enroll.partner_picker_label"))}</div>
              <div class="mq-parent-partner-grid" data-testid="parent-partner-picker">
                ${Object.values(this.overview?.available_partners || {})
                  .map((charSpec) => {
                    const cid = charSpec.character_id;
                    const defaultPartner =
                      Object.keys(this.overview?.available_partners || {})[0] || "patrol_blue";
                    const activePartner =
                      this.selectedPartnerByTwin[this.enrollTwinId] || defaultPartner;
                    const isSel = cid === activePartner;
                    const cUrl = worldAssetUrl(
                      charSpec.asset_path || `characters/${cid}.svg`
                    );
                    const cName = pickLocalized(charSpec, "display_name") || charSpec.display_name || cid;
                    return `
                      <button
                        type="button"
                        class="mq-btn mq-btn-secondary mq-parent-partner-btn"
                        data-parent-partner="${esc(cid)}"
                        data-selected="${isSel ? "true" : "false"}"
                        data-testid="parent-partner-btn-${esc(cid)}"
                      >
                        <img src="${esc(cUrl)}" alt="${esc(cName)}" width="36" height="36" />
                        <span>${esc(cName)}</span>
                      </button>
                    `;
                  })
                  .join("")}
              </div>
            </div>

            <div class="mq-row" style="margin-bottom:12px;">
              <label class="mq-pill">
                <input type="radio" name="avatar-style" value="cartoon" ${this.avatarStyle === "cartoon" ? "checked" : ""} /> ${esc(t("parent.enroll.style_cartoon"))}
              </label>
              <label class="mq-pill">
                <input type="radio" name="avatar-style" value="original" ${this.avatarStyle === "original" ? "checked" : ""} /> ${esc(t("parent.enroll.style_original"))}
              </label>
            </div>

            <div class="mq-form-row">
              <label>${esc(t("parent.enroll.anchor_cx", { val: this.avatarAnchor.cx.toFixed(2) }))}</label>
              <input id="slider-cx" type="range" min="0.2" max="0.8" step="0.01" value="${this.avatarAnchor.cx}" />
              <label>${esc(t("parent.enroll.anchor_cy", { val: this.avatarAnchor.cy.toFixed(2) }))}</label>
              <input id="slider-cy" type="range" min="0.2" max="0.8" step="0.01" value="${this.avatarAnchor.cy}" />
              <label>${esc(t("parent.enroll.anchor_scale", { val: this.avatarAnchor.scale.toFixed(2) }))}</label>
              <input id="slider-scale" type="range" min="0.6" max="1.5" step="0.02" value="${this.avatarAnchor.scale}" />
              <label>${esc(t("parent.enroll.anchor_rot", { val: this.avatarAnchor.rot_deg.toFixed(0) }))}</label>
              <input id="slider-rot" type="range" min="-20" max="20" step="1" value="${this.avatarAnchor.rot_deg}" />
            </div>

            <div class="mq-row">
              ${
                this.offline
                  ? ""
                  : `
              <button type="button" id="btn-capture-avatar" class="mq-btn mq-btn-secondary" ${this.enrollStream ? "" : "disabled"}>
                ${esc(t("parent.enroll.capture_avatar_btn"))}
              </button>
              `
              }
              <label class="mq-btn mq-btn-secondary">
                ${esc(t("parent.enroll.upload_avatar_btn"))}
                <input id="input-avatar-file" type="file" accept="image/*" style="display:none;" data-testid="input-avatar-file" />
              </label>
              ${
                this.offline
                  ? ""
                  : `
              <button type="button" id="btn-auto-anchor" class="mq-btn mq-btn-blue" data-testid="btn-auto-anchor" ${this.avatarPreviewBlob ? "" : "disabled"}>
                ${esc(t("parent.enroll.auto_anchor_btn"))}
              </button>
              `
              }
              <button type="button" id="btn-upload-avatar" class="mq-btn mq-btn-primary" data-testid="btn-upload-avatar" ${this.avatarPreviewBlob ? "" : "disabled"}>
                ${esc(this.offline ? t("parent.enroll.save_avatar_offline") : t("parent.enroll.save_avatar_server"))}
              </button>
            </div>
          </div>
        </div>
      </section>

      ${this.offline ? "" : this._renderExpressionCalibrationCardHtml(twins)}

      <!-- Separate Biometrics / Avatar / Combined Wipe -->
      <section class="mq-danger-zone" data-testid="privacy-wipe-zone">
        <h2 style="margin:0;">${esc(this.offline ? t("parent.enroll.wipe_title_offline") : t("parent.enroll.wipe_title_server"))}</h2>
        <div class="mq-row">
          ${
            this.offline
              ? ""
              : `
          <button type="button" id="btn-ask-del-bio" class="mq-btn mq-btn-danger" data-testid="btn-del-biometrics">
            ${esc(t("parent.enroll.del_bio_btn"))}
          </button>
          `
          }
          <button type="button" id="btn-ask-del-avatar" class="mq-btn mq-btn-danger" data-testid="btn-del-avatar">
            ${esc(t("parent.enroll.del_avatar_btn", { id: this.enrollTwinId }))}
          </button>
          ${
            this.offline
              ? ""
              : `
          <button type="button" id="btn-ask-del-all" class="mq-btn mq-btn-danger" data-testid="btn-del-all">
            ${esc(t("parent.enroll.del_all_btn"))}
          </button>
          `
          }
        </div>

        ${
          this.confirmDeleteMode
            ? `
          <div class="mq-card" style="background:#FFFFFF;" data-testid="delete-confirm-box">
            <strong>${esc(
              t("parent.enroll.confirm_prompt", {
                action:
                  this.confirmDeleteMode === "biometrics"
                    ? t("parent.enroll.confirm_bio")
                    : this.confirmDeleteMode === "avatar"
                    ? t("parent.enroll.confirm_avatar", { id: this.enrollTwinId })
                    : t("parent.enroll.confirm_all"),
              })
            )}</strong>
            <div class="mq-row" style="margin-top:10px;">
              <button type="button" id="btn-confirm-delete" class="mq-btn mq-btn-danger" data-testid="btn-confirm-delete">${esc(t("parent.enroll.confirm_btn"))}</button>
              <button type="button" id="btn-cancel-delete" class="mq-btn mq-btn-secondary">${esc(t("parent.enroll.cancel_btn"))}</button>
            </div>
          </div>
        `
            : ""
        }
      </section>
    `;

    const videoEl = bodyEl.querySelector("#enroll-video");
    if (videoEl && this.enrollStream) {
      videoEl.srcObject = this.enrollStream;
    }

    const renderAvatarPreview = () => {
      const slot = bodyEl.querySelector("#avatar-doll-preview");
      const saved = this.savedAvatarProfiles[this.enrollTwinId] || null;
      const previewUrl = this.avatarPreviewDataUrl || (saved ? saved.avatar_url : null);
      const defaultPartner =
        Object.keys(this.overview?.available_partners || {})[0] || "patrol_blue";
      const activePartner = this.selectedPartnerByTwin[this.enrollTwinId] || defaultPartner;
      renderPaperDollSvg(slot, {
        profile: {
          profile_id: this.enrollTwinId,
          display_name: this.enrollTwinId,
          partner_id: activePartner,
          avatar_style: previewUrl ? this.avatarStyle : "default_partner",
          avatar_url: previewUrl,
        },
        charactersCatalog: this.overview?.available_partners || {},
        anchorOverride: this.avatarAnchor,
        styleOverride: previewUrl ? this.avatarStyle : "default_partner",
        forcePhotoUrl: previewUrl,
        size: 200,
      });
    };
    renderAvatarPreview();

    bodyEl.querySelectorAll("[data-enroll-twin]").forEach((btn) => {
      btn.addEventListener("click", () => {
        this.enrollTwinId = btn.dataset.enrollTwin;
        this.avatarPreviewBlob = null;
        if (this.avatarPreviewDataUrl) {
          URL.revokeObjectURL(this.avatarPreviewDataUrl);
          this.avatarPreviewDataUrl = null;
        }
        this._syncEnrollStateFromTwin(this.enrollTwinId);
        this.render();
      });
    });

    bodyEl.querySelectorAll("[data-parent-partner]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const nextPartnerId = btn.dataset.parentPartner;
        if (!nextPartnerId) return;
        try {
          await this.api.parentUpdateProfilePartner(this.enrollTwinId, nextPartnerId);
          this.selectedPartnerByTwin[this.enrollTwinId] = nextPartnerId;
          const twinObj = this.overview?.twins?.find((t) => t.profile_id === this.enrollTwinId);
          if (twinObj) twinObj.partner_id = nextPartnerId;
          const charSpec = this.overview?.available_partners?.[nextPartnerId];
          const charName =
            (charSpec && pickLocalized(charSpec, "display_name")) ||
            charSpec?.display_name ||
            nextPartnerId;
          this.statusNotice = t("parent.enroll.partner_updated_notice", {
            id: this.enrollTwinId,
            partner: charName,
          });
        } catch (err) {
          this.statusNotice = err?.detail || t("parent.enroll.partner_failed_notice");
        }
        this.render();
      });
    });

    bodyEl.querySelector("#btn-toggle-cam")?.addEventListener("click", async () => {
      if (this.enrollStream) {
        this._stopEnrollCamera();
        this.render();
      } else if (navigator.mediaDevices?.getUserMedia) {
        try {
          this.enrollStream = await navigator.mediaDevices.getUserMedia({
            video: { facingMode: "user", width: { ideal: 480 }, height: { ideal: 360 } },
            audio: false,
          });
          this.render();
        } catch (err) {
          this.statusNotice = t("parent.enroll.camera_open_failed", {
            error: err?.message || String(err),
          });
          this.render();
        }
      }
    });

    bodyEl.querySelector("#btn-toggle-calibration")?.addEventListener("click", async () => {
      try {
        await this.api.updateParentSettings({ calibration_mode: !activeCal });
        await this._loadDashboardData();
      } catch (err) {
        this.statusNotice = err?.detail || t("parent.enroll.calibration_toggle_failed");
        this.render();
      }
    });

    bodyEl.querySelector("#btn-fetch-cal-frame")?.addEventListener("click", async () => {
      const devId = bodyEl.querySelector("#input-cal-device")?.value?.trim();
      this._calibrationDeviceId = devId || "";
      if (!devId) return;
      const img = bodyEl.querySelector("#cal-frame-img");
      if (img) {
        img.src = `/api/v1/parent/calibration-frame/${encodeURIComponent(devId)}?t=${Date.now()}`;
        img.style.display = "block";
      }
    });

    bodyEl.querySelector("#btn-capture-enroll")?.addEventListener("click", async () => {
      if (!videoEl || !this.enrollStream) return;
      const blob = await fileOrCanvasToJpegBlob(videoEl, 480);
      if (!blob) return;
      const tag = bodyEl.querySelector("#enroll-lighting-tag")?.value || "normal";
      try {
        const res = await this.api.enrollFacePhoto(this.enrollTwinId, blob, tag, false);
        this.statusNotice = t("parent.enroll.enroll_photo_added_notice", {
          count: formatNumber(res.total_embeddings),
        });
      } catch (err) {
        this.statusNotice = err?.detail || t("parent.enroll.enroll_photo_failed");
      }
      this.render();
    });

    bodyEl.querySelector("#input-enroll-files")?.addEventListener("change", async (e) => {
      const files = [...(e.target.files || [])].slice(0, 10);
      if (files.length === 0) return;
      const tag = bodyEl.querySelector("#enroll-lighting-tag")?.value || "normal";
      let okCount = 0;
      for (let i = 0; i < files.length; i += 1) {
        try {
          const img = await readFileAsImage(files[i]);
          const blob = await fileOrCanvasToJpegBlob(img, 480);
          if (!blob) continue;
          await this.api.enrollFacePhoto(this.enrollTwinId, blob, tag, i === 0);
          okCount += 1;
        } catch (err) {
          this.statusNotice = err?.detail || t("parent.enroll.enroll_photos_partial_failed");
          break;
        }
      }
      if (okCount > 0) {
        this.statusNotice = t("parent.enroll.enroll_photos_uploaded_notice", {
          count: formatNumber(okCount),
        });
      }
      this.render();
    });

    bodyEl.querySelectorAll('input[name="avatar-style"]').forEach((r) => {
      r.addEventListener("change", () => {
        this.avatarStyle = r.value;
        renderAvatarPreview();
      });
    });

    const bindSlider = (id, key) => {
      bodyEl.querySelector(id)?.addEventListener("input", (e) => {
        this.avatarAnchor[key] = Number(e.target.value);
        renderAvatarPreview();
      });
    };
    bindSlider("#slider-cx", "cx");
    bindSlider("#slider-cy", "cy");
    bindSlider("#slider-scale", "scale");
    bindSlider("#slider-rot", "rot_deg");

    const runAutoAnchor = async (blob) => {
      if (!blob) return;
      try {
        const res = await this.api.autoAnchorAvatar(blob);
        if (res?.detected && res.anchor) {
          this.avatarAnchor = {
            cx: Number(res.anchor.cx),
            cy: Number(res.anchor.cy),
            scale: Number(res.anchor.scale),
            rot_deg: Number(res.anchor.rot_deg),
          };
          this.statusNotice = t("parent.enroll.auto_anchor_ok_notice");
        } else {
          this.statusNotice = t("parent.enroll.auto_anchor_none_notice");
        }
      } catch (err) {
        this.statusNotice = err?.detail || t("parent.enroll.auto_anchor_failed");
      }
      this.render();
    };

    const setPreviewBlob = async (blob) => {
      this.avatarPreviewBlob = blob;
      if (this.avatarPreviewDataUrl) URL.revokeObjectURL(this.avatarPreviewDataUrl);
      this.avatarPreviewDataUrl = URL.createObjectURL(blob);
      this.render();
      if (!this.offline) {
        await runAutoAnchor(blob);
      }
    };

    bodyEl.querySelector("#btn-auto-anchor")?.addEventListener("click", async () => {
      if (!this.avatarPreviewBlob) return;
      await runAutoAnchor(this.avatarPreviewBlob);
    });

    bodyEl.querySelector("#btn-capture-avatar")?.addEventListener("click", async () => {
      if (!videoEl || !this.enrollStream) return;
      const blob = await fileOrCanvasToJpegBlob(videoEl, 480);
      if (blob) setPreviewBlob(blob);
    });

    bodyEl.querySelector("#input-avatar-file")?.addEventListener("change", async (e) => {
      const file = e.target.files?.[0];
      if (!file) return;
      const img = await readFileAsImage(file);
      const blob = await fileOrCanvasToJpegBlob(img, 480);
      if (blob) setPreviewBlob(blob);
    });

    bodyEl.querySelector("#btn-upload-avatar")?.addEventListener("click", async () => {
      if (!this.avatarPreviewBlob) return;
      try {
        const res = await this.api.uploadAvatar(this.enrollTwinId, this.avatarPreviewBlob, {
          style: this.avatarStyle,
          ...this.avatarAnchor,
        });
        this.savedAvatarProfiles[this.enrollTwinId] = {
          avatar_url: resolveAvatarUrl(res.avatar_url, Date.now()),
          avatar_style: res.avatar_style,
          anchor: res.anchor,
        };
        this.statusNotice = t("parent.enroll.avatar_updated_notice", { id: this.enrollTwinId });
      } catch (err) {
        this.statusNotice = err?.detail || t("parent.enroll.avatar_save_failed");
      }
      this.render();
    });

    this._bindExpressionCalibrationEvents(bodyEl);

    bodyEl.querySelector("#btn-ask-del-bio")?.addEventListener("click", () => {
      this.confirmDeleteMode = "biometrics";
      this.render();
    });
    bodyEl.querySelector("#btn-ask-del-avatar")?.addEventListener("click", () => {
      this.confirmDeleteMode = "avatar";
      this.render();
    });
    bodyEl.querySelector("#btn-ask-del-all")?.addEventListener("click", () => {
      this.confirmDeleteMode = "all";
      this.render();
    });
    bodyEl.querySelector("#btn-cancel-delete")?.addEventListener("click", () => {
      this.confirmDeleteMode = null;
      this.render();
    });
    bodyEl.querySelector("#btn-confirm-delete")?.addEventListener("click", async () => {
      const mode = this.confirmDeleteMode;
      this.confirmDeleteMode = null;
      try {
        if (mode === "biometrics") {
          await this.api.deleteBiometrics();
          this.statusNotice = t("parent.enroll.wipe_bio_done_notice");
        } else if (mode === "avatar") {
          await this.api.deleteAvatar(this.enrollTwinId);
          delete this.savedAvatarProfiles[this.enrollTwinId];
          this.avatarPreviewBlob = null;
          this.avatarPreviewDataUrl = null;
          this.statusNotice = t("parent.enroll.wipe_avatar_done_notice", { id: this.enrollTwinId });
        } else if (mode === "all") {
          await this.api.deleteBiometrics();
          await Promise.all(
            (this.overview?.twins || []).map((tItem) => this.api.deleteAvatar(tItem.profile_id))
          );
          this.savedAvatarProfiles = {};
          this.avatarPreviewBlob = null;
          this.avatarPreviewDataUrl = null;
          this.statusNotice = t("parent.enroll.wipe_all_done_notice");
        }
        await this._loadDashboardData();
      } catch (err) {
        this.statusNotice = err?.detail || t("parent.enroll.wipe_failed");
        this.render();
      }
    });
  }

  _stopEnrollCamera() {
    if (this.enrollStream) {
      for (const track of this.enrollStream.getTracks()) {
        try {
          track.stop();
        } catch (_) {}
      }
      this.enrollStream = null;
    }
  }
}

const parentRoot = globalThis.document?.getElementById?.("parent-root");
if (parentRoot) {
  const dash = new ParentDashboard(parentRoot);
  dash.init();
}
