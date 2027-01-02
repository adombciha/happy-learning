/**
 * Meow Quest V1.3 — Tower of Hanoi Pure-Tap SVG Board (tower_hanoi_v1)
 *
 * Interaction:
 *   - Pure Tap-Source -> Tap-Target only (zero drag-only mechanics).
 *   - Whole-peg tap targets >= 180x240px for ADHD/motor accessibility.
 *   - Client-only deselect when tapping an already-selected source peg.
 *   - 3-stage causal revert visual highlight & persistent rule badges.
 */

import { t } from "../i18n.js";

function esc(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

const DISK_COLORS = {
  1: { fill: "#FF8C42", stroke: "#C95B16", label: "1" },
  2: { fill: "#4A90E2", stroke: "#265EA3", label: "2" },
  3: { fill: "#58B970", stroke: "#2F7D43", label: "3" },
  4: { fill: "#9B72CF", stroke: "#69419E", label: "4" },
};

export function renderHanoiBoardSvg(
  containerEl,
  {
    pegs = [[], [], []],
    diskCount = 2,
    goalPeg = 2,
    selectedPeg = null,
    milestoneThresholds = [],
    hintSpec = null,
    conflictTargets = [],
    revertContext = null, // { stage: 1|2|3, ruleId, fromPeg, toPeg, disk }
    disabled = false,
    onPegTap = null,
  } = {}
) {
  if (!containerEl) return;

  const conflictPegs = new Set();
  const conflictDisks = new Set(); // "peg:disk"
  const activeBadges = new Set();
  for (const t of conflictTargets || []) {
    if (!t || typeof t !== "object") continue;
    if (t.kind === "peg" && Number.isInteger(t.peg)) {
      conflictPegs.add(t.peg);
    } else if (t.kind === "disk" && Number.isInteger(t.peg) && Number.isInteger(t.disk)) {
      conflictDisks.add(`${t.peg}:${t.disk}`);
    } else if (t.kind === "badge" && t.rule_badge_id) {
      activeBadges.add(String(t.rule_badge_id));
    }
  }

  const hintFrom = hintSpec?.kind === "hanoi_move" ? Number(hintSpec.from_peg) : null;
  const hintTo = hintSpec?.kind === "hanoi_move" ? Number(hintSpec.to_peg) : null;
  const isGuided = hintSpec?.scaffold_level === "guided_step";

  const pegCenters = [130, 360, 590];
  const baseLineY = 224;
  const diskH = 30;
  const diskGap = 4;

  // Compute reached 4-disk goal_prefix milestones monotonically for visual display
  const goalStack = Array.isArray(pegs[goalPeg]) ? pegs[goalPeg] : [];
  const milestonesHtml =
    diskCount === 4 && Array.isArray(milestoneThresholds) && milestoneThresholds.length > 0
      ? `
      <div class="mq-hanoi-milestones" data-testid="hanoi-milestones">
        <span style="font-weight:800;font-size:0.85rem;color:var(--ink-muted);">${esc(t("encounter.rule_puzzle.hanoi.milestones_label"))}</span>
        ${milestoneThresholds
          .map((m, idx) => {
            const prefix = Array.isArray(m.disks) ? m.disks : [];
            const ok =
              prefix.length > 0 &&
              goalStack.length >= prefix.length &&
              prefix.every((d, i) => Number(goalStack[i]) === Number(d));
            return `
              <span class="mq-milestone-pill" data-reached="${ok ? "true" : "false"}">
                ${ok ? "✓" : `${idx + 1}`} ${esc(t("encounter.rule_puzzle.hanoi.milestone_prefix", { prefix: prefix.join(",") }))}
              </span>
            `;
          })
          .join("")}
      </div>
    `
      : "";

  const pegsSvg = [0, 1, 2]
    .map((pegIdx) => {
      const cx = pegCenters[pegIdx];
      const stack = Array.isArray(pegs[pegIdx]) ? pegs[pegIdx] : [];
      const isSelected = selectedPeg === pegIdx;
      const isGoal = pegIdx === goalPeg;
      const isHintSrc = hintFrom === pegIdx;
      const isHintDst = hintTo === pegIdx;
      const isConflict =
        conflictPegs.has(pegIdx) ||
        (revertContext && revertContext.stage >= 2 && revertContext.toPeg === pegIdx);

      let frameStroke = "#E3C9A2";
      let frameFill = "rgba(255, 253, 247, 0.85)";
      let strokeDash = "";
      if (isSelected) {
        frameStroke = "#4A90E2";
        frameFill = "rgba(213, 236, 255, 0.55)";
      } else if (isConflict) {
        frameStroke = "#F26C6C";
        frameFill = "rgba(255, 228, 225, 0.72)";
      } else if (isHintSrc || isHintDst) {
        frameStroke = isGuided ? "#C9981B" : "#4A90E2";
        frameFill = isGuided ? "rgba(255, 241, 184, 0.55)" : "rgba(235, 246, 255, 0.72)";
        if (!isGuided) strokeDash = 'stroke-dasharray="8 6"';
      }

      const disksSvg = stack
        .map((diskVal, stackIdx) => {
          const d = Number(diskVal);
          const isTop = stackIdx === stack.length - 1;
          const lift = isSelected && isTop ? 24 : 0;
          const w = 58 + d * 26;
          const x = cx - w / 2;
          const y = baseLineY - (stackIdx + 1) * (diskH + diskGap) + diskGap - lift;
          const palette = DISK_COLORS[d] || DISK_COLORS[1];
          const isConflictDisk = conflictDisks.has(`${pegIdx}:${d}`);
          const diskStroke = isConflictDisk ? "#C44A4A" : isSelected && isTop ? "#2C6CB5" : palette.stroke;
          return `
            <g class="mq-hanoi-disk ${isSelected && isTop ? "is-selected" : ""} ${
              isConflictDisk ? "is-conflict" : ""
            }" data-disk="${d}" data-peg="${pegIdx}">
              <rect
                x="${x}"
                y="${y}"
                width="${w}"
                height="${diskH}"
                rx="12"
                fill="${palette.fill}"
                stroke="${diskStroke}"
                stroke-width="${isSelected && isTop ? 4 : 3}"
              />
              <text
                x="${cx}"
                y="${y + diskH / 2 + 5}"
                text-anchor="middle"
                fill="#FFFFFF"
                font-size="15"
                font-weight="900"
                style="pointer-events:none;"
              >${esc(palette.label)}</text>
            </g>
          `;
        })
        .join("");

      // Stage 1-2 ghost disk preview on target peg during causal revert animation
      let ghostDiskSvg = "";
      if (revertContext && revertContext.toPeg === pegIdx && Number.isInteger(revertContext.disk)) {
        const gd = Number(revertContext.disk);
        const gw = 58 + gd * 26;
        const gx = cx - gw / 2;
        const gy = revertContext.stage === 1 ? 52 : revertContext.stage === 2 ? 78 : 112;
        const gp = DISK_COLORS[gd] || DISK_COLORS[1];
        const ghostOpacity = revertContext.stage === 3 ? "0.25" : "0.85";
        ghostDiskSvg = `
          <g class="mq-hanoi-ghost-disk" opacity="${ghostOpacity}">
            <rect
              x="${gx}"
              y="${gy}"
              width="${gw}"
              height="${diskH}"
              rx="12"
              fill="${gp.fill}"
              stroke="#C44A4A"
              stroke-width="4"
              stroke-dasharray="6 4"
            />
            <text x="${cx}" y="${gy + 20}" text-anchor="middle" fill="#FFFFFF" font-size="15" font-weight="900">${esc(gp.label)}</text>
          </g>
        `;
      }

      const goalFlagSvg = isGoal
        ? `
          <g transform="translate(${cx + 12}, 26)" data-goal-peg="true">
            <line x1="0" y1="0" x2="0" y2="34" stroke="#3B9150" stroke-width="3" />
            <polygon points="0,0 44,10 0,20" fill="#58B970" stroke="#3B9150" stroke-width="2" />
            <text x="14" y="14" fill="#FFFFFF" font-size="10" font-weight="900" text-anchor="middle">${esc(t("encounter.rule_puzzle.hanoi.goal_flag"))}</text>
          </g>
        `
        : "";
      const pegName = t(`encounter.rule_puzzle.hanoi.peg_names.${pegIdx}`);
      const goalSuffix = isGoal ? ` (${t("encounter.rule_puzzle.hanoi.goal_flag")})` : "";

      return `
        <g
          role="button"
          tabindex="${disabled ? "-1" : "0"}"
          class="mq-hanoi-peg-target"
          data-hanoi-peg="${pegIdx}"
          data-testid="hanoi-peg-${pegIdx}"
          data-selected="${isSelected ? "true" : "false"}"
          data-goal="${isGoal ? "true" : "false"}"
          data-hint="${isHintSrc ? "from" : isHintDst ? "to" : "none"}"
          aria-label="${esc(t("encounter.rule_puzzle.hanoi.peg_label", { name: pegName, goal: goalSuffix }))}"
          style="cursor:${disabled ? "not-allowed" : "pointer"};"
        >
          <!-- Whole-peg hit target >= 180x240px (210x244px) -->
          <rect
            x="${cx - 105}"
            y="8"
            width="210"
            height="244"
            rx="18"
            fill="${frameFill}"
            stroke="${frameStroke}"
            stroke-width="${isSelected || isConflict || isHintSrc || isHintDst ? 4 : 2}"
            ${strokeDash}
          />
          <!-- Wooden Base & Peg Pole -->
          <rect x="${cx - 84}" y="${baseLineY}" width="168" height="14" rx="7" fill="#D4B48C" stroke="#B59063" stroke-width="2" />
          <rect x="${cx - 9}" y="52" width="18" height="${baseLineY - 52}" rx="8" fill="#E3C9A2" stroke="#B59063" stroke-width="2" />
          ${goalFlagSvg}
          ${disksSvg}
          ${ghostDiskSvg}
          <text
            x="${cx}"
            y="246"
            text-anchor="middle"
            fill="#5D4A3A"
            font-size="13"
            font-weight="800"
            style="pointer-events:none;"
          >${esc(pegName)}${isGoal ? " ★" : ""}</text>
        </g>
      `;
    })
    .join("");

  let hintArcSvg = "";
  if (hintFrom !== null && hintTo !== null && pegCenters[hintFrom] && pegCenters[hintTo]) {
    const x1 = pegCenters[hintFrom];
    const x2 = pegCenters[hintTo];
    const mx = (x1 + x2) / 2;
    const strokeCol = isGuided ? "#C9981B" : "#4A90E2";
    hintArcSvg = `
      <g style="pointer-events:none;" data-testid="hanoi-hint-arc">
        <defs>
          <marker id="mq-hanoi-arrow" markerWidth="10" markerHeight="10" refX="7" refY="3" orient="auto">
            <path d="M0,0 L8,3 L0,6 Z" fill="${strokeCol}" />
          </marker>
        </defs>
        <path
          d="M ${x1} 42 Q ${mx} 8 ${x2} 42"
          fill="none"
          stroke="${strokeCol}"
          stroke-width="4"
          stroke-dasharray="${isGuided ? "" : "7 5"}"
          marker-end="url(#mq-hanoi-arrow)"
        />
      </g>
    `;
  }

  let revertArcSvg = "";
  if (
    revertContext &&
    revertContext.stage >= 2 &&
    Number.isInteger(revertContext.fromPeg) &&
    Number.isInteger(revertContext.toPeg)
  ) {
    const x1 = pegCenters[revertContext.fromPeg];
    const x2 = pegCenters[revertContext.toPeg];
    if (x1 && x2) {
      const mx = (x1 + x2) / 2;
      revertArcSvg = `
        <path
          d="M ${x1} 58 Q ${mx} 18 ${x2} 58"
          fill="none"
          stroke="#F26C6C"
          stroke-width="4"
          stroke-dasharray="6 4"
          style="pointer-events:none;"
        />
      `;
    }
  }

  const badgeBigActive =
    activeBadges.has("badge_big_on_small") || revertContext?.ruleId === "RULE_BIG_ON_SMALL";
  const badgeTopActive =
    activeBadges.has("badge_top_only") || revertContext?.ruleId === "RULE_TOP_ONLY";

  containerEl.innerHTML = `
    <div class="mq-hanoi-wrap" data-testid="hanoi-board">
      <div class="mq-hanoi-top-strip">
        ${milestonesHtml}
        <div class="mq-rule-badges" data-testid="hanoi-rule-badges">
          <span class="mq-rule-badge" data-badge-id="badge_big_on_small" data-active="${badgeBigActive ? "true" : "false"}">
            ${esc(t("encounter.rule_puzzle.hanoi.rule_big_on_small"))}
          </span>
          <span class="mq-rule-badge" data-badge-id="badge_top_only" data-active="${badgeTopActive ? "true" : "false"}">
            ${esc(t("encounter.rule_puzzle.hanoi.rule_top_only"))}
          </span>
        </div>
      </div>

      <svg
        class="mq-hanoi-svg"
        viewBox="0 0 720 260"
        width="720"
        height="260"
        role="group"
        aria-label="${esc(t("encounter.rule_puzzle.hanoi.board_label"))}"
      >
        ${pegsSvg}
        ${hintArcSvg}
        ${revertArcSvg}
      </svg>
    </div>
  `;

  if (!disabled && typeof onPegTap === "function") {
    containerEl.querySelectorAll("[data-hanoi-peg]").forEach((el) => {
      el.addEventListener("pointerup", () => {
        const pegIdx = Number(el.dataset.hanoiPeg);
        if (Number.isInteger(pegIdx)) {
          onPegTap(pegIdx);
        }
      });
      el.addEventListener("keydown", (e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          const pegIdx = Number(el.dataset.hanoiPeg);
          if (Number.isInteger(pegIdx)) {
            onPegTap(pegIdx);
          }
        }
      });
    });
  }
}
