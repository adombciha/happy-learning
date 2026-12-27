/**
 * Meow Quest V1 — Aligned Comparison Bar SVG (S4 bar_compare_v1)
 */

function esc(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

export function renderBarCompareSvg(
  containerEl,
  {
    visualGroups = [],
    scaffoldLevel = "L0",
    closureSpec = null,
    handDemoActive = false,
  } = {}
) {
  if (!containerEl) return;

  const a = Math.max(1, Number(visualGroups?.[0] ?? 10));
  const b = Math.max(1, Number(visualGroups?.[1] ?? 6));
  const maxVal = Math.max(a, b, 1);
  const maxBarPx = 380;
  const wA = Math.round((a / maxVal) * maxBarPx);
  const wB = Math.round((b / maxVal) * maxBarPx);
  const minW = Math.min(wA, wB);
  const diffW = Math.abs(wA - wB);
  const isL2 = scaffoldLevel === "L2" || scaffoldLevel === "guided_completion" || Boolean(closureSpec) || handDemoActive;

  containerEl.innerHTML = `
    <div class="mq-visual-board" data-testid="bar-compare-board" data-scaffold="${esc(scaffoldLevel)}">
      <svg viewBox="0 0 520 144" width="100%" style="max-width:540px;" role="img" aria-label="對齊比較條狀圖 ${a} 與 ${b}">
        <!-- Top bar -->
        <text x="16" y="42" font-size="18" font-weight="800" fill="#3A2C22">${a}</text>
        <rect x="64" y="20" width="${wA}" height="34" rx="10" fill="#FF8C42" stroke="#D96922" stroke-width="3" />

        <!-- Bottom bar -->
        <text x="16" y="96" font-size="18" font-weight="800" fill="#3A2C22">${b}</text>
        <rect x="64" y="74" width="${wB}" height="34" rx="10" fill="#4A90E2" stroke="#2C6CB5" stroke-width="3" />

        <!-- Alignment dashed divider & difference highlight -->
        <line x1="${64 + minW}" y1="12" x2="${64 + minW}" y2="122" stroke="#C9981B" stroke-width="3" stroke-dasharray="6 4" />
        ${
          isL2 && diffW > 4
            ? `
          <rect
            x="${64 + minW}"
            y="14"
            width="${diffW}"
            height="102"
            rx="8"
            fill="rgba(247, 201, 72, 0.25)"
            stroke="#C9981B"
            stroke-width="3"
            stroke-dasharray="6 4"
          />
          <text x="${64 + minW + diffW / 2}" y="134" text-anchor="middle" font-size="15" font-weight="800" fill="#C9981B">
            多出 / 相差這一段！
          </text>
        `
            : ""
        }
      </svg>
      <div style="font-weight:800;color:var(--ink-muted);font-size:0.98rem;">
        ${isL2 ? "比一比虛線右邊相差的長度，用大數減小數！" : "把兩條排齊，比比看相差多少"}
      </div>
    </div>
  `;
}
