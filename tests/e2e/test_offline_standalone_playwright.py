"""Playwright E2E Acceptance Suite for Zero-Server Offline Standalone Mode (v0.22.0).

Serves built --mode demo and --mode full static bundles from content_packs/v1.9.0
via Python stdlib http.server.ThreadingHTTPServer mounted under /happy-learning/
with zero FastAPI backend running.
"""

from __future__ import annotations

import functools
import json
import re
import socket
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlsplit

import pytest
from playwright.sync_api import Page, expect, sync_playwright

from tools.build_offline import build_offline

REPO_ROOT = Path(__file__).resolve().parents[2]
PACK_VERSION = "v1.9.0"
SUBPATH_PREFIX = "/happy-learning"


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


class _SubpathStaticHandler(SimpleHTTPRequestHandler):
    """Serve an offline dist directory strictly under /happy-learning/."""

    extensions_map = {
        **SimpleHTTPRequestHandler.extensions_map,
        ".js": "application/javascript",
        ".mjs": "application/javascript",
        ".css": "text/css; charset=utf-8",
        ".html": "text/html; charset=utf-8",
        ".json": "application/json; charset=utf-8",
        ".webmanifest": "application/manifest+json; charset=utf-8",
        ".svg": "image/svg+xml",
        ".woff2": "font/woff2",
        ".m4a": "audio/mp4",
        ".webp": "image/webp",
        ".png": "image/png",
    }

    def __init__(self, *args: Any, dist_root: Path, **kwargs: Any) -> None:
        self._dist_root = dist_root.resolve()
        super().__init__(*args, directory=str(self._dist_root), **kwargs)

    def log_message(self, format: str, *args: Any) -> None:
        return

    def do_GET(self) -> None:
        req_path = urlsplit(self.path).path
        if req_path == SUBPATH_PREFIX:
            self.send_response(301)
            self.send_header("Location", f"{SUBPATH_PREFIX}/")
            self.end_headers()
            return
        if not req_path.startswith(f"{SUBPATH_PREFIX}/"):
            self.send_error(404, "Not mounted outside /happy-learning/")
            return
        super().do_GET()

    def do_HEAD(self) -> None:
        req_path = urlsplit(self.path).path
        if not req_path.startswith(f"{SUBPATH_PREFIX}/"):
            self.send_error(404, "Not mounted outside /happy-learning/")
            return
        super().do_HEAD()

    def translate_path(self, path: str) -> str:
        raw_path = unquote(urlsplit(path).path)
        if not raw_path.startswith(f"{SUBPATH_PREFIX}/"):
            return str(self._dist_root / "__nonexistent_outside_subpath__")
        rel = raw_path[len(f"{SUBPATH_PREFIX}/") :].lstrip("/")
        if not rel:
            rel = "index.html"
        parts = [p for p in rel.split("/") if p and p != "."]
        if ".." in parts:
            return str(self._dist_root / "__nonexistent_traversal__")
        return str(self._dist_root.joinpath(*parts))


@contextmanager
def _serve_subpath_dist(dist_dir: Path) -> Iterator[str]:
    port = _find_free_port()
    handler = functools.partial(_SubpathStaticHandler, dist_root=dist_dir)

    class _ReusableThreadingHTTPServer(ThreadingHTTPServer):
        allow_reuse_address = True
        daemon_threads = True

    server = _ReusableThreadingHTTPServer(("127.0.0.1", port), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{port}{SUBPATH_PREFIX}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def _attach_offline_monitors(page: Page) -> dict[str, list[str]]:
    events: dict[str, list[str]] = {
        "api_requests": [],
        "http_errors": [],
        "console_errors": [],
        "page_errors": [],
    }

    def on_request(req: Any) -> None:
        if "/api/v1/" in req.url:
            events["api_requests"].append(f"{req.method} {req.url}")

    def on_response(resp: Any) -> None:
        if resp.status >= 400:
            events["http_errors"].append(f"{resp.status} {resp.url}")

    page.on("request", on_request)
    page.on("response", on_response)
    page.on(
        "console",
        lambda msg: events["console_errors"].append(msg.text)
        if msg.type == "error"
        else None,
    )
    page.on("pageerror", lambda err: events["page_errors"].append(str(err)))
    return events


def _assert_zero_errors(events: dict[str, list[str]]) -> None:
    assert events["api_requests"] == [], f"Unexpected /api/v1/* calls: {events['api_requests']}"
    assert events["http_errors"] == [], f"HTTP >= 400 errors: {events['http_errors']}"
    assert events["console_errors"] == [], f"Console errors: {events['console_errors']}"
    assert events["page_errors"] == [], f"Uncaught page errors: {events['page_errors']}"


def _load_pool_variants(dist_dir: Path, pool_id: str) -> list[dict[str, Any]]:
    pool_path = dist_dir / "pack-assets" / "pools" / f"{pool_id}.json"
    data = json.loads(pool_path.read_text(encoding="utf-8"))
    return list(data.get("variants", []))


def _match_variant_from_story_dom(page: Page, variants: list[dict[str, Any]]) -> dict[str, Any]:
    story_lines = page.locator('[data-testid="zh-story-box"] .mq-zh-line').all_inner_texts()
    normalized_dom = "".join(re.sub(r"\s+", "", line) for line in story_lines)
    for var in variants:
        payload = var.get("payload", {})
        for key in ("story_lines_ivs", "story_lines_zh"):
            candidate = "".join(
                re.sub(r"\s+", "", str(line)) for line in payload.get(key, [])
            )
            if candidate and candidate == normalized_dom:
                return var
    raise AssertionError(
        f"Could not match rendered chinese_quest story {story_lines!r} to pool variants"
    )


def _extract_seconds(text: str) -> int:
    match = re.search(r"(\d+)", text)
    assert match is not None, f"Expected numeric seconds in {text!r}"
    return int(match.group(1))


def test_offline_demo_standalone_subpath_e2e(tmp_path: Path) -> None:
    """Verify --mode demo under /happy-learning/ with zero server & zero /api/v1/* traffic."""
    pack_dir = REPO_ROOT / "content_packs" / PACK_VERSION
    if not (pack_dir / "manifest.json").is_file():
        pytest.skip(f"Content pack {PACK_VERSION} not present at {pack_dir}")

    dist_demo = tmp_path / "dist_demo"
    build_offline(
        pack_version=PACK_VERSION,
        mode="demo",
        out_dir=dist_demo,
        base_path=".",
        packs_dir=REPO_ROOT / "content_packs",
        world_dir=REPO_ROOT / "world_registry",
        web_dir=REPO_ROOT / "web",
    )

    pool_zh_04_01 = _load_pool_variants(dist_demo, "pool_zh_04_01")
    pool_zh_04_02 = _load_pool_variants(dist_demo, "pool_zh_04_02")

    with _serve_subpath_dist(dist_demo) as base_url, sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        context = browser.new_context(
            viewport={"width": 1280, "height": 800},
            accept_downloads=True,
        )
        page = context.new_page()
        events = _attach_offline_monitors(page)

        # 1. Load /happy-learning/index.html -> Demo banner + reset + parent + twin grid
        page.goto(f"{base_url}/index.html", wait_until="networkidle")
        expect(page.locator('[data-testid="demo-banner"]')).to_be_visible()
        expect(page.locator('[data-testid="btn-reset-demo"]')).to_be_visible()
        expect(page.locator('[data-testid="btn-open-parent"]')).to_be_visible()

        # Pairing & camera login must be skipped in offline demo mode
        assert page.locator('[data-testid="pair-device-view"]').count() == 0
        assert page.locator('[data-testid="btn-start-mission"]').count() == 0

        expect(page.locator('[data-testid="fallback-twin-grid"]')).to_be_visible()
        expect(page.locator('[data-testid="twin-login-demo_hero"]')).to_be_visible()
        expect(page.locator('[data-testid="twin-login-demo_rookie"]')).to_be_visible()

        # 2. Enter demo_hero -> claim daily gift box
        page.locator('[data-testid="twin-login-demo_hero"]').click()
        page.locator('[data-testid="stage-map"]').wait_for(state="visible", timeout=8000)

        gift_btn = page.locator('[data-testid="btn-open-daily-gift"]')
        expect(gift_btn).to_be_visible()
        gift_btn.click()

        gift_modal = page.locator('[data-testid="daily-gift-unbox-modal"]')
        expect(gift_modal).to_be_visible()
        expect(page.locator('[data-testid="gift-claimed-part-name"]')).to_be_visible(timeout=5000)

        equip_gift_btn = page.locator('[data-testid="btn-equip-daily-gift"]')
        if equip_gift_btn.count() > 0 and equip_gift_btn.is_enabled():
            equip_gift_btn.click()
        page.locator('[data-testid="btn-close-daily-gift"]').click()
        expect(gift_modal).to_be_hidden()
        assert page.locator('[data-testid="btn-open-daily-gift"]').count() == 0

        # 3. Open Gear Locker & Secret Base (60s timer, place item, save outfit)
        page.locator('[data-testid="btn-open-locker"]').click()
        page.locator('[data-testid="gear-locker-view"]').wait_for(state="visible", timeout=5000)
        countdown_text = page.locator('[data-testid="locker-countdown"]').inner_text()
        secs = _extract_seconds(countdown_text)
        assert 1 <= secs <= 60, f"Unexpected locker countdown: {countdown_text!r}"

        page.locator('[data-testid="locker-tab-secret-base"]').click()
        page.locator('[data-testid="secret-base-view"]').wait_for(state="visible", timeout=5000)
        expect(page.locator('[data-testid="locker-countdown"]')).to_be_visible()

        # Slot 1 is initially empty in demo_seed.json (slots 0 & 2 are seeded)
        page.locator('[data-testid="secret-base-slot-1"]').click()
        unplaced_item = page.locator(
            '[data-testid^="secret-base-item-"][data-placed="false"]'
        ).first
        expect(unplaced_item).to_be_visible()
        unplaced_item.click()
        expect(page.locator('[data-testid="secret-base-slot-1"]')).to_have_attribute(
            "data-filled", "true"
        )

        # Switch back to outfit tab and save favorite outfit slot 1
        page.locator('[data-testid="locker-tab-outfit"]').click()
        page.locator('[data-testid="gear-locker-view"]').wait_for(state="visible", timeout=5000)
        page.locator('[data-testid="btn-save-outfit"]').click()
        page.locator('[data-testid="btn-locker-done"]').click()
        page.locator('[data-testid="stage-map"]').wait_for(state="visible", timeout=5000)
        expect(page.locator('[data-testid="secret-base-mini-count"]')).to_contain_text("3/5")

        # 4. Play stg_zh_04 (chinese_quest_v1 body_action pure-tap + order_blocks)
        page.locator('[data-testid="chapter-tab-4"]').click()
        stg_zh_btn = page.locator('[data-testid="btn-start-stg_zh_04"]')
        expect(stg_zh_btn).to_be_visible()
        expect(stg_zh_btn).to_be_enabled()
        stg_zh_btn.click()

        page.locator('[data-testid="btn-dispatch-continue"]').wait_for(
            state="visible", timeout=8000
        )
        page.locator('[data-testid="btn-dispatch-continue"]').click()

        # Wait for body_action slot to become interactive (pure-tap fallback active immediately)
        page.wait_for_function(
            """() => {
                const root = document.getElementById('app-root');
                const cq = document.querySelector('[data-testid="chinese-quest"]');
                const opt = document.querySelector('[data-testid^="zh-action-opt-"]');
                return root?.dataset.subPhase === 'CHINESE_QUEST'
                    && cq?.dataset.mode === 'body_action'
                    && opt && !opt.disabled;
            }""",
            timeout=12000,
        )
        assert page.locator('[data-testid="zh-action-meter"]').count() == 0

        # Check prefers-reduced-motion emulation and >= 64px pure-tap touch target bounds
        page.emulate_media(reduced_motion="reduce")
        action_buttons = page.locator('[data-testid^="zh-action-opt-"]')
        opt_count = action_buttons.count()
        assert opt_count >= 2
        for idx in range(opt_count):
            box = action_buttons.nth(idx).bounding_box()
            assert box is not None
            assert box["width"] >= 64.0 and box["height"] >= 64.0, (
                f"Pure-tap body_action button {idx} smaller than 64px: {box}"
            )

        body_var = _match_variant_from_story_dom(page, pool_zh_04_01)
        expected_action = body_var["payload"]["expected_action"]
        page.wait_for_timeout(500)  # Clear POST_SWAP_GUARD_MS (400ms)
        page.locator(f'[data-testid="zh-action-opt-{expected_action}"]').click()

        # Slot 2: order_blocks
        page.wait_for_function(
            """() => {
                const root = document.getElementById('app-root');
                const cq = document.querySelector('[data-testid="chinese-quest"]');
                const btn = document.querySelector('[data-testid^="zh-order-block-"]');
                return root?.dataset.subPhase === 'CHINESE_QUEST'
                    && cq?.dataset.mode === 'order_blocks'
                    && btn && !btn.disabled;
            }""",
            timeout=15000,
        )
        order_var = _match_variant_from_story_dom(page, pool_zh_04_02)
        page.wait_for_timeout(500)  # Clear POST_SWAP_GUARD_MS (400ms)
        for bid in order_var["payload"]["expected_order"]:
            page.locator(f'[data-testid="zh-order-block-{bid}"]').click()
        page.locator('[data-testid="btn-zh-submit"]').click()

        page.locator('[data-testid="mission-victory"]').wait_for(state="visible", timeout=10000)
        page.locator('[data-testid="btn-dispatch-continue"]').click()
        page.locator('[data-testid="reward-equip-view"]').wait_for(state="visible", timeout=8000)
        page.locator('[data-testid="btn-locker-done"]').click()
        page.locator('[data-testid="stage-map"]').wait_for(state="visible", timeout=5000)
        page.emulate_media(reduced_motion="no-preference")

        # 5. Navigate to ./parent.html -> Demo PIN 1234 -> verify hidden server-only controls
        page.locator('[data-testid="btn-open-parent"]').click()
        page.wait_for_url(f"{base_url}/parent.html*", timeout=8000)
        expect(page.locator('[data-testid="demo-pin-hint"]')).to_be_visible()
        page.locator('[data-testid="input-parent-pin"]').fill("1234")
        page.locator('[data-testid="btn-parent-login"]').click()
        page.locator('[data-testid="twin-diagnostics-section"]').wait_for(
            state="visible", timeout=8000
        )

        # Hidden server/camera/font-audit controls
        assert page.locator('[data-testid="link-font-audit"]').count() == 0
        assert page.locator('[data-testid="btn-toggle-vision"]').count() == 0
        assert page.locator('[data-testid="btn-gen-pair-code"]').count() == 0

        page.locator('[data-testid="nav-parent-enroll"]').click()
        expect(page.locator('[data-testid="parent-partner-picker"]')).to_be_visible()
        assert page.locator('[data-testid="svg-alignment-frame"]').count() == 0
        assert page.locator('[data-testid="btn-toggle-calibration"]').count() == 0
        assert page.locator('[data-testid="expression-calibration-card"]').count() == 0
        assert page.locator('[data-testid="btn-del-biometrics"]').count() == 0
        assert page.locator('[data-testid="btn-del-all"]').count() == 0
        page.locator('[data-testid="nav-parent-status"]').click()
        page.locator('[data-testid="twin-diagnostics-section"]').wait_for(
            state="visible", timeout=5000
        )

        # 6. Toggle SFX & Zhuyin, create a child profile, export backup JSON
        page.locator('[data-testid="toggle-sfx-enabled"]').click()
        expect(page.locator('[data-testid="sfx-global-status"]')).to_contain_text("靜音")

        page.locator('[data-testid="select-global-ui-language"]').select_option("zh-TW")
        expect(page.locator('[data-testid="zhuyin-global-status"]')).to_contain_text("關閉注音")

        page.locator('[data-testid="input-new-profile-name"]').fill("測試新小貓")
        page.locator('[data-testid="btn-create-profile"]').click()
        expect(page.locator('[data-testid^="profile-row-"]')).to_have_count(3, timeout=5000)

        with page.expect_download() as dl_info:
            page.locator('[data-testid="btn-export-backup"]').click()
        download = dl_info.value
        assert download.suggested_filename == "meow_quest_offline_backup.json"
        dl_path = tmp_path / "exported_demo_backup.json"
        download.save_as(dl_path)
        backup_payload = json.loads(dl_path.read_text(encoding="utf-8"))
        assert backup_payload["schema_version"] == "mq_offline_backup_v1"
        assert len(backup_payload["data"]["profiles"]) == 3
        assert "telemetry_events" not in backup_payload["data"]

        # 7. Return to child view and click 重置體驗 -> verify Demo seed restored
        page.locator('[data-testid="link-back-child"]').click()
        page.locator('[data-testid="fallback-twin-grid"]').wait_for(state="visible", timeout=8000)
        expect(page.locator('[data-testid^="twin-login-"]')).to_have_count(3)

        page.locator('[data-testid="btn-reset-demo"]').click()
        expect(page.locator('[data-testid^="twin-login-"]')).to_have_count(2, timeout=8000)
        expect(page.locator('[data-testid="twin-login-demo_hero"]')).to_be_visible()
        expect(page.locator('[data-testid="twin-login-demo_rookie"]')).to_be_visible()

        _assert_zero_errors(events)
        context.close()
        browser.close()


def test_offline_full_empty_welcome_and_idb_persistence_e2e(tmp_path: Path) -> None:
    """Verify --mode full empty-DB welcome flow, first-run PIN + recovery code & IDB persist."""
    pack_dir = REPO_ROOT / "content_packs" / PACK_VERSION
    if not (pack_dir / "manifest.json").is_file():
        pytest.skip(f"Content pack {PACK_VERSION} not present at {pack_dir}")

    dist_full = tmp_path / "dist_full"
    build_offline(
        pack_version=PACK_VERSION,
        mode="full",
        out_dir=dist_full,
        base_path=".",
        packs_dir=REPO_ROOT / "content_packs",
        world_dir=REPO_ROOT / "world_registry",
        web_dir=REPO_ROOT / "web",
    )

    with _serve_subpath_dist(dist_full) as base_url, sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 1280, "height": 800})
        page = context.new_page()
        events = _attach_offline_monitors(page)

        # 1. Fresh browser context (empty IDB) -> empty-DB welcome card
        page.goto(f"{base_url}/index.html", wait_until="networkidle")
        expect(page.locator('[data-testid="offline-empty-welcome"]')).to_be_visible()
        assert page.locator('[data-testid="demo-banner"]').count() == 0

        # 2. Go to ./parent.html -> first-run PIN setup -> one-time recovery code
        page.locator('[data-testid="btn-welcome-parent"]').click()
        page.wait_for_url(f"{base_url}/parent.html*", timeout=8000)

        expect(page.locator('[data-testid="first-run-pin-form"]')).to_be_visible()
        page.locator('[data-testid="input-setup-pin"]').fill("5678")
        page.locator('[data-testid="btn-setup-pin"]').click()

        recovery_el = page.locator('[data-testid="recovery-code-display"]')
        expect(recovery_el).to_be_visible(timeout=5000)
        recovery_code = recovery_el.inner_text().strip()
        assert len(recovery_code) >= 8

        page.locator('[data-testid="btn-ack-recovery-code"]').click()
        page.locator('[data-testid="twin-diagnostics-section"]').wait_for(
            state="visible", timeout=8000
        )

        # 3. Verify Tab 2 empty prompt before any profile exists
        page.locator('[data-testid="nav-parent-enroll"]').click()
        expect(page.locator('[data-testid="enroll-empty-prompt"]')).to_be_visible()

        # 4. Return to Tab 1 and create a profile
        page.locator('[data-testid="nav-parent-status"]').click()
        page.wait_for_function("() => window.location.hash === '#/status'", timeout=5000)
        page.wait_for_timeout(150)  # Allow async hashchange re-render to settle
        page.locator('[data-testid="input-new-profile-name"]').fill("全量小隊長")
        page.locator('[data-testid="btn-create-profile"]').click()
        expect(page.locator('[data-testid^="profile-row-"]')).to_have_count(1, timeout=5000)
        expect(page.locator('[data-testid^="input-edit-name-"]').first).to_have_value(
            "全量小隊長"
        )

        # 5. Reload parent.html and verify custom PIN & IndexedDB persistence
        page.reload(wait_until="networkidle")
        if page.locator('[data-testid="input-parent-pin"]').count() > 0:
            page.locator('[data-testid="input-parent-pin"]').fill("5678")
            page.locator('[data-testid="btn-parent-login"]').click()
        page.locator('[data-testid="twin-diagnostics-section"]').wait_for(
            state="visible", timeout=8000
        )
        expect(page.locator('[data-testid^="input-edit-name-"]').first).to_have_value(
            "全量小隊長"
        )

        # Verify logout + login with custom PIN 5678 works
        page.locator('[data-testid="btn-parent-logout"]').click()
        expect(page.locator('[data-testid="first-run-pin-form"]')).to_have_count(0)
        page.locator('[data-testid="input-parent-pin"]').fill("5678")
        page.locator('[data-testid="btn-parent-login"]').click()
        page.locator('[data-testid="twin-diagnostics-section"]').wait_for(
            state="visible", timeout=8000
        )

        # 6. Return to ./index.html and reload to confirm profile persists across reloads
        page.locator('[data-testid="link-back-child"]').click()
        page.locator('[data-testid="fallback-twin-grid"]').wait_for(state="visible", timeout=8000)
        assert page.locator('[data-testid="offline-empty-welcome"]').count() == 0
        expect(page.locator('[data-testid="fallback-twin-grid"]')).to_contain_text("全量小隊長")

        page.reload(wait_until="networkidle")
        page.locator('[data-testid="fallback-twin-grid"]').wait_for(state="visible", timeout=8000)
        expect(page.locator('[data-testid="fallback-twin-grid"]')).to_contain_text("全量小隊長")

        _assert_zero_errors(events)
        context.close()
        browser.close()
