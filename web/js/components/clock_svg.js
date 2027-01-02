/**
 * Meow Quest V1.1 — Interactive Analog Clock SVG (S16-S17, S19, S20)
 *
 * Two-Lock Pedagogy:
 *   - Lock 1: Short orange hour hand (clock-hour-hand) emphasized while !lock1Passed.
 *   - Lock 2: Long blue minute hand (clock-minute-hand) emphasized once lock1Passed,
 *             plus elapsed sweep arc (clock-elapsed-arc) when elapsedMinutes > 0.
 *   - L2 / guided / demo: outer 5-minute helper labels (05, 10, ..., 55, 00).
 */

import { t } from "../i18n.js";

function esc(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function polarToCartesian(cx, cy, r, degClockwiseFromTop) {
  const rad = ((degClockwiseFromTop - 90) * Math.PI) / 180;
  return {
    x: cx + r * Math.cos(rad),
    y: cy + r * Math.sin(rad),
  };
}

export function renderClockSvg(
  containerEl,
  {
    hour = 12,
    minute = 0,
    elapsedMinutes = 0,
    lock1Passed = false,
    scaffoldLevel = "L0",
    closureSpec = null,
    handDemoActive = false,
  } = {}
) {
  if (!containerEl) return;

  const cx = 160;
  const cy = 160;
  const dialR = 114;

  const hNorm = ((Number(hour) || 12) % 12) || 12;
  const mNorm = Math.max(0, Math.min(59, Number(minute) || 0));
  const elapsed = Math.max(0, Number(elapsedMinutes) || 0);

  const hourAngle = ((hNorm % 12) + mNorm / 60) * 30;
  const minuteAngle = mNorm * 6;
  const showMinuteHelpers =
    scaffoldLevel === "L2" ||
    scaffoldLevel === "guided_completion" ||
    Boolean(closureSpec) ||
    handDemoActive;

  // 60 tick marks
  let ticksHtml = "";
  for (let i = 0; i < 60; i += 1) {
    const deg = i * 6;
    const isFive = i % 5 === 0;
    const p1 = polarToCartesian(cx, cy, isFive ? dialR - 14 : dialR - 7, deg);
    const p2 = polarToCartesian(cx, cy, dialR - 2, deg);
    ticksHtml += `<line x1="${p1.x.toFixed(1)}" y1="${p1.y.toFixed(1)}" x2="${p2.x.toFixed(1)}" y2="${p2.y.toFixed(1)}" stroke="${isFive ? "#3A2C22" : "#B8A084"}" stroke-width="${isFive ? 3 : 1.5}" stroke-linecap="round" />`;
  }

  // 1-12 hour numerals + optional 5-minute outer helper numbers
  let numeralsHtml = "";
  let helperNumsHtml = "";
  for (let n = 1; n <= 12; n += 1) {
    const deg = n * 30;
    const pos = polarToCartesian(cx, cy, dialR - 30, deg);
    numeralsHtml += `<text x="${pos.x.toFixed(1)}" y="${(pos.y + 6).toFixed(1)}" text-anchor="middle" font-size="18" font-weight="900" fill="#3A2C22">${n}</text>`;

    if (showMinuteHelpers) {
      const mVal = (n * 5) % 60;
      const mLabel = String(mVal).padStart(2, "0");
      const hPos = polarToCartesian(cx, cy, dialR + 22, deg);
      helperNumsHtml += `<text x="${hPos.x.toFixed(1)}" y="${(hPos.y + 5).toFixed(1)}" text-anchor="middle" font-size="13" font-weight="800" fill="#2C6CB5">${mLabel}</text>`;
    }
  }

  // Elapsed arc, ghost minute hand, & cross-hour target ghost hour hand
  let elapsedHtml = "";
  const crossesHour = elapsed > 0 && mNorm + elapsed >= 60;
  if (elapsed > 0 && (lock1Passed || showMinuteHelpers)) {
    const sweepDeg = Math.min(359.5, elapsed * 6);
    const endAngle = minuteAngle + sweepDeg;
    const arcR = dialR - 10;
    const pStart = polarToCartesian(cx, cy, arcR, minuteAngle);
    const pEnd = polarToCartesian(cx, cy, arcR, endAngle);
    const largeArc = sweepDeg > 180 ? 1 : 0;

    let crossHourHandHtml = "";
    if (crossesHour) {
      const targetHourAngle = ((hNorm % 12) + (mNorm + elapsed) / 60) * 30;
      crossHourHandHtml = `
        <line
          data-testid="clock-hour-cross-hint"
          x1="${cx}"
          y1="${cy}"
          x2="${cx}"
          y2="${cy - 68}"
          stroke="#FF8C42"
          stroke-width="6"
          stroke-dasharray="5 4"
          stroke-linecap="round"
          opacity="0.82"
          transform="rotate(${targetHourAngle.toFixed(1)} ${cx} ${cy})"
        />
      `;
    }

    elapsedHtml = `
      <g>
        <path
          d="M ${cx} ${cy} L ${pStart.x.toFixed(1)} ${pStart.y.toFixed(1)} A ${arcR} ${arcR} 0 ${largeArc} 1 ${pEnd.x.toFixed(1)} ${pEnd.y.toFixed(1)} Z"
          fill="rgba(74, 144, 226, 0.14)"
        />
        <path
          data-testid="clock-elapsed-arc"
          d="M ${pStart.x.toFixed(1)} ${pStart.y.toFixed(1)} A ${arcR} ${arcR} 0 ${largeArc} 1 ${pEnd.x.toFixed(1)} ${pEnd.y.toFixed(1)}"
          fill="none"
          stroke="#4A90E2"
          stroke-width="6"
          stroke-dasharray="7 5"
          stroke-linecap="round"
        />
        ${crossHourHandHtml}
        <line
          x1="${cx}"
          y1="${cy}"
          x2="${cx}"
          y2="${cy - 100}"
          stroke="#4A90E2"
          stroke-width="4"
          stroke-dasharray="5 4"
          stroke-linecap="round"
          opacity="0.7"
          transform="rotate(${endAngle.toFixed(1)} ${cx} ${cy})"
        />
      </g>
    `;
  }

  const hourFocusRing = !lock1Passed
    ? `<circle cx="${cx}" cy="${cy}" r="72" fill="none" stroke="rgba(255, 140, 66, 0.35)" stroke-width="6" stroke-dasharray="6 4" />`
    : "";
  const minuteFocusRing = lock1Passed
    ? `<circle cx="${cx}" cy="${cy}" r="106" fill="none" stroke="rgba(74, 144, 226, 0.28)" stroke-width="5" stroke-dasharray="6 4" />`
    : "";

  const caption = !lock1Passed
    ? t("encounter.math_helpers.clock_lock1_caption")
    : elapsed > 0
    ? crossesHour
      ? t("encounter.math_helpers.clock_elapsed_cross_caption", { mins: elapsed })
      : t("encounter.math_helpers.clock_elapsed_caption", { mins: elapsed })
    : t("encounter.math_helpers.clock_lock2_caption");

  containerEl.innerHTML = `
    <div
      class="mq-visual-board"
      data-testid="clock-board"
      data-hour="${hNorm}"
      data-minute="${mNorm}"
      data-elapsed="${elapsed}"
      data-lock1-passed="${lock1Passed ? "true" : "false"}"
      data-scaffold="${esc(scaffoldLevel)}"
    >
      <svg
        data-testid="clock-svg"
        viewBox="0 0 320 320"
        width="280"
        height="280"
        style="max-width:100%;height:auto;"
        role="img"
        aria-label="${esc(t("encounter.math_helpers.clock_aria", { hour: hNorm, minute: String(mNorm).padStart(2, "0") }))}"
      >
        <!-- Outer bezel -->
        <circle cx="${cx}" cy="${cy}" r="${dialR + 6}" fill="#E3C9A2" stroke="#C7A472" stroke-width="4" />
        <circle cx="${cx}" cy="${cy}" r="${dialR}" fill="#FFFDF7" stroke="#C7A472" stroke-width="3" />

        ${ticksHtml}
        ${numeralsHtml}
        ${helperNumsHtml}
        ${hourFocusRing}
        ${minuteFocusRing}
        ${elapsedHtml}

        <!-- Short Hour Hand (Orange, 68px) -->
        <line
          data-testid="clock-hour-hand"
          x1="${cx}"
          y1="${cy}"
          x2="${cx}"
          y2="${cy - 68}"
          stroke="#FF8C42"
          stroke-width="9"
          stroke-linecap="round"
          opacity="${lock1Passed ? "0.75" : "1"}"
          transform="rotate(${hourAngle.toFixed(1)} ${cx} ${cy})"
        />

        <!-- Long Minute Hand (Blue, 102px) -->
        <line
          data-testid="clock-minute-hand"
          x1="${cx}"
          y1="${cy}"
          x2="${cx}"
          y2="${cy - 102}"
          stroke="#4A90E2"
          stroke-width="6"
          stroke-linecap="round"
          opacity="${lock1Passed ? "1" : "0.45"}"
          transform="rotate(${minuteAngle.toFixed(1)} ${cx} ${cy})"
        />

        <!-- Center cap -->
        <circle cx="${cx}" cy="${cy}" r="9" fill="#3A2C22" stroke="#FFFDF7" stroke-width="3" />
      </svg>
      <div style="font-weight:800;color:var(--ink-muted);font-size:0.98rem;">
        ${esc(caption)}
      </div>
    </div>
  `;
}
