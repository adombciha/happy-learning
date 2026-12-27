/**
 * Meow Quest V1 — Moss Eco-Recycling Micro-Comic (micro_comic_v1)
 */

function esc(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function worldImg(path, sha8) {
  const clean = String(path || "").replace(/^\/+/, "");
  return `/world-assets/${clean}${sha8 ? `?v=${encodeURIComponent(sha8)}` : ""}`;
}

export function renderEcoComic(
  containerEl,
  {
    variant = {},
    worldManifest = {},
    subtitleLit = false,
    closureMessage = null,
    inputsDisabled = false,
    onSelectOption = null,
    onReplayCue = null,
  } = {}
) {
  if (!containerEl) return;

  const payload = variant.payload || {};
  const questionCue = payload.question_cue || {};
  const qEn = questionCue.transcript?.en || "Where should this bottle go?";
  const qZh = questionCue.transcript?.zh_tw?.ivs || questionCue.transcript?.zh_tw?.plain || "環保分類選哪一個？";
  const options = payload.options || [];
  const sha8 = worldManifest.world_assets_sha8 || "";
  const isDisabled = Boolean(inputsDisabled);

  containerEl.innerHTML = `
    <section class="mq-card mq-lock-section" data-testid="eco-comic">
      <div class="mq-row" style="justify-content:space-between;">
        <span class="mq-pill" style="background:#DDF5E4;border-color:#3B9150;">環保綠貓 · 小小回收行動</span>
        <button type="button" id="btn-eco-replay" class="mq-btn mq-btn-secondary" style="padding:8px 16px;font-size:0.95rem;">
          再聽題目 (Space)
        </button>
      </div>

      ${
        closureMessage
          ? `<div class="mq-closure-banner" data-testid="eco-closure-banner">${esc(closureMessage)}</div>`
          : ""
      }

      <div style="display:flex;align-items:center;justify-content:center;gap:18px;padding:10px;">
        <div
          class="zh-vertical ${subtitleLit ? "zh-subtitle-lit" : "zh-subtitle-dim"}"
          style="font-size:1.6rem;min-height:130px;padding:8px 12px;background:#F2FBF5;border-radius:14px;border:2px solid #58B970;"
        >
          ${esc(qZh)}
        </div>
        <div style="font-size:1.25rem;font-weight:800;color:var(--accent-green-dark);">
          ${esc(qEn)}
        </div>
      </div>

      <div class="mq-lock-options">
        ${options
          .map((opt, idx) => {
            const iconPath = opt.icon_item_id ? `items/${opt.icon_item_id}.svg` : "characters/eco_green.svg";
            return `
            <button
              type="button"
              class="mq-btn mq-btn-green mq-option-btn"
              data-eco-option="${esc(opt.option_id)}"
              data-opt-idx="${idx}"
              data-testid="eco-opt-${esc(opt.option_id)}"
              ${isDisabled ? 'disabled aria-disabled="true"' : ""}
            >
              <img src="${esc(worldImg(iconPath, sha8))}" alt="" width="36" height="36" />
              <span>${esc(opt.label_zh || opt.label_en || opt.option_id)}</span>
              <span style="font-size:0.8rem;opacity:0.9;">[${idx + 1}]</span>
            </button>
          `;
          })
          .join("")}
      </div>
    </section>
  `;

  containerEl.querySelector("#btn-eco-replay")?.addEventListener("pointerup", () => {
    onReplayCue?.(questionCue);
  });

  if (!isDisabled) {
    containerEl.querySelectorAll("[data-eco-option]").forEach((btn) => {
      btn.addEventListener("pointerup", () => {
        onSelectOption?.(btn.dataset.ecoOption, Number(btn.dataset.optIdx));
      });
    });
  }
}
