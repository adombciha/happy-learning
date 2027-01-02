"""Playwright E2E Suite for M2 Favorite Outfits & My Secret Base Photo Scene.

Covers:
  - Shared single 60s locker countdown across 換裝穿搭 <-> 我的秘密基地 tab switch
    and only one POST /api/v1/sessions/{sid}/locker/enter request
  - Saving & re-applying a 3-slot favorite outfit (persists across page reload)
  - Pure-tap placement of unlocked pet_companion into slot 0 + monotonic day flourishes
    persisting across both Secret Base and STAGE_MAP read-only mini preview
  - Offline PNG photo card export ('拍張合照卡') with custom uploaded avatar photo
    and zero canvas taint / console / page / HTTP errors
"""

from __future__ import annotations

import io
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
from PIL import Image
from playwright.sync_api import expect, sync_playwright

REPO_ROOT = Path(__file__).resolve().parents[2]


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


def _make_sample_avatar_png() -> bytes:
    img = Image.new("RGB", (96, 96), (255, 196, 152))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


@pytest.fixture(scope="function")
def isolated_secret_base_server(
    tmp_path_factory: pytest.TempPathFactory,
) -> Iterator[dict[str, Any]]:
    _ensure_mock_content_pack()
    tmp_dir = tmp_path_factory.mktemp("secret_base_e2e_server")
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
        raise RuntimeError("Timed out waiting for isolated secret base server /healthz")

    try:
        yield {"base_url": base_url, "learning_db_path": learning_db}
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)


def _seed_unlocked_parts_and_days(learning_db_path: Path, days: int = 3) -> None:
    conn = sqlite3.connect(str(learning_db_path))
    try:
        unlocked = json.dumps(
            ["badge_rookie", "pet_panda", "prop_star_wand", "bg_treehouse_picnic"]
        )
        conn.execute(
            "UPDATE profiles SET unlocked_parts_json = ? WHERE profile_id = 'twin_a'",
            (unlocked,),
        )
        conn.execute(
            """
            INSERT INTO profile_reward_meta (
                profile_id, reward_days_completed, last_reward_date, unclaimed_gift_dates_json
            ) VALUES ('twin_a', ?, '2027-01-02', '[]')
            ON CONFLICT(profile_id) DO UPDATE SET
                reward_days_completed = excluded.reward_days_completed
            """,
            (days,),
        )
        conn.commit()
    finally:
        conn.close()


def _attach_error_listeners(
    page: Any,
    base_url: str,
    console_errors: list[str],
    page_errors: list[str],
    unexpected_http_errors: list[str],
) -> None:
    expected_401_paths = {
        "/api/v1/parent/overview",
        "/api/v1/parent/settings",
        "/api/v1/profiles",
    }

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
        if response.status >= 400 and not (response.status == 401 and path in expected_401_paths):
            unexpected_http_errors.append(f"{response.status} {path}")

    page.on("response", on_response)


def _assert_no_errors(
    console_errors: list[str],
    page_errors: list[str],
    unexpected_http_errors: list[str],
) -> None:
    real_console_errors = [
        err for err in console_errors if "the server responded with a status of 401" not in err
    ]
    assert unexpected_http_errors == [], f"Unexpected HTTP errors: {unexpected_http_errors}"
    assert real_console_errors == [], f"JS console errors: {real_console_errors}"
    assert page_errors == [], f"Uncaught page errors: {page_errors}"


def _pair_and_login_twin_a(
    page: Any,
    base_url: str,
    *,
    upload_avatar: bool = False,
) -> None:
    page.goto(f"{base_url}/parent/status", wait_until="networkidle")
    page.locator('[data-testid="input-parent-pin"]').fill("1234")
    page.locator('[data-testid="btn-parent-login"]').click()
    page.locator('[data-testid="twin-diagnostics-section"]').wait_for(
        state="visible", timeout=8000
    )

    if upload_avatar:
        png_bytes = _make_sample_avatar_png()
        resp = page.request.post(
            f"{base_url}/api/v1/parent/avatar/twin_a?style=cartoon",
            data=png_bytes,
            headers={"Content-Type": "application/octet-stream"},
        )
        assert resp.status == 200, f"Avatar upload failed: {resp.status} {resp.text()}"

    page.locator('[data-testid="btn-gen-pair-code"]').click()
    page.wait_for_function(
        """() => {
            const el = document.querySelector('[data-testid="pair-code-display"]');
            return el && /^\\d{6}$/.test(el.textContent.trim());
        }""",
        timeout=5000,
    )
    pair_code = page.locator('[data-testid="pair-code-display"]').inner_text().strip()

    page.goto(f"{base_url}/", wait_until="networkidle")
    page.locator('[data-testid="input-pair-code"]').fill(pair_code)
    page.locator('[data-testid="btn-submit-pair"]').click()
    page.locator('[data-testid="twin-login-twin_a"]').wait_for(state="visible", timeout=8000)
    page.locator('[data-testid="twin-login-twin_a"]').click()
    page.locator('[data-testid="stage-map"]').wait_for(state="visible", timeout=8000)


def _extract_seconds(text: str) -> int:
    m = re.search(r"(\d+)", text)
    assert m is not None, f"Could not parse countdown seconds from: {text!r}"
    return int(m.group(1))


def test_secret_base_shares_single_60s_timer(
    isolated_secret_base_server: dict[str, Any],
) -> None:
    """Switching to 我的秘密基地 shares the single 60s countdown & calls locker/enter once."""
    base_url = isolated_secret_base_server["base_url"]
    console_errors: list[str] = []
    page_errors: list[str] = []
    unexpected_http_errors: list[str] = []
    locker_enter_requests: list[str] = []

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 1280, "height": 800})
        page = context.new_page()
        _attach_error_listeners(page, base_url, console_errors, page_errors, unexpected_http_errors)
        page.on(
            "request",
            lambda req: locker_enter_requests.append(req.url)
            if req.method == "POST" and req.url.endswith("/locker/enter")
            else None,
        )

        _pair_and_login_twin_a(page, base_url)
        page.locator('[data-testid="btn-open-locker"]').click()
        page.locator('[data-testid="gear-locker-view"]').wait_for(state="visible", timeout=5000)

        t1 = _extract_seconds(page.locator('[data-testid="locker-countdown"]').inner_text())
        page.wait_for_timeout(2200)

        page.locator('[data-testid="locker-tab-secret-base"]').click()
        page.locator('[data-testid="secret-base-view"]').wait_for(state="visible", timeout=5000)
        page.wait_for_timeout(1100)

        t2 = _extract_seconds(page.locator('[data-testid="locker-countdown"]').inner_text())
        assert t2 < t1, f"Countdown did not continue decreasing across tabs: t1={t1}, t2={t2}"
        assert len(locker_enter_requests) == 1

        page.locator('[data-testid="locker-tab-outfit"]').click()
        page.locator('[data-testid="gear-locker-view"]').wait_for(state="visible", timeout=5000)
        assert len(locker_enter_requests) == 1

        browser.close()

    _assert_no_errors(console_errors, page_errors, unexpected_http_errors)


def test_favorite_outfit_and_secret_base_persist_across_reload(
    isolated_secret_base_server: dict[str, Any],
) -> None:
    """Save/apply favorite outfit + pure-tap Secret Base slot 0 persist across reload."""
    base_url = isolated_secret_base_server["base_url"]
    learning_db_path = Path(isolated_secret_base_server["learning_db_path"])
    _seed_unlocked_parts_and_days(learning_db_path, days=3)

    console_errors: list[str] = []
    page_errors: list[str] = []
    unexpected_http_errors: list[str] = []

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 1280, "height": 800})
        page = context.new_page()
        _attach_error_listeners(page, base_url, console_errors, page_errors, unexpected_http_errors)

        _pair_and_login_twin_a(page, base_url)
        page.locator('[data-testid="btn-open-locker"]').click()
        page.locator('[data-testid="gear-locker-view"]').wait_for(state="visible", timeout=5000)

        # Customize partner + badge and save to Outfit Slot 2
        page.locator('[data-testid="partner-btn-sky_pink"]').click()
        expect(page.locator('[data-testid="partner-btn-sky_pink"]')).to_have_attribute(
            "data-selected", "true"
        )
        page.locator('[data-testid="part-btn-badge_rookie"]').click()
        expect(page.locator('[data-testid="part-btn-badge_rookie"]')).to_have_attribute(
            "data-equipped", "true"
        )

        slot2_btn = page.locator('[data-testid="outfit-slot-2"]')
        slot2_btn.click()
        page.locator('[data-testid="btn-save-outfit"]').click()
        expect(slot2_btn).to_have_attribute("data-saved", "true", timeout=5000)

        # Change back to captain_milo and unequip badge_rookie, then re-apply Outfit Slot 2
        page.locator('[data-testid="partner-btn-captain_milo"]').click()
        expect(page.locator('[data-testid="partner-btn-captain_milo"]')).to_have_attribute(
            "data-selected", "true"
        )
        page.locator('[data-testid="part-btn-badge_rookie"]').click()
        expect(page.locator('[data-testid="part-btn-badge_rookie"]')).to_have_attribute(
            "data-equipped", "false"
        )

        slot2_btn.click()
        expect(page.locator('[data-testid="part-btn-badge_rookie"]')).to_have_attribute(
            "data-equipped", "true", timeout=5000
        )
        expect(page.locator('[data-testid="partner-btn-sky_pink"]')).to_have_attribute(
            "data-selected", "true", timeout=5000
        )

        # Switch to Secret Base: check monotonic days flourish & pure-tap slot 0 placement
        page.locator('[data-testid="locker-tab-secret-base"]').click()
        page.locator('[data-testid="secret-base-view"]').wait_for(state="visible", timeout=5000)

        days_pill_text = page.locator('[data-testid="secret-base-days-pill"]').inner_text()
        assert "3" in days_pill_text
        assert "連續" not in days_pill_text
        assert "歸零" not in days_pill_text
        expect(
            page.locator('#secret-base-svg-host svg g[data-flourish="bunting"]')
        ).to_have_count(1)
        expect(
            page.locator('#secret-base-svg-host svg g[data-flourish="flowers"]')
        ).to_have_count(1)

        slot0 = page.locator('[data-testid="secret-base-slot-0"]')
        slot0.click()
        page.locator('[data-testid="secret-base-item-pet_panda"]').click()
        expect(slot0).to_have_attribute("data-filled", "true", timeout=5000)

        page.locator('[data-testid="secret-base-bg-bg_treehouse_picnic"]').click()
        page.locator('[data-testid="btn-locker-done"]').click()
        page.locator('[data-testid="stage-map"]').wait_for(state="visible", timeout=5000)

        expect(page.locator('[data-testid="secret-base-mini-preview"]')).to_be_visible()
        expect(page.locator('[data-testid="secret-base-mini-count"]')).to_contain_text("1/5")

        # Full page reload & re-login: verify /profiles, /sessions/start + mini preview persist
        with page.expect_response(
            lambda resp: resp.url.endswith("/api/v1/profiles") and resp.status == 200,
            timeout=10000,
        ) as profiles_resp_info:
            page.reload(wait_until="networkidle")
        profiles_payload = profiles_resp_info.value.json()
        reloaded_twin_a = next(
            p for p in profiles_payload["profiles"] if p["profile_id"] == "twin_a"
        )
        assert reloaded_twin_a["partner_id"] == "sky_pink"
        assert reloaded_twin_a["equipped_parts"].get("chest_badge") == "badge_rookie"

        with page.expect_response(
            lambda resp: resp.url.endswith("/api/v1/sessions/start") and resp.status == 200,
            timeout=10000,
        ) as session_resp_info:
            page.locator('[data-testid="twin-login-twin_a"]').wait_for(
                state="visible", timeout=8000
            )
            page.locator('[data-testid="twin-login-twin_a"]').click()

        session_payload = session_resp_info.value.json()
        page.locator('[data-testid="stage-map"]').wait_for(state="visible", timeout=8000)

        expect(page.locator('[data-testid="secret-base-mini-preview"]')).to_be_visible()
        expect(page.locator('[data-testid="secret-base-mini-count"]')).to_contain_text("1/5")

        # Verify persisted outfit slot 2 & secret base via reloaded payload + mini SVG DOM
        reloaded_outfits = {o["slot_index"]: o for o in session_payload.get("outfits", [])}
        assert 2 in reloaded_outfits
        assert reloaded_outfits[2]["partner_id"] == "sky_pink"
        assert reloaded_outfits[2]["equipped_parts"].get("chest_badge") == "badge_rookie"

        reloaded_base = session_payload.get("secret_base", {})
        assert reloaded_base.get("scene_bg_part_id") == "bg_treehouse_picnic"
        assert reloaded_base.get("placed_items") == [{"part_id": "pet_panda", "slot_index": 0}]

        mini_hrefs = page.evaluate(
            """() => Array.from(
                document.querySelectorAll('#secret-base-mini-slot svg image')
            ).map(el => el.getAttribute('href') || '')"""
        )
        assert any("sky_pink" in h for h in mini_hrefs)
        assert any("pet_panda" in h for h in mini_hrefs)
        assert any("bg_treehouse_picnic" in h for h in mini_hrefs)
        assert any("badge_rookie" in h for h in mini_hrefs)

        browser.close()

    _assert_no_errors(console_errors, page_errors, unexpected_http_errors)


def test_secret_base_photo_card_export(
    isolated_secret_base_server: dict[str, Any],
    tmp_path: Path,
) -> None:
    """Clicking 拍張合照卡 exports a valid non-empty PNG even with custom uploaded avatar."""
    base_url = isolated_secret_base_server["base_url"]
    learning_db_path = Path(isolated_secret_base_server["learning_db_path"])
    _seed_unlocked_parts_and_days(learning_db_path, days=5)

    console_errors: list[str] = []
    page_errors: list[str] = []
    unexpected_http_errors: list[str] = []

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        context = browser.new_context(
            viewport={"width": 1280, "height": 800},
            accept_downloads=True,
        )
        page = context.new_page()
        _attach_error_listeners(page, base_url, console_errors, page_errors, unexpected_http_errors)

        _pair_and_login_twin_a(page, base_url, upload_avatar=True)
        page.locator('[data-testid="btn-open-locker"]').click()
        page.locator('[data-testid="gear-locker-view"]').wait_for(state="visible", timeout=5000)

        page.locator('[data-testid="locker-tab-secret-base"]').click()
        page.locator('[data-testid="secret-base-view"]').wait_for(state="visible", timeout=5000)

        # Place pet_panda in slot 0 and confirm custom avatar photo <image> is inside SVG
        page.locator('[data-testid="secret-base-slot-0"]').click()
        page.locator('[data-testid="secret-base-item-pet_panda"]').click()
        expect(page.locator('[data-testid="secret-base-slot-0"]')).to_have_attribute(
            "data-filled", "true", timeout=5000
        )

        avatar_href = page.evaluate(
            """() => {
                const imgs = Array.from(
                    document.querySelectorAll('#secret-base-svg-host svg image')
                );
                return imgs
                    .map(el => el.getAttribute('href') || '')
                    .find(h => h.includes('/avatar')) || '';
            }"""
        )
        assert "/api/v1/profiles/twin_a/avatar" in avatar_href

        with page.expect_download(timeout=10000) as dl_info:
            page.locator('[data-testid="btn-export-photo-card"]').click()
        download = dl_info.value
        assert download.suggested_filename.endswith(".png")

        out_png = tmp_path / "secret_base_card.png"
        download.save_as(str(out_png))
        raw = out_png.read_bytes()
        assert raw.startswith(b"\x89PNG\r\n\x1a\n")
        assert len(raw) > 2000

        browser.close()

    _assert_no_errors(console_errors, page_errors, unexpected_http_errors)
