/**
 * Meow Quest — Stateless Stage Map View
 */

import { DEFAULT_CHAPTER_TITLES } from "../chapter_defaults.js";
import { renderSecretBaseMiniPreview } from "../components/secret_base.js";
import { formatVerticalZhHtml } from "../components/story_panels.js";
import { formatNumber, getLanguageMeta, pickLocalized, t } from "../i18n.js";
import {
  bindDailyMissionsEvents,
  renderDailyMissionsBarHtml,
  renderRetroactiveStarToastHtml,
} from "./daily_missions_view.js";
import {
  bindGiftModalEvents,
  renderDailyGiftUnboxModalHtml,
} from "./gift_modal_view.js";

function esc(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function chapterOf(stg) {
  const explicit = Number(stg?.chapter);
  if (Number.isInteger(explicit) && explicit >= 1) return explicit;
  return Math.max(1, Math.ceil((Number(stg?.order) || 1) / 5));
}

function isCoreTrack(stg) {
  return !stg?.stage_track || stg.stage_track === "core";
}

export function renderStageMapView(mainEl, snapshot, handlers = {}) {
  if (!mainEl) return;

  const stages = [...(snapshot?.stageManifest?.stages || [])].sort((a, b) => a.order - b.order);
  const manifestChapters = Array.isArray(snapshot?.stageManifest?.chapters)
    ? [...snapshot.stageManifest.chapters].sort((a, b) => a.chapter_index - b.chapter_index)
    : [];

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
    for (const [idxStr, title] of Object.entries(DEFAULT_CHAPTER_TITLES)) {
      const i = Number(idxStr);
      chaptersByIdx.set(i, []);
      chapterMetaByIdx.set(i, {
        chapter_index: i,
        title_zh: title,
        title_ivs: title,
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

  let activeChapter = snapshot?.activeChapter ?? null;
  if (activeChapter === null) {
    const cpStage = snapshot?.checkpoint
      ? stages.find((s) => s.stage_id === snapshot.checkpoint.stage_id)
      : null;
    const coreStagesAll = stages.filter(isCoreTrack);
    const frontierCore = coreStagesAll.find((s) => {
      const st = s.progress?.status || "available";
      return st === "available" || st === "in_progress";
    });
    if (cpStage) {
      activeChapter = chapterOf(cpStage);
    } else if (frontierCore) {
      activeChapter = chapterOf(frontierCore);
    } else if (
      coreStagesAll.length > 0 &&
      coreStagesAll.every((s) => s.progress?.status === "cleared")
    ) {
      activeChapter = chapterOf(coreStagesAll[coreStagesAll.length - 1]);
    } else {
      activeChapter = sortedChapterIndices[0] || 1;
    }
  }

  const CHAPTERS_PER_PAGE = 10;
  const totalPages = Math.max(1, Math.ceil(sortedChapterIndices.length / CHAPTERS_PER_PAGE));
  const activePos = Math.max(0, sortedChapterIndices.indexOf(activeChapter));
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

  const visibleStages = chaptersByIdx.get(activeChapter) || [];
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

  const lockerUsed = Number(snapshot?.quota?.locker_visits_this_turn || 0) >= 1;
  const isTwilightOrGrace =
    snapshot?.quota?.ledger_status === "twilight" || snapshot?.quota?.ledger_status === "grace";
  const parkedStageId = snapshot?.checkpoint?.stage_id || null;

  const retroToastHtml = renderRetroactiveStarToastHtml(snapshot);
  const dailyMissionsHtml = renderDailyMissionsBarHtml(snapshot, stages, {
    isTwilightOrGrace,
    parkedStageId,
  });
  const giftModalHtml = renderDailyGiftUnboxModalHtml(snapshot);

  const worldManifest = snapshot?.worldManifest || {};
  const hqName =
    (worldManifest.hq_name_en ? pickLocalized(worldManifest, "hq_name") : null) ||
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
            const selected = activeChapter === ch;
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
              const showResumeBar = isParked && snapshot?.pendingResumeStageId === stg.stage_id;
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
      snapshot?.pendingOverwriteStage
        ? `
      <div class="mq-modal-backdrop" data-testid="checkpoint-overwrite-modal" role="dialog" aria-modal="true">
        <div class="mq-card mq-overwrite-modal">
          <div class="mq-pill" style="background:#FFF1B8;border-color:#C9981B;">${esc(t("stage_map.overwrite_modal.pill"))}</div>
          <h2 style="margin:0;">${esc(t("stage_map.overwrite_modal.title"))}</h2>
          <p style="margin:0;color:var(--ink-muted);font-weight:700;">
            ${esc(
              t("stage_map.overwrite_modal.desc", {
                title: pickLocalized(snapshot.pendingOverwriteStage, "title") || "",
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
      profile: snapshot?.activeProfile || {},
      worldManifest,
      secretBase: snapshot?.secretBase || { scene_bg_part_id: null, placed_items: [] },
      rewardDaysCompleted: snapshot?.rewardDaysCompleted || 0,
    });
  }

  bindDailyMissionsEvents(mainEl, stages, handlers);
  bindGiftModalEvents(mainEl, snapshot, handlers);

  mainEl.querySelector("#btn-open-locker")?.addEventListener("pointerup", () => {
    if (!lockerUsed) {
      handlers?.onOpenGearLocker?.();
    }
  });

  mainEl.querySelectorAll("[data-chapter-page]").forEach((pageBtn) => {
    pageBtn.addEventListener("pointerup", () => {
      const pIdx = Number(pageBtn.dataset.chapterPage);
      const pageFirstChapter = sortedChapterIndices[pIdx * CHAPTERS_PER_PAGE];
      if (pageFirstChapter !== undefined && pageFirstChapter !== activeChapter) {
        handlers?.onSelectChapter?.(pageFirstChapter);
      }
    });
  });

  mainEl.querySelectorAll("[data-chapter-tab]").forEach((tabBtn) => {
    tabBtn.addEventListener("pointerup", () => {
      const nextCh = Number(tabBtn.dataset.chapterTab);
      if (chaptersByIdx.has(nextCh) && nextCh !== activeChapter) {
        handlers?.onSelectChapter?.(nextCh);
      }
    });
  });

  mainEl.querySelectorAll("[data-start-stage]").forEach((btn) => {
    btn.addEventListener("pointerup", () => {
      const stgId = btn.dataset.startStage;
      const stage = visibleStages.find((s) => s.stage_id === stgId);
      if (!stage) return;
      handlers?.onRequestStageStart?.(stage);
    });
  });

  mainEl.querySelectorAll("[data-resume-continue]").forEach((btn) => {
    btn.addEventListener("pointerup", () => {
      const stgId = btn.dataset.resumeContinue;
      if (stgId) {
        handlers?.onSelectResumeChoice?.(stgId, true);
      }
    });
  });

  mainEl.querySelectorAll("[data-resume-restart]").forEach((btn) => {
    btn.addEventListener("pointerup", () => {
      if (isTwilightOrGrace) return;
      const stgId = btn.dataset.resumeRestart;
      if (stgId) {
        handlers?.onSelectResumeChoice?.(stgId, false);
      }
    });
  });

  mainEl.querySelector("#btn-cancel-overwrite")?.addEventListener("pointerup", () => {
    handlers?.onCancelOverwrite?.();
  });

  mainEl.querySelector("#btn-confirm-overwrite")?.addEventListener("pointerup", () => {
    handlers?.onConfirmOverwrite?.();
  });
}
