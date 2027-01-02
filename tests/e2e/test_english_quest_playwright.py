"""Playwright E2E Suite for V1.5.0 Dedicated English Track (english_quest_v1).

Builds a temporary mock-silence v1.5.0 pack inside tmp_path so
content_packs/active_pack.json (v1.4.2), data/learning.db, and data/biometrics.db
remain completely untouched.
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

from tests.conftest import build_fast_v15_test_pack

REPO_ROOT = Path(__file__).resolve().parents[2]


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _pair_and_login_twin_a(page: Any, base_url: str) -> None:
    import re

    page.goto(f"{base_url}/parent/status", wait_until="networkidle")
    page.locator('[data-testid="input-parent-pin"]').fill("1234")
    page.locator('[data-testid="btn-parent-login"]').click()
    page.wait_for_selector('[data-testid="btn-gen-pair-code"]', timeout=8000)
    page.locator('[data-testid="btn-gen-pair-code"]').click()
    code_el = page.locator('[data-testid="pair-code-display"]')
    expect(code_el).to_contain_text(re.compile(r"\d{6}"), timeout=5000)
    m = re.search(r"\d{6}", code_el.inner_text())
    assert m is not None, f"Pair code not found in {code_el.inner_text()!r}"
    code = m.group(0)

    page.goto(f"{base_url}/", wait_until="networkidle")
    page.locator('[data-testid="input-pair-code"]').fill(code)
    page.locator('[data-testid="btn-submit-pair"]').click()
    page.wait_for_selector('[data-testid="twin-login-twin_a"]', timeout=8000)
    page.locator('[data-testid="twin-login-twin_a"]').click()
    page.wait_for_selector('[data-testid="stage-map"]', timeout=8000)


def _wait_for_english_ready(page: Any) -> None:
    # Skip dispatch screen if visible
    skip_btn = page.locator('[data-testid="btn-dispatch-continue"]')
    for _ in range(20):
        if page.locator('[data-testid="english-quest"]').is_visible():
            break
        if skip_btn.is_visible():
            skip_btn.click()
        page.wait_for_timeout(120)
    expect(page.locator('[data-testid="english-quest"]')).to_be_visible(timeout=8000)
    # Wait for audio cue end so option buttons become enabled, plus 1200ms tap cooldown
    page.wait_for_function(
        """() => {
            const btn = document.querySelector('[data-eng-option]');
            return btn && !btn.disabled;
        }""",
        timeout=8000,
    )
    page.wait_for_timeout(1300)


@pytest.fixture(scope="function")
def isolated_v15_server(tmp_path_factory: pytest.TempPathFactory) -> Iterator[dict[str, Any]]:
    tmp_dir = tmp_path_factory.mktemp("english_v15_e2e")
    packs_root = tmp_dir / "packs"
    active_pack_path = build_fast_v15_test_pack(packs_root, version="v1.5.0-e2e")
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
            "--log-level",
            "warning",
        ],
        cwd=str(REPO_ROOT),
        env=env,
    )
    base_url = f"http://127.0.0.1:{port}"
    try:
        ready = False
        for _ in range(80):
            try:
                with urlopen(f"{base_url}/healthz", timeout=1) as resp:
                    if resp.status == 200:
                        ready = True
                        break
            except Exception:
                time.sleep(0.1)
        assert ready, "Isolated V1.5 server failed to start"
        yield {"base_url": base_url, "learning_db": learning_db, "packs_root": packs_root}
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


def _lookup_correct_option_from_pack(packs_root: Path, pool_id: str, variant_id: str) -> str:
    pool = json.loads((packs_root / "v1.5.0-e2e" / "pools" / f"{pool_id}.json").read_text("utf-8"))
    for v in pool["variants"]:
        if v["variant_id"] == variant_id:
            return str(v["payload"]["correct_option_id"])
    raise AssertionError(f"Variant {variant_id} not found in {pool_id}")


def test_english_quest_dual_band_scroll_wishlist_and_parent_badge(
    isolated_v15_server: dict[str, Any],
) -> None:
    base_url = isolated_v15_server["base_url"]
    learning_db: Path = isolated_v15_server["learning_db"]
    packs_root: Path = isolated_v15_server["packs_root"]

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 1280, "height": 800})
        page = context.new_page()

        _pair_and_login_twin_a(page, base_url)

        # Dual band (logic + english) must stay zero vertical scroll at 1280x800 and 1024x768
        for vp in ({"width": 1280, "height": 800}, {"width": 1024, "height": 768}):
            page.set_viewport_size(vp)
            page.wait_for_timeout(120)
            scroll_info = page.evaluate(
                "() => ({sh: document.documentElement.scrollHeight, ih: window.innerHeight})"
            )
            assert scroll_info["sh"] <= scroll_info["ih"], (
                f"Stage Map overflow at {vp}: {scroll_info}"
            )

        page.set_viewport_size({"width": 1280, "height": 800})
        band = page.locator('[data-testid="logic-stage-band"]')
        expect(band).to_be_visible()
        assert "has-dual-tracks" in (band.get_attribute("class") or "")

        # Day-1 unlocked English stage 1 (wish-list animals!)
        start_btn = page.locator('[data-testid="btn-start-stg_eng_01"]')
        expect(start_btn).to_be_enabled()
        start_btn.click()
        _wait_for_english_ready(page)

        # Verify Slot 1 is listen_picture with 4 >=64x64px options
        eq = page.locator('[data-testid="english-quest"]')
        assert eq.get_attribute("data-mode") == "listen_picture"
        box = page.locator('[data-eng-option]').first.bounding_box()
        assert box is not None and box["width"] >= 64 and box["height"] >= 64

        # Read active variant from learning.db checkpoint for deterministic wrong->L2->right
        def _active_variant_id() -> str:
            with sqlite3.connect(str(learning_db)) as conn:
                row = conn.execute(
                    "SELECT boss_frame_json FROM active_encounter_checkpoint "
                    "WHERE profile_id='twin_a';"
                ).fetchone()
                return str(json.loads(row[0])["active_variant_id"])

        vid1 = _active_variant_id()
        correct1 = _lookup_correct_option_from_pack(packs_root, "pool_eng_01_01", vid1)
        wrong_btn = page.locator(f'[data-eng-option]:not([data-eng-option="{correct1}"])').first
        wrong_btn.click()
        expect(page.locator('[data-testid="eng-closure-banner"]')).to_be_visible(timeout=5000)
        page.wait_for_timeout(2400)
        _wait_for_english_ready(page)

        # 2nd miss triggers L2 scaffold hint
        vid1b = _active_variant_id()
        assert vid1b != vid1
        correct1b = _lookup_correct_option_from_pack(packs_root, "pool_eng_01_01", vid1b)
        page.locator(f'[data-eng-option]:not([data-eng-option="{correct1b}"])').first.click()
        page.wait_for_timeout(2400)
        _wait_for_english_ready(page)
        expect(page.locator('[data-testid="eng-l2-badge"]')).to_be_visible(timeout=5000)

        # Solve slot 1 -> advances to slot 2 (phonics_letter with masked first letter!)
        vid1c = _active_variant_id()
        correct1c = _lookup_correct_option_from_pack(packs_root, "pool_eng_01_01", vid1c)
        page.locator(f'[data-testid="eng-opt-{correct1c}"]').click()
        page.wait_for_timeout(500)
        _wait_for_english_ready(page)

        expect(page.locator('[data-testid="english-quest"]')).to_have_attribute(
            "data-mode", "phonics_letter"
        )
        masked_word = page.locator('[data-testid="eng-phonics-word"]').inner_text().strip()
        assert masked_word.startswith("_"), f"Expected masked first letter, got {masked_word!r}"

        vid2 = _active_variant_id()
        correct2 = _lookup_correct_option_from_pack(packs_root, "pool_eng_01_02", vid2)
        page.locator(f'[data-testid="eng-opt-{correct2}"]').click()

        # Clears stage -> REWARD_EQUIP screen with badge_eng_01 & partner head-suit picker
        expect(page.locator('[data-testid="reward-equip-view"]')).to_be_visible(timeout=8000)
        rp_btn = page.locator('[data-testid="partner-btn-red_panda"]')
        expect(rp_btn).to_be_visible(timeout=5000)
        rp_btn.click()
        expect(page.locator('[data-testid="partner-btn-red_panda"]')).to_have_attribute(
            "data-selected", "true", timeout=5000
        )
        # Verify strict 10-layer PAPER_DOLL_LAYERS Z-order and active red_panda partner attribute
        doll_check = page.evaluate(
            """() => {
                const svg = document.querySelector('#locker-doll-canvas svg.mq-paper-doll-svg');
                return {
                    partner: svg?.getAttribute('data-partner-id'),
                    layers: Array.from(svg?.querySelectorAll('g[data-layer]') || [])
                        .map(g => g.dataset.layer),
                };
            }"""
        )
        assert doll_check["partner"] == "red_panda"
        assert doll_check["layers"] == [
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

        # Verify Option A1 feathered_fusion mask + radialGradient and 404 fallback
        fusion_check = page.evaluate(
            """async () => {
                const mod = await import('/js/components/paper_doll_svg.js');
                const host = document.createElement('div');
                document.body.appendChild(host);
                const dummy = 'data:image/svg+xml,' + encodeURIComponent(
                    '<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"></svg>'
                );
                const svg = mod.renderPaperDollSvg(host, {
                    profile: {
                        profile_id: 'twin_a',
                        display_name: 'Test',
                        partner_id: 'red_panda',
                        avatar_style: 'cartoon',
                        avatar_url: dummy,
                    },
                    size: 160,
                });
                const faceLayer = svg.querySelector('g[data-layer="face_portrait"]');
                const hasMask = Boolean(svg.querySelector('mask ellipse'));
                const hasGrad = Boolean(svg.querySelector('radialGradient stop'));
                const hasTail = Boolean(svg.querySelector('g[data-role="red-panda-tail"]'));
                const mode = faceLayer?.getAttribute('data-face-mode');
                host.remove();

                const host2 = document.createElement('div');
                document.body.appendChild(host2);
                const svg2 = mod.renderPaperDollSvg(host2, {
                    profile: {
                        profile_id: 'twin_a',
                        display_name: 'Test',
                        partner_id: 'red_panda',
                        avatar_style: 'cartoon',
                        avatar_url: '/api/v1/profiles/nonexistent_404_check/avatar',
                    },
                    size: 160,
                });
                await new Promise(r => setTimeout(r, 400));
                const fb = svg2.getAttribute('data-avatar-fallback') === 'true';
                const fl2 = svg2.querySelector('g[data-layer="face_portrait"]');
                const fbMode = fl2?.getAttribute('data-face-mode');
                host2.remove();
                return { mode, hasMask, hasGrad, hasTail, fb, fbMode };
            }"""
        )
        assert fusion_check == {
            "mode": "feathered_fusion",
            "hasMask": True,
            "hasGrad": True,
            "hasTail": True,
            "fb": True,
            "fbMode": "default_partner",
        }, f"Unexpected fusion check: {fusion_check}"

        page.locator('[data-testid="btn-locker-done"]').click()
        expect(page.locator('[data-testid="stage-map"]')).to_be_visible(timeout=8000)

        # Reload confirms red_panda partner persists on server & topbar mini paper doll
        page.reload(wait_until="networkidle")
        twin_btn = page.locator('[data-testid="twin-login-twin_a"]')
        expect(twin_btn).to_be_visible(timeout=8000)
        twin_btn.click()
        expect(page.locator('[data-testid="stage-map"]')).to_be_visible(timeout=8000)
        persisted_partner = page.evaluate(
            """() => {
                const svg = document.querySelector('#topbar-mini-doll svg.mq-paper-doll-svg');
                return svg?.getAttribute('data-partner-id');
            }"""
        )
        assert persisted_partner == "red_panda"

        # Ch2 English stage should now be unlocked
        page.locator('[data-testid="chapter-tab-2"]').click()
        expect(page.locator('[data-testid="btn-start-stg_eng_02"]')).to_be_enabled(timeout=5000)

        # Parent dashboard shows teal 英文冒險 badge on stg_eng_01
        page.goto(f"{base_url}/parent/status", wait_until="networkidle")
        expect(page.locator('[data-testid="english-badge-stg_eng_01"]')).to_be_visible(
            timeout=5000
        )

        # Parent /parent/enroll shows 小貓熊 partner button and auto-anchor button
        page.locator('[data-testid="nav-parent-enroll"]').click()
        expect(page.locator('[data-testid="parent-partner-btn-red_panda"]')).to_be_visible(
            timeout=5000
        )
        expect(page.locator('[data-testid="parent-partner-btn-red_panda"]')).to_contain_text(
            "小貓熊"
        )
        expect(page.locator('[data-testid="btn-auto-anchor"]')).to_be_visible(timeout=5000)

        # Font audit page loads cleanly with active pack entries
        page.goto(f"{base_url}/dev/font-audit", wait_until="networkidle")
        expect(page.locator("body")).to_contain_text("許願小動物")

        browser.close()
