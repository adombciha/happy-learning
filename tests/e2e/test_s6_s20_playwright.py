"""Milestone M4 E2E Playwright Suite for S6-S20, Visuals, Zhuyin & Parent Diagnostics.

Covers both Chromium and WebKit with isolated Uvicorn + temp SQLite DBs:
  - 4-chapter stage map pagination (5 cards/page, single-row 5-column desktop layout)
    and player-switch activeChapter reset (twin_a <-> twin_b)
  - S1-S5 learning.db backward compatibility (S5 cleared -> twin_a on Ch2, S6 unlocked)
  - Vertical BpmfIVS zhuyin bounding-box non-clipping assertions (.mq-stage-zh, .mq-story-zh,
    .mq-eco-zh, including 2-digit .zh-tcu numerals)
  - Chapter 2 (S6-S10): place_value_blocks_svg.js, carry-bundle-10, borrow-break-ten,
    two-lock strict gating, quiet-public comic, and 4-armor boss_noise_bot
  - Chapter 3 (S11-S15): group_array_svg.js, Lock 1 mul vs add, S13 5-split dashed hint
    (mul-5split-hint), safety comic, and 4-armor boss_maze_drone
  - Chapter 4 (S16-S20): clock_svg.js (hour/minute hands, elapsed arc, H:MM Lock 2,
    hideCountPill in story_panels), S18 basket division (div-basket, div-basket-items,
    Lock 1 div vs mul/add), daily/traffic comic, S20 boss_time_dragon_mech & ultimate gear
  - /parent/status chapter diagnostics (parent-chapter-progress, tabs 1-4, twin separation)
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
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any
from urllib.request import urlopen

import jsonschema
import pytest
from playwright.sync_api import expect, sync_playwright

REPO_ROOT = Path(__file__).resolve().parents[2]

S1_TO_S5_IDS = (
    "stg_math_addsub10_001",
    "stg_math_add20_002",
    "stg_math_sub20_003",
    "stg_math_cmp_eco_004",
    "stg_math_boss_005",
)

CHAPTER_STAGE_IDS: dict[int, tuple[str, ...]] = {
    1: S1_TO_S5_IDS,
    2: (
        "stg_math_add2d_nocarry_006",
        "stg_math_add2d_carry_007",
        "stg_math_sub2d_008",
        "stg_math_2d_quiet_009",
        "stg_math_boss_ch2_010",
    ),
    3: (
        "stg_math_mul_2_5_011",
        "stg_math_mul_3_4_012",
        "stg_math_mul_6_9_013",
        "stg_math_mul_safety_014",
        "stg_math_boss_ch3_015",
    ),
    4: (
        "stg_clock_hour_half_016",
        "stg_clock_5min_elapsed_017",
        "stg_math_div_share_018",
        "stg_math_daily_traffic_019",
        "stg_math_boss_final_020",
    ),
}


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
    return ok_resp.get("content", {}).get("application/json", {}).get("schema")


def _validate_against_openapi(
    openapi: dict[str, Any], method: str, path: str, payload: Any
) -> None:
    schema = _resolve_openapi_schema(openapi, method, path)
    if schema is None:
        return
    resolver = jsonschema.RefResolver.from_schema(openapi)
    jsonschema.validate(instance=payload, schema=schema, resolver=resolver)


@pytest.fixture(scope="function")
def isolated_s6_s20_server(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    """Spawn an isolated Uvicorn server with S1-S5 pre-cleared for twin_a (backward-compat DB)."""
    tmp_dir = tmp_path_factory.mktemp("s6_s20_e2e_server")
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

    # Seed S1-S5 as cleared for twin_a to verify V1 -> V1.1 DB backward compatibility;
    # keep twin_b at 0 cleared stages to verify player-switch activeChapter reset.
    conn = sqlite3.connect(str(learning_db))
    try:
        for stg_id in S1_TO_S5_IDS:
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
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )

    base_url = f"http://127.0.0.1:{port}"
    deadline = time.monotonic() + 20.0
    ready = False
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            out = proc.stdout.read().decode("utf-8", errors="replace") if proc.stdout else ""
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
        raise RuntimeError("Timed out waiting for isolated S6-S20 server /healthz")

    try:
        yield base_url
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)


def _assert_vertical_zh_not_clipped(
    page: Any,
    selector: str,
    *,
    card_selector: str | None = None,
    require_tcu: bool = False,
) -> None:
    """Assert scroll bounds, ink-range padding, and parent card containment for vertical zhuyin."""
    res = page.evaluate(
        """({ selector, cardSelector, requireTcu }) => {
            const els = Array.from(document.querySelectorAll(selector)).filter((el) => {
                const r = el.getBoundingClientRect();
                return r.width > 0 && r.height > 0;
            });
            const violations = [];
            let tcuCount = 0;

            for (const el of els) {
                const tag = el.dataset.testid || selector;
                const elRect = el.getBoundingClientRect();
                tcuCount += el.querySelectorAll('.zh-tcu').length;

                if (el.scrollHeight > el.clientHeight + 1) {
                    const msg = `${tag}: scrollH(${el.scrollHeight}) > clientH(${el.clientHeight})`;
                    violations.push(msg);
                }
                if (el.scrollWidth > el.clientWidth + 1) {
                    const msg = `${tag}: scrollW(${el.scrollWidth}) > clientW(${el.clientWidth})`;
                    violations.push(msg);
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
                        const msg = `${tag}: right ink margin ${rightGap.toFixed(1)}px < 1.5px`;
                        violations.push(msg);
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

            if (requireTcu && tcuCount === 0) {
                violations.push(`${selector}: expected at least one .zh-tcu 2-digit numeral`);
            }
            return { count: els.length, tcuCount, violations };
        }""",
        {"selector": selector, "cardSelector": card_selector, "requireTcu": require_tcu},
    )
    assert res["count"] > 0, f"No visible elements matched {selector}"
    assert res["violations"] == [], f"Vertical zhuyin clipping violations: {res['violations']}"


def _assert_chapter_grid_single_row_5_cards(page: Any, chapter_num: int) -> None:
    """Verify exactly 5 cards for the active chapter aligned in a single 5-column desktop row."""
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


def _solve_stage_s6_s20(
    page: Any,
    captured_variants: list[dict[str, Any]],
    *,
    wrong_on_slot_index: int | None = None,
    on_closure_demo: Callable[[int, dict[str, Any]], None] | None = None,
    on_lock1_visible: Callable[[int, dict[str, Any]], None] | None = None,
    on_lock2_visible: Callable[[int, dict[str, Any]], None] | None = None,
    on_comic_visible: Callable[[int, dict[str, Any]], None] | None = None,
) -> None:
    """Drive one stage through the UI, respecting tap cooldowns and running per-slot hooks."""
    page.locator('[data-testid="btn-dispatch-continue"]').wait_for(state="visible", timeout=8000)
    page.locator('[data-testid="btn-dispatch-continue"]').click()

    last_tap_ts = 0.0
    slot_idx = -1
    seen_slots: set[str] = set()
    wrong_done = False

    def _wait_ready_for_tap(entered_subphase_ts: float) -> None:
        # Respect both 400ms post-swap guard (since entering subPhase) and 1200ms tap cooldown
        since_swap = time.monotonic() - entered_subphase_ts
        since_tap = time.monotonic() - last_tap_ts
        wait_sec = max(0.48 - since_swap, 1.26 - since_tap)
        if wait_sec > 0:
            page.wait_for_timeout(int(wait_sec * 1000))

    while True:
        reward_locator = page.locator('[data-testid="reward-equip-view"]')
        lock1_locator = page.locator('[data-testid="lock1-panel"]')
        lock2_locator = page.locator('[data-testid="lock2-panel"]')
        eco_locator = page.locator('[data-testid="eco-comic"]')

        page.wait_for_function(
            """() => {
                if (document.querySelector('[data-testid="reward-equip-view"]')) return true;
                const root = document.getElementById('app-root');
                const sub = root ? root.dataset.subPhase : '';
                return ['LOCK1_RELATION', 'LOCK2_TENFRAME', 'ECO_COMIC'].includes(sub);
            }""",
            timeout=15000,
        )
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
            page.locator(f'[data-testid="eco-opt-{correct_opt}"]').click()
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
                page.locator(f'[data-testid="lock1-opt-{wrong_op}"]').click()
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

            page.locator(f'[data-testid="lock1-opt-{lock1_ans}"]').click()
            last_tap_ts = time.monotonic()
            try:
                lock2_locator.wait_for(state="visible", timeout=6000)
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
            page.locator(f'[data-lock2-val="{lock2_ans}"]').click()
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
            page.locator(f'[data-lock2-val="{lock2_ans}"]').click()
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
def test_s6_s20_full_curriculum_and_diagnostics(
    isolated_s6_s20_server: str, engine_name: str
) -> None:
    """Verify Ch2-4 (S6-S20), 4-chapter tabs, zhuyin bounding boxes, and /parent/status."""
    base_url = isolated_s6_s20_server

    with urlopen(f"{base_url}/openapi.json", timeout=5.0) as resp:
        openapi_schema = json.loads(resp.read().decode("utf-8"))

    with urlopen(f"{base_url}/healthz", timeout=5.0) as resp:
        health_data = json.loads(resp.read().decode("utf-8"))
        assert health_data["active_pack_version"] == "v1.2.0"
        assert health_data["font_source"] == "BpmfGenSenRounded-Regular"
        assert health_data["ivs_verified"] is True

    console_errors: list[str] = []
    page_errors: list[str] = []
    unexpected_http_errors: list[str] = []
    captured_variants: list[dict[str, Any]] = []

    expected_probe_401_paths = {
        "/api/v1/parent/overview",
        "/api/v1/parent/settings",
        "/api/v1/profiles",
    }

    with sync_playwright() as pw:
        browser_type = getattr(pw, engine_name)
        browser = browser_type.launch(headless=True)
        context = browser.new_context(viewport={"width": 1280, "height": 800})
        page = context.new_page()

        page.on(
            "console",
            lambda msg: console_errors.append(msg.text) if msg.type == "error" else None,
        )
        page.on("pageerror", lambda err: page_errors.append(str(err)))

        def on_response(response: Any) -> None:
            url = response.url
            if not url.startswith(base_url):
                return
            path = url[len(base_url) :].split("?", 1)[0]
            if not (path.startswith("/api/") or path == "/healthz"):
                return
            if response.status >= 400:
                if not (response.status == 401 and path in expected_probe_401_paths):
                    unexpected_http_errors.append(f"{response.status} {path}")
                return
            if "application/json" not in response.headers.get("content-type", ""):
                return
            try:
                body = response.json()
            except Exception:
                return

            method = response.request.method.upper()
            _validate_against_openapi(openapi_schema, method, path, body)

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

        page.on("response", on_response)

        # 1. Parent login: set 30-min turn soft cap so 15 stages never hit 10-min cap, get pair code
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

        # 3. Login as twin_a (S1-S5 cleared -> must land on Chapter 2 with S6 unlocked)
        page.locator('[data-testid="twin-login-twin_a"]').click()
        page.locator('[data-testid="stage-map"]').wait_for(state="visible", timeout=8000)

        for ch in range(1, 11):
            tab = page.locator(f'[data-testid="chapter-tab-{ch}"]')
            expect(tab).to_be_visible()
            box = tab.bounding_box()
            assert box is not None and box["height"] >= 64.0
        expect(page.locator('[data-testid="chapter-tab-2"]')).to_have_attribute(
            "aria-selected", "true"
        )

        # Verify 5-card single-row layout & .mq-stage-zh non-clipping across all 4 chapters
        for ch in (1, 3, 4, 2):
            page.locator(f'[data-testid="chapter-tab-{ch}"]').click()
            expect(page.locator(f'[data-testid="chapter-tab-{ch}"]')).to_have_attribute(
                "aria-selected", "true"
            )
            _assert_chapter_grid_single_row_5_cards(page, ch)
            _assert_vertical_zh_not_clipped(
                page,
                ".mq-stage-zh",
                card_selector=".mq-stage-card",
            )

        # 4. Verify switching player (twin_a -> twin_b) resets activeChapter cleanly to Chapter 1
        page.locator("#btn-switch-player").click()
        page.locator('[data-testid="twin-login-twin_b"]').wait_for(state="visible", timeout=8000)
        page.locator('[data-testid="twin-login-twin_b"]').click()
        page.locator('[data-testid="stage-map"]').wait_for(state="visible", timeout=8000)
        expect(page.locator('[data-testid="chapter-tab-1"]')).to_have_attribute(
            "aria-selected", "true"
        )
        _assert_chapter_grid_single_row_5_cards(page, 1)

        # Switch back to twin_a -> lands cleanly on Chapter 2 with S6 unlocked
        page.locator("#btn-switch-player").click()
        page.locator('[data-testid="twin-login-twin_a"]').wait_for(state="visible", timeout=8000)
        page.locator('[data-testid="twin-login-twin_a"]').click()
        page.locator('[data-testid="stage-map"]').wait_for(state="visible", timeout=8000)
        expect(page.locator('[data-testid="chapter-tab-2"]')).to_have_attribute(
            "aria-selected", "true"
        )

        def _finish_reward_and_return_map() -> None:
            page.locator('[data-testid="reward-equip-view"]').wait_for(
                state="visible", timeout=8000
            )
            page.locator('[data-testid="btn-locker-done"]').click()
            page.locator('[data-testid="stage-map"]').wait_for(state="visible", timeout=8000)

        # ===== CHAPTER 2 (S6-S10) =====
        # S6: no-carry 2d add, place-value-board, .mq-story-zh + .zh-tcu non-clipping
        s6_story_checked = False

        def _check_s6_lock1(_slot: int, _v: dict[str, Any]) -> None:
            nonlocal s6_story_checked
            expect(page.locator('[data-testid="place-value-board"]')).to_be_visible()
            assert page.locator('[data-testid="story-panels"] .mq-pill').count() >= 1
            if not s6_story_checked:
                _assert_vertical_zh_not_clipped(
                    page,
                    ".mq-story-zh",
                    card_selector=".mq-story-panel",
                    require_tcu=True,
                )
                s6_story_checked = True

        page.locator('[data-testid="btn-start-stg_math_add2d_nocarry_006"]').click()
        _solve_stage_s6_s20(page, captured_variants, on_lock1_visible=_check_s6_lock1)
        assert s6_story_checked
        _finish_reward_and_return_map()

        # S7: carry 10-to-1 bundle (carry-bundle-10) verified on wrong-answer CLOSURE_DEMO
        carry_bundle_seen = False

        def _check_s7_closure(_slot: int, _v: dict[str, Any]) -> None:
            nonlocal carry_bundle_seen
            expect(page.locator('[data-testid="place-value-board"]')).to_be_visible()
            expect(page.locator('[data-testid="carry-bundle-10"]')).to_be_visible()
            carry_bundle_seen = True

        page.locator('[data-testid="btn-start-stg_math_add2d_carry_007"]').click()
        _solve_stage_s6_s20(
            page,
            captured_variants,
            wrong_on_slot_index=0,
            on_closure_demo=_check_s7_closure,
        )
        assert carry_bundle_seen
        _finish_reward_and_return_map()

        # S8: borrow 1-to-10 break (borrow-break-ten) on Slot 2 CLOSURE_DEMO
        borrow_break_seen = False

        def _check_s8_closure(_slot: int, _v: dict[str, Any]) -> None:
            nonlocal borrow_break_seen
            expect(page.locator('[data-testid="place-value-board"]')).to_be_visible()
            expect(page.locator('[data-testid="borrow-break-ten"]')).to_be_visible()
            borrow_break_seen = True

        page.locator('[data-testid="btn-start-stg_math_sub2d_008"]').click()
        _solve_stage_s6_s20(
            page,
            captured_variants,
            wrong_on_slot_index=1,
            on_closure_demo=_check_s8_closure,
        )
        assert borrow_break_seen
        _finish_reward_and_return_map()

        # S9: 2-digit life + quiet-public comic (eco_comic theme badge)
        s9_comic_seen = False

        def _check_s9_comic(_slot: int, _v: dict[str, Any]) -> None:
            nonlocal s9_comic_seen
            badge = page.locator('[data-testid="eco-theme-badge"]').inner_text()
            assert "輕聲細語" in badge, f"Unexpected S9 comic badge: {badge}"
            _assert_vertical_zh_not_clipped(
                page, ".mq-eco-zh", card_selector='[data-testid="eco-comic"]'
            )
            s9_comic_seen = True

        page.locator('[data-testid="btn-start-stg_math_2d_quiet_009"]').click()
        _solve_stage_s6_s20(page, captured_variants, on_comic_visible=_check_s9_comic)
        assert s9_comic_seen
        _finish_reward_and_return_map()

        # S10: Chapter 2 4-armor boss (boss_noise_bot)
        s10_boss_checked = False

        def _check_s10_boss(_slot: int, _v: dict[str, Any]) -> None:
            nonlocal s10_boss_checked
            if not s10_boss_checked:
                expect(page.locator('[data-testid="boss-arena"]')).to_be_visible()
                expect(
                    page.locator('[data-testid="boss-arena"] img[src*="boss_noise_bot.svg"]')
                ).to_be_visible()
                assert (
                    page.locator(
                        '[data-testid="boss-arena"] .mq-armor-plate[data-intact="true"]'
                    ).count()
                    == 4
                )
                s10_boss_checked = True

        page.locator('[data-testid="btn-start-stg_math_boss_ch2_010"]').click()
        _solve_stage_s6_s20(page, captured_variants, on_lock1_visible=_check_s10_boss)
        assert s10_boss_checked
        _finish_reward_and_return_map()

        # ===== CHAPTER 3 (S11-S15) =====
        page.locator('[data-testid="chapter-tab-3"]').click()
        expect(page.locator('[data-testid="chapter-tab-3"]')).to_have_attribute(
            "aria-selected", "true"
        )

        # S11: group_array_svg.js + Lock 1 mul vs add
        s11_checked = False

        def _check_s11(_slot: int, _v: dict[str, Any]) -> None:
            nonlocal s11_checked
            expect(page.locator('[data-testid="group-array-board"]')).to_be_visible()
            expect(page.locator('[data-testid="lock1-opt-mul"]')).to_be_visible()
            expect(page.locator('[data-testid="lock1-opt-add"]')).to_be_visible()
            s11_checked = True

        page.locator('[data-testid="btn-start-stg_math_mul_2_5_011"]').click()
        _solve_stage_s6_s20(page, captured_variants, on_lock1_visible=_check_s11)
        assert s11_checked
        _finish_reward_and_return_map()

        # S12: mul 3 & 4
        page.locator('[data-testid="btn-start-stg_math_mul_3_4_012"]').click()
        _solve_stage_s6_s20(page, captured_variants)
        _finish_reward_and_return_map()

        # S13: mul 6-9 with 5-split dashed hint (mul-5split-hint)
        s13_split_seen = False

        def _check_s13_split(_slot: int, _v: dict[str, Any]) -> None:
            nonlocal s13_split_seen
            expect(page.locator('[data-testid="group-array-board"]')).to_be_visible()
            expect(page.locator('[data-testid="mul-5split-hint"]')).to_be_visible()
            s13_split_seen = True

        page.locator('[data-testid="btn-start-stg_math_mul_6_9_013"]').click()
        _solve_stage_s6_s20(page, captured_variants, on_lock1_visible=_check_s13_split)
        assert s13_split_seen
        _finish_reward_and_return_map()

        # S14: mul life + safety comic
        s14_comic_seen = False

        def _check_s14_comic(_slot: int, _v: dict[str, Any]) -> None:
            nonlocal s14_comic_seen
            badge = page.locator('[data-testid="eco-theme-badge"]').inner_text()
            assert "自我保護" in badge, f"Unexpected S14 comic badge: {badge}"
            _assert_vertical_zh_not_clipped(
                page, ".mq-eco-zh", card_selector='[data-testid="eco-comic"]'
            )
            s14_comic_seen = True

        page.locator('[data-testid="btn-start-stg_math_mul_safety_014"]').click()
        _solve_stage_s6_s20(page, captured_variants, on_comic_visible=_check_s14_comic)
        assert s14_comic_seen
        _finish_reward_and_return_map()

        # S15: Chapter 3 4-armor boss (boss_maze_drone)
        s15_boss_checked = False

        def _check_s15_boss(_slot: int, _v: dict[str, Any]) -> None:
            nonlocal s15_boss_checked
            if not s15_boss_checked:
                expect(
                    page.locator('[data-testid="boss-arena"] img[src*="boss_maze_drone.svg"]')
                ).to_be_visible()
                assert (
                    page.locator(
                        '[data-testid="boss-arena"] .mq-armor-plate[data-intact="true"]'
                    ).count()
                    == 4
                )
                s15_boss_checked = True

        page.locator('[data-testid="btn-start-stg_math_boss_ch3_015"]').click()
        _solve_stage_s6_s20(page, captured_variants, on_lock1_visible=_check_s15_boss)
        assert s15_boss_checked
        _finish_reward_and_return_map()

        # ===== CHAPTER 4 (S16-S20) =====
        page.locator('[data-testid="chapter-tab-4"]').click()
        expect(page.locator('[data-testid="chapter-tab-4"]')).to_have_attribute(
            "aria-selected", "true"
        )

        # S16: Clock hour & half-hour (clock-board, clock-svg, hour/minute hands, hideCountPill)
        s16_clock_checked = False

        def _check_s16_clock(_slot: int, _v: dict[str, Any]) -> None:
            nonlocal s16_clock_checked
            expect(page.locator('[data-testid="clock-board"]')).to_be_visible()
            expect(page.locator('[data-testid="clock-svg"]')).to_be_visible()
            hour_hand = page.locator('[data-testid="clock-hour-hand"]')
            minute_hand = page.locator('[data-testid="clock-minute-hand"]')
            expect(hour_hand).to_be_attached()
            expect(minute_hand).to_be_attached()
            hands_ok = page.evaluate(
                """() => {
                    const h = document.querySelector('[data-testid="clock-hour-hand"]');
                    const m = document.querySelector('[data-testid="clock-minute-hand"]');
                    if (!h || !m) return false;
                    const hLen = Math.hypot(
                        Number(h.getAttribute('x2')) - Number(h.getAttribute('x1')),
                        Number(h.getAttribute('y2')) - Number(h.getAttribute('y1'))
                    );
                    const mLen = Math.hypot(
                        Number(m.getAttribute('x2')) - Number(m.getAttribute('x1')),
                        Number(m.getAttribute('y2')) - Number(m.getAttribute('y1'))
                    );
                    return hLen > 0 && mLen > hLen
                        && getComputedStyle(h).display !== 'none'
                        && getComputedStyle(m).display !== 'none';
                }"""
            )
            assert hands_ok, "Clock hour/minute hands must be rendered with minute > hour length"
            assert page.locator('[data-testid="story-panels"] .mq-pill').count() == 0, (
                "hideCountPill must suppress count pills on clock_face_v1 panels"
            )
            _assert_vertical_zh_not_clipped(
                page, ".mq-story-zh", card_selector=".mq-story-panel"
            )
            s16_clock_checked = True

        page.locator('[data-testid="btn-start-stg_clock_hour_half_016"]').click()
        _solve_stage_s6_s20(page, captured_variants, on_lock1_visible=_check_s16_clock)
        assert s16_clock_checked
        _finish_reward_and_return_map()

        # S17: 5-min & elapsed time (clock-elapsed-arc + "H:MM" Lock 2 options + hideCountPill)
        s17_elapsed_seen = False

        def _check_s17_lock2(slot_idx: int, variant: dict[str, Any]) -> None:
            nonlocal s17_elapsed_seen
            assert page.locator('[data-testid="story-panels"] .mq-pill').count() == 0
            if slot_idx == 1 or int(variant.get("payload", {}).get("elapsed_minutes", 0)) > 0:
                arc = page.locator('[data-testid="clock-elapsed-arc"]')
                expect(arc).to_be_attached()
                d_attr = arc.get_attribute("d") or ""
                assert d_attr.startswith("M "), f"Unexpected clock-elapsed-arc path: {d_attr}"
                opt0_text = page.locator('[data-testid="lock2-opt-0"]').inner_text()
                assert ":" in opt0_text, f"Expected H:MM option on elapsed clock, got {opt0_text}"
                s17_elapsed_seen = True

        page.locator('[data-testid="btn-start-stg_clock_5min_elapsed_017"]').click()
        _solve_stage_s6_s20(page, captured_variants, on_lock2_visible=_check_s17_lock2)
        assert s17_elapsed_seen
        _finish_reward_and_return_map()

        # S18: Basket division (div-basket, div-basket-items on CLOSURE_DEMO, Lock 1 div vs mul/add)
        s18_lock1_checked = False
        s18_items_seen = False

        def _check_s18_lock1(_slot: int, _v: dict[str, Any]) -> None:
            nonlocal s18_lock1_checked
            expect(
                page.locator('[data-testid="group-array-board"][data-layout="group_basket_div_v1"]')
            ).to_be_visible()
            assert page.locator('[data-testid="div-basket"]').count() >= 2
            expect(page.locator('[data-testid="lock1-opt-div"]')).to_be_visible()
            expect(page.locator('[data-testid="lock1-opt-mul"]')).to_be_visible()
            expect(page.locator('[data-testid="lock1-opt-add"]')).to_be_visible()
            s18_lock1_checked = True

        def _check_s18_closure(_slot: int, _v: dict[str, Any]) -> None:
            nonlocal s18_items_seen
            assert page.locator('[data-testid="div-basket-items"]').count() >= 2
            s18_items_seen = True

        page.locator('[data-testid="btn-start-stg_math_div_share_018"]').click()
        _solve_stage_s6_s20(
            page,
            captured_variants,
            wrong_on_slot_index=0,
            on_lock1_visible=_check_s18_lock1,
            on_closure_demo=_check_s18_closure,
        )
        assert s18_lock1_checked
        assert s18_items_seen
        _finish_reward_and_return_map()

        # S19: daily routine clock + share div + queue/traffic comic
        s19_comic_seen = False

        def _check_s19_comic(_slot: int, _v: dict[str, Any]) -> None:
            nonlocal s19_comic_seen
            badge = page.locator('[data-testid="eco-theme-badge"]').inner_text()
            assert "排隊與過馬路" in badge, f"Unexpected S19 comic badge: {badge}"
            _assert_vertical_zh_not_clipped(
                page, ".mq-eco-zh", card_selector='[data-testid="eco-comic"]'
            )
            s19_comic_seen = True

        page.locator('[data-testid="btn-start-stg_math_daily_traffic_019"]').click()
        _solve_stage_s6_s20(page, captured_variants, on_comic_visible=_check_s19_comic)
        assert s19_comic_seen
        _finish_reward_and_return_map()

        # S20: Final 4-armor boss (boss_time_dragon_mech) & ultimate gear unlock
        s20_boss_checked = False

        def _check_s20_boss(_slot: int, _v: dict[str, Any]) -> None:
            nonlocal s20_boss_checked
            if not s20_boss_checked:
                expect(
                    page.locator(
                        '[data-testid="boss-arena"] img[src*="boss_time_dragon_mech.svg"]'
                    )
                ).to_be_visible()
                assert (
                    page.locator(
                        '[data-testid="boss-arena"] .mq-armor-plate[data-intact="true"]'
                    ).count()
                    == 4
                )
                s20_boss_checked = True

        page.locator('[data-testid="btn-start-stg_math_boss_final_020"]').click()
        _solve_stage_s6_s20(page, captured_variants, on_lock1_visible=_check_s20_boss)
        assert s20_boss_checked

        # Verify S20 ultimate gear unlock & equip both parts
        page.locator('[data-testid="reward-equip-view"]').wait_for(state="visible", timeout=8000)
        hat_btn = page.locator('[data-testid="part-btn-hat_ultimate_hero"]')
        frame_btn = page.locator('[data-testid="part-btn-frame_ultimate_skyship"]')
        expect(hat_btn).to_be_visible()
        expect(frame_btn).to_be_visible()
        hat_btn.click()
        expect(hat_btn).to_have_attribute("data-equipped", "true", timeout=5000)
        frame_btn.click()
        expect(frame_btn).to_have_attribute("data-equipped", "true", timeout=5000)
        page.locator('[data-testid="btn-locker-done"]').click()
        page.locator('[data-testid="stage-map"]').wait_for(state="visible", timeout=8000)

        # ===== PARENT DIAGNOSTICS (/parent/status) =====
        page.goto(f"{base_url}/parent/status", wait_until="networkidle")
        page.locator('[data-testid="twin-metrics-twin_a"]').wait_for(state="visible", timeout=8000)
        expect(page.locator('[data-testid="parent-chapter-progress"]')).to_be_visible()

        for ch in range(1, 11):
            expect(page.locator(f'[data-testid="parent-chapter-tab-{ch}"]')).to_be_visible()

        for ch in range(1, 5):
            ch_tab = page.locator(f'[data-testid="parent-chapter-tab-{ch}"]')
            expect(ch_tab).to_be_visible()
            ch_tab.click()
            expect(ch_tab).to_have_attribute("aria-selected", "true")
            assert "5/5" in ch_tab.inner_text()
            for stg_id in CHAPTER_STAGE_IDS[ch]:
                row = page.locator(f'[data-testid="parent-stage-row-{stg_id}"]')
                expect(row).to_be_visible()
                expect(row).to_have_attribute("data-stage-status", "cleared")
                row_text = row.inner_text()
                assert "%" in row_text and "★" in row_text

        # S20 cleared -> Ch5 S21 is immediately available
        page.locator('[data-testid="parent-chapter-tab-5"]').click()
        expect(
            page.locator('[data-testid="parent-stage-row-stg_math_add3d_hundreds_021"]')
        ).to_have_attribute("data-stage-status", "available")

        # Verify twin_b tab remains strictly separate and un-cleared
        page.locator('[data-testid="twin-tab-twin_b"]').click()
        page.locator('[data-testid="twin-metrics-twin_b"]').wait_for(state="visible", timeout=5000)
        expect(page.locator('[data-testid="parent-chapter-tab-1"]')).to_be_visible()
        assert "0/5" in page.locator('[data-testid="parent-chapter-tab-1"]').inner_text()
        expect(
            page.locator('[data-testid="parent-stage-row-stg_math_addsub10_001"]')
        ).to_have_attribute("data-stage-status", "available")
        page.locator('[data-testid="parent-chapter-tab-2"]').click()
        expect(
            page.locator('[data-testid="parent-stage-row-stg_math_add2d_nocarry_006"]')
        ).to_have_attribute("data-stage-status", "locked")

        browser.close()

    real_console_errors = [
        err for err in console_errors if "the server responded with a status of 401" not in err
    ]
    assert unexpected_http_errors == [], f"Unexpected HTTP errors: {unexpected_http_errors}"
    assert real_console_errors == [], f"JS console errors detected: {real_console_errors}"
    assert page_errors == [], f"Uncaught page errors detected: {page_errors}"
