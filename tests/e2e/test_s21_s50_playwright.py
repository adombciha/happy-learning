"""Milestone 3 E2E Playwright Suite for Chapters 5-10 (S21-S50), 10-Chapter Nav & Parent UI.

Covers both Chromium and WebKit with isolated Uvicorn + temp SQLite DBs:
  - 10-chapter stage map pagination (5x2 desktop grid for chapter-tab-1..chapter-tab-10,
    zero horizontal overflow, strictly 5 stage cards in a single 5-column desktop row)
  - S1-S20 learning.db backward compatibility (S20 cleared -> twin_a lands on Ch5, S21 unlocked)
  - Vertical BpmfIVS zhuyin bounding-box non-clipping checks across Chapters 5-10
  - Chapter 5 (S21-S25): 3-digit place_value_blocks_svg.js (hundred-flat, carry-bundle-10,
    borrow-break-ten, borrow-break-hundred), water comic, S25 boss_leak_bot
  - Chapter 6 (S26-S30): coin_purse_svg.js (coin-make10-hint, coin-change-hint), honesty comic,
    S30 boss_coin_greed_mech
  - Chapter 7 (S31-S35): ruler_measure_svg.js (0-aligned add, ruler-non0-start, ruler-diff-hint,
    ruler-meter-hint), teamwork comic, S35 boss_stretch_mech
  - Chapter 8 (S36-S40): group_array_svg.js (group_array_missing_v1 mul-missing-hint,
    group_array_2step_v1 mul-2step-add & mul-2step-sub), emotion comic, S40 boss_spiral_storm_mech
  - Chapter 9 (S41-S45): clock_svg.js cross-hour (clock-hour-cross-hint) & group_basket_rem_v1
    (div-remainder-tray, div-basket-items), cybersafety comic, S45 boss_screen_static_mech
  - Chapter 10 (S46-S50): fraction_pie_svg.js (fraction_pie_v1, fraction_bar_v1, fraction-part,
    fraction-l2-hint, hideCountPill, two-lock strict gating), respect comic,
    S50 4-shield boss_prism_guardian_mech + 6-piece legendary prism paper-doll unlock
  - /parent/status 10-chapter diagnostics (parent-chapter-tab-1..10) & zero 404 assets
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import socket
import sqlite3
import subprocess
import sys
import time
from collections import deque
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any, cast
from urllib.request import urlopen

import jsonschema
import pytest
from playwright.sync_api import expect, sync_playwright

REPO_ROOT = Path(__file__).resolve().parents[2]
CURRICULUM_GRAPH_PATH = REPO_ROOT / "content_packs" / "v1.2.0" / "curriculum_graph.json"


def _load_chapter_stage_ids() -> dict[int, tuple[str, ...]]:
    graph = json.loads(CURRICULUM_GRAPH_PATH.read_text(encoding="utf-8"))
    by_ch: dict[int, list[str]] = {ch: [] for ch in range(1, 11)}
    for stg in sorted(graph["stages"], key=lambda s: int(s["order"])):
        ch = int(stg.get("chapter") or ((int(stg["order"]) - 1) // 5 + 1))
        by_ch[ch].append(str(stg["stage_id"]))
    return {ch: tuple(ids) for ch, ids in by_ch.items()}


CHAPTER_STAGE_IDS: dict[int, tuple[str, ...]] = _load_chapter_stage_ids()
S1_TO_S20_IDS: tuple[str, ...] = tuple(
    sid for ch in range(1, 5) for sid in CHAPTER_STAGE_IDS[ch]
)

S50_LEGENDARY_PARTS: tuple[str, ...] = (
    "hat_legend_prism",
    "goggles_legend_prism",
    "vest_legend_prism",
    "cape_legend_prism",
    "badge_legend_prism",
    "frame_legend_prism",
)


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _ensure_v120_pack() -> Path:
    """Return existing v1.2.0 pack path without modifying active_pack.json or v1.2.0/."""
    v120_dir = REPO_ROOT / "content_packs" / "v1.2.0"
    if (v120_dir / "manifest.json").is_file():
        return v120_dir

    active_pack = REPO_ROOT / "content_packs" / "active_pack.json"
    prev_active = active_pack.read_text(encoding="utf-8") if active_pack.is_file() else None
    try:
        subprocess.run(
            [sys.executable, "-m", "tools.generate_placeholder_assets"],
            cwd=str(REPO_ROOT),
            check=True,
        )
        subprocess.run(
            [sys.executable, "-m", "tools.build_pack", "--version", "v1.2.0", "--mock-silence"],
            cwd=str(REPO_ROOT),
            check=True,
        )
    finally:
        if prev_active is not None:
            active_pack.write_text(prev_active, encoding="utf-8")
        elif active_pack.is_file():
            active_pack.unlink()
    return v120_dir


def _stage_isolated_v120_pack(tmp_dir: Path) -> Path:
    """Copy read-only v1.2.0 pack into tmp_dir and return isolated active_pack.json path."""
    v120_src = _ensure_v120_pack()
    packs_dir = tmp_dir / "content_packs"
    packs_dir.mkdir(parents=True, exist_ok=True)
    v120_dst = packs_dir / "v1.2.0"
    shutil.copytree(v120_src, v120_dst)
    manifest_sha256 = hashlib.sha256(
        (v120_dst / "manifest.json").read_bytes()
    ).hexdigest()
    active_pack_path = packs_dir / "active_pack.json"
    active_pack_path.write_text(
        json.dumps(
            {
                "active_version": "v1.2.0",
                "manifest_sha256": manifest_sha256,
                "updated_at": "2026-12-28T00:00:00+00:00",
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    return active_pack_path


def _resolve_openapi_schema(
    openapi: dict[str, Any], method: str, path: str
) -> dict[str, Any] | None:
    paths = openapi.get("paths", {})
    matched_spec = paths.get(path)
    if matched_spec is None:
        for template, spec in paths.items():
            pattern = "^" + re.sub(r"\{[^/]+\}", r"[^/]+", template) + "$"
            if re.match(pattern, path):
                matched_spec = spec
                break
    if not matched_spec:
        return None
    op_spec = matched_spec.get(method.lower())
    if not op_spec:
        return None
    responses = op_spec.get("responses", {})
    ok_resp = responses.get("200") or responses.get("201")
    if not ok_resp:
        return None
    return cast(
        dict[str, Any] | None,
        ok_resp.get("content", {}).get("application/json", {}).get("schema"),
    )


def _validate_against_openapi(
    openapi: dict[str, Any],
    method: str,
    path: str,
    payload: Any,
    resolver: Any | None = None,
) -> None:
    schema = _resolve_openapi_schema(openapi, method, path)
    if schema is None:
        return
    eff_resolver = resolver or jsonschema.RefResolver.from_schema(openapi)
    jsonschema.validate(instance=payload, schema=schema, resolver=eff_resolver)


@pytest.fixture(scope="function")
def isolated_s21_s50_server(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    """Spawn an isolated Uvicorn server with S1-S20 pre-cleared for twin_a."""
    tmp_dir = tmp_path_factory.mktemp("s21_s50_e2e_server")
    isolated_active_pack = _stage_isolated_v120_pack(tmp_dir)
    port = _find_free_port()
    learning_db = tmp_dir / "learning.db"

    env = os.environ.copy()
    env.update(
        {
            "APP_HOST": "127.0.0.1",
            "APP_PORT": str(port),
            "VISION_ENABLED": "false",
            "ACTIVE_PACK_PATH": str(isolated_active_pack),
            "LEARNING_DB_PATH": str(learning_db),
            "BIOMETRICS_DB_PATH": str(tmp_dir / "biometrics.db"),
            "BACKUP_DIR": str(tmp_dir / "backups"),
            "AVATAR_DIR": str(tmp_dir / "avatars"),
            "PARENT_PIN_INITIAL": "1234",
            "PYTHONUNBUFFERED": "1",
        }
    )

    subprocess.run(
        [sys.executable, "-m", "app.cli", "init-db"],
        cwd=str(REPO_ROOT),
        env=env,
        check=True,
    )

    # Seed S1-S20 as cleared for twin_a (backward compatibility DB -> Ch5 S21 unlocked)
    conn = sqlite3.connect(str(learning_db))
    try:
        for stg_id in S1_TO_S20_IDS:
            conn.execute(
                """
                INSERT INTO stage_progress (
                    profile_id, stage_id, status, stars, independent_rate, cleared_at, updated_at
                ) VALUES ('twin_a', ?, 'cleared', 3, 1.0, 1000, 1000);
                """,
                (stg_id,),
            )
        conn.commit()
    finally:
        conn.close()

    uvicorn_log_path = tmp_dir / "uvicorn.log"
    uvicorn_log_fh = uvicorn_log_path.open("w", encoding="utf-8")
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "app.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
        ],
        cwd=str(REPO_ROOT),
        env=env,
        stdout=uvicorn_log_fh,
        stderr=subprocess.STDOUT,
    )

    base_url = f"http://127.0.0.1:{port}"
    deadline = time.monotonic() + 20.0
    ready = False
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            uvicorn_log_fh.flush()
            out = uvicorn_log_path.read_text(encoding="utf-8", errors="replace")
            uvicorn_log_fh.close()
            raise RuntimeError(f"Uvicorn exited early:\n{out}")
        try:
            with urlopen(f"{base_url}/healthz", timeout=1.0) as resp:
                if resp.status == 200:
                    data = json.loads(resp.read().decode("utf-8"))
                    if data.get("core_ready"):
                        ready = True
                        break
        except Exception:
            pass
        time.sleep(0.25)

    if not ready:
        proc.terminate()
        proc.wait(timeout=5)
        uvicorn_log_fh.close()
        raise RuntimeError("Timed out waiting for isolated S21-S50 server /healthz")

    try:
        yield base_url
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)
        finally:
            uvicorn_log_fh.close()


def _assert_vertical_zh_not_clipped(
    page: Any,
    selector: str,
    *,
    card_selector: str | None = None,
) -> None:
    """Assert scroll bounds, ink-range padding, and parent card containment for vertical zhuyin."""
    res = page.evaluate(
        """({ selector, cardSelector }) => {
            const els = Array.from(document.querySelectorAll(selector)).filter((el) => {
                const r = el.getBoundingClientRect();
                return r.width > 0 && r.height > 0;
            });
            const violations = [];

            for (const el of els) {
                const tag = el.dataset.testid || selector;
                const elRect = el.getBoundingClientRect();

                if (el.scrollHeight > el.clientHeight + 1) {
                    violations.push(
                        `${tag}: scrollH(${el.scrollHeight}) > clientH(${el.clientHeight})`
                    );
                }
                if (el.scrollWidth > el.clientWidth + 1) {
                    violations.push(
                        `${tag}: scrollW(${el.scrollWidth}) > clientW(${el.clientWidth})`
                    );
                }

                const range = document.createRange();
                range.selectNodeContents(el);
                const rRect = range.getBoundingClientRect();
                if (rRect.width > 0 && rRect.height > 0) {
                    const topGap = rRect.top - elRect.top;
                    const botGap = elRect.bottom - rRect.bottom;
                    const rightGap = elRect.right - rRect.right;
                    const leftGap = rRect.left - elRect.left;
                    if (topGap < 3.5) {
                        violations.push(`${tag}: top ink margin ${topGap.toFixed(1)}px < 3.5px`);
                    }
                    if (botGap < 3.5) {
                        violations.push(`${tag}: bot ink margin ${botGap.toFixed(1)}px < 3.5px`);
                    }
                    if (rightGap < 1.5) {
                        violations.push(
                            `${tag}: right ink margin ${rightGap.toFixed(1)}px < 1.5px`
                        );
                    }
                    if (leftGap < 1.5) {
                        violations.push(`${tag}: left ink margin ${leftGap.toFixed(1)}px < 1.5px`);
                    }
                }

                if (cardSelector) {
                    const card = el.closest(cardSelector);
                    if (!card) {
                        violations.push(`${tag}: missing parent ${cardSelector}`);
                    } else {
                        const cRect = card.getBoundingClientRect();
                        if (
                            elRect.left < cRect.left - 0.5 ||
                            elRect.right > cRect.right + 0.5 ||
                            elRect.top < cRect.top - 0.5 ||
                            elRect.bottom > cRect.bottom + 0.5
                        ) {
                            violations.push(`${tag}: box escapes parent ${cardSelector}`);
                        }
                    }
                }
            }
            return { count: els.length, violations };
        }""",
        {"selector": selector, "cardSelector": card_selector},
    )
    assert res["count"] > 0, f"No visible elements matched {selector}"
    assert res["violations"] == [], f"Vertical zhuyin clipping violations: {res['violations']}"


def _assert_10_chapter_tabs_grid(page: Any, prefix: str = "chapter-tab-") -> None:
    """Assert 10 chapter tabs form a non-crowded 5x2 desktop grid with zero horizontal overflow."""
    layout = page.evaluate(
        """(prefix) => {
            const rects = [];
            for (let ch = 1; ch <= 10; ch += 1) {
                const el = document.querySelector(`[data-testid="${prefix}${ch}"]`);
                if (!el) return { error: `Missing ${prefix}${ch}` };
                const r = el.getBoundingClientRect();
                rects.push({
                    ch,
                    left: r.left,
                    right: r.right,
                    top: r.top,
                    bottom: r.bottom,
                    width: r.width,
                    height: r.height,
                });
            }
            const row1 = rects.slice(0, 5);
            const row2 = rects.slice(5, 10);
            const r1TopSpread =
                Math.max(...row1.map(r => r.top)) - Math.min(...row1.map(r => r.top));
            const r2TopSpread =
                Math.max(...row2.map(r => r.top)) - Math.min(...row2.map(r => r.top));
            const rowGap = Math.min(...row2.map(r => r.top)) - Math.max(...row1.map(r => r.bottom));
            const r1NoOverlap = row1.every((r, i) => i === 0 || r.left >= row1[i - 1].right + 5.5);
            const r2NoOverlap = row2.every((r, i) => i === 0 || r.left >= row2[i - 1].right + 5.5);
            const overflowX = document.documentElement.scrollWidth - window.innerWidth;
            return {
                r1TopSpread,
                r2TopSpread,
                rowGap,
                r1NoOverlap,
                r2NoOverlap,
                minHeight: Math.min(...rects.map(r => r.height)),
                overflowX,
            };
        }""",
        prefix,
    )
    assert "error" not in layout, layout
    assert layout["r1TopSpread"] <= 4.0, layout
    assert layout["r2TopSpread"] <= 4.0, layout
    assert layout["rowGap"] >= 5.5, layout
    assert layout["r1NoOverlap"] and layout["r2NoOverlap"], layout
    assert layout["overflowX"] <= 1, f"Horizontal overflow detected: {layout}"


def _assert_chapter_grid_single_row_5_cards(page: Any, chapter_num: int) -> None:
    """Verify strictly 5 stage cards for active chapter in a single 5-column desktop row."""
    expected_ids = CHAPTER_STAGE_IDS[chapter_num]
    cards = page.locator('[data-testid^="stage-card-"]')
    assert cards.count() == 5, f"Expected 5 cards in chapter {chapter_num}, got {cards.count()}"
    for stg_id in expected_ids:
        expect(page.locator(f'[data-testid="stage-card-{stg_id}"]')).to_be_visible()

    layout = page.evaluate(
        """() => {
            const rects = Array.from(document.querySelectorAll('[data-testid^="stage-card-"]'))
                .map((el) => el.getBoundingClientRect());
            const tops = rects.map((r) => r.top);
            const lefts = rects.map((r) => r.left);
            return {
                count: rects.length,
                topSpread: Math.max(...tops) - Math.min(...tops),
                strictlyIncreasingLeft: lefts.every((v, i) => i === 0 || v > lefts[i - 1] + 8),
            };
        }"""
    )
    assert layout["count"] == 5
    assert layout["topSpread"] <= 4.0, f"Stage cards wrapped to 2nd row: {layout}"
    assert layout["strictlyIncreasingLeft"], f"Stage cards not 5-column aligned: {layout}"


def _safe_click(
    page: Any,
    locator: Any,
    *,
    settled_js: str | None = None,
) -> None:
    """Scroll into view and click, falling back to pointerup if WebKit swallows it."""
    locator.scroll_into_view_if_needed()
    page.wait_for_timeout(50)
    locator.click()
    if settled_js is not None:
        try:
            page.wait_for_function(settled_js, timeout=1500)
        except Exception:
            if locator.count() > 0 and locator.is_visible() and locator.is_enabled():
                locator.dispatch_event("pointerup")


def _solve_stage(
    page: Any,
    captured_variants: list[dict[str, Any]],
    *,
    wrong_on_slot_index: int | None = None,
    on_closure_demo: Callable[[int, dict[str, Any]], None] | None = None,
    on_lock1_visible: Callable[[int, dict[str, Any]], None] | None = None,
    on_lock2_visible: Callable[[int, dict[str, Any]], None] | None = None,
    on_comic_visible: Callable[[int, dict[str, Any]], None] | None = None,
    recent_http: deque[str] | None = None,
    console_errors: list[str] | None = None,
    page_errors: list[str] | None = None,
    recent_requests: deque[str] | None = None,
) -> None:
    """Drive one stage through the UI, respecting tap cooldowns and running per-slot hooks."""
    try:
        page.locator('[data-testid="btn-dispatch-continue"]').wait_for(
            state="visible", timeout=10000
        )
    except Exception as exc:
        diag = page.evaluate(
            """() => {
                const root = document.getElementById('app-root');
                const s44 = document.querySelector(
                    '[data-testid="btn-start-stg_math_time_cyber_044"]'
                );
                const s45 = document.querySelector(
                    '[data-testid="btn-start-stg_math_boss_ch9_045"]'
                );
                return {
                    phase: root ? root.dataset.phase : null,
                    subPhase: root ? root.dataset.subPhase : null,
                    s44Disabled: s44 ? s44.disabled : null,
                    s45Disabled: s45 ? s45.disabled : null,
                    bodySnippet: document.body ? document.body.innerText.slice(0, 300) : null,
                };
            }"""
        )
        tail_http = list(recent_http) if recent_http is not None else []
        tail_req = list(recent_requests) if recent_requests is not None else []
        raise AssertionError(
            f"Dispatch continue timeout diag={diag} recent_http={tail_http} "
            f"recent_req={tail_req} console_err={console_errors} page_err={page_errors}"
        ) from exc
    _safe_click(
        page,
        page.locator('[data-testid="btn-dispatch-continue"]'),
        settled_js='() => document.getElementById("app-root")?.dataset.subPhase !== "DISPATCH"',
    )

    last_tap_ts = 0.0
    slot_idx = -1
    seen_slots: set[str] = set()
    wrong_done = False

    def _wait_ready_for_tap(entered_subphase_ts: float) -> None:
        since_swap = time.monotonic() - entered_subphase_ts
        since_tap = time.monotonic() - last_tap_ts
        wait_sec = max(0.65 - since_swap, 1.45 - since_tap)
        if wait_sec > 0:
            page.wait_for_timeout(int(wait_sec * 1000))

    while True:
        reward_locator = page.locator('[data-testid="reward-equip-view"]')
        lock1_locator = page.locator('[data-testid="lock1-panel"]')
        lock2_locator = page.locator('[data-testid="lock2-panel"]')
        eco_locator = page.locator('[data-testid="eco-comic"]')

        try:
            page.wait_for_function(
                """() => {
                    if (document.querySelector('[data-testid="reward-equip-view"]')) return true;
                    const root = document.getElementById('app-root');
                    const sub = root ? root.dataset.subPhase : '';
                    return ['LOCK1_RELATION', 'LOCK2_TENFRAME', 'ECO_COMIC'].includes(sub);
                }""",
                timeout=20000,
            )
        except Exception as exc:
            diag = page.evaluate(
                """() => {
                    const root = document.getElementById('app-root');
                    const two = document.querySelector('[data-testid="two-lock-math"]');
                    const quota = document.querySelector('#quota-banner-slot');
                    return {
                        phase: root ? root.dataset.phase : null,
                        subPhase: root ? root.dataset.subPhase : null,
                        twoSub: two ? two.dataset.subPhase : null,
                        quotaText: quota ? quota.innerText : null,
                        bodySnippet: document.body ? document.body.innerText.slice(0, 300) : null,
                    };
                }"""
            )
            tail_v = captured_variants[-1].get("variant_id") if captured_variants else None
            raise AssertionError(
                f"Subphase wait timeout at slot_idx={slot_idx} last_vid={tail_v} diag={diag}"
            ) from exc
        entered_subphase_ts = time.monotonic()

        if reward_locator.count() > 0 and reward_locator.is_visible():
            break

        _wait_ready_for_tap(entered_subphase_ts)

        if reward_locator.count() > 0 and reward_locator.is_visible():
            break

        current_variant = captured_variants[-1] if captured_variants else {}
        slot_id = str(current_variant.get("slot_id") or "")
        if slot_id and slot_id not in seen_slots:
            seen_slots.add(slot_id)
            slot_idx += 1

        payload = current_variant.get("payload", {})

        if eco_locator.count() > 0 and eco_locator.is_visible():
            if on_comic_visible is not None:
                on_comic_visible(slot_idx, current_variant)
            correct_opt = payload.get("correct_option_id")
            assert correct_opt, "Missing correct_option_id in micro_comic_v1 payload"
            _safe_click(
                page,
                page.locator(f'[data-testid="eco-opt-{correct_opt}"]'),
                settled_js=(
                    '() => !!document.querySelector("[data-testid=reward-equip-view]") '
                    '|| document.getElementById("app-root")?.dataset.subPhase !== "ECO_COMIC"'
                ),
            )
            last_tap_ts = time.monotonic()
            page.wait_for_function(
                """() => {
                    if (document.querySelector('[data-testid="reward-equip-view"]')) return true;
                    const root = document.getElementById('app-root');
                    return !root || root.dataset.subPhase !== 'ECO_COMIC';
                }""",
                timeout=8000,
            )
            continue

        if lock1_locator.count() > 0 and lock1_locator.is_visible():
            assert lock2_locator.count() == 0, (
                "Lock 2 options must remain strictly hidden before Lock 1 passes"
            )
            if on_lock1_visible is not None:
                on_lock1_visible(slot_idx, current_variant)

            lock1_ans = payload.get("lock1_answer")
            lock1_opts = payload.get("lock1_options", [])

            if (
                wrong_on_slot_index is not None
                and slot_idx == wrong_on_slot_index
                and not wrong_done
            ):
                wrong_op = next((op for op in lock1_opts if str(op) != str(lock1_ans)), None)
                assert wrong_op is not None
                first_vid = current_variant.get("variant_id")
                _safe_click(
                    page,
                    page.locator(f'[data-testid="lock1-opt-{wrong_op}"]'),
                    settled_js=(
                        '() => !!document.querySelector("[data-testid=closure-demo-banner]") '
                        '|| document.getElementById("app-root")?.dataset.subPhase '
                        '!== "LOCK1_RELATION"'
                    ),
                )
                last_tap_ts = time.monotonic()
                page.locator('[data-testid="closure-demo-banner"]').wait_for(
                    state="visible", timeout=5000
                )
                if on_closure_demo is not None:
                    on_closure_demo(slot_idx, current_variant)
                page.wait_for_function(
                    """() => {
                        const el = document.querySelector('[data-testid="two-lock-math"]');
                        return el && el.dataset.subPhase === 'LOCK1_RELATION';
                    }""",
                    timeout=8000,
                )
                assert captured_variants[-1].get("variant_id") != first_vid
                wrong_done = True
                continue

            _safe_click(
                page,
                page.locator(f'[data-testid="lock1-opt-{lock1_ans}"]'),
                settled_js=(
                    '() => !!document.querySelector("[data-testid=lock2-panel]") '
                    '|| !!document.querySelector("[data-testid=closure-demo-banner]") '
                    '|| document.getElementById("app-root")?.dataset.subPhase !== "LOCK1_RELATION"'
                ),
            )
            last_tap_ts = time.monotonic()
            try:
                lock2_locator.wait_for(state="visible", timeout=10000)
            except Exception as exc:
                diag = page.evaluate(
                    """() => {
                        const root = document.getElementById('app-root');
                        const two = document.querySelector('[data-testid="two-lock-math"]');
                        return {
                            phase: root ? root.dataset.phase : null,
                            subPhase: root ? root.dataset.subPhase : null,
                            lock1Passed: two ? two.dataset.lock1Passed : null,
                            twoSub: two ? two.dataset.subPhase : null,
                            closureVisible: !!document.querySelector(
                                '[data-testid="closure-demo-banner"]'
                            ),
                            rewardVisible: !!document.querySelector(
                                '[data-testid="reward-equip-view"]'
                            ),
                        };
                    }"""
                )
                raise AssertionError(
                    f"Lock2 timeout on slot_idx={slot_idx} slot_id={slot_id} "
                    f"vid={current_variant.get('variant_id')} lock1_ans={lock1_ans!r} "
                    f"diag={diag}"
                ) from exc
            _wait_ready_for_tap(time.monotonic())

            current_variant = captured_variants[-1]
            payload = current_variant.get("payload", {})
            if on_lock2_visible is not None:
                on_lock2_visible(slot_idx, current_variant)
            lock2_ans = payload.get("lock2_answer")
            _safe_click(
                page,
                page.locator(f'[data-lock2-val="{lock2_ans}"]'),
                settled_js=(
                    '() => !!document.querySelector("[data-testid=reward-equip-view]") '
                    '|| document.getElementById("app-root")?.dataset.subPhase !== "LOCK2_TENFRAME"'
                ),
            )
            last_tap_ts = time.monotonic()
            page.wait_for_function(
                """() => {
                    if (document.querySelector('[data-testid="reward-equip-view"]')) return true;
                    const root = document.getElementById('app-root');
                    return !root || root.dataset.subPhase !== 'LOCK2_TENFRAME';
                }""",
                timeout=8000,
            )
            continue

        if lock2_locator.count() > 0 and lock2_locator.is_visible():
            if on_lock2_visible is not None:
                on_lock2_visible(slot_idx, current_variant)
            lock2_ans = payload.get("lock2_answer")
            _safe_click(
                page,
                page.locator(f'[data-lock2-val="{lock2_ans}"]'),
                settled_js=(
                    '() => !!document.querySelector("[data-testid=reward-equip-view]") '
                    '|| document.getElementById("app-root")?.dataset.subPhase !== "LOCK2_TENFRAME"'
                ),
            )
            last_tap_ts = time.monotonic()
            page.wait_for_function(
                """() => {
                    if (document.querySelector('[data-testid="reward-equip-view"]')) return true;
                    const root = document.getElementById('app-root');
                    return !root || root.dataset.subPhase !== 'LOCK2_TENFRAME';
                }""",
                timeout=8000,
            )


@pytest.mark.parametrize("engine_name", ["chromium", "webkit"])
def test_s21_s50_full_curriculum_and_diagnostics(
    isolated_s21_s50_server: str, engine_name: str
) -> None:
    """Verify Ch5-Ch10 (S21-S50), 10-chapter tabs, visual components, zhuyin, and /parent/status."""
    base_url = isolated_s21_s50_server

    with urlopen(f"{base_url}/openapi.json", timeout=5.0) as resp:
        openapi_schema = json.loads(resp.read().decode("utf-8"))
    openapi_resolver = jsonschema.RefResolver.from_schema(openapi_schema)

    with urlopen(f"{base_url}/healthz", timeout=5.0) as resp:
        health_data = json.loads(resp.read().decode("utf-8"))
        assert health_data["active_pack_version"] == "v1.2.0"
        assert health_data["font_source"] == "BpmfGenSenRounded-Regular"
        assert health_data["ivs_verified"] is True

    console_errors: list[str] = []
    page_errors: list[str] = []
    unexpected_http_errors: list[str] = []
    captured_variants: list[dict[str, Any]] = []
    recent_http: deque[str] = deque(maxlen=12)
    recent_requests: deque[str] = deque(maxlen=12)

    expected_probe_401_paths = {
        "/api/v1/parent/overview",
        "/api/v1/parent/settings",
        "/api/v1/profiles",
    }

    with sync_playwright() as pw:
        browser_type = getattr(pw, engine_name)

        def on_response(response: Any) -> None:
            url = response.url
            if not url.startswith(base_url):
                return
            path = url[len(base_url) :].split("?", 1)[0]
            recent_http.append(f"{response.request.method.upper()} {response.status} {path}")
            if response.status >= 400:
                if not (response.status == 401 and path in expected_probe_401_paths):
                    unexpected_http_errors.append(f"{response.status} {path}")
                return
            if not (path.startswith("/api/") or path == "/healthz"):
                return
            if "application/json" not in response.headers.get("content-type", ""):
                return
            try:
                body = response.json()
            except Exception:
                return

            method = response.request.method.upper()
            _validate_against_openapi(
                openapi_schema, method, path, body, resolver=openapi_resolver
            )

            if (
                path == "/api/v1/encounters/start"
                and isinstance(body, dict)
                and body.get("variant")
            ):
                captured_variants.append(body["variant"])
            elif (
                path == "/api/v1/encounters/attempt"
                and isinstance(body, dict)
                and body.get("next_variant")
            ):
                captured_variants.append(body["next_variant"])
            elif path == "/api/v1/sessions/start" and isinstance(body, dict):
                cp = body.get("checkpoint")
                if isinstance(cp, dict) and cp.get("active_variant"):
                    captured_variants.append(cp["active_variant"])

        def _open_page(storage_state: Any | None = None) -> tuple[Any, Any, Any]:
            b = browser_type.launch(headless=True)
            ctx_kwargs: dict[str, Any] = {"viewport": {"width": 1280, "height": 800}}
            if storage_state is not None:
                ctx_kwargs["storage_state"] = storage_state
            ctx = b.new_context(**ctx_kwargs)
            pg = ctx.new_page()
            pg.on(
                "console",
                lambda msg: console_errors.append(msg.text) if msg.type == "error" else None,
            )
            pg.on("pageerror", lambda err: page_errors.append(str(err)))
            pg.on(
                "request",
                lambda req: recent_requests.append(
                    f"{req.method.upper()} {req.url.replace(base_url, '')}"
                )
                if req.url.startswith(base_url)
                else None,
            )
            pg.on("response", on_response)
            return b, ctx, pg

        browser, context, page = _open_page()

        # 1. Parent login: set 30-min turn soft cap so S21-S50 finish in one turn, get pair code
        page.goto(f"{base_url}/parent/status", wait_until="networkidle")
        page.locator('[data-testid="input-parent-pin"]').fill("1234")
        page.locator('[data-testid="btn-parent-login"]').click()
        page.locator('[data-testid="twin-diagnostics-section"]').wait_for(
            state="visible", timeout=8000
        )
        page.locator('[data-testid="btn-cap-1800"]').click()
        page.locator('[data-testid="parent-notice"]').wait_for(state="visible", timeout=5000)

        page.locator('[data-testid="btn-gen-pair-code"]').click()
        page.wait_for_function(
            """() => {
                const el = document.querySelector('[data-testid="pair-code-display"]');
                return el && /^\\d{6}$/.test(el.textContent.trim());
            }""",
            timeout=5000,
        )
        pair_code = page.locator('[data-testid="pair-code-display"]').inner_text().strip()

        # 2. Pair child workspace & verify BpmfSubset font loaded
        page.goto(f"{base_url}/", wait_until="networkidle")
        font_loaded = page.evaluate(
            """async () => {
                await document.fonts.load('1em BpmfSubset', '這數還');
                await document.fonts.ready;
                return document.fonts.check('1em BpmfSubset', '這');
            }"""
        )
        assert font_loaded is True, "BpmfSubset font did not load"

        page.locator('[data-testid="input-pair-code"]').fill(pair_code)
        page.locator('[data-testid="btn-submit-pair"]').click()
        page.locator('[data-testid="fallback-twin-grid"]').wait_for(state="visible", timeout=8000)

        # 3. Login as twin_a (S1-S20 cleared -> lands on Chapter 5 with S21 unlocked)
        page.locator('[data-testid="twin-login-twin_a"]').click()
        page.locator('[data-testid="stage-map"]').wait_for(state="visible", timeout=8000)

        for ch in range(1, 11):
            tab = page.locator(f'[data-testid="chapter-tab-{ch}"]')
            expect(tab).to_be_visible()
            box = tab.bounding_box()
            assert box is not None and box["height"] >= 64.0
        _assert_10_chapter_tabs_grid(page, prefix="chapter-tab-")
        expect(page.locator('[data-testid="chapter-tab-5"]')).to_have_attribute(
            "aria-selected", "true"
        )

        # Verify 5-card single-row layout & .mq-stage-zh non-clipping across Chapters 5-10
        for ch in (6, 7, 8, 9, 10, 5):
            page.locator(f'[data-testid="chapter-tab-{ch}"]').click()
            expect(page.locator(f'[data-testid="chapter-tab-{ch}"]')).to_have_attribute(
                "aria-selected", "true"
            )
            _assert_chapter_grid_single_row_5_cards(page, ch)
            _assert_vertical_zh_not_clipped(
                page, ".mq-stage-zh", card_selector=".mq-stage-card"
            )

        # Switch to twin_b -> resets to Ch1, switch back to twin_a -> lands on Ch5
        page.locator("#btn-switch-player").click()
        page.locator('[data-testid="twin-login-twin_b"]').wait_for(state="visible", timeout=8000)
        page.locator('[data-testid="twin-login-twin_b"]').click()
        page.locator('[data-testid="stage-map"]').wait_for(state="visible", timeout=8000)
        expect(page.locator('[data-testid="chapter-tab-1"]')).to_have_attribute(
            "aria-selected", "true"
        )

        page.locator("#btn-switch-player").click()
        page.locator('[data-testid="twin-login-twin_a"]').wait_for(state="visible", timeout=8000)
        page.locator('[data-testid="twin-login-twin_a"]').click()
        page.locator('[data-testid="stage-map"]').wait_for(state="visible", timeout=8000)
        expect(page.locator('[data-testid="chapter-tab-5"]')).to_have_attribute(
            "aria-selected", "true"
        )

        def _finish_reward_and_return_map() -> None:
            page.locator('[data-testid="reward-equip-view"]').wait_for(
                state="visible", timeout=8000
            )
            _safe_click(
                page,
                page.locator('[data-testid="btn-locker-done"]'),
                settled_js='() => !!document.querySelector("[data-testid=stage-map]")',
            )
            page.locator('[data-testid="stage-map"]').wait_for(state="visible", timeout=8000)

        def _start_and_solve(stage_id: str, **kwargs: Any) -> None:
            _safe_click(
                page,
                page.locator(f'[data-testid="btn-start-{stage_id}"]'),
                settled_js=(
                    '() => document.getElementById("app-root")?.dataset.phase !== "STAGE_MAP"'
                ),
            )
            _solve_stage(
                page,
                captured_variants,
                recent_http=recent_http,
                console_errors=console_errors,
                page_errors=page_errors,
                recent_requests=recent_requests,
                **kwargs,
            )

        def _select_chapter(ch: int) -> None:
            tab = page.locator(f'[data-testid="chapter-tab-{ch}"]')
            _safe_click(
                page,
                tab,
                settled_js=(
                    f'() => document.querySelector(\'[data-testid="chapter-tab-{ch}"]\')'
                    '?.getAttribute("aria-selected") === "true"'
                ),
            )
            expect(tab).to_have_attribute("aria-selected", "true")

        # ===== CHAPTER 5 (S21-S25): 3-digit Place-Value Blocks =====
        s21_checked = False

        def _check_s21(_slot: int, _v: dict[str, Any]) -> None:
            nonlocal s21_checked
            expect(page.locator('[data-testid="place-value-board"]')).to_be_visible()
            assert page.locator('[data-testid="hundred-flat"]').count() >= 1
            if not s21_checked:
                _assert_vertical_zh_not_clipped(
                    page, ".mq-story-zh", card_selector=".mq-story-panel"
                )
                s21_checked = True

        _start_and_solve("stg_math_add3d_hundreds_021", on_lock1_visible=_check_s21)
        assert s21_checked
        _finish_reward_and_return_map()

        # S22: 3-digit carry-bundle-10 on Slot 2 CLOSURE_DEMO
        s22_carry_seen = False

        def _check_s22_closure(_slot: int, _v: dict[str, Any]) -> None:
            nonlocal s22_carry_seen
            expect(page.locator('[data-testid="place-value-board"]')).to_be_visible()
            expect(page.locator('[data-testid="carry-bundle-10"]')).to_be_visible()
            s22_carry_seen = True

        _start_and_solve(
            "stg_math_add3d_carry_022",
            wrong_on_slot_index=1,
            on_closure_demo=_check_s22_closure,
        )
        assert s22_carry_seen
        _finish_reward_and_return_map()

        # S23: 3-digit borrow-break-ten & borrow-break-hundred on Slot 2 CLOSURE_DEMO
        s23_borrow_seen = False

        def _check_s23_closure(_slot: int, _v: dict[str, Any]) -> None:
            nonlocal s23_borrow_seen
            expect(page.locator('[data-testid="place-value-board"]')).to_be_visible()
            expect(page.locator('[data-testid="borrow-break-ten"]')).to_be_visible()
            expect(page.locator('[data-testid="borrow-break-hundred"]')).to_be_visible()
            s23_borrow_seen = True

        _start_and_solve(
            "stg_math_sub3d_borrow_023",
            wrong_on_slot_index=1,
            on_closure_demo=_check_s23_closure,
        )
        assert s23_borrow_seen
        _finish_reward_and_return_map()

        # S24: 3-digit water comic
        s24_comic_seen = False

        def _check_s24_comic(_slot: int, _v: dict[str, Any]) -> None:
            nonlocal s24_comic_seen
            expect(page.locator('[data-testid="eco-theme-badge"]')).to_be_visible()
            _assert_vertical_zh_not_clipped(
                page, ".mq-eco-zh", card_selector='[data-testid="eco-comic"]'
            )
            s24_comic_seen = True

        _start_and_solve("stg_math_3d_water_024", on_comic_visible=_check_s24_comic)
        assert s24_comic_seen
        _finish_reward_and_return_map()

        # S25: Ch5 4-armor boss (boss_leak_bot)
        s25_boss_checked = False

        def _check_s25_boss(_slot: int, _v: dict[str, Any]) -> None:
            nonlocal s25_boss_checked
            if not s25_boss_checked:
                expect(
                    page.locator('[data-testid="boss-arena"] img[src*="boss_leak_bot.svg"]')
                ).to_be_visible()
                assert (
                    page.locator(
                        '[data-testid="boss-arena"] .mq-armor-plate[data-intact="true"]'
                    ).count()
                    == 4
                )
                s25_boss_checked = True

        _start_and_solve("stg_math_boss_ch5_025", on_lock1_visible=_check_s25_boss)
        assert s25_boss_checked
        _finish_reward_and_return_map()

        # ===== CHAPTER 6 (S26-S30): NTD Coins & Change =====
        _select_chapter(6)

        # S26: coin-purse-board + coin-make10-hint on CLOSURE_DEMO
        s26_make10_seen = False

        def _check_s26_lock1(_slot: int, _v: dict[str, Any]) -> None:
            expect(
                page.locator('[data-testid="coin-purse-board"][data-layout="coin_purse_v1"]')
            ).to_be_visible()
            _assert_vertical_zh_not_clipped(
                page, ".mq-story-zh", card_selector=".mq-story-panel"
            )

        def _check_s26_closure(_slot: int, _v: dict[str, Any]) -> None:
            nonlocal s26_make10_seen
            expect(page.locator('[data-testid="coin-make10-hint"]')).to_be_visible()
            s26_make10_seen = True

        _start_and_solve(
            "stg_math_coin_convert_026",
            wrong_on_slot_index=0,
            on_lock1_visible=_check_s26_lock1,
            on_closure_demo=_check_s26_closure,
        )
        assert s26_make10_seen
        _finish_reward_and_return_map()

        # S27: shopping sum
        _start_and_solve("stg_math_coin_sum_027")
        _finish_reward_and_return_map()

        # S28: payment & change (coin-change-hint)
        s28_change_seen = False

        def _check_s28(_slot: int, _v: dict[str, Any]) -> None:
            nonlocal s28_change_seen
            expect(page.locator('[data-testid="coin-purse-board"]')).to_be_visible()
            expect(page.locator('[data-testid="coin-change-hint"]')).to_be_visible()
            s28_change_seen = True

        _start_and_solve("stg_math_coin_change_028", on_lock1_visible=_check_s28)
        assert s28_change_seen
        _finish_reward_and_return_map()

        # S29: honesty comic
        s29_comic_seen = False

        def _check_s29_comic(_slot: int, _v: dict[str, Any]) -> None:
            nonlocal s29_comic_seen
            _assert_vertical_zh_not_clipped(
                page, ".mq-eco-zh", card_selector='[data-testid="eco-comic"]'
            )
            s29_comic_seen = True

        _start_and_solve("stg_math_coin_honesty_029", on_comic_visible=_check_s29_comic)
        assert s29_comic_seen
        _finish_reward_and_return_map()

        # S30: Ch6 4-armor boss (boss_coin_greed_mech)
        s30_boss_checked = False

        def _check_s30_boss(_slot: int, _v: dict[str, Any]) -> None:
            nonlocal s30_boss_checked
            if not s30_boss_checked:
                expect(
                    page.locator(
                        '[data-testid="boss-arena"] img[src*="boss_coin_greed_mech.svg"]'
                    )
                ).to_be_visible()
                assert (
                    page.locator(
                        '[data-testid="boss-arena"] .mq-armor-plate[data-intact="true"]'
                    ).count()
                    == 4
                )
                s30_boss_checked = True

        _start_and_solve("stg_math_boss_ch6_030", on_lock1_visible=_check_s30_boss)
        assert s30_boss_checked
        _finish_reward_and_return_map()

        # ===== CHAPTER 7 (S31-S35): Ruler Length & Meter-Cm =====
        _select_chapter(7)

        # S31: 0-aligned ruler add
        s31_checked = False

        def _check_s31(_slot: int, _v: dict[str, Any]) -> None:
            nonlocal s31_checked
            expect(
                page.locator('[data-testid="ruler-measure-board"][data-layout="ruler_measure_v1"]')
            ).to_be_visible()
            s31_checked = True

        _start_and_solve("stg_math_len_zero_031", on_lock1_visible=_check_s31)
        assert s31_checked
        _finish_reward_and_return_map()

        # S32: non-0-start ruler
        s32_non0_seen = False

        def _check_s32(_slot: int, _v: dict[str, Any]) -> None:
            nonlocal s32_non0_seen
            expect(page.locator('[data-testid="ruler-non0-start"]')).to_be_visible()
            s32_non0_seen = True

        _start_and_solve("stg_math_len_non0_032", on_lock1_visible=_check_s32)
        assert s32_non0_seen
        _finish_reward_and_return_map()

        # S33: length comparison difference
        s33_diff_seen = False

        def _check_s33(_slot: int, _v: dict[str, Any]) -> None:
            nonlocal s33_diff_seen
            expect(page.locator('[data-testid="ruler-diff-hint"]')).to_be_visible()
            s33_diff_seen = True

        _start_and_solve("stg_math_len_cmp_033", on_lock1_visible=_check_s33)
        assert s33_diff_seen
        _finish_reward_and_return_map()

        # S34: meter-cm conversion + teamwork comic
        s34_meter_seen = False
        s34_comic_seen = False

        def _check_s34_lock1(_slot: int, v: dict[str, Any]) -> None:
            nonlocal s34_meter_seen
            if v.get("payload", {}).get("op") == "m_to_cm":
                expect(page.locator('[data-testid="ruler-meter-hint"]')).to_be_visible()
                s34_meter_seen = True

        def _check_s34_comic(_slot: int, _v: dict[str, Any]) -> None:
            nonlocal s34_comic_seen
            _assert_vertical_zh_not_clipped(
                page, ".mq-eco-zh", card_selector='[data-testid="eco-comic"]'
            )
            s34_comic_seen = True

        _start_and_solve(
            "stg_math_len_m_team_034",
            on_lock1_visible=_check_s34_lock1,
            on_comic_visible=_check_s34_comic,
        )
        assert s34_meter_seen and s34_comic_seen
        _finish_reward_and_return_map()

        # S35: Ch7 4-armor boss (boss_stretch_mech)
        s35_boss_checked = False

        def _check_s35_boss(_slot: int, _v: dict[str, Any]) -> None:
            nonlocal s35_boss_checked
            if not s35_boss_checked:
                expect(
                    page.locator('[data-testid="boss-arena"] img[src*="boss_stretch_mech.svg"]')
                ).to_be_visible()
                assert (
                    page.locator(
                        '[data-testid="boss-arena"] .mq-armor-plate[data-intact="true"]'
                    ).count()
                    == 4
                )
                s35_boss_checked = True

        _start_and_solve("stg_math_boss_ch7_035", on_lock1_visible=_check_s35_boss)
        assert s35_boss_checked
        _finish_reward_and_return_map()

        # Verify session/DB persistence across fresh browser session after Ch7 (S35)
        page.locator("#btn-switch-player").click()
        page.locator('[data-testid="twin-login-twin_a"]').wait_for(state="visible", timeout=8000)
        saved_state = context.storage_state()
        browser.close()
        browser, context, page = _open_page(storage_state=saved_state)
        page.goto(f"{base_url}/", wait_until="networkidle")
        page.locator('[data-testid="twin-login-twin_a"]').wait_for(state="visible", timeout=8000)
        page.locator('[data-testid="twin-login-twin_a"]').click()
        page.locator('[data-testid="stage-map"]').wait_for(state="visible", timeout=8000)

        # ===== CHAPTER 8 (S36-S40): Missing Factor & 2-Step Multiplication =====
        expect(page.locator('[data-testid="chapter-tab-8"]')).to_have_attribute(
            "aria-selected", "true"
        )

        # S36: multiplication commutativity
        _start_and_solve("stg_math_mul_commute_036")
        _finish_reward_and_return_map()

        # S37: missing_mul (group_array_missing_v1 + mul-missing-hint)
        s37_missing_seen = False

        def _check_s37(_slot: int, _v: dict[str, Any]) -> None:
            nonlocal s37_missing_seen
            expect(
                page.locator(
                    '[data-testid="group-array-board"][data-layout="group_array_missing_v1"]'
                )
            ).to_be_visible()
            expect(page.locator('[data-testid="mul-missing-hint"]')).to_be_visible()
            s37_missing_seen = True

        _start_and_solve("stg_math_mul_missing_037", on_lock1_visible=_check_s37)
        assert s37_missing_seen
        _finish_reward_and_return_map()

        # S38: mul_add (group_array_2step_v1 + mul-2step-add)
        s38_2step_seen = False

        def _check_s38(_slot: int, v: dict[str, Any]) -> None:
            nonlocal s38_2step_seen
            if v.get("payload", {}).get("op") == "mul_add":
                expect(
                    page.locator(
                        '[data-testid="group-array-board"][data-layout="group_array_2step_v1"]'
                    )
                ).to_be_visible()
                expect(page.locator('[data-testid="mul-2step-add"]')).to_be_visible()
                s38_2step_seen = True

        _start_and_solve("stg_math_mul_2step_add_038", on_lock1_visible=_check_s38)
        assert s38_2step_seen
        _finish_reward_and_return_map()

        # S39: mul_sub (mul-2step-sub) + emotion comic
        s39_sub_seen = False
        s39_comic_seen = False

        def _check_s39_lock1(_slot: int, v: dict[str, Any]) -> None:
            nonlocal s39_sub_seen
            if v.get("payload", {}).get("op") == "mul_sub":
                expect(page.locator('[data-testid="mul-2step-sub"]')).to_be_visible()
                s39_sub_seen = True

        def _check_s39_comic(_slot: int, _v: dict[str, Any]) -> None:
            nonlocal s39_comic_seen
            _assert_vertical_zh_not_clipped(
                page, ".mq-eco-zh", card_selector='[data-testid="eco-comic"]'
            )
            s39_comic_seen = True

        _start_and_solve(
            "stg_math_mul_2step_emotion_039",
            on_lock1_visible=_check_s39_lock1,
            on_comic_visible=_check_s39_comic,
        )
        assert s39_sub_seen and s39_comic_seen
        _finish_reward_and_return_map()

        # S40: Ch8 4-armor boss (boss_spiral_storm_mech)
        s40_boss_checked = False

        def _check_s40_boss(_slot: int, _v: dict[str, Any]) -> None:
            nonlocal s40_boss_checked
            if not s40_boss_checked:
                expect(
                    page.locator(
                        '[data-testid="boss-arena"] img[src*="boss_spiral_storm_mech.svg"]'
                    )
                ).to_be_visible()
                assert (
                    page.locator(
                        '[data-testid="boss-arena"] .mq-armor-plate[data-intact="true"]'
                    ).count()
                    == 4
                )
                s40_boss_checked = True

        _start_and_solve("stg_math_boss_ch8_040", on_lock1_visible=_check_s40_boss)
        assert s40_boss_checked
        _finish_reward_and_return_map()

        # ===== CHAPTER 9 (S41-S45): Cross-Hour Clock & Remainder Division =====
        _select_chapter(9)

        # S41: quarter-hour clock
        s41_checked = False

        def _check_s41(_slot: int, _v: dict[str, Any]) -> None:
            nonlocal s41_checked
            expect(page.locator('[data-testid="clock-board"]')).to_be_visible()
            assert page.locator('[data-testid="story-panels"] .mq-pill').count() == 0
            s41_checked = True

        _start_and_solve("stg_clock_quarter_041", on_lock1_visible=_check_s41)
        assert s41_checked
        _finish_reward_and_return_map()

        # S42: cross-hour elapsed clock (clock-hour-cross-hint + clock-elapsed-arc)
        s42_cross_seen = False

        def _check_s42_lock2(_slot: int, _v: dict[str, Any]) -> None:
            nonlocal s42_cross_seen
            expect(page.locator('[data-testid="clock-elapsed-arc"]')).to_be_attached()
            expect(page.locator('[data-testid="clock-hour-cross-hint"]')).to_be_attached()
            s42_cross_seen = True

        _start_and_solve("stg_clock_cross_hour_042", on_lock2_visible=_check_s42_lock2)
        assert s42_cross_seen
        _finish_reward_and_return_map()

        # S43: division with remainder (group_basket_rem_v1 + div-remainder-tray)
        s43_rem_seen = False
        s43_closure_seen = False

        def _check_s43_lock1(_slot: int, _v: dict[str, Any]) -> None:
            nonlocal s43_rem_seen
            expect(
                page.locator(
                    '[data-testid="group-array-board"][data-layout="group_basket_rem_v1"]'
                )
            ).to_be_visible()
            expect(page.locator('[data-testid="div-remainder-tray"]')).to_be_visible()
            s43_rem_seen = True

        def _check_s43_closure(_slot: int, _v: dict[str, Any]) -> None:
            nonlocal s43_closure_seen
            assert page.locator('[data-testid="div-basket-items"]').count() >= 2
            expect(page.locator('[data-testid="div-remainder-tray"]')).to_be_visible()
            s43_closure_seen = True

        _start_and_solve(
            "stg_math_div_remainder_043",
            wrong_on_slot_index=0,
            on_lock1_visible=_check_s43_lock1,
            on_closure_demo=_check_s43_closure,
        )
        assert s43_rem_seen and s43_closure_seen
        _finish_reward_and_return_map()

        # S44: cybersafety comic
        s44_comic_seen = False

        def _check_s44_comic(_slot: int, _v: dict[str, Any]) -> None:
            nonlocal s44_comic_seen
            _assert_vertical_zh_not_clipped(
                page, ".mq-eco-zh", card_selector='[data-testid="eco-comic"]'
            )
            s44_comic_seen = True

        _start_and_solve("stg_math_time_cyber_044", on_comic_visible=_check_s44_comic)
        assert s44_comic_seen
        _finish_reward_and_return_map()

        # S45: Ch9 4-armor boss (boss_screen_static_mech)
        s45_boss_checked = False

        def _check_s45_boss(_slot: int, _v: dict[str, Any]) -> None:
            nonlocal s45_boss_checked
            if not s45_boss_checked:
                expect(
                    page.locator(
                        '[data-testid="boss-arena"] img[src*="boss_screen_static_mech.svg"]'
                    )
                ).to_be_visible()
                assert (
                    page.locator(
                        '[data-testid="boss-arena"] .mq-armor-plate[data-intact="true"]'
                    ).count()
                    == 4
                )
                s45_boss_checked = True

        _start_and_solve("stg_math_boss_ch9_045", on_lock1_visible=_check_s45_boss)
        assert s45_boss_checked
        _finish_reward_and_return_map()

        # ===== CHAPTER 10 (S46-S50): Fractions & S50 Legendary Boss =====
        _select_chapter(10)

        # S46: fraction_pie_v1 & fraction_bar_v1, hideCountPill, fraction-l2-hint on CLOSURE_DEMO
        s46_pie_seen = False
        s46_bar_seen = False
        s46_closure_seen = False

        def _check_s46_lock1(slot_idx: int, _v: dict[str, Any]) -> None:
            nonlocal s46_pie_seen, s46_bar_seen
            board = page.locator('[data-testid="fraction-board"]')
            expect(board).to_be_visible()
            assert page.locator('[data-testid="fraction-part"]').count() >= 2
            assert page.locator('[data-testid="story-panels"] .mq-pill').count() == 0, (
                "hideCountPill must suppress count pills on fraction_v1 panels"
            )
            layout = board.get_attribute("data-layout")
            if slot_idx == 0:
                assert layout == "fraction_pie_v1"
                _assert_vertical_zh_not_clipped(
                    page, ".mq-story-zh", card_selector=".mq-story-panel"
                )
                s46_pie_seen = True
            elif slot_idx == 1:
                assert layout == "fraction_bar_v1"
                s46_bar_seen = True

        def _check_s46_closure(_slot: int, _v: dict[str, Any]) -> None:
            nonlocal s46_closure_seen
            expect(page.locator('[data-testid="fraction-l2-hint"]')).to_be_visible()
            s46_closure_seen = True

        _start_and_solve(
            "stg_frac_half_unit_046",
            wrong_on_slot_index=0,
            on_lock1_visible=_check_s46_lock1,
            on_closure_demo=_check_s46_closure,
        )
        assert s46_pie_seen and s46_bar_seen and s46_closure_seen
        _finish_reward_and_return_map()

        # S47: fraction_compare
        s47_cmp_seen = False

        def _check_s47(_slot: int, _v: dict[str, Any]) -> None:
            nonlocal s47_cmp_seen
            expect(
                page.locator('[data-testid="fraction-board"][data-op="fraction_compare"]')
            ).to_be_visible()
            assert page.locator('[data-testid="fraction-part"]').count() >= 4
            s47_cmp_seen = True

        _start_and_solve("stg_frac_compare_047", on_lock1_visible=_check_s47)
        assert s47_cmp_seen
        _finish_reward_and_return_map()

        # S48: multi-part fractions
        _start_and_solve("stg_frac_multi_parts_048")
        _finish_reward_and_return_map()

        # S49: respect comic
        s49_comic_seen = False

        def _check_s49_comic(_slot: int, _v: dict[str, Any]) -> None:
            nonlocal s49_comic_seen
            _assert_vertical_zh_not_clipped(
                page, ".mq-eco-zh", card_selector='[data-testid="eco-comic"]'
            )
            s49_comic_seen = True

        _start_and_solve("stg_frac_share_respect_049", on_comic_visible=_check_s49_comic)
        assert s49_comic_seen
        _finish_reward_and_return_map()

        # S50: Comprehensive 4-armor boss (boss_prism_guardian_mech) + 6-piece legendary set
        s50_slots_seen: set[int] = set()

        def _check_s50_boss(slot_idx: int, v: dict[str, Any]) -> None:
            if slot_idx == 0:
                expect(
                    page.locator(
                        '[data-testid="boss-arena"] img[src*="boss_prism_guardian_mech.svg"]'
                    )
                ).to_be_visible()
                assert (
                    page.locator(
                        '[data-testid="boss-arena"] .mq-armor-plate[data-intact="true"]'
                    ).count()
                    == 4
                )
            layout = str(v.get("layout_frame") or "")
            if layout == "place_value_blocks_v1":
                expect(page.locator('[data-testid="place-value-board"]')).to_be_visible()
            elif layout == "coin_purse_v1":
                expect(page.locator('[data-testid="coin-purse-board"]')).to_be_visible()
            elif layout == "ruler_measure_v1":
                expect(page.locator('[data-testid="ruler-measure-board"]')).to_be_visible()
            elif layout in ("group_array_2step_v1", "group_basket_rem_v1"):
                expect(page.locator('[data-testid="group-array-board"]')).to_be_visible()
            elif layout == "clock_face_v1":
                expect(page.locator('[data-testid="clock-board"]')).to_be_visible()
            elif layout in ("fraction_pie_v1", "fraction_bar_v1"):
                expect(page.locator('[data-testid="fraction-board"]')).to_be_visible()
            s50_slots_seen.add(slot_idx)

        _start_and_solve("stg_math_boss_halfway_050", on_lock1_visible=_check_s50_boss)
        assert s50_slots_seen == {0, 1, 2, 3}

        # Verify S50 6-piece legendary paper-doll unlock & equip
        page.locator('[data-testid="reward-equip-view"]').wait_for(state="visible", timeout=8000)
        for part_id in S50_LEGENDARY_PARTS:
            part_btn = page.locator(f'[data-testid="part-btn-{part_id}"]')
            expect(part_btn).to_be_visible()
            part_btn.click()
            expect(part_btn).to_have_attribute("data-equipped", "true", timeout=5000)
        page.locator('[data-testid="btn-locker-done"]').click()
        page.locator('[data-testid="stage-map"]').wait_for(state="visible", timeout=8000)

        # ===== PARENT DIAGNOSTICS (/parent/status) across Chapters 1-10 =====
        page.goto(f"{base_url}/parent/status", wait_until="networkidle")
        page.locator('[data-testid="twin-metrics-twin_a"]').wait_for(state="visible", timeout=8000)
        expect(page.locator('[data-testid="parent-chapter-progress"]')).to_be_visible()
        _assert_10_chapter_tabs_grid(page, prefix="parent-chapter-tab-")

        for ch in range(1, 11):
            ch_tab = page.locator(f'[data-testid="parent-chapter-tab-{ch}"]')
            ch_tab.click()
            expect(ch_tab).to_have_attribute("aria-selected", "true")
            assert "5/5" in ch_tab.inner_text()
            for stg_id in CHAPTER_STAGE_IDS[ch]:
                row = page.locator(f'[data-testid="parent-stage-row-{stg_id}"]')
                expect(row).to_be_visible()
                expect(row).to_have_attribute("data-stage-status", "cleared")
                row_text = row.inner_text()
                assert "%" in row_text and "★" in row_text

        # Verify twin_b remains isolated and Ch5 S21 stays locked
        page.locator('[data-testid="twin-tab-twin_b"]').click()
        page.locator('[data-testid="twin-metrics-twin_b"]').wait_for(state="visible", timeout=5000)
        assert "0/5" in page.locator('[data-testid="parent-chapter-tab-1"]').inner_text()
        expect(
            page.locator('[data-testid="parent-stage-row-stg_math_addsub10_001"]')
        ).to_have_attribute("data-stage-status", "available")
        page.locator('[data-testid="parent-chapter-tab-5"]').click()
        expect(
            page.locator('[data-testid="parent-stage-row-stg_math_add3d_hundreds_021"]')
        ).to_have_attribute("data-stage-status", "locked")

        browser.close()

    real_console_errors = [
        err for err in console_errors if "the server responded with a status of 401" not in err
    ]
    assert unexpected_http_errors == [], f"Unexpected HTTP errors: {unexpected_http_errors}"
    assert real_console_errors == [], f"JS console errors detected: {real_console_errors}"
    assert page_errors == [], f"Uncaught page errors detected: {page_errors}"
