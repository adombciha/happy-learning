"""Playwright E2E Suite for v0.23.0 Dual-Axis i18n (language x voice)."""

from __future__ import annotations

import os
import re
import socket
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlsplit
from urllib.request import urlopen

import pytest
from playwright.sync_api import Page, expect, sync_playwright

from tests.conftest import build_fast_v15_test_pack
from tools.build_offline import build_offline

REPO_ROOT = Path(__file__).resolve().parents[2]
SUBPATH_PREFIX = "/happy-learning"
_CJK_RE = re.compile(r"[\u4e00-\u9fff]")


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _attach_error_monitors(page: Page) -> dict[str, list[str]]:
    events: dict[str, list[str]] = {"console_errors": [], "page_errors": [], "bad_http": []}
    page.on(
        "console",
        lambda msg: events["console_errors"].append(msg.text) if msg.type == "error" else None,
    )
    page.on("pageerror", lambda exc: events["page_errors"].append(str(exc)))
    page.on(
        "response",
        lambda r: events["bad_http"].append(f"{r.status} {r.url}") if r.status >= 400 else None,
    )
    return events


def _pair_device(page: Page, base_url: str) -> str:
    page.goto(f"{base_url}/parent/status", wait_until="networkidle")
    if page.locator('[data-testid="input-parent-pin"]').is_visible():
        page.locator('[data-testid="input-parent-pin"]').fill("1234")
        page.locator('[data-testid="btn-parent-login"]').click()
    page.wait_for_selector('[data-testid="btn-gen-pair-code"]', timeout=8000)
    page.locator('[data-testid="btn-gen-pair-code"]').click()
    code_el = page.locator('[data-testid="pair-code-display"]')
    expect(code_el).to_contain_text(re.compile(r"\d{6}"), timeout=5000)
    m = re.search(r"\d{6}", code_el.inner_text())
    assert m is not None
    return m.group(0)


def _skip_dispatch_until(page: Page, target_testid: str) -> None:
    skip_btn = page.locator('[data-testid="btn-dispatch-continue"]')
    for _ in range(30):
        if page.locator(f'[data-testid="{target_testid}"]').is_visible():
            return
        if skip_btn.is_visible():
            skip_btn.click()
        page.wait_for_timeout(120)
    expect(page.locator(f'[data-testid="{target_testid}"]')).to_be_visible(timeout=8000)


@pytest.fixture(scope="module")
def isolated_v23_server(tmp_path_factory: pytest.TempPathFactory) -> Iterator[dict[str, Any]]:
    tmp_dir = tmp_path_factory.mktemp("bilingual_v23_e2e")
    packs_root = tmp_dir / "packs"
    pack_version = "v0.23.0-e2e"
    active_pack_path = build_fast_v15_test_pack(
        packs_root, version=pack_version, include_zh_audio=True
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
        raise RuntimeError("Isolated v0.23.0 server failed to start.")

    try:
        yield {
            "base_url": base_url,
            "packs_root": packs_root,
            "pack_version": pack_version,
            "tmp_dir": tmp_dir,
        }
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


class _SubpathStaticHandler(SimpleHTTPRequestHandler):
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
        if not req_path.startswith(f"{SUBPATH_PREFIX}/"):
            self.send_error(404, "Outside subpath")
            return
        super().do_GET()

    def translate_path(self, path: str) -> str:
        raw_path = unquote(urlsplit(path).path)
        rel = raw_path[len(f"{SUBPATH_PREFIX}/") :].lstrip("/") or "index.html"
        parts = [p for p in rel.split("/") if p and p != "."]
        if ".." in parts:
            return str(self._dist_root / "__traversal_blocked__")
        return str(self._dist_root.joinpath(*parts))


def test_bilingual_three_languages_pure_chinese_and_dual_child_server(
    isolated_v23_server: dict[str, Any],
) -> None:
    base_url = isolated_v23_server["base_url"]
    requested_audio: list[str] = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 1280, "height": 800})
        page = context.new_page()
        events = _attach_error_monitors(page)
        page.on(
            "request",
            lambda r: requested_audio.append(r.url)
            if (".m4a" in r.url or "/audio/" in r.url)
            else None,
        )

        # 1. Parent configures global zh-TW-bpmf, twin_a=en-US/en-US, twin_b=zh-TW/cmn-TW
        pair_code = _pair_device(page, base_url)
        expect(page.locator('[data-testid="select-global-ui-language"]')).to_have_value(
            "zh-TW-bpmf"
        )
        expect(page.locator('[data-testid="zhuyin-global-status"]')).to_contain_text("顯示注音")

        page.locator('[data-testid="select-ui-language-twin_a"]').select_option("en-US")
        page.locator('[data-testid="select-voice-locale-twin_a"]').select_option("en-US")
        with page.expect_response(
            lambda r: "/api/v1/parent/overview" in r.url
        ), page.expect_response(
            lambda r: "/api/v1/parent/profiles/twin_a" in r.url and r.request.method == "PATCH"
        ) as r_a:
            page.locator('[data-testid="btn-save-profile-twin_a"]').click()
        assert r_a.value.status == 200
        assert r_a.value.json()["ui_language_override"] == "en-US"
        expect(page.locator('[data-testid="select-ui-language-twin_a"]')).to_have_value("en-US")

        page.locator('[data-testid="select-ui-language-twin_b"]').select_option("zh-TW")
        page.locator('[data-testid="select-voice-locale-twin_b"]').select_option("cmn-TW")
        with page.expect_response(
            lambda r: "/api/v1/parent/overview" in r.url
        ), page.expect_response(
            lambda r: "/api/v1/parent/profiles/twin_b" in r.url and r.request.method == "PATCH"
        ) as r_b:
            page.locator('[data-testid="btn-save-profile-twin_b"]').click()
        assert r_b.value.status == 200
        assert r_b.value.json()["ui_language_override"] == "zh-TW"
        expect(page.locator('[data-testid="select-ui-language-twin_b"]')).to_have_value("zh-TW")

        # Parent global switch to en-US translates parent dashboard & daily mission summary
        with page.expect_response(lambda r: "/api/v1/parent/overview" in r.url):
            page.locator('[data-testid="select-global-ui-language"]').select_option("en-US")
        expect(page.locator("body")).to_have_attribute("data-writing-mode", "horizontal")
        expect(page.locator('[data-testid="select-global-ui-language"]')).to_have_value("en-US")
        with page.expect_response(lambda r: "/api/v1/parent/overview" in r.url):
            page.locator('[data-testid="select-global-ui-language"]').select_option("zh-TW-bpmf")
        expect(page.locator("body")).to_have_attribute("data-writing-mode", "vertical-zh")

        # 2. Pair child browser and verify pre-login quick switcher cycles 3 languages
        page.goto(f"{base_url}/", wait_until="networkidle")
        page.locator('[data-testid="input-pair-code"]').fill(pair_code)
        page.locator('[data-testid="btn-submit-pair"]').click()
        page.wait_for_selector('[data-testid="quick-select-language"]', timeout=8000)
        # Clear expected pre-auth 401s from initial /parent/status & unpaired / checks
        events["console_errors"].clear()
        events["bad_http"].clear()

        for code, wmode, zhuyin in (
            ("zh-TW-bpmf", "vertical-zh", "on"),
            ("zh-TW", "vertical-zh", "off"),
            ("en-US", "horizontal", "off"),
            ("zh-TW-bpmf", "vertical-zh", "on"),
        ):
            page.locator('[data-testid="quick-select-language"]').select_option(code)
            expect(page.locator("body")).to_have_attribute("data-language", code)
            expect(page.locator("body")).to_have_attribute("data-writing-mode", wmode)
            expect(page.locator("body")).to_have_attribute("data-zhuyin", zhuyin)

        # 3. Child B (zh-TW pure Chinese + cmn-TW): NO English subtitle on mission dispatch
        page.locator('[data-testid="twin-login-twin_b"]').click()
        page.wait_for_selector('[data-testid="stage-map"]', timeout=8000)
        assert page.locator('[data-testid="quick-locale-switcher"]').count() == 0
        expect(page.locator("body")).to_have_attribute("data-language", "zh-TW")
        expect(page.locator("body")).to_have_attribute("data-zhuyin", "off")

        page.locator('[data-testid="btn-start-stg_zh_01"]').click()
        page.wait_for_selector('[data-testid="mission-dispatch"]', timeout=8000)
        assert page.locator('[data-testid="dispatch-en"]').count() == 0
        _skip_dispatch_until(page, "chinese-quest")
        expect(page.locator('[data-testid="chinese-quest"]')).to_be_visible()

        # 4. Child A (en-US + en-US): horizontal writingMode, no duplicate stage-zh,
        #    english_quest_v1 L0 non-spoiler & hidden hint_zh, chinese_quest_v1 blocks zh_story_*
        page.goto(f"{base_url}/", wait_until="networkidle")
        page.wait_for_selector('[data-testid="twin-login-twin_a"]', timeout=8000)
        page.locator('[data-testid="twin-login-twin_a"]').click()
        page.wait_for_selector('[data-testid="stage-map"]', timeout=8000)
        assert page.locator('[data-testid="quick-locale-switcher"]').count() == 0
        expect(page.locator("html")).to_have_attribute("lang", "en-US")
        expect(page.locator("html")).to_have_attribute("dir", "ltr")
        expect(page.locator("body")).to_have_attribute("data-language", "en-US")
        expect(page.locator("body")).to_have_attribute("data-writing-mode", "horizontal")
        assert page.locator('[data-testid^="stage-zh-"]').count() == 0

        horiz_modes = page.evaluate(
            """() => Array.from(document.querySelectorAll('.zh-vertical'))
                .map((el) => getComputedStyle(el).writingMode)"""
        )
        assert all(m == "horizontal-tb" for m in horiz_modes), horiz_modes

        # english_quest_v1 L0 non-spoiler & hint_zh hidden
        page.locator('[data-testid="btn-start-stg_eng_01"]').click()
        _skip_dispatch_until(page, "english-quest")
        eng_prompt = page.locator('[data-testid="eng-prompt-zh"]').inner_text()
        assert eng_prompt.strip() != ""
        assert not _CJK_RE.search(eng_prompt), f"Unexpected CJK in English prompt: {eng_prompt}"
        assert "Find the " not in eng_prompt, f"L0 spoiler leaked: {eng_prompt}"
        assert "Which letter starts " not in eng_prompt, f"L0 spoiler leaked: {eng_prompt}"

        # chinese_quest_v1 under en-US: English story text & NO zh_story_* / zh_evidence_* audio
        requested_audio.clear()
        page.locator("#btn-back-map").click()
        page.wait_for_selector('[data-testid="stage-map"]', timeout=8000)
        page.locator('[data-testid="btn-start-stg_zh_01"]').click()
        if page.locator('[data-testid="btn-confirm-overwrite"]').is_visible():
            page.locator('[data-testid="btn-confirm-overwrite"]').click()
        _skip_dispatch_until(page, "chinese-quest")
        zh_story_txt = page.locator('[data-testid="zh-story-box"]').inner_text()
        assert zh_story_txt.strip() != ""
        assert not _CJK_RE.search(zh_story_txt), f"CJK leaked in en-US reading box: {zh_story_txt}"
        assert not any(
            ("zh_story_" in u or "zh_evidence_" in u) for u in requested_audio
        ), requested_audio

        assert not events["console_errors"], events["console_errors"]
        assert not events["page_errors"], events["page_errors"]
        assert not events["bad_http"], events["bad_http"]
        context.close()
        browser.close()


def test_bilingual_offline_demo_subpath_e2e(
    isolated_v23_server: dict[str, Any],
) -> None:
    dist_dir = isolated_v23_server["tmp_dir"] / "offline_v23_demo"
    build_offline(
        pack_version=isolated_v23_server["pack_version"],
        mode="demo",
        out_dir=dist_dir,
        packs_dir=isolated_v23_server["packs_root"],
        base_path=".",
    )
    port = _find_free_port()
    handler = partial(_SubpathStaticHandler, dist_root=dist_dir)
    server = ThreadingHTTPServer(("127.0.0.1", port), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base_url = f"http://127.0.0.1:{port}{SUBPATH_PREFIX}"
    api_requests: list[str] = []

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(viewport={"width": 1280, "height": 800})
            page = context.new_page()
            events = _attach_error_monitors(page)
            page.on(
                "request",
                lambda r: api_requests.append(r.url) if "/api/v1/" in r.url else None,
            )

            page.goto(f"{base_url}/", wait_until="networkidle")
            page.wait_for_selector('[data-testid="quick-select-language"]', timeout=8000)

            page.locator('[data-testid="quick-select-language"]').select_option("en-US")
            expect(page.locator("body")).to_have_attribute("data-language", "en-US")
            expect(page.locator("body")).to_have_attribute("data-writing-mode", "horizontal")
            expect(page.locator('[data-testid="btn-reset-demo"]')).to_contain_text("Reset")

            page.locator('[data-testid="quick-select-language"]').select_option("zh-TW")
            expect(page.locator("body")).to_have_attribute("data-language", "zh-TW")
            expect(page.locator("body")).to_have_attribute("data-zhuyin", "off")

            page.locator('[data-testid="quick-select-language"]').select_option("zh-TW-bpmf")
            expect(page.locator("body")).to_have_attribute("data-zhuyin", "on")

            assert not api_requests, api_requests
            assert not events["console_errors"], events["console_errors"]
            assert not events["page_errors"], events["page_errors"]
            assert not events["bad_http"], events["bad_http"]
            context.close()
            browser.close()
    finally:
        server.shutdown()
        server.server_close()
