"""Playwright E2E Suite for Cute Paper Doll, Daily 3 Missions, Gift Unbox & SFX (M1-C).

Covers:
  - 10-layer Q-version paper-doll SVG Z-order & bounded pet_companion placement
  - STAGE_MAP daily 3-mission bar with zero negative/clinical wording
  - Mission 2 helper launch -> stage clear -> Mission 2 helper button hidden
  - Daily gift unbox modal + source="daily_gift" 1-tap equip without consuming locker visit
  - Gear Locker V2 layer tabs (preserved across equip), locked pastel silhouettes & 60s countdown
  - Parent dashboard sfx_enabled toggle persistence & parent-only reason_code display
  - prefers-reduced-motion: reduce disables animation durations cleanly
  - Zero console/page/unexpected HTTP errors across Chromium
"""

from __future__ import annotations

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

REPO_ROOT = Path(__file__).resolve().parents[2]
FORBIDDEN_CHILD_WORDS = ("錯題", "弱項", "補救", "表情分析", "困惑")


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _ensure_mock_content_pack() -> None:
    active_pack = REPO_ROOT / "content_packs" / "active_pack.json"
    if active_pack.is_file():
        return
    subprocess.run(
        [sys.executable, "-m", "tools.generate_placeholder_assets"],
        cwd=str(REPO_ROOT),
        check=True,
    )
    subprocess.run(
        [sys.executable, "-m", "tools.build_pack", "--version", "v1.0.0", "--mock-silence"],
        cwd=str(REPO_ROOT),
        check=True,
    )


@pytest.fixture(scope="function")
def isolated_cute_rewards_server(
    tmp_path_factory: pytest.TempPathFactory,
) -> Iterator[dict[str, Any]]:
    _ensure_mock_content_pack()
    tmp_dir = tmp_path_factory.mktemp("cute_rewards_e2e_server")
    port = _find_free_port()
    learning_db = tmp_dir / "learning.db"

    env = os.environ.copy()
    env.update(
        {
            "APP_HOST": "127.0.0.1",
            "APP_PORT": str(port),
            "VISION_ENABLED": "false",
            "TLS_CERT_FILE": "",
            "TLS_KEY_FILE": "",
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
        raise RuntimeError("Timed out waiting for isolated cute rewards server /healthz")

    try:
        yield {"base_url": base_url, "learning_db_path": learning_db}
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)


def _solve_stage_through_ui(page: Any, captured_variants: list[dict[str, Any]]) -> None:
    page.locator('[data-testid="btn-dispatch-continue"]').wait_for(state="visible", timeout=8000)
    page.locator('[data-testid="btn-dispatch-continue"]').click()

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
            timeout=12000,
        )

        if reward_locator.count() > 0 and reward_locator.is_visible():
            break

        page.wait_for_timeout(1250)
        if reward_locator.count() > 0 and reward_locator.is_visible():
            break

        current_variant = captured_variants[-1] if captured_variants else {}
        payload = current_variant.get("payload", {})

        if eco_locator.count() > 0 and eco_locator.is_visible():
            correct_opt = payload.get("correct_option_id")
            page.locator(f'[data-testid="eco-opt-{correct_opt}"]').click()
            page.wait_for_timeout(400)
            continue

        if lock1_locator.count() > 0 and lock1_locator.is_visible():
            lock1_ans = payload.get("lock1_answer")
            page.locator(f'[data-testid="lock1-opt-{lock1_ans}"]').click()
            lock2_locator.wait_for(state="visible", timeout=6000)
            page.wait_for_timeout(1300)

            current_variant = captured_variants[-1]
            payload = current_variant.get("payload", {})
            lock2_ans = payload.get("lock2_answer")
            page.locator(f'[data-lock2-val="{lock2_ans}"]').click()
            page.wait_for_timeout(400)
            continue

        if lock2_locator.count() > 0 and lock2_locator.is_visible():
            lock2_ans = payload.get("lock2_answer")
            page.locator(f'[data-lock2-val="{lock2_ans}"]').click()
            page.wait_for_timeout(400)


def test_cute_rewards_e2e(isolated_cute_rewards_server: dict[str, Any]) -> None:
    """Verify 10-layer paper doll, daily 3 missions, gift unbox, locker V2, SFX & parent view."""
    base_url = isolated_cute_rewards_server["base_url"]
    learning_db_path = Path(isolated_cute_rewards_server["learning_db_path"])

    # Seed a PUZZLED telemetry event on stg_math_addsub10_001 so Mission 2 selects it
    conn = sqlite3.connect(str(learning_db_path))
    try:
        now_ms = int(time.time() * 1000)
        conn.execute(
            """
            INSERT INTO telemetry_events (
                event_uuid, ts_ms, profile_id, device_id, session_id,
                content_version, stage_id, slot_id, variant_id,
                event_type, payload_json
            ) VALUES (
                'ev_e2e_puzzled_01', ?, 'twin_a', 'seed_dev', 'seed_sess',
                'v1.0.0', 'stg_math_addsub10_001', 'slot_1', 'var_1',
                'expression_reaction', '{"label":"PUZZLED"}'
            );
            """,
            (now_ms,),
        )
        conn.commit()
    finally:
        conn.close()

    console_errors: list[str] = []
    page_errors: list[str] = []
    unexpected_http_errors: list[str] = []
    captured_variants: list[dict[str, Any]] = []
    expected_401_paths = {
        "/api/v1/parent/overview",
        "/api/v1/parent/settings",
        "/api/v1/profiles",
    }

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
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
                if not (response.status == 401 and path in expected_401_paths):
                    unexpected_http_errors.append(f"{response.status} {path}")
                return
            if "application/json" not in (response.headers.get("content-type", "")):
                return
            try:
                body = response.json()
            except Exception:
                return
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

        page.on("response", on_response)

        # 1. Parent login & generate pair code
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

        # 2. Child workspace -> pair device -> check 10-layer SVG order -> login
        page.goto(f"{base_url}/", wait_until="networkidle")
        page.locator('[data-testid="input-pair-code"]').fill(pair_code)
        page.locator('[data-testid="btn-submit-pair"]').click()
        page.locator('[data-testid="fallback-twin-grid"]').wait_for(state="visible", timeout=8000)

        layers_login = page.evaluate(
            """() => {
                const svg = document.querySelector(
                    '[data-testid="twin-login-twin_a"] svg.mq-paper-doll-svg'
                );
                if (!svg) return [];
                return Array.from(svg.querySelectorAll('g[data-layer]')).map(
                    g => g.dataset.layer
                );
            }"""
        )
        assert layers_login == [
            "scene_bg",
            "vehicle_frame",
            "cape_back",
            "uniform_body",
            "face_portrait",
            "eyewear",
            "headgear",
            "chest_badge",
            "hand_prop",
            "pet_companion",
        ]

        page.locator('[data-testid="twin-login-twin_a"]').click()
        page.locator('[data-testid="stage-map"]').wait_for(state="visible", timeout=8000)

        # 3. Verify daily 3 missions bar & zero clinical/negative labels
        missions_bar = page.locator('[data-testid="daily-missions-bar"]')
        expect(missions_bar).to_be_visible()
        child_text = page.locator("#app-root").inner_text()
        for bad_word in FORBIDDEN_CHILD_WORDS:
            assert bad_word not in child_text, f"Forbidden word '{bad_word}' in child UI"

        helper_btn = page.locator('[data-testid="btn-mission-helper"]')
        expect(helper_btn).to_be_visible()
        assert helper_btn.get_attribute("data-target-stage") == "stg_math_addsub10_001"

        # 4. Launch Mission 2 via '去幫忙！' & clear stg_math_addsub10_001 with 3 stars
        helper_btn.click()
        _solve_stage_through_ui(page, captured_variants)
        expect(page.locator('[data-testid="part-btn-badge_rookie"]')).to_be_visible()
        page.locator('[data-testid="btn-locker-done"]').click()
        page.locator('[data-testid="stage-map"]').wait_for(state="visible", timeout=5000)

        # Mission 2 helper button is now hidden; gift CTA is visible
        assert page.locator('[data-testid="btn-mission-helper"]').count() == 0
        gift_cta = page.locator('[data-testid="btn-open-daily-gift"]')
        expect(gift_cta).to_be_visible()

        # 5. Open daily gift unbox modal & 1-tap equip with source="daily_gift"
        gift_cta.click()
        gift_modal = page.locator('[data-testid="daily-gift-unbox-modal"]')
        expect(gift_modal).to_be_visible(timeout=5000)
        expect(page.locator('[data-testid="gift-claimed-part-name"]')).to_be_visible(timeout=5000)

        equip_gift_btn = page.locator('[data-testid="btn-equip-daily-gift"]')
        expect(equip_gift_btn).to_be_visible()
        equip_gift_btn.click()
        expect(equip_gift_btn).to_be_disabled(timeout=5000)

        page.locator('[data-testid="btn-close-daily-gift"]').click()
        expect(gift_modal).to_have_count(0)
        expect(page.locator('[data-testid="btn-open-daily-gift"]')).to_have_count(0)

        # Locker must still be usable (daily_gift equip didn't consume locker visit)
        locker_btn = page.locator('[data-testid="btn-open-locker"]')
        expect(locker_btn).to_be_enabled()

        # 6. Open Gear Locker V2 -> check 60s countdown, layer tabs, locked silhouettes & pet box
        locker_btn.click()
        page.locator('[data-testid="gear-locker-view"]').wait_for(state="visible", timeout=5000)
        expect(page.locator('[data-testid="locker-countdown"]')).to_be_visible()

        layers_locker = page.evaluate(
            """() => {
                const svg = document.querySelector(
                    '[data-testid="gear-locker-view"] svg.mq-paper-doll-svg'
                );
                if (!svg) return [];
                return Array.from(svg.querySelectorAll('g[data-layer]')).map(
                    g => g.dataset.layer
                );
            }"""
        )
        assert len(layers_locker) == 10

        # Verify pet_companion bounded placement box (x=306, y=312, width=188, height=188)
        pet_box = page.evaluate(
            """() => {
                const sel =
                    '[data-testid="gear-locker-view"] svg.mq-paper-doll-svg ' +
                    'g[data-layer="pet_companion"] image';
                const img = document.querySelector(sel);
                if (!img) return null;
                return {
                    x: img.getAttribute('x'),
                    y: img.getAttribute('y'),
                    width: img.getAttribute('width'),
                    height: img.getAttribute('height'),
                };
            }"""
        )
        assert pet_box == {"x": "306", "y": "312", "width": "188", "height": "188"}

        # Switch to scene_bg tab and verify locked pastel silhouettes + unlock hints
        page.locator('[data-testid="layer-tab-scene_bg"]').click()
        expect(page.locator('[data-testid="layer-tab-scene_bg"]')).to_have_attribute(
            "aria-selected", "true"
        )
        bg_locked = page.locator('[data-testid="part-btn-bg_bamboo_forest"]')
        expect(bg_locked).to_be_visible()
        expect(bg_locked).to_have_attribute("data-locked", "true")
        assert "禮盒" in bg_locked.inner_text()

        # Switch to pet_companion tab, toggle unlocked pet and verify active layer filter stays
        page.locator('[data-testid="layer-tab-pet_companion"]').click()
        unlocked_pet = page.locator('.mq-part-btn[data-locked="false"]').first
        expect(unlocked_pet).to_be_visible()
        unlocked_pet.click()
        page.wait_for_timeout(300)
        expect(page.locator('[data-testid="layer-tab-pet_companion"]')).to_have_attribute(
            "aria-selected", "true"
        )

        page.locator('[data-testid="btn-locker-done"]').click()
        page.locator('[data-testid="stage-map"]').wait_for(state="visible", timeout=5000)
        expect(page.locator('[data-testid="btn-open-locker"]')).to_be_disabled()

        # 7. Parent Dashboard: sfx_enabled toggle persistence + parent-only reason_code
        page.goto(f"{base_url}/parent/status", wait_until="networkidle")
        page.locator('[data-testid="parent-daily-missions-card"]').wait_for(
            state="visible", timeout=8000
        )
        reason_el = page.locator('[data-testid="parent-mission-reason-code"]')
        expect(reason_el).to_be_visible()
        expect(reason_el).to_have_attribute("data-reason-code", "expression_puzzled")

        sfx_btn = page.locator('[data-testid="toggle-sfx-enabled"]')
        expect(sfx_btn).to_be_visible()
        sfx_btn.click()
        expect(page.locator('[data-testid="sfx-global-status"]')).to_contain_text(
            "靜音模式", timeout=5000
        )
        page.reload(wait_until="networkidle")
        expect(page.locator('[data-testid="sfx-global-status"]')).to_contain_text(
            "靜音模式", timeout=5000
        )

        # 8. Verify prefers-reduced-motion: reduce disables animation durations cleanly
        page.emulate_media(reduced_motion="reduce")
        page.goto(f"{base_url}/", wait_until="networkidle")
        page.locator('[data-testid="fallback-twin-grid"]').wait_for(
            state="visible", timeout=8000
        )
        anim_dur = page.evaluate(
            """() => {
                const el = document.querySelector('.mq-doll-idle');
                if (!el) return null;
                return getComputedStyle(el).animationDuration;
            }"""
        )
        assert anim_dur in {"0.01ms", "1e-05s", "0s"}, (
            f"Unexpected reduced-motion duration: {anim_dur}"
        )

        browser.close()

    real_console_errors = [
        err for err in console_errors if "the server responded with a status of 401" not in err
    ]
    assert unexpected_http_errors == [], f"Unexpected HTTP errors: {unexpected_http_errors}"
    assert real_console_errors == [], f"JS console errors: {real_console_errors}"
    assert page_errors == [], f"Uncaught page errors: {page_errors}"
