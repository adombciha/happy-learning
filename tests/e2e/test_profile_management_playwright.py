"""Playwright E2E Suite for V1.7.0 Dynamic Child Profile Management."""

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
def isolated_v17_server(tmp_path_factory: pytest.TempPathFactory) -> Iterator[dict[str, Any]]:
    tmp_dir = tmp_path_factory.mktemp("profiles_v17_e2e")
    packs_root = tmp_dir / "packs"
    active_pack_path = build_fast_v15_test_pack(packs_root, version="v1.7.0-e2e")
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
        raise RuntimeError("Isolated V1.7.0 server failed to start.")

    try:
        yield {"base_url": base_url}
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


def test_dynamic_profile_create_login_rename_archive_and_restore(
    isolated_v17_server: dict[str, Any],
) -> None:
    base_url = isolated_v17_server["base_url"]

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 1280, "height": 800})
        page = context.new_page()

        # Login to parent dashboard & pair device
        page.goto(f"{base_url}/parent/status", wait_until="networkidle")
        page.locator('[data-testid="input-parent-pin"]').fill("1234")
        page.locator('[data-testid="btn-parent-login"]').click()
        page.wait_for_selector('[data-testid="parent-profiles-section"]', timeout=8000)

        page.locator('[data-testid="btn-gen-pair-code"]').click()
        code_el = page.locator('[data-testid="pair-code-display"]')
        expect(code_el).to_contain_text(re.compile(r"\d{6}"), timeout=5000)
        m = re.search(r"\d{6}", code_el.inner_text())
        assert m is not None
        pair_code = m.group(0)

        # Create a 3rd child profile
        page.locator('[data-testid="input-new-profile-name"]').fill("小晴")
        page.locator('[data-testid="select-new-profile-partner"]').select_option("red_panda")
        page.locator('[data-testid="btn-create-profile"]').click()
        expect(page.locator('[data-testid="parent-notice"]')).to_contain_text("小晴", timeout=5000)
        new_row = page.locator('[data-testid="active-profiles-list"] [data-profile-row]').filter(
            has=page.locator('input[value="小晴"]')
        )
        expect(new_row).to_have_count(1)
        new_pid = new_row.get_attribute("data-profile-row")
        assert new_pid and new_pid.startswith("child_")

        # Pair device & verify 3 cards fit without horizontal overflow on login screen
        page.goto(f"{base_url}/", wait_until="networkidle")
        page.locator('[data-testid="input-pair-code"]').fill(pair_code)
        page.locator('[data-testid="btn-submit-pair"]').click()
        expect(page.locator(f'[data-testid="twin-login-{new_pid}"]')).to_be_visible(timeout=8000)
        sw = page.evaluate("() => document.documentElement.scrollWidth <= window.innerWidth")
        assert sw is True

        # Start session as the newly created child
        page.locator(f'[data-testid="twin-login-{new_pid}"]').click()
        expect(page.locator('[data-testid="stage-map"]')).to_be_visible(timeout=8000)

        # Rename & archive in parent dashboard
        page.goto(f"{base_url}/parent/status", wait_until="networkidle")
        page.locator(f'[data-testid="input-edit-name-{new_pid}"]').fill("晴晴隊長")
        page.locator(f'[data-testid="btn-save-profile-{new_pid}"]').click()
        expect(page.locator('[data-testid="parent-notice"]')).to_contain_text(
            "晴晴隊長", timeout=5000
        )

        page.locator(f'[data-testid="btn-archive-profile-{new_pid}"]').click()
        expect(page.locator(f'[data-testid="archived-row-{new_pid}"]')).to_be_visible(timeout=5000)

        # Hidden on child login screen
        page.goto(f"{base_url}/", wait_until="networkidle")
        expect(page.locator(f'[data-testid="twin-login-{new_pid}"]')).to_have_count(0)

        # Restore profile -> back on login screen
        page.goto(f"{base_url}/parent/status", wait_until="networkidle")
        page.locator(f'[data-testid="btn-restore-profile-{new_pid}"]').click()
        expect(page.locator(f'[data-testid="profile-row-{new_pid}"]')).to_be_visible(timeout=5000)

        page.goto(f"{base_url}/", wait_until="networkidle")
        expect(page.locator(f'[data-testid="twin-login-{new_pid}"]')).to_be_visible(timeout=8000)
        expect(page.locator(f'[data-testid="twin-login-{new_pid}"]')).to_contain_text("晴晴隊長")

        browser.close()
