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
            ? "裝置快取空間不足，無法繼續預先下載語音。"
            : `語音快取失敗（${data.reason || "unknown"}）`;
        this.render();
      }
    });
  }

  async init() {
    this.api = await createApiClient();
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
        this.statusNotice = err?.detail || "載入資料失敗";
      }
    }
    this.render();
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

    const enrollLabel = this.offline ? "頭像與夥伴設定" : "拍照建檔 (/parent/enroll)";
    const statusLabel = this.offline ? "診斷與設定" : "診斷與設定 (/parent/status)";
    const pageHeading =
      this.route === "enroll"
        ? this.offline
          ? "頭像與夥伴設定"
          : "生物特徵與頭像建檔"
        : "學習診斷與系統控制";

    this.rootEl.innerHTML = `
      <header class="mq-card mq-parent-nav">
        <div>
          <div class="mq-pill">Meow Quest 家長控制台</div>
          <h1 style="margin:6px 0 0;">${pageHeading}</h1>
        </div>
        <div class="mq-row">
          ${
            this.offline
              ? `<a href="${esc(childPageUrl())}" class="mq-btn mq-btn-secondary" data-testid="link-back-child">返回冒險</a>`
              : ""
          }
          <button
            type="button"
            id="nav-status"
            class="mq-btn ${this.route === "status" ? "mq-btn-blue" : "mq-btn-secondary"}"
            data-testid="nav-parent-status"
          >
            ${statusLabel}
          </button>
          <button
            type="button"
            id="nav-enroll"
            class="mq-btn ${this.route === "enroll" ? "mq-btn-blue" : "mq-btn-secondary"}"
            data-testid="nav-parent-enroll"
          >
            ${enrollLabel}
          </button>
          ${
            this.offline
              ? ""
              : `<a href="/dev/font-audit" class="mq-btn mq-btn-secondary" data-testid="link-font-audit">字型稽核</a>`
          }
          <button type="button" id="btn-parent-logout" class="mq-btn mq-btn-secondary" data-testid="btn-parent-logout">
            登出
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
    const backLinkHtml = this.offline
      ? `<div style="margin-bottom:12px;"><a href="${esc(childPageUrl())}" class="mq-btn mq-btn-secondary" data-testid="link-back-child">返回冒險</a></div>`
      : "";

    if (this.offline && this.pendingRecoveryCode) {
      this.rootEl.innerHTML = `
        <section class="mq-card" style="max-width:480px;margin:48px auto;">
          ${backLinkHtml}
          <div class="mq-pill" style="background:#FFF1B8;border-color:#C9981B;">重要・單次復原碼</div>
          <h1 style="margin:8px 0;">請妥善抄寫您的家長復原碼</h1>
          <p style="margin:0 0 14px;color:var(--ink-muted);">
            若日後忘記家長 PIN 碼，可使用此一次性復原碼重設。離開此畫面後將不再顯示。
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
            我已記下復原碼，進入控制台
          </button>
        </section>
      `;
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
          <div class="mq-pill">首次家長安全設定</div>
          <h1 style="margin:8px 0;">設定專屬家長 PIN 碼</h1>
          <p style="margin:0 0 14px;color:var(--ink-muted);">
            請設定至少 4 碼的家長 PIN，系統會同時產生一組一次性復原碼供忘記密碼時使用。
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
              placeholder="設定家長 PIN（至少 4 碼）"
              data-testid="input-setup-pin"
              required
            />
            <button type="submit" class="mq-btn mq-btn-primary" data-testid="btn-setup-pin">
              建立 PIN 碼並產生復原碼
            </button>
          </form>
        </section>
      `;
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
          this.pinError = err?.detail || "PIN 碼設定失敗（至少需 4 碼）";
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
        <div class="mq-pill">家長安全驗證</div>
        <h1 style="margin:8px 0;">請輸入家長 PIN 碼</h1>
        <p style="margin:0 0 14px;color:var(--ink-muted);">
          登入後可檢視每位孩子的獨立診斷、管理角色與限時、設定頭像${this.offline ? "" : "／生物特徵建檔"}（有效期 15 分鐘）。
        </p>
        ${
          isDemoOffline
            ? `<div class="mq-pill" style="background:#FFF3CF;border-color:#C9981B;margin-bottom:12px;" data-testid="demo-pin-hint">示範模式預設 PIN：1234</div>`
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
            placeholder="輸入家長 PIN"
            data-testid="input-parent-pin"
            required
          />
          <button type="submit" class="mq-btn mq-btn-primary" data-testid="btn-parent-login">
            登入控制台
          </button>
        </form>
        ${
          isFullOffline
            ? `
          <div style="margin-top:14px;">
            <button type="button" id="btn-forgot-pin" class="mq-btn mq-btn-secondary" data-testid="btn-forgot-pin">
              忘記 PIN？使用復原碼重設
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
                placeholder="輸入復原碼（例如 XXXX-XXXX）"
                data-testid="input-recovery-code"
                required
              />
              <input
                id="input-reset-new-pin"
                class="mq-input"
                type="password"
                inputmode="numeric"
                minlength="4"
                placeholder="輸入新 PIN 碼（至少 4 碼）"
                data-testid="input-reset-new-pin"
                required
              />
              <button type="submit" class="mq-btn mq-btn-blue" data-testid="btn-submit-reset-pin">
                確認重設 PIN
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

    this.rootEl.querySelector("#parent-login-form")?.addEventListener("submit", async (e) => {
      e.preventDefault();
      const pin = this.rootEl.querySelector("#input-parent-pin")?.value || "";
      try {
        await this.api.parentLogin(pin);
        await this._loadDashboardData();
      } catch (err) {
        this.pinError = err?.detail || "PIN 碼錯誤";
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
        this.pinError = err?.detail || "復原碼無效或 PIN 格式不符";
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
    const zhSpeechMode = String(this.settings?.zh_speech_mode || "off");
    const zhAudioCount = Number(health.zh_audio_assets_count ?? 0);

    bodyEl.innerHTML = `
      <!-- Profile Independent Tabs (never side-by-side comparison) -->
      <section class="mq-card" data-testid="twin-diagnostics-section">
        <div class="mq-row" style="justify-content:space-between;margin-bottom:16px;">
          <div class="mq-tab-bar" role="tablist" aria-label="小隊員獨立診斷分頁">
            ${twins
              .map(
                (t) => `
              <button
                type="button"
                role="tab"
                aria-selected="${t.profile_id === activeTwin?.profile_id ? "true" : "false"}"
                class="mq-tab-btn"
                data-twin-tab="${esc(t.profile_id)}"
                data-testid="twin-tab-${esc(t.profile_id)}"
              >
                ${esc(t.display_name)} 獨立診斷
              </button>
            `
              )
              .join("")}
          </div>
          <div class="mq-row">
            <a href="${esc(this.api.getExportUrl("json"))}" class="mq-btn mq-btn-secondary" data-testid="btn-export-json">匯出脫敏 JSON</a>
            <a href="${esc(this.api.getExportUrl("csv"))}" class="mq-btn mq-btn-secondary" data-testid="btn-export-csv">匯出脫敏 CSV</a>
          </div>
        </div>

        ${
          activeTwin
            ? this._renderSingleTwinMetricsHtml(activeTwin)
            : `<p>尚無孩子診斷資料</p>`
        }
      </section>

      <!-- Controls & System Health -->
      <section class="mq-card" data-testid="parent-controls-section">
        <h2 style="margin-top:0;">系統控制與健康燈號</h2>
        <div class="mq-health-row" style="margin-bottom:16px;">
          <span class="mq-pill">
            <span class="mq-health-dot ${healthDotClass(Boolean(health.core_ready))}"></span>
            核心引擎：${health.core_ready ? "就緒" : "未就緒"}
          </span>
          <span class="mq-pill">
            <span class="mq-health-dot ${healthDotClass(!visionEnabled || Boolean(health.vision_ready))}"></span>
            視覺 Worker：${health.vision_ready ? "運行中" : "停用 / M1 模式"}
          </span>
          <span class="mq-pill">
            <span class="mq-health-dot ${healthDotClass(certDays === null || certDays >= 7, certWarn)}"></span>
            TLS 憑證：${certDays === null || certDays === undefined ? "localhost 免憑證" : `剩餘 ${certDays} 天`}
          </span>
          <span class="mq-pill">
            字型：${esc(health.font_source || "-")} (IVS=${String(Boolean(health.ivs_verified))})
          </span>
          <span class="mq-pill">
            內容包：${esc(health.active_pack_version || "-")} · 英文音檔 ${esc(health.audio_assets_count ?? 0)}
          </span>
          <span class="mq-pill" data-testid="zh-audio-health-pill">
            <span class="mq-health-dot ${healthDotClass(true, zhAudioCount === 0)}"></span>
            中文語音包：${zhAudioCount} 支 (cmn-TW)
          </span>
          <span class="mq-pill">
            備份數：${esc(health.backup_count ?? 0)}
          </span>
        </div>

        <div class="mq-metrics-grid">
          ${
            this.offline
              ? ""
              : `
          <div class="mq-metric-card">
            <span class="mq-metric-label">M2 視覺辨識開關 (VISION_ENABLED)</span>
            <div style="font-weight:800;">目前：${visionEnabled ? "開啟 (M2)" : "關閉 (M1 純觸控)"}</div>
            <button type="button" id="btn-toggle-vision" class="mq-btn mq-btn-secondary" data-testid="btn-toggle-vision">
              切換為 ${visionEnabled ? "關閉 (M1)" : "開啟 (M2)"}
            </button>
          </div>
          `
          }

          <div class="mq-metric-card">
            <span class="mq-metric-label">單輪護眼上限 (turn_soft_cap_seconds)</span>
            <div style="font-weight:800;">目前：${Math.round(turnSoftCap / 60)} 分鐘</div>
            <div class="mq-row">
              <button type="button" id="btn-cap-600" class="mq-btn ${turnSoftCap === 600 ? "mq-btn-blue" : "mq-btn-secondary"}" data-testid="btn-cap-600">
                10 分鐘
              </button>
              <button type="button" id="btn-cap-1800" class="mq-btn ${turnSoftCap === 1800 ? "mq-btn-blue" : "mq-btn-secondary"}" data-testid="btn-cap-1800">
                30 分鐘
              </button>
            </div>
          </div>

          ${
            this.offline
              ? ""
              : `
          <div class="mq-metric-card">
            <span class="mq-metric-label">一次性裝置配對碼 (5 分鐘有效)</span>
            <div style="font-size:1.5rem;font-weight:900;letter-spacing:3px;" data-testid="pair-code-display">
              ${this.pairCodeInfo ? esc(this.pairCodeInfo.pair_code) : "尚未產生"}
            </div>
            <button type="button" id="btn-gen-pair-code" class="mq-btn mq-btn-primary" data-testid="btn-gen-pair-code">
              產生 6 位數配對碼
            </button>
          </div>
          `
          }

          <div class="mq-metric-card">
            <span class="mq-metric-label">注音符號顯示（全域預設）</span>
            <div style="font-weight:800;" data-testid="zhuyin-global-status">目前：${showZhuyin ? "顯示注音" : "關閉注音（純國字）"}</div>
            <button type="button" id="btn-toggle-zhuyin" class="mq-btn ${showZhuyin ? "mq-btn-blue" : "mq-btn-secondary"}" data-testid="btn-toggle-zhuyin">
              切換為 ${showZhuyin ? "純國字（關閉注音）" : "顯示直式注音"}
            </button>
          </div>

          <div class="mq-metric-card">
            <span class="mq-metric-label">兒童端可愛音效（SFX 總開關）</span>
            <div style="font-weight:800;" data-testid="sfx-global-status">目前：${sfxEnabled ? "開啟音效" : "靜音模式"}</div>
            <button type="button" id="btn-toggle-sfx" class="mq-btn ${sfxEnabled ? "mq-btn-blue" : "mq-btn-secondary"}" data-testid="toggle-sfx-enabled">
              切換為 ${sfxEnabled ? "靜音" : "開啟音效"}
            </button>
          </div>

          <div class="mq-metric-card">
            <span class="mq-metric-label">中文語音朗讀（全域預設・AOT 台灣國語音檔）</span>
            <div style="font-weight:800;" data-testid="zh-speech-global-status">
              目前：${zhSpeechMode === "auto" ? "自動朗讀" : zhSpeechMode === "on_tap" ? "點喇叭才唸" : "關閉"}
            </div>
            <div class="mq-row" style="gap:8px;">
              <button type="button" class="mq-btn ${zhSpeechMode === "off" ? "mq-btn-blue" : "mq-btn-secondary"}" data-zh-speech-mode="off" data-testid="btn-zh-speech-off" style="padding:8px 12px;font-size:0.9rem;">
                關閉
              </button>
              <button type="button" class="mq-btn ${zhSpeechMode === "on_tap" ? "mq-btn-blue" : "mq-btn-secondary"}" data-zh-speech-mode="on_tap" data-testid="btn-zh-speech-on_tap" style="padding:8px 12px;font-size:0.9rem;">
                點 🔊 才唸
              </button>
              <button type="button" class="mq-btn ${zhSpeechMode === "auto" ? "mq-btn-blue" : "mq-btn-secondary"}" data-zh-speech-mode="auto" data-testid="btn-zh-speech-auto" style="padding:8px 12px;font-size:0.9rem;">
                自動朗讀
              </button>
            </div>
            ${
              zhAudioCount === 0
                ? `<div style="font-size:0.8rem;color:var(--ink-muted);">目前內容包尚未包含 cmn-TW 中文音檔，請以 --with-zh-audio 建置新包後生效。</div>`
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
          this.statusNotice = err?.detail || "匯出 JSON 報告失敗";
          this.render();
        }
      });

      bodyEl.querySelector('[data-testid="btn-export-csv"]')?.addEventListener("click", async (e) => {
        e.preventDefault();
        try {
          const res = await this.api.exportReportData("csv");
          downloadBlobText(res.filename, res.mimeType, res.content);
        } catch (err) {
          this.statusNotice = err?.detail || "匯出 CSV 報告失敗";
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
          this.statusNotice = "已匯出本機學習紀錄與頭像備份檔。";
          this.render();
        } catch (err) {
          this.statusNotice = err?.detail || "匯出備份檔失敗";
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
          this.statusNotice = "已成功匯入備份檔並還原資料！";
          await this._loadDashboardData();
        } catch (err) {
          this.statusNotice = err?.detail || err?.message || "備份檔格式錯誤，無法還原。";
          this.render();
        }
      });

      bodyEl.querySelectorAll("[data-precache-group]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          const groupId = btn.dataset.precacheGroup;
          const group = (this.precacheGroups || []).find((g) => g.group_id === groupId);
          if (!group) return;
          if (!("serviceWorker" in navigator) || !window.isSecureContext) {
            this.statusNotice = "此瀏覽環境不支援離線 Service Worker 快取。";
            this.render();
            return;
          }
          try {
            const reg = await navigator.serviceWorker.ready.catch(() => null);
            const sw = navigator.serviceWorker.controller || reg?.active;
            if (!sw) {
              this.statusNotice = "離線快取服務尚未啟用，請重新整理後再試。";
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
            this.statusNotice = err?.message || "啟動離線快取失敗";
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
        this.statusNotice = `已為 ${activeTwin.display_name} 增加 10 分鐘並重設冷卻。`;
        await this._loadDashboardData();
      } catch (err) {
        this.statusNotice = err?.detail || "解鎖失敗";
        this.render();
      }
    });

    bodyEl.querySelector("#btn-toggle-vision")?.addEventListener("click", async () => {
      try {
        await this.api.updateParentSettings({ vision_enabled: !visionEnabled });
        this.statusNotice = `已切換 VISION_ENABLED = ${!visionEnabled}`;
        await this._loadDashboardData();
      } catch (err) {
        this.statusNotice = `無法切換視覺模式：${err?.detail || "缺少視覺依賴或模型"}`;
        this.render();
      }
    });

    bodyEl.querySelector("#btn-cap-600")?.addEventListener("click", async () => {
      await this.api.updateParentSettings({ turn_soft_cap_seconds: 600 });
      this.statusNotice = "已設定單輪護眼上限為 10 分鐘。";
      await this._loadDashboardData();
    });

    bodyEl.querySelector("#btn-cap-1800")?.addEventListener("click", async () => {
      await this.api.updateParentSettings({ turn_soft_cap_seconds: 1800 });
      this.statusNotice = "已設定單輪護眼上限為 30 分鐘。";
      await this._loadDashboardData();
    });

    bodyEl.querySelector("#btn-gen-pair-code")?.addEventListener("click", async () => {
      try {
        this.pairCodeInfo = await this.api.createPairCode();
        this.statusNotice = `已產生 5 分鐘配對碼：${this.pairCodeInfo.pair_code}`;
        this.render();
      } catch (err) {
        this.statusNotice = err?.detail || "產生配對碼失敗";
        this.render();
      }
    });

    bodyEl.querySelector("#btn-toggle-zhuyin")?.addEventListener("click", async () => {
      try {
        await this.api.updateParentSettings({ show_zhuyin: !showZhuyin });
        this.statusNotice = !showZhuyin ? "已開啟全域直式注音顯示。" : "已關閉全域注音符號（改為純國字）。";
        await this._loadDashboardData();
      } catch (err) {
        this.statusNotice = err?.detail || "切換注音設定失敗";
        this.render();
      }
    });

    bodyEl.querySelector("#btn-toggle-sfx")?.addEventListener("click", async () => {
      try {
        await this.api.updateParentSettings({ sfx_enabled: !sfxEnabled });
        this.statusNotice = !sfxEnabled ? "已開啟兒童端可愛音效。" : "已關閉兒童端可愛音效（靜音）。";
        await this._loadDashboardData();
      } catch (err) {
        this.statusNotice = err?.detail || "切換音效設定失敗";
        this.render();
      }
    });

    bodyEl.querySelectorAll("[data-zh-speech-mode]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const mode = btn.dataset.zhSpeechMode;
        if (!mode) return;
        try {
          await this.api.updateParentSettings({ zh_speech_mode: mode });
          const label = mode === "auto" ? "自動朗讀" : mode === "on_tap" ? "點 🔊 才唸" : "關閉";
          this.statusNotice = `已將全域中文語音設為「${label}」。`;
          await this._loadDashboardData();
        } catch (err) {
          this.statusNotice = err?.detail || "切換中文語音設定失敗";
          this.render();
        }
      });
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
        <h2 style="margin-top:0;">本機備份與還原（JSON）</h2>
        <p style="margin:0 0 14px;color:var(--ink-muted);">
          可將所有孩子的通關星等、穿搭、秘密基地與紙娃娃頭像匯出為 JSON 備份檔，或匯入還原至本機瀏覽器。
        </p>
        <div class="mq-row">
          <button type="button" id="btn-export-backup" class="mq-btn mq-btn-blue" data-testid="btn-export-backup">
            匯出備份檔 (JSON)
          </button>
          <label class="mq-btn mq-btn-secondary">
            匯入還原備份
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
          <h2 style="margin:0;">離線語音預先快取</h2>
          <span class="mq-pill">${swAvailable ? "PWA 快取可用" : "需 HTTPS / localhost"}</span>
        </div>
        ${
          !swAvailable
            ? `<p style="margin:0;color:var(--ink-muted);">目前環境非 HTTPS 或 localhost，無法啟用 Service Worker 離線語音預先快取。</p>`
            : groups.length === 0
            ? `<p style="margin:0;color:var(--ink-muted);">尚無可預先快取的章節語音清單。</p>`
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
                    ? `下載中 (${st.done}/${st.total})...`
                    : st.status === "done"
                    ? "已離線就緒 ✓"
                    : "預先下載此組語音";
                return `
                  <div class="mq-metric-card" data-testid="precache-group-${esc(gid)}">
                    <div class="mq-row" style="justify-content:space-between;">
                      <strong>${esc(g.label_zh || gid)}</strong>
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
            `<option value="${esc(ch.character_id)}" ${ch.character_id === selectedId ? "selected" : ""}>${esc(ch.display_name || ch.character_id)}</option>`
        )
        .join("");
    const archived = Array.isArray(this.overview?.archived_profiles)
      ? this.overview.archived_profiles
      : [];
    const defaultPartnerId = partners[0]?.character_id || "patrol_blue";

    return `
      <section class="mq-card" data-testid="parent-profiles-section">
        <div class="mq-row" style="justify-content:space-between;margin-bottom:12px;">
          <h2 style="margin:0;">小隊員角色管理（新增／編輯／停用）</h2>
          <span class="mq-pill">啟用中：${twins.length} 位</span>
        </div>

        <form id="create-profile-form" class="mq-profile-row-card" style="margin-bottom:14px;background:#FFF6DF;" data-testid="create-profile-form">
          <strong style="margin-right:4px;">新增角色：</strong>
          <input
            type="text"
            id="input-new-profile-name"
            class="mq-input"
            maxlength="24"
            placeholder="輸入孩子暱稱"
            data-testid="input-new-profile-name"
            required
          />
          <input
            type="color"
            id="input-new-profile-color"
            class="mq-profile-color-input"
            value="#10B981"
            aria-label="選擇代表色"
            data-testid="input-new-profile-color"
          />
          <select
            id="select-new-profile-partner"
            class="mq-input"
            aria-label="選擇預設夥伴"
            data-testid="select-new-profile-partner"
          >
            ${partnerOptions(defaultPartnerId)}
          </select>
          <button type="submit" class="mq-btn mq-btn-green" data-testid="btn-create-profile">
            新增小隊員
          </button>
        </form>

        <div class="mq-profile-mgmt-grid" data-testid="active-profiles-list">
          ${twins
            .map((t) => {
              const canArchive = twins.length > 1;
              return `
              <div class="mq-profile-row-card" data-profile-row="${esc(t.profile_id)}" data-testid="profile-row-${esc(t.profile_id)}">
                <span class="mq-pill" style="font-size:0.8rem;">${esc(t.profile_id)}</span>
                <input
                  type="text"
                  class="mq-input"
                  maxlength="24"
                  value="${esc(t.display_name)}"
                  data-edit-name="${esc(t.profile_id)}"
                  data-testid="input-edit-name-${esc(t.profile_id)}"
                  aria-label="${esc(t.display_name)} 暱稱"
                />
                <input
                  type="color"
                  class="mq-profile-color-input"
                  value="${esc(t.theme_color || "#3B82F6")}"
                  data-edit-color="${esc(t.profile_id)}"
                  data-testid="input-edit-color-${esc(t.profile_id)}"
                  aria-label="${esc(t.display_name)} 代表色"
                />
                <select
                  class="mq-input"
                  data-edit-partner="${esc(t.profile_id)}"
                  data-testid="select-edit-partner-${esc(t.profile_id)}"
                  aria-label="${esc(t.display_name)} 預設夥伴"
                >
                  ${partnerOptions(t.partner_id || defaultPartnerId)}
                </select>
                <select
                  class="mq-input"
                  data-edit-zhuyin="${esc(t.profile_id)}"
                  data-testid="select-zhuyin-${esc(t.profile_id)}"
                  aria-label="${esc(t.display_name)} 注音覆寫"
                >
                  <option value="inherit" ${(t.show_zhuyin_override || "inherit") === "inherit" ? "selected" : ""}>注音：依全域</option>
                  <option value="on" ${t.show_zhuyin_override === "on" ? "selected" : ""}>注音：開</option>
                  <option value="off" ${t.show_zhuyin_override === "off" ? "selected" : ""}>注音：關</option>
                </select>
                <select
                  class="mq-input"
                  data-edit-zhspeech="${esc(t.profile_id)}"
                  data-testid="select-zhspeech-${esc(t.profile_id)}"
                  aria-label="${esc(t.display_name)} 中文語音覆寫"
                >
                  <option value="inherit" ${(t.zh_speech_mode_override || "inherit") === "inherit" ? "selected" : ""}>語音：依全域</option>
                  <option value="off" ${t.zh_speech_mode_override === "off" ? "selected" : ""}>語音：關閉</option>
                  <option value="on_tap" ${t.zh_speech_mode_override === "on_tap" ? "selected" : ""}>語音：點喇叭</option>
                  <option value="auto" ${t.zh_speech_mode_override === "auto" ? "selected" : ""}>語音：自動</option>
                </select>
                <button
                  type="button"
                  class="mq-btn mq-btn-blue"
                  data-save-profile="${esc(t.profile_id)}"
                  data-testid="btn-save-profile-${esc(t.profile_id)}"
                >
                  儲存
                </button>
                <button
                  type="button"
                  class="mq-btn mq-btn-danger"
                  data-archive-profile="${esc(t.profile_id)}"
                  data-testid="btn-archive-profile-${esc(t.profile_id)}"
                  ${canArchive ? "" : "disabled"}
                  title="${canArchive ? "停用後會保留歷史學習紀錄" : "至少需保留 1 位啟用角色"}"
                >
                  停用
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
            <div class="mq-metric-label" style="margin-bottom:8px;">已停用角色（歷史紀錄已保留，可隨時恢復）</div>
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
                    恢復啟用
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
    const twin = twins.find((t) => t.profile_id === this.enrollTwinId) || twins[0] || null;
    const calCounts = twin?.expression_diagnostics?.calibrated_counts || {};
    const items = [
      ["FOCUSED", "專注", "👀"],
      ["HAPPY", "開心", "😊"],
      ["PUZZLED", "疑惑", "🤔"],
      ["DISCOURAGED", "失落", "😔"],
    ];
    return `
      <section class="mq-card" data-testid="expression-calibration-card">
        <div class="mq-row" style="justify-content:space-between;margin-bottom:12px;">
          <div>
            <h2 style="margin:0;">3. 表情特徵校準（純 52 維向量，不存照片）</h2>
            <div class="mq-metric-label">對象：${esc(twin?.display_name || this.enrollTwinId || "-")} · 僅儲存 208 bytes 數值向量於 biometrics.db</div>
          </div>
          <button type="button" id="btn-reset-expressions" class="mq-btn mq-btn-secondary" data-testid="btn-reset-expressions">
            重設此童表情校準
          </button>
        </div>
        <div class="mq-metrics-grid">
          ${items
            .map(([code, zh, emoji]) => {
              const cnt = Number(calCounts[code] || 0);
              return `
                <div class="mq-metric-card" data-testid="expr-cal-tile-${code}">
                  <div class="mq-row" style="justify-content:space-between;">
                    <strong style="font-size:1.1rem;">${emoji} ${zh}</strong>
                    <span class="mq-pill" style="font-size:0.8rem;" data-testid="expr-cal-count-${code}">${cnt} 筆</span>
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
                      拍照擷取
                    </button>
                    <label class="mq-btn mq-btn-secondary" style="padding:8px 12px;font-size:0.88rem;">
                      上傳照片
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
        this.statusNotice = `已新增「${label}」表情校準向量（目前共 ${res.label_count} 筆，未儲存原圖）。`;
        await this._loadDashboardData();
      } catch (err) {
        this.statusNotice = err?.detail || "表情校準失敗（需開啟 M2 視覺並含單一人臉）";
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
        this.statusNotice = `已清除 ${this.enrollTwinId} 的所有表情校準向量。`;
        await this._loadDashboardData();
      } catch (err) {
        this.statusNotice = err?.detail || "清除表情校準失敗";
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
        this.statusNotice = `已新增小隊員「${created.display_name}」(${created.profile_id})！`;
        await this._loadDashboardData();
      } catch (err) {
        this.statusNotice = err?.detail || "新增角色失敗";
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
        const zhuyinOvr =
          bodyEl.querySelector(`[data-edit-zhuyin="${CSS.escape(pid)}"]`)?.value || "inherit";
        const zhSpeechOvr =
          bodyEl.querySelector(`[data-edit-zhspeech="${CSS.escape(pid)}"]`)?.value || "inherit";
        const patch = {
          display_name: nameVal,
          theme_color: colorVal,
          partner_id: partnerVal,
          show_zhuyin_override: zhuyinOvr,
          zh_speech_mode_override: zhSpeechOvr,
        };
        try {
          const updated = await this.api.updateParentProfile(pid, patch);
          this.statusNotice = `已儲存「${updated.display_name}」的角色設定。`;
          await this._loadDashboardData();
        } catch (err) {
          this.statusNotice = err?.detail || "儲存角色設定失敗";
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
          this.statusNotice = `已停用「${archived.display_name}」（學習紀錄已保留）。`;
          await this._loadDashboardData();
        } catch (err) {
          this.statusNotice = err?.detail || "停用角色失敗";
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
          this.statusNotice = `已恢復啟用「${restored.display_name}」。`;
          await this._loadDashboardData();
        } catch (err) {
          this.statusNotice = err?.detail || "恢復角色失敗";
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
      cleared: "已通關",
      in_progress: "進行中",
      available: "可挑戰",
      locked: "未解鎖",
    };

    const chapterProgressHtml = `
      <div class="mq-chapter-progress-card" data-testid="parent-chapter-progress">
        <div class="mq-row" style="justify-content:space-between;">
          <h4 style="margin:0;font-size:1.08rem;">分章節學習進度（主線與邏輯挑戰）</h4>
          <span class="mq-metric-label">點擊章節分頁查看各關卡狀態與獨立解題率</span>
        </div>

        <div class="mq-tab-bar mq-parent-chapter-tabs" role="tablist" aria-label="章節進度分頁">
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
                  <div>第 ${chIdx} 章（${ch.stages_cleared ?? 0}/${ch.stages_total ?? 0}）</div>
                  <div style="font-size:0.78rem;opacity:0.9;">
                    ${ch.stars_earned ?? 0}/${ch.stars_max ?? 0} ★ · 獨立 ${ratePct}%
                  </div>
                </button>
              `;
            })
            .join("")}
        </div>

        <div class="mq-chapter-summary-strip">
          <span class="mq-pill">${esc(activeChapter.title_zh || `第 ${activeChapterIdx} 章`)}</span>
          <span class="mq-pill">通關：${activeChapter.stages_cleared ?? 0} / ${activeChapter.stages_total ?? 0} 關</span>
          <span class="mq-pill">總星等：${activeChapter.stars_earned ?? 0} / ${activeChapter.stars_max ?? 0} ★</span>
          <span class="mq-pill">平均獨立解題率：${Math.round(Number(activeChapter.mean_independent_rate || 0) * 100)}%</span>
        </div>

        ${
          (activeChapter.stages || []).length === 0
            ? `<div style="color:var(--ink-muted);font-weight:700;">本章節目前無關卡資料</div>`
            : `
          <div class="mq-stage-table-wrap">
            <table class="mq-stage-table">
              <thead>
                <tr>
                  <th>關卡</th>
                  <th>狀態</th>
                  <th>星等</th>
                  <th>獨立解題率</th>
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
                    return `
                      <tr data-testid="parent-stage-row-${esc(stg.stage_id)}" data-stage-status="${esc(st)}" data-stage-track="${esc(stg.stage_track || "core")}">
                        <td>
                          <strong>${esc(stg.title_zh)}</strong>
                          ${
                            isLogic
                              ? `<span class="mq-logic-badge" data-testid="logic-badge-${esc(stg.stage_id)}">邏輯挑戰</span>`
                              : isEnglish
                              ? `<span class="mq-english-badge" data-testid="english-badge-${esc(stg.stage_id)}">英文冒險</span>`
                              : isChinese
                              ? `<span class="mq-chinese-badge" data-testid="chinese-badge-${esc(stg.stage_id)}">國語理解</span>`
                              : ""
                          }
                        </td>
                        <td>
                          <span class="mq-status-badge" data-status="${esc(st)}">
                            ${esc(statusLabels[st] || st)}
                          </span>
                        </td>
                        <td style="color:var(--accent-gold-dark);font-weight:800;">${esc(starStr)} (${stars}/3)</td>
                        <td><strong>${ratePct}%</strong></td>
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
          <h3 style="margin:0;">${esc(twin.display_name)} 今日與近期表現</h3>
          <button type="button" id="btn-unlock-today" class="mq-btn mq-btn-green" data-testid="btn-unlock-today">
            加時 10 分鐘並解除冷卻
          </button>
        </div>

        <div class="mq-metrics-grid">
          <div class="mq-metric-card">
            <span class="mq-metric-label">第一鎖首次正確率（題意理解）</span>
            <span class="mq-metric-val">${lock1Pct}%</span>
          </div>
          <div class="mq-metric-card">
            <span class="mq-metric-label">第二鎖平均 / 中位秒數（30s 夾限）</span>
            <span class="mq-metric-val">${lock2Mean}s / ${lock2Median}s</span>
          </div>
          <div class="mq-metric-card">
            <span class="mq-metric-label">專注力分數（0–100 EMA）</span>
            <span class="mq-metric-val">${attnScore}</span>
            <span style="font-size:0.8rem;color:var(--ink-muted);">
              ${Object.entries(breakdown).map(([k, v]) => `${k}: ${Math.round(Number(v) * 100)}%`).join(" · ") || "離散互動模式"}
            </span>
          </div>
          <div class="mq-metric-card">
            <span class="mq-metric-label">盲猜偵測（連點 / 固定位置）</span>
            <span class="mq-metric-val">${twin.rapid_tap_burst_count ?? 0} / ${twin.position_bias_count ?? 0}</span>
          </div>
          <div class="mq-metric-card">
            <span class="mq-metric-label">今日活躍 / 牆上秒數與狀態</span>
            <span style="font-weight:800;font-size:1.1rem;">
              ${q.active_seconds_used ?? 0}s / ${q.wall_seconds_used ?? 0}s (${esc(q.status || "active")})
            </span>
            <span style="font-size:0.85rem;color:var(--ink-muted);">
              剩餘活躍：${q.active_remaining_sec ?? 0}s · 本輪剩餘：${q.turn_remaining_sec ?? 0}s
            </span>
          </div>
          <div class="mq-metric-card">
            <span class="mq-metric-label">刷臉相似度稽核（SFace Top1 / Margin）</span>
            <span style="font-weight:800;font-size:1.1rem;">
              ${Number(fsa.mean_top1_cosine || 0).toFixed(3)} / ${Number(fsa.mean_margin || 0).toFixed(3)}
            </span>
            <span style="font-size:0.85rem;color:var(--ink-muted);">
              總掃描次數：${fsa.total_scans ?? 0}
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
    const REASON_EXPLANATIONS = {
      expression_puzzled: "近期偵測困惑／失落反應，優先安排溫柔複習（孩子端不顯示負面標籤）",
      low_mastery: "近期獨立解題率偏低或星等 ≤ 1，安排小動物陪伴再練習一次",
      spaced_review: "距離上次通關已超過 5 天，安排間隔複習鞏固記憶",
      track_variety: "鼓勵跨軌道探索（數學／邏輯／英文／國語），維持新鮮感",
    };

    return `
      <div class="mq-reasoning-diag-card" data-testid="parent-daily-missions-card">
        <div class="mq-row" style="justify-content:space-between;">
          <h4 style="margin:0;font-size:1.08rem;">今日 3 任務進度與弱項選題說明（僅家長可見）</h4>
          <div class="mq-row" style="gap:8px;">
            <span class="mq-pill" style="font-size:0.8rem;">完成 ${summary.completed_count ?? 0} / 3</span>
            <span class="mq-pill" style="font-size:0.8rem;">累積達成天數：${summary.reward_days_completed ?? 0} 天</span>
            <span class="mq-pill" style="font-size:0.8rem;">待領禮盒：${summary.unclaimed_gift_count ?? 0}</span>
          </div>
        </div>
        <div class="mq-metrics-grid" style="margin-top:10px;">
          ${summary.missions
            .map((m) => {
              const done = Boolean(m.completed);
              const rc = m.reason_code || "";
              const rcText = REASON_EXPLANATIONS[rc] || "";
              return `
                <div class="mq-metric-card" data-testid="parent-mission-${esc(m.kind)}">
                  <div class="mq-row" style="justify-content:space-between;">
                    <span class="mq-metric-label">${esc(m.title_zh)}</span>
                    <span class="mq-status-badge" data-status="${done ? "cleared" : "available"}">
                      ${done ? "已完成" : `${Number(m.current_count || 0)} / ${Number(m.target_count || 1)}`}
                    </span>
                  </div>
                  ${
                    m.target_stage_id
                      ? `<div style="font-size:0.85rem;font-weight:800;">目標關卡：${esc(m.target_stage_id)}</div>`
                      : ""
                  }
                  ${
                    rc
                      ? `
                        <div style="margin-top:4px;font-size:0.82rem;color:var(--ink-muted);" data-testid="parent-mission-reason-code" data-reason-code="${esc(rc)}">
                          <strong>選題原因（${esc(rc)}）：</strong>${esc(rcText)}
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
      ["FOCUSED", "專注", "#4A90E2"],
      ["HAPPY", "開心", "#58B970"],
      ["PUZZLED", "疑惑", "#F59E0B"],
      ["DISCOURAGED", "失落", "#F26C6C"],
    ];

    return `
      <div class="mq-reasoning-diag-card" data-testid="expression-diagnostics-card">
        <div class="mq-row" style="justify-content:space-between;">
          <h4 style="margin:0;font-size:1.08rem;">見題表情反應摘要（僅家長可見）</h4>
          <span class="mq-pill" style="font-size:0.8rem;" data-testid="expr-cal-badge">
            ${calTotal > 0 ? `已校準 ${calTotal} 筆個人樣本` : "內建基準模型"} · 共 ${total} 次觀測
          </span>
        </div>
        <div class="mq-expr-bars-grid">
          ${LABELS.map(([code, zh, color]) => {
            const pct = Math.round(Number(dist[code] || 0) * 100);
            return `
              <div class="mq-expr-bar-row" data-testid="expr-bar-${code}">
                <div class="mq-row" style="justify-content:space-between;">
                  <strong>${zh}</strong>
                  <span>${pct}%</span>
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
            <div class="mq-metric-label" style="margin-bottom:6px;">較常出現「疑惑／失落」的關卡：</div>
            <div class="mq-reasoning-rule-pills">
              ${hotspots
                .map(
                  (h) =>
                    `<span class="mq-pill" data-testid="expr-hotspot-${esc(h.stage_id)}">${esc(h.title_zh)}（疑惑 ${Number(h.puzzled_count || 0)} · 失落 ${Number(h.discouraged_count || 0)}）</span>`
                )
                .join("")}
            </div>
          </div>
        `
            : `<div class="mq-metric-label" style="margin-top:10px;">目前尚未偵測到高頻疑惑或失落關卡（需開啟 M2 視覺模式累積資料）。</div>`
        }
      </div>
    `;
  }

  _renderReasoningDiagnosticsHtml(twin) {
    const rd = twin.reasoning_diagnostics || {};
    const RULE_LABELS = {
      RULE_BIG_ON_SMALL: "大盤壓小盤",
      RULE_TOP_ONLY: "只能拿頂盤",
      RULE_ROW_DUP: "橫行重複",
      RULE_COL_DUP: "直行重複",
      RULE_BOX_DUP: "小宮格重複",
      RULE_CELL_BLOCKED: "誤點障礙格",
      RULE_GIVEN_LOCKED: "誤改固定格",
      RULE_DEAD_END: "進入死局",
    };
    const byRule = rd.violation_by_rule || {};
    const entries = Object.entries(byRule).sort((a, b) => Number(b[1]) - Number(a[1]));
    const accPct = Math.round(Number(rd.rule_check_accuracy || 0) * 100);
    return `
      <div class="mq-reasoning-diag-card" data-testid="parent-reasoning-diagnostics">
        <div class="mq-row" style="justify-content:space-between;">
          <h4 style="margin:0;font-size:1.08rem;">規則推理診斷（邏輯挑戰關）</h4>
          <span class="mq-metric-label">與核心數學題指標分開統計</span>
        </div>
        <div class="mq-metrics-grid" style="margin-top:10px;">
          <div class="mq-metric-card">
            <span class="mq-metric-label">違規總次數</span>
            <span class="mq-metric-val" data-testid="rd-total-violations">${rd.total_violations ?? 0}</span>
          </div>
          <div class="mq-metric-card">
            <span class="mq-metric-label">規則確認卡正確率（答對 / 總計）</span>
            <span class="mq-metric-val" data-testid="rd-rule-check-acc">${accPct}%</span>
            <span style="font-size:0.8rem;color:var(--ink-muted);">${rd.rule_check_first_try_correct ?? 0} / ${rd.rule_check_total ?? 0} 次</span>
          </div>
          <div class="mq-metric-card">
            <span class="mq-metric-label">繞圈救援 / 死局提示</span>
            <span class="mq-metric-val" data-testid="rd-rescue-deadend">${rd.loop_rescue_count ?? 0} / ${rd.dead_end_count ?? 0}</span>
          </div>
        </div>
        ${
          entries.length === 0
            ? `<div style="margin-top:10px;color:var(--ink-muted);font-weight:700;">尚無規則違規紀錄</div>`
            : `<div class="mq-reasoning-rule-pills" data-testid="rd-rule-breakdown">${entries
                .map(
                  ([rid, cnt]) =>
                    `<span class="mq-pill">${esc(RULE_LABELS[rid] || rid)}：${Number(cnt)} 次</span>`
                )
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
          <h2 style="margin-top:0;">頭像與夥伴設定</h2>
          <p style="margin:0;color:var(--ink-muted);font-weight:700;">
            請先於「診斷與設定」新增小隊員角色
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
                (t) => `
              <button
                type="button"
                aria-selected="${t.profile_id === this.enrollTwinId ? "true" : "false"}"
                class="mq-tab-btn"
                data-enroll-twin="${esc(t.profile_id)}"
              >
                ${this.offline ? "設定對象" : "建檔對象"}：${esc(t.display_name)}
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
              ${this.enrollStream ? "關閉預覽相機" : "開啟相機對位"}
            </button>
            <button type="button" id="btn-toggle-calibration" class="mq-btn ${activeCal ? "mq-btn-gold" : "mq-btn-secondary"}" data-testid="btn-toggle-calibration">
              ${activeCal ? `關閉 60s 校準 (${calSec}s)` : "開啟 60s 校準預覽"}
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
            <h2 style="margin-top:0;">1. 刷臉特徵註冊（5–10 張）與對位框</h2>
            <div class="mq-align-frame-wrap" style="margin:0 auto 14px;" data-testid="svg-alignment-frame">
              <video id="enroll-video" class="mq-align-video" autoplay muted playsinline></video>
              <svg class="mq-align-svg" viewBox="0 0 300 300" aria-label="頭盔與護目鏡對位框">
                <!-- Semi-transparent helmet & goggles SVG guide -->
                <path d="M55,150 A95,95 0 0,1 245,150" fill="none" stroke="#FF8C42" stroke-width="5" stroke-dasharray="8 6" />
                <ellipse cx="150" cy="162" rx="74" ry="88" fill="none" stroke="#4A90E2" stroke-width="4" stroke-dasharray="6 4" />
                <rect x="86" y="122" width="54" height="34" rx="14" fill="rgba(74,144,226,0.12)" stroke="#4A90E2" stroke-width="3" />
                <rect x="160" y="122" width="54" height="34" rx="14" fill="rgba(74,144,226,0.12)" stroke="#4A90E2" stroke-width="3" />
                <line x1="140" y1="139" x2="160" y2="139" stroke="#4A90E2" stroke-width="3" />
              </svg>
            </div>

            <div class="mq-form-row">
              <label for="enroll-lighting-tag">光源標籤</label>
              <select id="enroll-lighting-tag" class="mq-input">
                <option value="normal">正常室內光 (normal)</option>
                <option value="bright">明亮光線 (bright)</option>
                <option value="dim">偏暗室內光 (dim)</option>
              </select>
            </div>

            <div class="mq-row" style="margin-bottom:10px;">
              <button type="button" id="btn-capture-enroll" class="mq-btn mq-btn-blue" ${this.enrollStream ? "" : "disabled"}>
                從相機拍 1 張註冊照
              </button>
              <label class="mq-btn mq-btn-secondary">
                選擇 5–10 張照片上傳
                <input id="input-enroll-files" type="file" accept="image/*" multiple style="display:none;" data-testid="input-enroll-files" />
              </label>
            </div>

            ${
              activeCal
                ? `
              <div style="margin-top:12px;padding-top:12px;border-top:2px dashed var(--border-warm);">
                <div class="mq-row">
                  <input id="input-cal-device" class="mq-input" placeholder="輸入 device_id 檢視校準圖" value="${esc(this._calibrationDeviceId)}" />
                  <button type="button" id="btn-fetch-cal-frame" class="mq-btn mq-btn-secondary">載入校準幀</button>
                </div>
                <img id="cal-frame-img" alt="校準預覽" style="max-width:100%;margin-top:8px;border-radius:12px;display:none;" />
              </div>
            `
                : ""
            }
          </div>
          `
          }

          <!-- Right: 1-Photo Paper Doll Avatar Upload & Anchor Preview -->
          <div class="mq-card" style="background:var(--bg-card-soft);">
            <h2 style="margin-top:0;">${this.offline ? "紙娃娃夥伴頭套與大頭貼設定" : "2. 紙娃娃夥伴頭套與五官融合（最多 1 張）"}</h2>
            <div id="avatar-doll-preview" style="display:flex;justify-content:center;margin-bottom:12px;"></div>

            <div style="margin-bottom:12px;">
              <div style="font-size:0.9rem;font-weight:800;margin-bottom:6px;">夥伴頭套</div>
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
                    return `
                      <button
                        type="button"
                        class="mq-btn mq-btn-secondary mq-parent-partner-btn"
                        data-parent-partner="${esc(cid)}"
                        data-selected="${isSel ? "true" : "false"}"
                        data-testid="parent-partner-btn-${esc(cid)}"
                      >
                        <img src="${esc(cUrl)}" alt="${esc(charSpec.display_name || cid)}" width="36" height="36" />
                        <span>${esc(charSpec.display_name || cid)}</span>
                      </button>
                    `;
                  })
                  .join("")}
              </div>
            </div>

            <div class="mq-row" style="margin-bottom:12px;">
              <label class="mq-pill">
                <input type="radio" name="avatar-style" value="cartoon" ${this.avatarStyle === "cartoon" ? "checked" : ""} /> 羽化五官融合（方案 A1・繪本動物頭套）
              </label>
              <label class="mq-pill">
                <input type="radio" name="avatar-style" value="original" ${this.avatarStyle === "original" ? "checked" : ""} /> 圓框原圖（保留動物頭耳）
              </label>
            </div>

            <div class="mq-form-row">
              <label>雙眼中心 X (cx: ${this.avatarAnchor.cx.toFixed(2)})</label>
              <input id="slider-cx" type="range" min="0.2" max="0.8" step="0.01" value="${this.avatarAnchor.cx}" />
              <label>雙眼中心 Y (cy: ${this.avatarAnchor.cy.toFixed(2)})</label>
              <input id="slider-cy" type="range" min="0.2" max="0.8" step="0.01" value="${this.avatarAnchor.cy}" />
              <label>縮放 (scale: ${this.avatarAnchor.scale.toFixed(2)})</label>
              <input id="slider-scale" type="range" min="0.6" max="1.5" step="0.02" value="${this.avatarAnchor.scale}" />
              <label>旋轉 (rot_deg: ${this.avatarAnchor.rot_deg.toFixed(0)}°)</label>
              <input id="slider-rot" type="range" min="-20" max="20" step="1" value="${this.avatarAnchor.rot_deg}" />
            </div>

            <div class="mq-row">
              ${
                this.offline
                  ? ""
                  : `
              <button type="button" id="btn-capture-avatar" class="mq-btn mq-btn-secondary" ${this.enrollStream ? "" : "disabled"}>
                從相機擷取頭像
              </button>
              `
              }
              <label class="mq-btn mq-btn-secondary">
                選取 1 張頭像照片
                <input id="input-avatar-file" type="file" accept="image/*" style="display:none;" data-testid="input-avatar-file" />
              </label>
              ${
                this.offline
                  ? ""
                  : `
              <button type="button" id="btn-auto-anchor" class="mq-btn mq-btn-blue" data-testid="btn-auto-anchor" ${this.avatarPreviewBlob ? "" : "disabled"}>
                自動對準五官
              </button>
              `
              }
              <button type="button" id="btn-upload-avatar" class="mq-btn mq-btn-primary" data-testid="btn-upload-avatar" ${this.avatarPreviewBlob ? "" : "disabled"}>
                ${this.offline ? "儲存頭像至本機" : "儲存頭像至伺服器"}
              </button>
            </div>
          </div>
        </div>
      </section>

      ${this.offline ? "" : this._renderExpressionCalibrationCardHtml(twins)}

      <!-- Separate Biometrics / Avatar / Combined Wipe -->
      <section class="mq-danger-zone" data-testid="privacy-wipe-zone">
        <h2 style="margin:0;">${this.offline ? "頭像清除" : "隱私資料獨立清除"}</h2>
        <div class="mq-row">
          ${
            this.offline
              ? ""
              : `
          <button type="button" id="btn-ask-del-bio" class="mq-btn mq-btn-danger" data-testid="btn-del-biometrics">
            DELETE 生物特徵 (biometrics.db)
          </button>
          `
          }
          <button type="button" id="btn-ask-del-avatar" class="mq-btn mq-btn-danger" data-testid="btn-del-avatar">
            DELETE 紙娃娃頭像 (${esc(this.enrollTwinId)})
          </button>
          ${
            this.offline
              ? ""
              : `
          <button type="button" id="btn-ask-del-all" class="mq-btn mq-btn-danger" data-testid="btn-del-all">
            一鍵全部清除（生物特徵＋所有孩子頭像）
          </button>
          `
          }
        </div>

        ${
          this.confirmDeleteMode
            ? `
          <div class="mq-card" style="background:#FFFFFF;" data-testid="delete-confirm-box">
            <strong>確定要執行「${
              this.confirmDeleteMode === "biometrics"
                ? "刪除所有生物特徵"
                : this.confirmDeleteMode === "avatar"
                ? `刪除 ${esc(this.enrollTwinId)} 紙娃娃頭像`
                : "清除所有生物特徵與所有孩子頭像"
            }」嗎？此動作無法復原。</strong>
            <div class="mq-row" style="margin-top:10px;">
              <button type="button" id="btn-confirm-delete" class="mq-btn mq-btn-danger" data-testid="btn-confirm-delete">確定刪除</button>
              <button type="button" id="btn-cancel-delete" class="mq-btn mq-btn-secondary">取消</button>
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
          const charName =
            this.overview?.available_partners?.[nextPartnerId]?.display_name || nextPartnerId;
          this.statusNotice = `已將 ${this.enrollTwinId} 的夥伴頭套切換為「${charName}」！`;
        } catch (err) {
          this.statusNotice = err?.detail || "切換夥伴頭套失敗";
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
          this.statusNotice = `無法開啟相機：${err?.message || err}`;
          this.render();
        }
      }
    });

    bodyEl.querySelector("#btn-toggle-calibration")?.addEventListener("click", async () => {
      try {
        await this.api.updateParentSettings({ calibration_mode: !activeCal });
        await this._loadDashboardData();
      } catch (err) {
        this.statusNotice = err?.detail || "切換校準模式失敗";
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
        this.statusNotice = `已新增註冊照（共 ${res.total_embeddings} 張）`;
      } catch (err) {
        this.statusNotice = err?.detail || "註冊照上傳失敗";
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
          this.statusNotice = err?.detail || "部分註冊照上傳失敗";
          break;
        }
      }
      if (okCount > 0) {
        this.statusNotice = `已成功上傳 ${okCount} 張註冊照至 biometrics.db`;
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
          this.statusNotice = "已自動對準五官！可再用滑桿微調";
        } else {
          this.statusNotice = "未偵測到正臉（或未啟用 M2），請用滑桿手動微調";
        }
      } catch (err) {
        this.statusNotice = err?.detail || "自動對位失敗，請用滑桿手動微調";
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
        this.statusNotice = `已更新 ${this.enrollTwinId} 的紙娃娃頭像！`;
      } catch (err) {
        this.statusNotice = err?.detail || "頭像儲存失敗";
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
          this.statusNotice = "已清空所有生物特徵向量與臉部稽核欄位（紙娃娃頭像保留）。";
        } else if (mode === "avatar") {
          await this.api.deleteAvatar(this.enrollTwinId);
          delete this.savedAvatarProfiles[this.enrollTwinId];
          this.avatarPreviewBlob = null;
          this.avatarPreviewDataUrl = null;
          this.statusNotice = `已刪除 ${this.enrollTwinId} 的紙娃娃頭像並退回預設救援貓。`;
        } else if (mode === "all") {
          await this.api.deleteBiometrics();
          await Promise.all(
            (this.overview?.twins || []).map((t) => this.api.deleteAvatar(t.profile_id))
          );
          this.savedAvatarProfiles = {};
          this.avatarPreviewBlob = null;
          this.avatarPreviewDataUrl = null;
          this.statusNotice = "已全部清除生物特徵與所有孩子頭像。";
        }
        await this._loadDashboardData();
      } catch (err) {
        this.statusNotice = err?.detail || "清除失敗";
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
