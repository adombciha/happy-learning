/**
 * Meow Quest — Stateless Daily Missions Bar & Retroactive Star Toast View
 */

import { formatNumber, getLanguageMeta, pickLocalized, t } from "../i18n.js";

function esc(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

export function renderRetroactiveStarToastHtml(snapshot) {
  const retro = snapshot?.retroactiveStarParts;
  if (!Array.isArray(retro) || retro.length === 0) {
    return "";
  }
  const langMeta = getLanguageMeta();
  const catalog = snapshot?.worldManifest?.avatar_parts || {};
  const names = retro
    .map((pid) => (catalog[pid] ? pickLocalized(catalog[pid], "name") : pid))
    .slice(0, 4)
    .join(langMeta.hide_zh_hints ? ", " : "、");
  const extraCount =
    retro.length > 4
      ? t("stage_map.daily_missions.retro_extra", {
          count: formatNumber(retro.length - 4),
        })
      : "";
  return `
    <div class="mq-retro-toast" data-testid="retroactive-star-toast" role="status">
      <div class="mq-row" style="gap:12px;">
        <span class="mq-pill" style="background:#FFF1B8;border-color:#C9981B;">${esc(t("stage_map.daily_missions.retro_badge"))}</span>
        <span style="font-weight:800;">
          ${esc(
            t("stage_map.daily_missions.retro_toast", {
              stars: formatNumber(snapshot?.totalStars || 0),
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

export function renderDailyMissionsBarHtml(
  snapshot,
  stages,
  { isTwilightOrGrace = false, parkedStageId = null } = {}
) {
  const snap = snapshot?.dailyMissions;
  if (!snap || !Array.isArray(snap.missions)) {
    return "";
  }
  const langMeta = getLanguageMeta();
  const giftCount = Number(snapshot?.unclaimedGiftCount || 0);
  const completedCount = Number(snap.completed_count || 0);
  const missionsCopy = snapshot?.worldManifest?.rewards_copy?.missions || {};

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
        const targetStg = (stages || []).find((s) => s.stage_id === targetSid);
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
          <span class="mq-pill">${esc(t("stage_map.daily_missions.days_pill", { days: formatNumber(Math.max(0, Number(snapshot?.rewardDaysCompleted) || 0)) }))}</span>
          <span class="mq-pill">${esc(t("stage_map.daily_missions.stars_pill", { stars: formatNumber(Math.max(0, Number(snapshot?.totalStars) || 0)) }))}</span>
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

export function bindDailyMissionsEvents(mainEl, stages, handlers) {
  if (!mainEl) return;
  mainEl.querySelector("#btn-dismiss-retro-toast")?.addEventListener("pointerup", () => {
    handlers?.onDismissRetroToast?.();
  });

  mainEl.querySelector("#btn-open-daily-gift")?.addEventListener("pointerup", () => {
    handlers?.onOpenDailyGift?.();
  });

  mainEl.querySelector("#btn-mission-helper")?.addEventListener("pointerup", () => {
    const targetStageId = mainEl.querySelector("#btn-mission-helper")?.dataset.targetStage;
    handlers?.onStartMissionHelper?.(targetStageId, stages);
  });
}
