/**
 * Meow Quest V1 — Twilight, Grace, Gentle Story Nudge & Lock Overlays
 *
 * Covers:
 *   - TWILIGHT_BANNER (no new stage opening; finish current turn)
 *   - GRACE_FINAL_ITEM (<= 90s grace to finish current question)
 *   - Gentle story nudge bubble ("Ready, Captain?" / 「隊長，再聽一次題目嗎？」)
 *   - TURN_COOLDOWN (600s -> return to LOGIN for sibling handoff)
 *   - SINGLE_REST (180s eye-rest countdown -> resume)
 *   - DAILY_LOCKED (goodnight screen until tomorrow)
 */

import { getLanguageMeta, t } from "../i18n.js";

function esc(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function formatSec(sec) {
  const s = Math.max(0, Math.floor(Number(sec) || 0));
  const m = Math.floor(s / 60);
  const rem = s % 60;
  return `${m}:${String(rem).padStart(2, "0")}`;
}

export function renderQuotaBanner(containerEl, { quotaBanner = null, quota = {} } = {}) {
  if (!containerEl) return;
  if (!quotaBanner) {
    containerEl.innerHTML = "";
    return;
  }

  const isGrace = quotaBanner === "GRACE_FINAL_ITEM";
  containerEl.innerHTML = `
    <div class="mq-twilight-banner" data-testid="${isGrace ? "grace-banner" : "twilight-banner"}">
      <span>
        ${esc(isGrace ? t("rest_lock.grace_banner") : t("rest_lock.twilight_banner"))}
      </span>
      <span class="mq-pill">${esc(t("rest_lock.remaining_turn", { time: formatSec(quota.turn_remaining_sec) }))}</span>
    </div>
  `;
}

export function renderNudgeBubble(containerEl, { visible = false, onAcceptNudge = null } = {}) {
  if (!containerEl) return;
  if (!visible) {
    containerEl.innerHTML = "";
    return;
  }
  const showEnSubtitle = Boolean(getLanguageMeta().show_en_subtitle);
  const hideZhHints = Boolean(getLanguageMeta().hide_zh_hints);
  const titleText = t("rest_lock.nudge_title");
  const subtitleText = t("rest_lock.nudge_subtitle");
  containerEl.innerHTML = `
    <div class="mq-nudge-bubble" data-testid="nudge-bubble">
      <div>
        ${
          hideZhHints || showEnSubtitle
            ? `<div style="font-weight:900;font-size:1.1rem;">${esc(titleText)}</div>`
            : ""
        }
        <div style="font-weight:700;color:var(--ink-muted);">${esc(subtitleText)}</div>
      </div>
      <button type="button" id="btn-nudge-replay" class="mq-btn mq-btn-gold">
        ${esc(t("rest_lock.nudge_btn"))}
      </button>
    </div>
  `;
  containerEl.querySelector("#btn-nudge-replay")?.addEventListener("pointerup", () => {
    onAcceptNudge?.();
  });
}

export function renderLockedOverlay(
  containerEl,
  {
    subPhase = "DAILY_LOCKED", // "TURN_COOLDOWN" | "SINGLE_REST" | "DAILY_LOCKED"
    restRemainingSec = 0,
    profile = {},
    onSwitchSibling = null,
    onResumeAfterRest = null,
  } = {}
) {
  if (!containerEl) return;
  const name = profile.display_name || t("common.default_captain_label");

  if (subPhase === "TURN_COOLDOWN") {
    containerEl.innerHTML = `
      <section class="mq-card mq-locked-screen" data-testid="locked-turn-cooldown">
        <div class="mq-pill">${esc(t("rest_lock.cooldown.pill"))}</div>
        <h1 style="margin:0;">${esc(t("rest_lock.cooldown.title", { name }))}</h1>
        <p style="margin:0;font-size:1.15rem;color:var(--ink-muted);">
          ${esc(t("rest_lock.cooldown.body", { time: formatSec(restRemainingSec) }))}
        </p>
        <button type="button" id="btn-handoff-sibling" class="mq-btn mq-btn-primary" data-testid="btn-handoff-sibling">
          ${esc(t("rest_lock.cooldown.btn"))}
        </button>
      </section>
    `;
    containerEl.querySelector("#btn-handoff-sibling")?.addEventListener("pointerup", () => {
      onSwitchSibling?.();
    });
    return;
  }

  if (subPhase === "SINGLE_REST") {
    const canResume = Number(restRemainingSec) <= 0;
    containerEl.innerHTML = `
      <section class="mq-card mq-locked-screen" data-testid="locked-single-rest">
        <div class="mq-pill">${esc(t("rest_lock.single_rest.pill"))}</div>
        <h1 style="margin:0;">${esc(t("rest_lock.single_rest.title"))}</h1>
        <div style="font-size:2.4rem;font-weight:900;color:var(--accent-blue-dark);" data-testid="single-rest-timer">
          ${esc(formatSec(restRemainingSec))}
        </div>
        <p style="margin:0;color:var(--ink-muted);font-weight:700;">
          ${esc(canResume ? t("rest_lock.single_rest.ready_msg") : t("rest_lock.single_rest.wait_msg"))}
        </p>
        <div class="mq-row" style="justify-content:center;">
          <button
            type="button"
            id="btn-resume-rest"
            class="mq-btn mq-btn-green"
            data-testid="btn-resume-rest"
            ${canResume ? "" : "disabled"}
          >
            ${esc(t("rest_lock.single_rest.resume_btn"))}
          </button>
          <button type="button" id="btn-back-login" class="mq-btn mq-btn-secondary">
            ${esc(t("rest_lock.single_rest.back_login_btn"))}
          </button>
        </div>
      </section>
    `;
    containerEl.querySelector("#btn-resume-rest")?.addEventListener("pointerup", () => {
      if (canResume) onResumeAfterRest?.();
    });
    containerEl.querySelector("#btn-back-login")?.addEventListener("pointerup", () => {
      onSwitchSibling?.();
    });
    return;
  }

  containerEl.innerHTML = `
    <section class="mq-card mq-locked-screen" data-testid="locked-daily">
      <div class="mq-pill">${esc(t("rest_lock.daily_locked.pill"))}</div>
      <h1 style="margin:0;">${esc(t("rest_lock.daily_locked.title", { name }))}</h1>
      <p style="margin:0;font-size:1.15rem;color:var(--ink-muted);">
        ${esc(t("rest_lock.daily_locked.body"))}
      </p>
      <button type="button" id="btn-daily-switch" class="mq-btn mq-btn-secondary" data-testid="btn-daily-switch">
        ${esc(t("rest_lock.daily_locked.switch_btn"))}
      </button>
    </section>
  `;
  containerEl.querySelector("#btn-daily-switch")?.addEventListener("pointerup", () => {
    onSwitchSibling?.();
  });
}
