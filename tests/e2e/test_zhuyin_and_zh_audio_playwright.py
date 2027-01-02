"""Playwright E2E Suite for V1.8.0 Zhuyin Display Toggle & AOT cmn-TW Audio."""

from __future__ import annotations

import os
import re
import socket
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


@pytest.fixture(scope="function")
def isolated_v18_server(tmp_path_factory: pytest.TempPathFactory) -> Iterator[dict[str, Any]]:
    tmp_dir = tmp_path_factory.mktemp("zhuyin_zh_audio_v18_e2e")
    packs_root = tmp_dir / "packs"
    active_pack_path = build_fast_v15_test_pack(
        packs_root, version="v1.8.0-e2e", include_zh_audio=True
    )
    port = _find_free_port()

    env = os.environ.copy()
    env.update(
        {
            "APP_HOST": "127.0.0.1",
            "APP_PORT": str(port),
            "VISION_ENABLED": "false",
            "TLS_CERT_FILE": "",
            "TLS_KEY_FILE": "",
            "LEARNING_DB_PATH": str(tmp_dir / "learning.db"),
            "BIOMETRICS_DB_PATH": str(tmp_dir / "biometrics.db"),
            "BACKUP_DIR": str(tmp_dir / "backups"),
            "AVATAR_DIR": str(tmp_dir / "avatars"),
            "ACTIVE_PACK_PATH": str(active_pack_path),
            "PARENT_PIN_INITIAL": "1234",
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
        stderr=subprocess.PIPE,
    )
    base_url = f"http://127.0.0.1:{port}"
    deadline = time.time() + 15.0
    while time.time() < deadline:
        try:
            with urlopen(f"{base_url}/healthz", timeout=1.5) as resp:
                if resp.status == 200:
                    break
        except Exception:
            time.sleep(0.2)
    else:
        proc.terminate()
        raise RuntimeError("Isolated V1.8.0 server failed to start.")

    try:
        yield {"base_url": base_url}
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


def test_zhuyin_toggle_per_child_override_and_zh_audio_button(
    isolated_v18_server: dict[str, Any],
) -> None:
    base_url = isolated_v18_server["base_url"]
    zh_audio_responses: list[int] = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 1280, "height": 800})
        page = context.new_page()
        page.on(
            "response",
            lambda r: zh_audio_responses.append(r.status) if "/audio/zh/" in r.url else None,
        )

        # Parent configures global Zhuyin OFF (zh-TW) + voice on_tap, twin_b override Zhuyin ON
        page.goto(f"{base_url}/parent/status", wait_until="networkidle")
        page.locator('[data-testid="input-parent-pin"]').fill("1234")
        page.locator('[data-testid="btn-parent-login"]').click()
        page.wait_for_selector('[data-testid="select-global-ui-language"]', timeout=8000)

        expect(page.locator('[data-testid="zh-audio-health-pill"]')).to_contain_text(
            re.compile(r"[1-9]\d*\s*支")
        )
        with page.expect_response(lambda r: "/api/v1/parent/overview" in r.url):
            page.locator('[data-testid="select-global-ui-language"]').select_option("zh-TW")
        expect(page.locator('[data-testid="zhuyin-global-status"]')).to_contain_text("關閉注音")

        with page.expect_response(lambda r: "/api/v1/parent/overview" in r.url):
            page.locator('[data-testid="select-global-voice-locale"]').select_option(
                "en-US+cmn-TW-tap"
            )
        expect(page.locator('[data-testid="select-global-voice-locale"]')).to_have_value(
            "en-US+cmn-TW-tap"
        )

        page.locator('[data-testid="select-ui-language-twin_b"]').select_option("zh-TW-bpmf")
        with page.expect_response(
            lambda r: "/api/v1/parent/overview" in r.url
        ), page.expect_response(
            lambda r: "/api/v1/parent/profiles/twin_b" in r.url and r.request.method == "PATCH"
        ) as r_b:
            page.locator('[data-testid="btn-save-profile-twin_b"]').click()
        assert r_b.value.status == 200
        assert r_b.value.json()["ui_language_override"] == "zh-TW-bpmf"
        expect(page.locator('[data-testid="parent-notice"]')).to_contain_text("已儲存")

        page.locator('[data-testid="btn-gen-pair-code"]').click()
        code_el = page.locator('[data-testid="pair-code-display"]')
        expect(code_el).to_contain_text(re.compile(r"\d{6}"), timeout=5000)
        m = re.search(r"\d{6}", code_el.inner_text())
        assert m is not None
        pair_code = m.group(0)

        # Log in as twin_a -> Zhuyin OFF, computed font NOT BpmfSubset, no IVS selectors
        page.goto(f"{base_url}/", wait_until="networkidle")
        page.locator('[data-testid="input-pair-code"]').fill(pair_code)
        page.locator('[data-testid="btn-submit-pair"]').click()
        page.wait_for_selector('[data-testid="twin-login-twin_a"]', timeout=8000)
        page.locator('[data-testid="twin-login-twin_a"]').click()
        page.wait_for_selector('[data-testid="stage-map"]', timeout=8000)

        assert page.evaluate("() => document.body.dataset.zhuyin") == "off"
        zh_style_info = page.evaluate(
            """() => {
                const el = document.querySelector('.zh-vertical');
                const ff = el ? getComputedStyle(el).fontFamily : '';
                const text = el ? el.textContent || '' : '';
                const hasIvs = /[\\u{E0100}-\\u{E01EF}]/u.test(text);
                return { ff, hasIvs };
            }"""
        )
        assert not zh_style_info["ff"].startswith('"BpmfSubset"')
        assert not zh_style_info["ff"].startswith("BpmfSubset")
        assert zh_style_info["hasIvs"] is False

        # Enter stg_zh_01 -> verify 🔊 聽中文 button works & zero scroll at 1280x800 and 1024x768
        for vp in ({"width": 1280, "height": 800}, {"width": 1024, "height": 768}):
            page.set_viewport_size(vp)
            page.wait_for_timeout(120)
            ov = page.evaluate(
                """() => ({
                    sh: document.documentElement.scrollHeight,
                    ih: window.innerHeight,
                    sw: document.documentElement.scrollWidth,
                    iw: window.innerWidth,
                })"""
            )
            assert ov["sh"] <= ov["ih"] and ov["sw"] <= ov["iw"]

        page.set_viewport_size({"width": 1280, "height": 800})
        page.locator('[data-testid="btn-start-stg_zh_01"]').click()
        skip_btn = page.locator('[data-testid="btn-dispatch-continue"]')
        for _ in range(25):
            if page.locator('[data-testid="chinese-quest"]').is_visible():
                break
            if skip_btn.is_visible():
                skip_btn.click()
            page.wait_for_timeout(120)
        expect(page.locator('[data-testid="chinese-quest"]')).to_be_visible(timeout=8000)
        zh_btn = page.locator('[data-testid="btn-play-zh-audio"]')
        expect(zh_btn).to_be_visible(timeout=5000)
        zh_btn.click()
        assert any(s == 200 for s in zh_audio_responses), f"Got responses: {zh_audio_responses}"

        # Switch to twin_b -> per-child override keeps Zhuyin ON
        page.goto(f"{base_url}/", wait_until="networkidle")
        page.wait_for_selector('[data-testid="twin-login-twin_b"]', timeout=8000)
        page.locator('[data-testid="twin-login-twin_b"]').click()
        page.wait_for_selector('[data-testid="stage-map"]', timeout=8000)
        assert page.evaluate("() => document.body.dataset.zhuyin") == "on"

        browser.close()
