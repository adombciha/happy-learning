"""Playwright E2E Suite for V1.6.0 Chinese Reading Comprehension (chinese_quest_v1).

Tests triple-track zero vertical scroll at 1280x800 & 1024x768, Day-1 stg_zh_01
(block_build wrong -> closure -> L2 -> solve, condition_pick -> reward badge_zh_01),
stg_zh_02 (order_blocks), parent dashboard 國語理解 badge, and /dev/font-audit.
"""

from __future__ import annotations

import json
import os
import re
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

from tests.conftest import build_fast_v15_test_pack

REPO_ROOT = Path(__file__).resolve().parents[2]


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _pair_and_login_twin_a(page: Any, base_url: str) -> None:
    page.goto(f"{base_url}/parent/status", wait_until="networkidle")
    page.locator('[data-testid="input-parent-pin"]').fill("1234")
    page.locator('[data-testid="btn-parent-login"]').click()
    page.wait_for_selector('[data-testid="btn-gen-pair-code"]', timeout=8000)
    page.locator('[data-testid="btn-gen-pair-code"]').click()
    code_el = page.locator('[data-testid="pair-code-display"]')
    expect(code_el).to_contain_text(re.compile(r"\d{6}"), timeout=5000)
    m = re.search(r"\d{6}", code_el.inner_text())
    assert m is not None
    code = m.group(0)

    page.goto(f"{base_url}/", wait_until="networkidle")
    page.locator('[data-testid="input-pair-code"]').fill(code)
    page.locator('[data-testid="btn-submit-pair"]').click()
    page.wait_for_selector('[data-testid="twin-login-twin_a"]', timeout=8000)
    page.locator('[data-testid="twin-login-twin_a"]').click()
    page.wait_for_selector('[data-testid="stage-map"]', timeout=8000)


def _wait_for_chinese_ready(page: Any) -> None:
    skip_btn = page.locator('[data-testid="btn-dispatch-continue"]')
    for _ in range(25):
        if page.locator('[data-testid="chinese-quest"]').is_visible():
            break
        if skip_btn.is_visible():
            skip_btn.click()
        page.wait_for_timeout(120)
    expect(page.locator('[data-testid="chinese-quest"]')).to_be_visible(timeout=8000)
    page.wait_for_timeout(1350)


@pytest.fixture(scope="function")
def isolated_v16_server(tmp_path_factory: pytest.TempPathFactory) -> Iterator[dict[str, Any]]:
    tmp_dir = tmp_path_factory.mktemp("chinese_v16_e2e")
    packs_root = tmp_dir / "packs"
    active_pack_path = build_fast_v15_test_pack(packs_root, version="v1.6.0-e2e")
    learning_db = tmp_dir / "learning.db"
    port = _find_free_port()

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
            "ACTIVE_PACK_PATH": str(active_pack_path),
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
    deadline = time.time() + 15.0
    while time.time() < deadline:
        try:
            with urlopen(f"{base_url}/healthz", timeout=1.0) as resp:
                if resp.status == 200:
                    break
        except Exception:
            time.sleep(0.2)
    else:
        proc.terminate()
        raise RuntimeError("Isolated V1.6 E2E server failed to start.")

    try:
        yield {"base_url": base_url, "learning_db": learning_db, "packs_root": packs_root}
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


def _lookup_variant(packs_root: Path, pool_id: str, variant_id: str) -> dict[str, Any]:
    pool = json.loads((packs_root / "v1.6.0-e2e" / "pools" / f"{pool_id}.json").read_text("utf-8"))
    for v in pool["variants"]:
        if v["variant_id"] == variant_id:
            return dict(v)
    raise AssertionError(f"Variant {variant_id} not found in {pool_id}")


def test_chinese_quest_triple_band_scroll_blocks_order_and_badge(
    isolated_v16_server: dict[str, Any],
) -> None:
    base_url = isolated_v16_server["base_url"]
    learning_db: Path = isolated_v16_server["learning_db"]
    packs_root: Path = isolated_v16_server["packs_root"]

    def _active_variant_id() -> str:
        with sqlite3.connect(str(learning_db)) as conn:
            row = conn.execute(
                "SELECT boss_frame_json FROM active_encounter_checkpoint WHERE profile_id='twin_a';"
            ).fetchone()
            return str(json.loads(row[0])["active_variant_id"])

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 1280, "height": 800})
        page = context.new_page()

        _pair_and_login_twin_a(page, base_url)

        # Triple-track band must stay ZERO vertical scroll at BOTH 1280x800 and 1024x768
        for vp in ({"width": 1280, "height": 800}, {"width": 1024, "height": 768}):
            page.set_viewport_size(vp)
            page.wait_for_timeout(150)
            scroll_info = page.evaluate(
                """() => ({
                    sh: document.documentElement.scrollHeight,
                    ih: window.innerHeight,
                    sw: document.documentElement.scrollWidth,
                    iw: window.innerWidth,
                })"""
            )
            assert scroll_info["sh"] <= scroll_info["ih"], (
                f"Stage Map vertical overflow at {vp}: {scroll_info}"
            )
            assert scroll_info["sw"] <= scroll_info["iw"], (
                f"Stage Map horizontal overflow at {vp}: {scroll_info}"
            )

        page.set_viewport_size({"width": 1280, "height": 800})
        band = page.locator('[data-testid="logic-stage-band"]')
        cls = band.get_attribute("class") or ""
        assert "has-dual-tracks" in cls and "has-triple-tracks" in cls

        # Start Day-1 unlocked stg_zh_01 (wish-list animal block_build!)
        page.locator('[data-testid="btn-start-stg_zh_01"]').click()
        _wait_for_chinese_ready(page)
        expect(page.locator('[data-testid="chinese-quest"]')).to_have_attribute(
            "data-mode", "block_build"
        )
        expect(page.locator('[data-testid="zh-story-box"]')).to_be_visible()
        expect(page.locator('[data-testid="zh-question-box"]')).to_be_visible()

        # Intentionally place in a wrong empty cell -> closure banner
        v1 = _lookup_variant(packs_root, "pool_zh_01_01", _active_variant_id())
        bid1 = v1["payload"]["blocks"][0]["block_id"]
        exp_r, exp_c = v1["payload"]["expected_placements"][bid1]
        wrong_cell = page.locator(
            f'button[data-grid-row]:not([data-testid="zh-cell-{exp_r}-{exp_c}"])'
        ).first
        wrong_cell.click()
        page.locator('[data-testid="btn-zh-submit"]').click()
        expect(page.locator('[data-testid="zh-closure-banner"]')).to_be_visible(timeout=5000)
        page.wait_for_timeout(2400)
        _wait_for_chinese_ready(page)

        # Solve swapped block_build variant
        v1b = _lookup_variant(packs_root, "pool_zh_01_01", _active_variant_id())
        bid1b = v1b["payload"]["blocks"][0]["block_id"]
        er, ec = v1b["payload"]["expected_placements"][bid1b]
        page.locator(f'[data-testid="zh-block-{bid1b}"]').click()
        page.locator(f'[data-testid="zh-cell-{er}-{ec}"]').click()
        page.locator('[data-testid="btn-zh-submit"]').click()
        page.wait_for_timeout(500)
        _wait_for_chinese_ready(page)

        # Slot 2: condition_pick
        expect(page.locator('[data-testid="chinese-quest"]')).to_have_attribute(
            "data-mode", "condition_pick"
        )
        v2 = _lookup_variant(packs_root, "pool_zh_01_02", _active_variant_id())
        for eid in v2["payload"]["expected_ids"]:
            page.locator(f'[data-testid="zh-cond-{eid}"]').click()
        page.locator('[data-testid="btn-zh-submit"]').click()

        # Cleared -> REWARD_EQUIP shows badge_zh_01
        expect(page.locator('[data-testid="reward-equip-view"]')).to_be_visible(timeout=8000)
        expect(page.locator('[data-testid="part-btn-badge_zh_01"]')).to_be_visible(timeout=5000)
        page.locator('[data-testid="btn-locker-done"]').click()
        expect(page.locator('[data-testid="stage-map"]')).to_be_visible(timeout=8000)

        # Ch2 stg_zh_02 (order_blocks) is now unlocked & playable
        page.locator('[data-testid="chapter-tab-2"]').click()
        btn_z2 = page.locator('[data-testid="btn-start-stg_zh_02"]')
        expect(btn_z2).to_be_enabled(timeout=5000)
        btn_z2.click()
        _wait_for_chinese_ready(page)
        expect(page.locator('[data-testid="chinese-quest"]')).to_have_attribute(
            "data-mode", "order_blocks"
        )
        vz2 = _lookup_variant(packs_root, "pool_zh_02_01", _active_variant_id())
        for bid in vz2["payload"]["expected_order"]:
            page.locator(f'[data-testid="zh-order-block-{bid}"]').click()
        page.locator('[data-testid="btn-zh-submit"]').click()
        page.wait_for_timeout(500)
        _wait_for_chinese_ready(page)

        # Parent dashboard shows 國語理解 badge on stg_zh_01
        page.goto(f"{base_url}/parent/status", wait_until="networkidle")
        expect(page.locator('[data-testid="chinese-badge-stg_zh_01"]')).to_be_visible(
            timeout=5000
        )

        # Font audit loads cleanly
        page.goto(f"{base_url}/dev/font-audit", wait_until="networkidle")
        expect(page.locator("body")).to_contain_text("許願動物擺積木")

        browser.close()
