"""Milestone M5 E2E Playwright Suite for V1.3 Rule-Based Reasoning Puzzles.

Runs against an isolated Uvicorn server with temporary SQLite DBs in tmp_path and an
ephemeral free port, leaving data/learning.db, data/biometrics.db, and
content_packs/active_pack.json (v1.3.0) completely untouched.
"""

from __future__ import annotations

import copy
import json
import os
import socket
import sqlite3
import subprocess
import sys
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from urllib.request import urlopen

import pytest
from playwright.sync_api import expect, sync_playwright

from app.services.puzzle_engine import (
    evaluate_math_path_payload,
    solve_rule_grid_unique_naked_single,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
ACTIVE_PACK_PATH = REPO_ROOT / "content_packs" / "active_pack.json"


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _safe_click(page: Any, locator: Any, *, settled_js: str | None = None) -> None:
    locator.scroll_into_view_if_needed()
    page.wait_for_timeout(40)
    locator.click()
    if settled_js is not None:
        try:
            page.wait_for_function(settled_js, timeout=1500)
        except Exception:
            if locator.count() > 0 and locator.is_visible() and locator.is_enabled():
                locator.dispatch_event("pointerup")


@pytest.fixture(scope="function")
def isolated_v13_server(tmp_path_factory: pytest.TempPathFactory) -> Iterator[dict[str, Any]]:
    """Spawn an isolated Uvicorn server pointing read-only at v1.3.0 active_pack.json."""
    if not ACTIVE_PACK_PATH.is_file():
        pytest.skip("content_packs/active_pack.json missing")
    active_meta = json.loads(ACTIVE_PACK_PATH.read_text(encoding="utf-8"))
    if active_meta.get("active_version") not in {"v1.3.0", "v1.4.0"}:
        pytest.skip("v1.3.0/v1.4.0 pack not active")

    tmp_dir = tmp_path_factory.mktemp("logic_v13_e2e")
    port = _find_free_port()
    learning_db = tmp_dir / "learning.db"

    env = os.environ.copy()
    env.update(
        {
            "APP_HOST": "127.0.0.1",
            "APP_PORT": str(port),
            "VISION_ENABLED": "false",
            "LEARNING_DB_PATH": str(learning_db),
            "BIOMETRICS_DB_PATH": str(tmp_dir / "biometrics.db"),
            "BACKUP_DIR": str(tmp_dir / "backups"),
            "AVATAR_DIR": str(tmp_dir / "avatars"),
            "ACTIVE_PACK_PATH": str(ACTIVE_PACK_PATH),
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

    # Seed S1-S2 & S6-S7 cleared for twin_a so Ch1 & Ch2 logic challenges are immediately available
    conn = sqlite3.connect(str(learning_db))
    try:
        for stg_id in (
            "stg_math_addsub10_001",
            "stg_math_add20_002",
            "stg_math_add2d_nocarry_006",
            "stg_math_add2d_carry_007",
        ):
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

    log_path = tmp_dir / "uvicorn.log"
    log_fh = log_path.open("w", encoding="utf-8")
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
        stdout=log_fh,
        stderr=subprocess.STDOUT,
    )

    base_url = f"http://127.0.0.1:{port}"
    deadline = time.monotonic() + 20.0
    ready = False
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            log_fh.flush()
            out = log_path.read_text(encoding="utf-8", errors="replace")
            log_fh.close()
            raise RuntimeError(f"Uvicorn exited early:\n{out}")
        try:
            with urlopen(f"{base_url}/healthz", timeout=1.0) as resp:
                if resp.status == 200 and json.loads(resp.read().decode("utf-8")).get("core_ready"):
                    ready = True
                    break
        except Exception:
            pass
        time.sleep(0.2)

    if not ready:
        proc.terminate()
        proc.wait(timeout=5)
        log_fh.close()
        raise RuntimeError("Timed out waiting for isolated V1.3 E2E server")

    try:
        yield {"base_url": base_url, "learning_db": learning_db}
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)
        finally:
            log_fh.close()


def _assert_zero_vertical_scroll(page: Any, label: str) -> None:
    metrics = page.evaluate(
        """() => ({
            scrollH: document.documentElement.scrollHeight,
            innerH: window.innerHeight,
            scrollW: document.documentElement.scrollWidth,
            innerW: window.innerWidth,
        })"""
    )
    assert metrics["scrollH"] <= metrics["innerH"] + 1, f"{label} vertical scroll: {metrics}"
    assert metrics["scrollW"] <= metrics["innerW"] + 1, f"{label} horizontal scroll: {metrics}"


def _assert_min_box(page: Any, selector: str, min_w: float, min_h: float, label: str) -> None:
    loc = page.locator(selector)
    count = loc.count()
    assert count > 0, f"Missing {label} ({selector})"
    for idx in range(count):
        box = loc.nth(idx).bounding_box()
        assert box is not None, f"{label}[{idx}] has no bounding box"
        assert box["width"] >= min_w - 1.0 and box["height"] >= min_h - 1.0, (
            f"{label}[{idx}] too small: {box}, expected >= {min_w}x{min_h}"
        )


def _find_dead_end_move(
    payload: dict[str, Any], cells: list[list[str | None]], solution: list[list[str | None]]
) -> tuple[int, int, str] | None:
    """Find a locally legal placement that causes board_solvable=False."""
    n = int(payload["grid_size"])
    blocked = {(int(b["row"]), int(b["col"])) for b in payload.get("blocked_cells", [])}
    for r in range(n):
        for c in range(n):
            if (r, c) in blocked or cells[r][c] is not None:
                continue
            for sym in payload["symbol_set"]:
                if sym == solution[r][c]:
                    continue
                if any(cells[r][cc] == sym for cc in range(n)):
                    continue
                if any(cells[rr][c] == sym for rr in range(n)):
                    continue
                trial = copy.deepcopy(cells)
                trial[r][c] = sym
                sol = solve_rule_grid_unique_naked_single(payload, current_cells=trial)
                if not sol["board_solvable"]:
                    return (r, c, sym)
    return None


@pytest.mark.parametrize("viewport", [(1280, 800), (1024, 768)])
def test_logic_challenges_pure_tap_resume_and_parent_audit(
    isolated_v13_server: dict[str, Any], viewport: tuple[int, int]
) -> None:
    base_url = isolated_v13_server["base_url"]
    learning_db: Path = isolated_v13_server["learning_db"]
    vw, vh = viewport

    console_errors: list[str] = []
    page_errors: list[str] = []
    unexpected_http: list[str] = []
    captured_start_variants: list[dict[str, Any]] = []
    captured_attempts: list[dict[str, Any]] = []
    leaked_solution_grid: list[str] = []

    expected_probe_401 = {"/api/v1/parent/overview", "/api/v1/parent/settings", "/api/v1/profiles"}

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": vw, "height": vh})
        page = context.new_page()

        page.on(
            "console",
            lambda m: console_errors.append(m.text) if m.type == "error" else None,
        )
        page.on("pageerror", lambda err: page_errors.append(str(err)))

        def on_response(resp: Any) -> None:
            if not resp.url.startswith(base_url):
                return
            path = resp.url[len(base_url) :].split("?", 1)[0]
            if resp.status >= 400:
                if not (resp.status == 401 and path in expected_probe_401):
                    unexpected_http.append(f"{resp.status} {path}")
                return
            if (path.startswith("/api/") or path == "/healthz") and "application/json" in (
                resp.headers.get("content-type", "")
            ):
                txt = resp.text()
                if "solution_grid" in txt:
                    leaked_solution_grid.append(path)
                try:
                    body = json.loads(txt)
                except Exception:
                    return
                if (
                    path == "/api/v1/encounters/start"
                    and isinstance(body, dict)
                    and body.get("variant")
                ):
                    captured_start_variants.append(body["variant"])
                elif path == "/api/v1/encounters/attempt" and isinstance(body, dict):
                    captured_attempts.append(body)

        page.on("response", on_response)

        # 1. Parent login & pair code
        page.goto(f"{base_url}/parent/status", wait_until="networkidle")
        page.locator('[data-testid="input-parent-pin"]').fill("1234")
        page.locator('[data-testid="btn-parent-login"]').click()
        page.locator('[data-testid="twin-diagnostics-section"]').wait_for(
            state="visible", timeout=8000
        )
        page.locator('[data-testid="btn-gen-pair-code"]').click()
        page.wait_for_function(
            """() => {
                const el = document.querySelector('[data-testid="pair-code-display"]');
                return el && /^\\d{6}$/.test(el.textContent.trim());
            }""",
            timeout=5000,
        )
        pair_code = page.locator('[data-testid="pair-code-display"]').inner_text().strip()

        # 2. Pair child workspace & login as twin_a
        page.goto(f"{base_url}/", wait_until="networkidle")
        page.locator('[data-testid="input-pair-code"]').fill(pair_code)
        page.locator('[data-testid="btn-submit-pair"]').click()
        page.locator('[data-testid="fallback-twin-grid"]').wait_for(state="visible", timeout=8000)

        page.locator('[data-testid="twin-login-twin_b"]').click()
        page.locator('[data-testid="stage-map"]').wait_for(state="visible", timeout=8000)
        _safe_click(
            page,
            page.locator('[data-testid="chapter-tab-2"]'),
            settled_js=(
                '() => document.querySelector(\'[data-testid="chapter-tab-2"]\')'
                '?.getAttribute("aria-selected") === "true"'
            ),
        )
        locked_ch2_btn = page.locator('[data-testid="btn-start-stg_logic_grid3_easy_02"]')
        expect(locked_ch2_btn).to_be_disabled()
        expect(locked_ch2_btn).to_contain_text("第 7 關")
        assert "第 2 關" not in locked_ch2_btn.inner_text()

        _safe_click(
            page,
            page.locator("#btn-switch-player"),
            settled_js='() => !!document.querySelector("[data-testid=twin-login-twin_a]")',
        )
        page.locator('[data-testid="twin-login-twin_a"]').click()
        page.locator('[data-testid="stage-map"]').wait_for(state="visible", timeout=8000)

        # Verify Ch1 map: 10 chapter tabs, core-only 2/5 counter, logic band, zero vertical scroll
        expect(page.locator('[data-testid="chapter-tab-1"]')).to_contain_text("2/5 關")
        expect(page.locator('[data-testid="logic-stage-band"]')).to_be_visible()
        expect(page.locator('[data-testid="stage-card-stg_logic_hanoi2_01"]')).to_be_visible()
        _assert_zero_vertical_scroll(page, f"stage_map_{vw}x{vh}")

        # 3. Start Ch1 Hanoi (stg_logic_hanoi2_01): Show-One, Try-One onboarding
        _safe_click(
            page,
            page.locator('[data-testid="btn-start-stg_logic_hanoi2_01"]'),
            settled_js='() => document.getElementById("app-root")?.dataset.phase !== "STAGE_MAP"',
        )
        page.locator('[data-testid="btn-dispatch-continue"]').wait_for(
            state="visible", timeout=8000
        )
        _safe_click(
            page,
            page.locator('[data-testid="btn-dispatch-continue"]'),
            settled_js='() => !!document.querySelector("[data-testid=logic-onboarding]")',
        )
        expect(page.locator('[data-testid="logic-onboarding"]')).to_be_visible()
        _safe_click(
            page,
            page.locator('[data-testid="btn-onboarding-start"]'),
            settled_js='() => !!document.querySelector("[data-testid=hanoi-board]")',
        )
        page.locator('[data-testid="hanoi-board"]').wait_for(state="visible", timeout=5000)
        page.wait_for_timeout(450)  # Clear POST_SWAP_GUARD_MS (400ms)

        # Verify touch target sizes and zero vertical scroll on Hanoi board
        _assert_zero_vertical_scroll(page, f"hanoi_{vw}x{vh}")
        _assert_min_box(
            page, '[data-testid="puzzle-toolbar"] .mq-tool-btn', 64, 64, "hanoi_toolbar"
        )
        _assert_min_box(page, "[data-hanoi-peg]", 180, 240, "hanoi_peg")

        h_variant = captured_start_variants[-1]
        start_peg = int(h_variant["payload"]["start_peg"])
        goal_peg = int(h_variant["payload"]["goal_peg"])
        aux_peg = 3 - start_peg - goal_peg

        def _tap_peg(peg_idx: int) -> None:
            _safe_click(page, page.locator(f'[data-testid="hanoi-peg-{peg_idx}"]'))

        # Legal move 1: start -> aux
        _tap_peg(start_peg)
        expect(page.locator(f'[data-testid="hanoi-peg-{start_peg}"]')).to_have_attribute(
            "data-selected", "true"
        )
        _tap_peg(aux_peg)
        expect(page.locator('[data-testid="puzzle-step-seq"]')).to_contain_text("步數：1")
        page.wait_for_timeout(280)

        # Illegal RULE_BIG_ON_SMALL (disk 2 onto disk 1 at aux_peg) -> 3-stage revert
        _tap_peg(start_peg)
        _tap_peg(aux_peg)
        page.locator('[data-testid="rule-feedback-banner"]').wait_for(state="visible", timeout=3000)
        page.wait_for_timeout(1300)  # Wait for revert animation + 1200ms cooldown

        # 2nd consecutive violation -> LOGIC_RULE_CHECK 2-choice card
        _tap_peg(start_peg)
        _tap_peg(aux_peg)
        page.locator('[data-testid="rule-check-card"]').wait_for(state="visible", timeout=4000)
        page.wait_for_timeout(450)
        opt0_svg = page.locator('[data-testid="rule-check-opt-0"] svg').evaluate(
            "el => el.outerHTML"
        )
        opt1_svg = page.locator('[data-testid="rule-check-opt-1"] svg').evaluate(
            "el => el.outerHTML"
        )
        assert opt0_svg != opt1_svg, "Rule check options must render distinct visuals"
        rc_prompt = captured_attempts[-1]["rule_check_prompt"]
        correct_idx = next(
            idx for idx, opt in enumerate(rc_prompt["options"]) if opt.get("is_correct")
        )
        _safe_click(
            page,
            page.locator(f'[data-testid="rule-check-opt-{correct_idx}"]'),
            settled_js='() => !!document.querySelector("[data-testid=hanoi-board]")',
        )
        page.locator('[data-testid="hanoi-board"]').wait_for(state="visible", timeout=4000)
        expect(page.locator('[data-testid="puzzle-step-seq"]')).to_contain_text("步數：2")
        page.wait_for_timeout(280)

        # Test Undo + Reset toolbar buttons, then solve in 3 optimal moves
        _safe_click(page, page.locator('[data-testid="btn-puzzle-undo"]'))
        expect(page.locator('[data-testid="puzzle-step-seq"]')).to_contain_text("步數：3")
        page.wait_for_timeout(280)

        _safe_click(page, page.locator('[data-testid="btn-puzzle-reset"]'))
        expect(page.locator('[data-testid="puzzle-step-seq"]')).to_contain_text("步數：4")
        page.wait_for_timeout(280)

        for fp, tp in ((start_peg, aux_peg), (start_peg, goal_peg), (aux_peg, goal_peg)):
            _tap_peg(fp)
            _tap_peg(tp)
            page.wait_for_timeout(280)

        page.locator('[data-testid="reward-equip-view"]').wait_for(state="visible", timeout=8000)
        _safe_click(
            page,
            page.locator('[data-testid="btn-locker-done"]'),
            settled_js='() => !!document.querySelector("[data-testid=stage-map]")',
        )
        page.locator('[data-testid="stage-map"]').wait_for(state="visible", timeout=6000)
        # Verify checkpoint cleared after stage_cleared (no parked badge on Ch1 Hanoi card)
        expect(
            page.locator('[data-testid="stage-card-stg_logic_hanoi2_01"]')
        ).to_have_attribute("data-has-checkpoint", "false")
        expect(
            page.locator('[data-testid="stage-card-stg_logic_hanoi2_01"]')
        ).to_have_attribute("data-status", "cleared")

        # 4. Switch to Chapter 2 and start Rule Grid (stg_logic_grid3_easy_02)
        _safe_click(
            page,
            page.locator('[data-testid="chapter-tab-2"]'),
            settled_js=(
                '() => document.querySelector(\'[data-testid="chapter-tab-2"]\')'
                '?.getAttribute("aria-selected") === "true"'
            ),
        )
        _safe_click(
            page,
            page.locator('[data-testid="btn-start-stg_logic_grid3_easy_02"]'),
            settled_js='() => document.getElementById("app-root")?.dataset.phase !== "STAGE_MAP"',
        )
        page.locator('[data-testid="btn-dispatch-continue"]').wait_for(
            state="visible", timeout=8000
        )
        _safe_click(
            page,
            page.locator('[data-testid="btn-dispatch-continue"]'),
            settled_js='() => !!document.querySelector("[data-testid=logic-onboarding]")',
        )
        page.locator('[data-testid="logic-onboarding"]').wait_for(state="visible", timeout=5000)
        _safe_click(
            page,
            page.locator('[data-testid="btn-onboarding-start"]'),
            settled_js='() => !!document.querySelector("[data-testid=rule-grid-board]")',
        )
        page.locator('[data-testid="rule-grid-board"]').wait_for(state="visible", timeout=5000)
        page.wait_for_timeout(450)

        # Verify zero vertical scroll and >=64x64px cells/palette/toolbar on Rule Grid
        _assert_zero_vertical_scroll(page, f"grid_{vw}x{vh}")
        _assert_min_box(page, '[data-testid="puzzle-toolbar"] .mq-tool-btn', 64, 64, "grid_toolbar")
        _assert_min_box(page, '[data-grid-cell="true"]', 64, 64, "grid_cell")
        _assert_min_box(page, '[data-palette-symbol]', 64, 64, "grid_palette")

        # Verify Rule Grid uses 橫行/直行 (no 橫排/直排) and localized Chinese palette labels
        grid_card_text = page.locator('[data-testid="rule-puzzle-view"]').inner_text()
        assert "橫行" in grid_card_text and "直行" in grid_card_text
        assert "橫排" not in grid_card_text and "直排" not in grid_card_text
        cell0_aria = page.locator('[data-testid="grid-cell-0-0"]').get_attribute("aria-label") or ""
        assert "橫行" in cell0_aria and "橫排" not in cell0_aria
        palette_texts = page.locator(
            '[data-testid="grid-palette"] [data-palette-symbol]'
        ).all_inner_texts()
        for raw_sym in ("fish", "apple", "star", "bell", "leaf", "cookie", "berry", "carrot"):
            assert all(raw_sym not in txt.lower() for txt in palette_texts), palette_texts

        g_variant = captured_start_variants[-1]
        g_payload = g_variant["payload"]
        sol_info = solve_rule_grid_unique_naked_single(g_payload)
        assert sol_info["valid_setup"] is True and sol_info["solution_grid"] is not None
        solution_grid = sol_info["solution_grid"]
        given_set = {(int(g["row"]), int(g["col"])) for g in g_payload["given_cells"]}
        blocked_set = {(int(b["row"]), int(b["col"])) for b in g_payload.get("blocked_cells", [])}

        init_cells: list[list[str | None]] = [[None for _ in range(3)] for _ in range(3)]
        for g in g_payload["given_cells"]:
            init_cells[int(g["row"])][int(g["col"])] = str(g["symbol"])

        # Trigger RULE_DEAD_END if available, then Undo to recover
        dead_move = _find_dead_end_move(g_payload, init_cells, solution_grid)
        if dead_move is not None:
            dr, dc, dsym = dead_move
            _safe_click(page, page.locator(f'[data-testid="grid-symbol-{dsym}"]'))
            _safe_click(page, page.locator(f'[data-testid="grid-cell-{dr}-{dc}"]'))
            page.locator('[data-testid="grid-dead-end-warning"]').wait_for(
                state="visible", timeout=4000
            )
            page.wait_for_timeout(280)
            _safe_click(page, page.locator('[data-testid="btn-puzzle-undo"]'))
            expect(page.locator('[data-testid="grid-dead-end-warning"]')).to_have_count(0)
            page.wait_for_timeout(280)

        # Make 1 legal placement, then test Q3 resume bar & overwrite modal
        first_cell = next(
            (r, c)
            for r in range(3)
            for c in range(3)
            if (r, c) not in given_set and (r, c) not in blocked_set
        )
        fr, fc = first_cell
        fsym = str(solution_grid[fr][fc])
        _safe_click(page, page.locator(f'[data-testid="grid-symbol-{fsym}"]'))
        _safe_click(page, page.locator(f'[data-testid="grid-cell-{fr}-{fc}"]'))
        page.wait_for_timeout(280)

        # Back to map -> click another stage -> overwrite warning modal -> cancel
        _safe_click(
            page,
            page.locator("#btn-back-map"),
            settled_js='() => !!document.querySelector("[data-testid=stage-map]")',
        )
        _safe_click(
            page,
            page.locator('[data-testid="btn-start-stg_math_sub2d_008"]'),
            settled_js='() => !!document.querySelector("[data-testid=checkpoint-overwrite-modal]")',
        )
        expect(page.locator('[data-testid="checkpoint-overwrite-modal"]')).to_be_visible()
        _safe_click(
            page,
            page.locator('[data-testid="btn-cancel-overwrite"]'),
            settled_js='() => !document.querySelector("[data-testid=checkpoint-overwrite-modal]")',
        )

        # Reload session (re-entry) -> lands on STAGE_MAP with parked Ch2 grid highlighted
        page.reload(wait_until="networkidle")
        page.locator('[data-testid="twin-login-twin_b"]').click()
        page.locator('[data-testid="stage-map"]').wait_for(state="visible", timeout=8000)
        _safe_click(
            page,
            page.locator('[data-testid="chapter-tab-2"]'),
            settled_js=(
                '() => document.querySelector(\'[data-testid="chapter-tab-2"]\')'
                '?.getAttribute("aria-selected") === "true"'
            ),
        )
        locked_ch2_btn = page.locator('[data-testid="btn-start-stg_logic_grid3_easy_02"]')
        expect(locked_ch2_btn).to_be_disabled()
        expect(locked_ch2_btn).to_contain_text("第 7 關")
        assert "第 2 關" not in locked_ch2_btn.inner_text()

        _safe_click(
            page,
            page.locator("#btn-switch-player"),
            settled_js='() => !!document.querySelector("[data-testid=twin-login-twin_a]")',
        )
        page.locator('[data-testid="twin-login-twin_a"]').click()
        page.locator('[data-testid="stage-map"]').wait_for(state="visible", timeout=8000)
        expect(page.locator('[data-testid="parked-checkpoint-badge"]')).to_be_visible()

        # Verify twilight disables resume=false while keeping parked resume=true reachable
        conn = sqlite3.connect(str(learning_db))
        try:
            conn.execute(
                "UPDATE daily_usage_ledger SET status = 'twilight' WHERE profile_id = 'twin_a';"
            )
            conn.commit()
        finally:
            conn.close()

        # Re-login under twilight -> opens Q3 2-choice resume bar with restart disabled
        page.locator("#btn-switch-player").click()
        page.locator('[data-testid="twin-login-twin_b"]').click()
        page.locator('[data-testid="stage-map"]').wait_for(state="visible", timeout=8000)
        _safe_click(
            page,
            page.locator('[data-testid="chapter-tab-2"]'),
            settled_js=(
                '() => document.querySelector(\'[data-testid="chapter-tab-2"]\')'
                '?.getAttribute("aria-selected") === "true"'
            ),
        )
        locked_ch2_btn = page.locator('[data-testid="btn-start-stg_logic_grid3_easy_02"]')
        expect(locked_ch2_btn).to_be_disabled()
        expect(locked_ch2_btn).to_contain_text("第 7 關")
        assert "第 2 關" not in locked_ch2_btn.inner_text()

        _safe_click(
            page,
            page.locator("#btn-switch-player"),
            settled_js='() => !!document.querySelector("[data-testid=twin-login-twin_a]")',
        )
        page.locator('[data-testid="twin-login-twin_a"]').click()
        page.locator('[data-testid="stage-map"]').wait_for(state="visible", timeout=8000)
        _safe_click(
            page,
            page.locator('[data-testid="btn-start-stg_logic_grid3_easy_02"]'),
            settled_js='() => !!document.querySelector("[data-testid=logic-resume-bar]")',
        )
        expect(page.locator('[data-testid="logic-resume-bar"]')).to_be_visible()
        expect(page.locator('[data-testid="btn-resume-continue"]')).to_be_enabled()
        expect(page.locator('[data-testid="btn-resume-restart"]')).to_be_disabled()

        # Restore active quota and click "繼續上次盤面" -> skips dispatch straight to board
        conn = sqlite3.connect(str(learning_db))
        try:
            conn.execute(
                "UPDATE daily_usage_ledger SET status = 'active' WHERE profile_id = 'twin_a';"
            )
            conn.commit()
        finally:
            conn.close()

        _safe_click(
            page,
            page.locator('[data-testid="btn-resume-continue"]'),
            settled_js='() => !!document.querySelector("[data-testid=rule-grid-board]")',
        )
        page.locator('[data-testid="rule-grid-board"]').wait_for(state="visible", timeout=6000)
        page.wait_for_timeout(450)

        # Finish remaining cells of 3x3 Rule Grid to clear Ch2 challenge
        for r in range(3):
            for c in range(3):
                if (r, c) in given_set or (r, c) in blocked_set or (r, c) == (fr, fc):
                    continue
                sym = str(solution_grid[r][c])
                _safe_click(page, page.locator(f'[data-testid="grid-symbol-{sym}"]'))
                _safe_click(page, page.locator(f'[data-testid="grid-cell-{r}-{c}"]'))
                page.wait_for_timeout(280)

        page.locator('[data-testid="reward-equip-view"]').wait_for(state="visible", timeout=8000)

        # 5. Verify Parent Dashboard chapter_progress + 邏輯挑戰 badge & font_audit.html ivs_ok
        page.goto(f"{base_url}/parent/status", wait_until="networkidle")
        page.locator('[data-testid="twin-diagnostics-section"]').wait_for(
            state="visible", timeout=8000
        )
        expect(page.locator('[data-testid="parent-chapter-progress"]')).to_be_visible()
        expect(page.locator('[data-testid="logic-badge-stg_logic_hanoi2_01"]')).to_be_visible()
        scroll_w = page.evaluate(
            "() => document.documentElement.scrollWidth <= window.innerWidth + 1"
        )
        assert scroll_w, f"Parent dashboard horizontal overflow at {vw}x{vh}"

        page.goto(f"{base_url}/dev/font-audit", wait_until="networkidle")
        page.locator("#curriculum-grid .audit-item").first.wait_for(state="visible", timeout=8000)
        audit_summary = page.evaluate(
            """() => {
                const badges = Array.from(document.querySelectorAll('[data-ivs-ok]'));
                const failed = badges.filter(b => b.dataset.ivsOk !== 'true').length;
                return { total: badges.length, failed };
            }"""
        )
        assert audit_summary["total"] > 0 and audit_summary["failed"] == 0, audit_summary

        context.close()
        browser.close()

    real_console_errors = [
        err for err in console_errors if "the server responded with a status of 401" not in err
    ]
    assert real_console_errors == [], f"Console errors: {real_console_errors}"
    assert page_errors == [], f"Page errors: {page_errors}"
    assert unexpected_http == [], f"Unexpected HTTP >=400: {unexpected_http}"
    assert leaked_solution_grid == [], f"solution_grid leaked in: {leaked_solution_grid}"


@pytest.mark.parametrize("viewport", [(1280, 800), (1024, 768)])
def test_phase2_zone_zoom_math_path_and_reasoning_diagnostics(
    isolated_v13_server: dict[str, Any], viewport: tuple[int, int]
) -> None:
    """Verify Ch11-20 pager, math_path_v1, 6x6 zone_zoom, and parent reasoning diagnostics."""
    active_meta = json.loads(ACTIVE_PACK_PATH.read_text(encoding="utf-8"))
    if active_meta.get("active_version") != "v1.4.0":
        pytest.skip("v1.4.0 pack not active")

    base_url = isolated_v13_server["base_url"]
    learning_db: Path = isolated_v13_server["learning_db"]
    vw, vh = viewport

    # Seed S50, S51, S52, S76, S77 cleared so Ch11 math_path and Ch16 6x6 zone_zoom are unlocked
    conn = sqlite3.connect(str(learning_db))
    try:
        for stg_id in (
            "stg_math_boss_halfway_050",
            "stg_g3_add3d_carry_051",
            "stg_g3_add3d_cascade_052",
            "stg_g3_coin_sum_076",
            "stg_g3_coin_change_077",
        ):
            conn.execute(
                """
                INSERT OR REPLACE INTO stage_progress (
                    profile_id, stage_id, status, stars, independent_rate, cleared_at, updated_at
                ) VALUES ('twin_a', ?, 'cleared', 3, 1.0, 1000, 1000);
                """,
                (stg_id,),
            )
        conn.commit()
    finally:
        conn.close()

    console_errors: list[str] = []
    page_errors: list[str] = []
    unexpected_http: list[str] = []
    captured_start_variants: list[dict[str, Any]] = []
    expected_probe_401 = {"/api/v1/parent/overview", "/api/v1/parent/settings", "/api/v1/profiles"}

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": vw, "height": vh})
        page = context.new_page()

        page.on(
            "console",
            lambda m: console_errors.append(m.text) if m.type == "error" else None,
        )
        page.on("pageerror", lambda err: page_errors.append(str(err)))

        def on_response(resp: Any) -> None:
            if not resp.url.startswith(base_url):
                return
            path = resp.url[len(base_url) :].split("?", 1)[0]
            if resp.status >= 400:
                if not (resp.status == 401 and path in expected_probe_401):
                    unexpected_http.append(f"{resp.status} {path}")
                return
            if path == "/api/v1/encounters/start" and "application/json" in (
                resp.headers.get("content-type", "")
            ):
                body = json.loads(resp.text())
                if isinstance(body, dict) and body.get("variant"):
                    captured_start_variants.append(body["variant"])

        page.on("response", on_response)

        # 1. Parent login & pair code
        page.goto(f"{base_url}/parent/status", wait_until="networkidle")
        page.locator('[data-testid="input-parent-pin"]').fill("1234")
        page.locator('[data-testid="btn-parent-login"]').click()
        page.locator('[data-testid="twin-diagnostics-section"]').wait_for(
            state="visible", timeout=8000
        )
        page.locator('[data-testid="btn-gen-pair-code"]').click()
        page.wait_for_function(
            """() => {
                const el = document.querySelector('[data-testid="pair-code-display"]');
                return el && /^\\d{6}$/.test(el.textContent.trim());
            }""",
            timeout=5000,
        )
        pair_code = page.locator('[data-testid="pair-code-display"]').inner_text().strip()

        # 2. Pair child workspace & login as twin_a
        page.goto(f"{base_url}/", wait_until="networkidle")
        page.locator('[data-testid="input-pair-code"]').fill(pair_code)
        page.locator('[data-testid="btn-submit-pair"]').click()
        page.locator('[data-testid="fallback-twin-grid"]').wait_for(state="visible", timeout=8000)
        page.locator('[data-testid="twin-login-twin_a"]').click()
        page.locator('[data-testid="stage-map"]').wait_for(state="visible", timeout=8000)

        # Verify 20-chapter pager (Page 1 = Ch11-20) has zero vertical scroll
        expect(page.locator('[data-testid="chapter-pager"]')).to_be_visible()
        _safe_click(
            page,
            page.locator('[data-testid="chapter-page-1"]'),
            settled_js='() => !!document.querySelector(\'[data-testid="chapter-tab-11"]\')',
        )
        expect(page.locator('[data-testid="chapter-tab-20"]')).to_be_visible()
        _assert_zero_vertical_scroll(page, f"stage_map_ch11_20_{vw}x{vh}")

        # 3. Play Ch11 math_path_v1: out-of-order RULE_TOP_ONLY + losing branch RULE_DEAD_END + Undo
        _safe_click(
            page,
            page.locator('[data-testid="btn-start-stg_logic_mathpath_11"]'),
            settled_js='() => document.getElementById("app-root")?.dataset.phase !== "STAGE_MAP"',
        )
        page.locator('[data-testid="btn-dispatch-continue"]').wait_for(
            state="visible", timeout=8000
        )
        _safe_click(
            page,
            page.locator('[data-testid="btn-dispatch-continue"]'),
            settled_js='() => !!document.querySelector("[data-testid=logic-onboarding]")',
        )
        _safe_click(
            page,
            page.locator('[data-testid="btn-onboarding-start"]'),
            settled_js='() => !!document.querySelector("[data-testid=math-path-board]")',
        )
        page.locator('[data-testid="math-path-board"]').wait_for(state="visible", timeout=5000)
        page.wait_for_timeout(450)
        _assert_zero_vertical_scroll(page, f"math_path_{vw}x{vh}")

        mp_payload = captured_start_variants[-1]["payload"]
        ev = evaluate_math_path_payload(mp_payload)
        assert ev["winning_paths"] and ev["losing_paths"]
        lose_path = ev["losing_paths"][0][0]
        win_path = ev["winning_paths"][0][0]

        # Out-of-order tap on layer 1 before layer 0 -> RULE_TOP_ONLY feedback
        _safe_click(page, page.locator(f'[data-testid="math-path-node-1-{lose_path[1]}"]'))
        page.locator('[data-testid="rule-feedback-banner"]').wait_for(state="visible", timeout=3000)
        page.wait_for_timeout(1300)

        # Follow losing branch -> RULE_DEAD_END (Zero Game Over callout)
        for l_idx, nid in enumerate(lose_path):
            _safe_click(page, page.locator(f'[data-testid="math-path-node-{l_idx}-{nid}"]'))
            page.wait_for_timeout(320)
        page.locator('[data-testid="math-path-dead-end"]').wait_for(state="visible", timeout=4000)

        # Reset & follow winning branch
        _safe_click(page, page.locator('[data-testid="btn-puzzle-reset"]'))
        page.wait_for_timeout(320)
        for l_idx, nid in enumerate(win_path):
            _safe_click(page, page.locator(f'[data-testid="math-path-node-{l_idx}-{nid}"]'))
            page.wait_for_timeout(320)

        page.locator('[data-testid="reward-equip-view"]').wait_for(state="visible", timeout=8000)
        _safe_click(
            page,
            page.locator('[data-testid="btn-locker-done"]'),
            settled_js='() => !!document.querySelector("[data-testid=stage-map]")',
        )

        # 4. Play Ch16 6x6 rule_grid_v1 zone_zoom
        _safe_click(
            page,
            page.locator('[data-testid="chapter-tab-16"]'),
            settled_js=(
                '() => document.querySelector(\'[data-testid="chapter-tab-16"]\')'
                '?.getAttribute("aria-selected") === "true"'
            ),
        )
        _safe_click(
            page,
            page.locator('[data-testid="btn-start-stg_logic_grid6_easy_16"]'),
            settled_js='() => document.getElementById("app-root")?.dataset.phase !== "STAGE_MAP"',
        )
        page.locator('[data-testid="btn-dispatch-continue"]').wait_for(
            state="visible", timeout=8000
        )
        _safe_click(
            page,
            page.locator('[data-testid="btn-dispatch-continue"]'),
            settled_js='() => !!document.querySelector("[data-testid=rule-grid-board]")',
        )
        page.locator('[data-testid="rule-grid-board"]').wait_for(state="visible", timeout=5000)
        page.wait_for_timeout(450)
        _assert_zero_vertical_scroll(page, f"grid6_{vw}x{vh}")

        g_payload = captured_start_variants[-1]["payload"]
        sol_info = solve_rule_grid_unique_naked_single(g_payload)
        assert sol_info["valid_setup"] is True and sol_info["solution_grid"] is not None
        solution_grid = sol_info["solution_grid"]
        given_set = {(int(g["row"]), int(g["col"])) for g in g_payload["given_cells"]}
        blocked_set = {(int(b["row"]), int(b["col"])) for b in g_payload.get("blocked_cells", [])}
        empty_cells = [
            (r, c)
            for r in range(6)
            for c in range(6)
            if (r, c) not in given_set and (r, c) not in blocked_set
        ]

        if vw >= 960:
            expect(page.locator(".mq-grid-wrap.is-split")).to_be_visible()
        expect(page.locator('[data-testid="grid-zone-selector"]')).to_be_visible()
        for r, c in empty_cells:
            zone_id = f"z_{(r // 2) * 2}_{(c // 3) * 3}"
            if page.locator('[data-testid="grid-zone-selector"]').count() > 0:
                _safe_click(page, page.locator(f'[data-testid="grid-zone-{zone_id}"]'))
                page.locator('[data-testid="grid-mini-locator"]').wait_for(
                    state="visible", timeout=3000
                )
            sym = str(solution_grid[r][c])
            _safe_click(page, page.locator(f'[data-testid="grid-symbol-{sym}"]'))
            _safe_click(page, page.locator(f'[data-testid="grid-cell-{r}-{c}"]'))
            page.wait_for_timeout(240)
            if page.locator('[data-testid="grid-zone-back"]').count() > 0:
                _safe_click(page, page.locator('[data-testid="grid-zone-back"]'))
                page.wait_for_timeout(160)

        page.locator('[data-testid="reward-equip-view"]').wait_for(state="visible", timeout=8000)

        # 5. Verify Parent Dashboard 20 chapter tabs & reasoning diagnostics card
        page.goto(f"{base_url}/parent/status", wait_until="networkidle")
        page.locator('[data-testid="twin-diagnostics-section"]').wait_for(
            state="visible", timeout=8000
        )
        expect(page.locator('[data-testid="parent-chapter-tab-11"]')).to_be_visible()
        expect(page.locator('[data-testid="parent-chapter-tab-20"]')).to_be_visible()
        expect(page.locator('[data-testid="parent-reasoning-diagnostics"]')).to_be_visible()
        viol_val = int(page.locator('[data-testid="rd-total-violations"]').inner_text().strip())
        assert viol_val >= 1, f"Expected >= 1 puzzle violation in diagnostics, got {viol_val}"
        rd_rescue_txt = page.locator('[data-testid="rd-rescue-deadend"]').inner_text().strip()
        assert int(rd_rescue_txt.split("/")[-1].strip()) >= 1, rd_rescue_txt
        scroll_w = page.evaluate(
            "() => document.documentElement.scrollWidth <= window.innerWidth + 1"
        )
        assert scroll_w, f"Parent dashboard horizontal overflow at {vw}x{vh}"

        context.close()
        browser.close()

    real_console_errors = [
        err for err in console_errors if "the server responded with a status of 401" not in err
    ]
    assert real_console_errors == [], f"Console errors: {real_console_errors}"
    assert page_errors == [], f"Page errors: {page_errors}"
    assert unexpected_http == [], f"Unexpected HTTP >=400: {unexpected_http}"
