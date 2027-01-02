/**
 * Meow Quest V1 — Cat-Ear Mirror Login Scanner & 1-Tap Twin Fallback Cards
 */

import { t } from "../i18n.js";
import { renderPaperDollSvg } from "./paper_doll_svg.js";

function esc(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function statusBadgeText(profile) {
  const sec = Number(profile.rest_remaining_sec || 0);
  const mins = Math.max(1, Math.ceil(sec / 60));
  switch (profile.status) {
    case "turn_cooldown":
      return t("login.status_badges.turn_cooldown", { mins });
    case "single_rest":
      return t("login.status_badges.single_rest", { sec });
    case "daily_locked":
      return t("login.status_badges.daily_locked");
    case "active_other_device":
      return t("login.status_badges.active_other_device");
    case "active_same_device":
      return t("login.status_badges.active_same_device");
    default:
      return t("login.status_badges.available");
  }
}

export function renderLoginScanner(
  rootEl,
  {
    subPhase = "SCAN", // "SCAN" | "CONFIRM" | "FALLBACK_TAP"
    profiles = [],
    matchedProfile = null,
    statusMessage = "",
    visionEnabled = false,
    worldManifest = {},
    isOffline = false,
    offlineMode = null,
    parentHref = "/parent",
    onStartScan = null,
    onConfirmProfile = null,
    onFallbackTap = null,
    onShowFallback = null,
    onCreateStarterProfile = null,
  } = {}
) {
  if (!rootEl) return;

  const effectiveStatus = statusMessage || t("login.scan_prompt");
  const mirrorAria = t("login.scan_mirror_aria");

  const isDisabled = (p) =>
    p.status === "turn_cooldown" ||
    p.status === "single_rest" ||
    p.status === "daily_locked" ||
    p.status === "active_other_device";

  if (isOffline && profiles.length === 0 && subPhase !== "CONFIRM") {
    rootEl.innerHTML = `
      <section class="mq-login-wrap" data-testid="offline-empty-welcome" data-offline-mode="${esc(offlineMode || "full")}">
        <div class="mq-card" style="text-align:center;max-width:600px;width:100%;">
          <div class="mq-pill" style="margin-bottom:10px;">${esc(t("login.hq_pill"))}</div>
          <h1 style="margin:6px 0 10px;">${esc(t("login.offline_empty.title"))}</h1>
          <p style="margin:0 0 20px;color:var(--ink-muted);font-weight:700;">
            ${esc(t("login.offline_empty.body"))}
          </p>
          <div class="mq-row" style="justify-content:center;">
            <a
              href="${esc(parentHref)}"
              class="mq-btn mq-btn-blue"
              data-testid="btn-welcome-parent"
            >
              ${esc(t("login.offline_empty.parent_btn"))}
            </a>
            <button
              type="button"
              id="btn-create-starter-profile"
              class="mq-btn mq-btn-primary"
              data-testid="btn-create-starter-profile"
            >
              ${esc(t("login.offline_empty.starter_btn"))}
            </button>
          </div>
        </div>
      </section>
    `;
    rootEl.querySelector("#btn-create-starter-profile")?.addEventListener("pointerup", () => {
      onCreateStarterProfile?.();
    });
    return;
  }

  if (subPhase === "CONFIRM" && matchedProfile) {
    rootEl.innerHTML = `
      <section class="mq-login-wrap" data-testid="login-confirm">
        <div class="mq-card" style="text-align:center;max-width:460px;width:100%;">
          <div class="mq-pill" style="margin-bottom:12px;">${esc(t("login.confirm_pill"))}</div>
          <h1 style="margin:0 0 12px;">${esc(t("login.welcome_captain", { name: matchedProfile.display_name }))}</h1>
          <div id="confirm-doll-slot" style="display:flex;justify-content:center;margin:8px 0 16px;"></div>
          <div class="mq-row" style="justify-content:center;">
            <button type="button" id="btn-confirm-go" class="mq-btn mq-btn-primary" data-testid="btn-confirm-go">
              ${esc(t("login.go_btn"))}
            </button>
            <button type="button" id="btn-not-me" class="mq-btn mq-btn-secondary" data-testid="btn-not-me">
              ${esc(t("login.not_me_btn"))}
            </button>
          </div>
        </div>
      </section>
    `;
    const dollSlot = rootEl.querySelector("#confirm-doll-slot");
    renderPaperDollSvg(dollSlot, {
      profile: matchedProfile,
      equippedParts: matchedProfile.equipped_parts || {},
      avatarPartsCatalog: worldManifest.avatar_parts || {},
      charactersCatalog: worldManifest.characters || {},
      worldSha8: worldManifest.world_assets_sha8 || "",
      size: 200,
    });
    rootEl.querySelector("#btn-confirm-go")?.addEventListener("pointerup", () => {
      onConfirmProfile?.(matchedProfile);
    });
    rootEl.querySelector("#btn-not-me")?.addEventListener("pointerup", () => {
      onShowFallback?.();
    });
    return;
  }

  const showFallbackGrid = subPhase === "FALLBACK_TAP" || !visionEnabled;

  rootEl.innerHTML = `
    <section class="mq-login-wrap" data-testid="login-screen">
      <div class="mq-card" style="text-align:center;max-width:740px;width:100%;">
        <div class="mq-pill" style="margin-bottom:10px;">${esc(t("login.hq_pill"))}</div>
        <h1 style="margin:4px 0 8px;">${esc(showFallbackGrid ? t("login.fallback_heading") : t("login.scan_heading"))}</h1>
        <p style="margin:0 0 18px;color:var(--ink-muted);font-weight:700;" data-testid="login-status-msg">
          ${esc(effectiveStatus)}
        </p>

        ${
          subPhase === "SCAN"
            ? `
          <div style="display:flex;flex-direction:column;align-items:center;gap:16px;margin-bottom:18px;">
            <div class="mq-cat-mirror" aria-label="${esc(mirrorAria)}">
              <svg viewBox="0 0 240 240" width="240" height="240">
                <polygon points="40,86 58,18 104,58" fill="#FF8C42" stroke="#D96922" stroke-width="5" stroke-linejoin="round" />
                <polygon points="200,86 182,18 136,58" fill="#FF8C42" stroke="#D96922" stroke-width="5" stroke-linejoin="round" />
                <circle cx="120" cy="128" r="78" fill="#FFF9EE" stroke="#FF8C42" stroke-width="6" stroke-dasharray="10 8" />
                <circle cx="94" cy="120" r="8" fill="#3A2C22" />
                <circle cx="146" cy="120" r="8" fill="#3A2C22" />
                <path d="M104,146 Q120,160 136,146" fill="none" stroke="#3A2C22" stroke-width="5" stroke-linecap="round" />
              </svg>
            </div>
            <div class="mq-row" style="justify-content:center;">
              <button type="button" id="btn-start-mission" class="mq-btn mq-btn-primary" data-testid="btn-start-mission">
                ${esc(t("login.start_mission_btn"))}
              </button>
              <button type="button" id="btn-manual-fallback" class="mq-btn mq-btn-secondary" data-testid="btn-manual-fallback">
                ${esc(t("login.manual_fallback_btn"))}
              </button>
            </div>
          </div>
        `
            : ""
        }

        ${
          showFallbackGrid
            ? `
          <div class="mq-twin-grid" data-testid="fallback-twin-grid">
            ${profiles
              .map((p) => {
                const disabled = isDisabled(p);
                return `
                <button
                  type="button"
                  class="mq-twin-card"
                  data-profile-id="${esc(p.profile_id)}"
                  data-disabled="${disabled ? "true" : "false"}"
                  data-testid="twin-login-${esc(p.profile_id)}"
                  ${disabled ? "disabled" : ""}
                >
                  <div class="mq-twin-doll" data-doll-for="${esc(p.profile_id)}"></div>
                  <div style="font-size:1.4rem;font-weight:900;color:${esc(p.theme_color || "#3A2C22")};">
                    ${esc(p.display_name)}
                  </div>
                  <div class="mq-pill">${esc(statusBadgeText(p))}</div>
                </button>
              `;
              })
              .join("")}
          </div>
        `
            : ""
        }
      </div>
    </section>
  `;

  if (subPhase === "SCAN") {
    rootEl.querySelector("#btn-start-mission")?.addEventListener("pointerup", () => {
      onStartScan?.();
    });
    rootEl.querySelector("#btn-manual-fallback")?.addEventListener("pointerup", () => {
      onShowFallback?.();
    });
  }

  if (showFallbackGrid) {
    for (const p of profiles) {
      const slot = rootEl.querySelector(`[data-doll-for="${CSS.escape(p.profile_id)}"]`);
      renderPaperDollSvg(slot, {
        profile: p,
        equippedParts: p.equipped_parts || {},
        avatarPartsCatalog: worldManifest.avatar_parts || {},
        charactersCatalog: worldManifest.characters || {},
        worldSha8: worldManifest.world_assets_sha8 || "",
        size: 132,
      });

      const btn = rootEl.querySelector(`[data-profile-id="${CSS.escape(p.profile_id)}"]`);
      if (btn && !isDisabled(p)) {
        btn.addEventListener("pointerup", () => {
          onFallbackTap?.(p);
        });
      }
    }
  }
}
