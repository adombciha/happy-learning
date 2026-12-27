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
        ${
          isGrace
            ? "太陽公公要下山了！先把這一題完成就可以好好休息喔！"
            : "喵喵樹屋黃昏時間到了！先把目前的關卡完成，準備換手休息。"
        }
      </span>
      <span class="mq-pill">本輪剩餘 ${esc(formatSec(quota.turn_remaining_sec))}</span>
    </div>
  `;
}

export function renderNudgeBubble(containerEl, { visible = false, onAcceptNudge = null } = {}) {
  if (!containerEl) return;
  if (!visible) {
    containerEl.innerHTML = "";
    return;
  }
  containerEl.innerHTML = `
    <div class="mq-nudge-bubble" data-testid="nudge-bubble">
      <div>
        <div style="font-weight:900;font-size:1.1rem;">Ready, Captain?</div>
        <div style="font-weight:700;color:var(--ink-muted);">隊長，再聽一次題目嗎？</div>
      </div>
      <button type="button" id="btn-nudge-replay" class="mq-btn mq-btn-gold">
        再聽一次！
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

  if (subPhase === "TURN_COOLDOWN") {
    containerEl.innerHTML = `
      <section class="mq-card mq-locked-screen" data-testid="locked-turn-cooldown">
        <div class="mq-pill">換手休息時間</div>
        <h1 style="margin:0;">${esc(profile.display_name || "隊長")} 這輪任務完成囉！</h1>
        <p style="margin:0;font-size:1.15rem;color:var(--ink-muted);">
          請讓眼睛休息一下（冷卻剩餘 ${esc(formatSec(restRemainingSec))}），現在換另一位兄弟上場救援吧！
        </p>
        <button type="button" id="btn-handoff-sibling" class="mq-btn mq-btn-primary" data-testid="btn-handoff-sibling">
          換兄弟登入接手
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
        <div class="mq-pill">護眼短休時間</div>
        <h1 style="margin:0;">起來伸展一下、看看遠方吧！</h1>
        <div style="font-size:2.4rem;font-weight:900;color:var(--accent-blue-dark);" data-testid="single-rest-timer">
          ${esc(formatSec(restRemainingSec))}
        </div>
        <p style="margin:0;color:var(--ink-muted);font-weight:700;">
          ${canResume ? "護眼時間到了，可以繼續冒險囉！" : "休息 3 分鐘後就能繼續玩喔！"}
        </p>
        <div class="mq-row" style="justify-content:center;">
          <button
            type="button"
            id="btn-resume-rest"
            class="mq-btn mq-btn-green"
            data-testid="btn-resume-rest"
            ${canResume ? "" : "disabled"}
          >
            繼續救援冒險
          </button>
          <button type="button" id="btn-back-login" class="mq-btn mq-btn-secondary">
            回登入畫面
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
      <div class="mq-pill">晚安！今日救援配額圓滿達成</div>
      <h1 style="margin:0;">${esc(profile.display_name || "隊長")} 今天超棒！</h1>
      <p style="margin:0;font-size:1.15rem;color:var(--ink-muted);">
        喵喵樹屋基地已經熄燈休息囉，我們明天再一起出動！
      </p>
      <button type="button" id="btn-daily-switch" class="mq-btn mq-btn-secondary" data-testid="btn-daily-switch">
        切換另一位隊員
      </button>
    </section>
  `;
  containerEl.querySelector("#btn-daily-switch")?.addEventListener("pointerup", () => {
    onSwitchSibling?.();
  });
}
