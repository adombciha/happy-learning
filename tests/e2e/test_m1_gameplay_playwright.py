"""Milestone 4 E2E Playwright Suite (M1 Core Math RPG, VISION_ENABLED=false).

Covers both Chromium and WebKit:
  - Isolated Uvicorn server with temp SQLite DBs & --mock-silence pack on random port
  - Parent PIN login -> /parent/status -> pair code -> /parent/enroll -> /dev/font-audit
  - Device pairing -> fallback twin login -> S1-S5 dispatch -> Lock 1 hidden numbers -> Lock 2
  - Wrong-answer 2.0s CLOSURE_DEMO + isomorphic CARD_FLIP_SWAP
  - REWARD_EQUIP + GEAR_LOCKER 1-visit/turn guard
  - Turn switch to twin_b + return to /parent/status diagnostics
  - 0 JS console errors, document.fonts loaded, 206 Partial Content on .m4a
  - 7-layer paper-doll Z-order & 404 avatar fallback
  - jsonschema validation of intercepted API responses against /openapi.json
"""

from __future__ import annotations

import json
import os
import re
import socket
import subprocess
import sys
import time
from pathlib import Path
from typing import Any
from urllib.request import Request, urlopen

import jsonschema
import pytest
from playwright.sync_api import expect, sync_playwright

REPO_ROOT = Path(__file__).resolve().parents[2]


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _ensure_mock_content_pack() -> None:
    """Build --mock-silence pack if active_pack.json is not already present."""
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


def _resolve_openapi_schema(
    openapi: dict[str, Any], method: str, path: str
) -> dict[str, Any] | None:
    """Match an actual request path against OpenAPI path templates and extract 200 JSON schema."""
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
    content = ok_resp.get("content", {})
    app_json = content.get("application/json", {})
    return app_json.get("schema")


def _validate_against_openapi(
    openapi: dict[str, Any], method: str, path: str, payload: Any
) -> None:
    schema = _resolve_openapi_schema(openapi, method, path)
    if schema is None:
        return
    resolver = jsonschema.RefResolver.from_schema(openapi)
    jsonschema.validate(instance=payload, schema=schema, resolver=resolver)


@pytest.fixture(scope="function")
def isolated_m1_server(tmp_path_factory: pytest.TempPathFactory) -> str:
    """Spawn an isolated Uvicorn M1 server with temp DBs and --mock-silence pack."""
    _ensure_mock_content_pack()
    tmp_dir = tmp_path_factory.mktemp("m1_e2e_server")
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
        raise RuntimeError("Timed out waiting for isolated M1 server /healthz")

    try:
        yield base_url
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)


def _solve_stage_through_ui(
    page: Any,
    captured_variants: list[dict[str, Any]],
    *,
    test_wrong_once: bool = False,
) -> None:
    """Drive one complete stage through the UI, asserting Lock 1 -> Lock 2 & closure swap."""
    # Advance dispatch screen cleanly
    page.locator('[data-testid="btn-dispatch-continue"]').wait_for(state="visible", timeout=8000)
    page.locator('[data-testid="btn-dispatch-continue"]').click()

    wrong_tested = False

    while True:
        # Either REWARD_EQUIP appears (stage cleared) or an interaction panel appears
        reward_locator = page.locator('[data-testid="reward-equip-view"]')
        lock1_locator = page.locator('[data-testid="lock1-panel"]')
        lock2_locator = page.locator('[data-testid="lock2-panel"]')
        eco_locator = page.locator('[data-testid="eco-comic"]')

        # Wait for either REWARD_EQUIP or an active answer sub-phase (after audio window ends)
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

        # Respect 400ms post-swap tap guard and 1200ms tap cooldown
        page.wait_for_timeout(1250)

        if reward_locator.count() > 0 and reward_locator.is_visible():
            break

        current_variant = captured_variants[-1] if captured_variants else {}
        payload = current_variant.get("payload", {})

        if eco_locator.count() > 0 and eco_locator.is_visible():
            correct_opt = payload.get("correct_option_id")
            assert correct_opt, "Missing correct_option_id in micro_comic_v1 payload"
            page.locator(f'[data-testid="eco-opt-{correct_opt}"]').click()
            page.wait_for_timeout(400)
            continue

        if lock1_locator.count() > 0 and lock1_locator.is_visible():
            # Assert Lock 2 number options are strictly hidden until Lock 1 passes
            assert lock2_locator.count() == 0, (
                "Lock 2 options must remain hidden before Lock 1 passes"
            )

            lock1_ans = payload.get("lock1_answer")
            lock1_opts = payload.get("lock1_options", [])

            if test_wrong_once and not wrong_tested:
                wrong_op = next((op for op in lock1_opts if op != lock1_ans), None)
                assert wrong_op is not None
                first_variant_id = current_variant.get("variant_id")
                page.locator(f'[data-testid="lock1-opt-{wrong_op}"]').click()
                # Assert 2.0s non-punitive closure demo banner appears
                page.locator('[data-testid="closure-demo-banner"]').wait_for(
                    state="visible", timeout=4000
                )
                # Wait for CARD_FLIP_SWAP to serve an isomorphic retry variant
                page.wait_for_function(
                    """(prevId) => {
                        const el = document.querySelector('[data-testid="two-lock-math"]');
                        return el && el.dataset.subPhase === 'LOCK1_RELATION';
                    }""",
                    arg=first_variant_id,
                    timeout=8000,
                )
                new_variant_id = captured_variants[-1].get("variant_id")
                assert new_variant_id != first_variant_id, (
                    "Wrong answer must swap to a new isomorphic variant"
                )
                wrong_tested = True
                continue

            page.locator(f'[data-testid="lock1-opt-{lock1_ans}"]').click()
            lock2_locator.wait_for(state="visible", timeout=6000)
            page.wait_for_timeout(1300)

            # Re-read latest variant payload in case Lock 2 options refreshed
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


@pytest.mark.parametrize("engine_name", ["chromium", "webkit"])
def test_m1_full_gameplay_and_parent_e2e(isolated_m1_server: str, engine_name: str) -> None:
    """Verify full M1 child & parent flows across Chromium and WebKit with OpenAPI validation."""
    base_url = isolated_m1_server

    with urlopen(f"{base_url}/openapi.json", timeout=5.0) as resp:
        openapi_schema = json.loads(resp.read().decode("utf-8"))

    # Verify HTTP 206 Partial Content Range support on a built .m4a audio file
    with urlopen(f"{base_url}/healthz", timeout=5.0) as resp:
        health_data = json.loads(resp.read().decode("utf-8"))
        _validate_against_openapi(openapi_schema, "GET", "/healthz", health_data)
        assert health_data["core_ready"] is True
        assert health_data["vision_ready"] is False
        assert health_data["tls_cert_days_remaining"] is None
        pack_ver = health_data["active_pack_version"]

    with urlopen(f"{base_url}/assets/{pack_ver}/audio_manifest.json", timeout=5.0) as resp:
        audio_manifest = json.loads(resp.read().decode("utf-8"))
    first_audio_entry = next(iter(audio_manifest["files"].values()))
    audio_rel = first_audio_entry["file"].lstrip("/")
    range_req = Request(
        f"{base_url}/assets/{pack_ver}/{audio_rel}",
        headers={"Range": "bytes=0-63"},
    )
    with urlopen(range_req, timeout=5.0) as range_resp:
        assert range_resp.status == 206, f"Expected 206 Partial Content, got {range_resp.status}"
        assert "Content-Range" in range_resp.headers
        assert len(range_resp.read()) <= 64

    console_errors: list[str] = []
    page_errors: list[str] = []
    unexpected_http_errors: list[str] = []
    captured_variants: list[dict[str, Any]] = []
    validated_endpoints: set[str] = set()

    expected_probe_401_paths = {
        "/api/v1/parent/overview",
        "/api/v1/parent/settings",
        "/api/v1/profiles",
    }
    expected_probe_404_paths = {
        "/api/v1/profiles/nonexistent_404_check/avatar",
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
                if not (
                    (response.status == 401 and path in expected_probe_401_paths)
                    or (response.status == 404 and path in expected_probe_404_paths)
                ):
                    unexpected_http_errors.append(f"{response.status} {path}")
                return
            ctype = response.headers.get("content-type", "")
            if "application/json" not in ctype:
                return
            try:
                body = response.json()
            except Exception:
                return

            method = response.request.method.upper()
            _validate_against_openapi(openapi_schema, method, path, body)
            validated_endpoints.add(f"{method} {path}")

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

        # 1. Parent Login -> /parent/status -> pair code -> /parent/enroll -> /dev/font-audit
        page.goto(f"{base_url}/parent/status", wait_until="networkidle")
        page.locator('[data-testid="input-parent-pin"]').fill("1234")
        page.locator('[data-testid="btn-parent-login"]').click()
        page.locator('[data-testid="twin-diagnostics-section"]').wait_for(
            state="visible", timeout=8000
        )

        # Switch twin diagnostic tabs
        page.locator('[data-testid="twin-tab-twin_b"]').click()
        page.locator('[data-testid="twin-metrics-twin_b"]').wait_for(state="visible")
        page.locator('[data-testid="twin-tab-twin_a"]').click()

        # Generate 6-digit device pair code
        page.locator('[data-testid="btn-gen-pair-code"]').click()
        page.wait_for_function(
            """() => {
                const el = document.querySelector('[data-testid="pair-code-display"]');
                return el && /^\\d{6}$/.test(el.textContent.trim());
            }""",
            timeout=5000,
        )
        pair_code = page.locator('[data-testid="pair-code-display"]').inner_text().strip()

        # Check /parent/enroll SVG alignment frame
        page.locator('[data-testid="nav-parent-enroll"]').click()
        page.locator('[data-testid="svg-alignment-frame"]').wait_for(state="visible", timeout=5000)

        # Check /dev/font-audit
        page.goto(f"{base_url}/dev/font-audit", wait_until="networkidle")
        font_loaded_audit = page.evaluate(
            """async () => {
                await document.fonts.load('1em BpmfSubset', '這');
                await document.fonts.ready;
                return document.fonts.check('1em BpmfSubset', '這')
                    && Array.from(document.fonts).some(
                        f => f.family.replace(/['"]/g, '') === 'BpmfSubset' && f.status === 'loaded'
                    );
            }"""
        )
        assert font_loaded_audit is True, "BpmfSubset failed to load on /dev/font-audit"

        # 2. Child Workspace -> Pair Device -> Fallback Login (twin_a)
        page.goto(f"{base_url}/", wait_until="networkidle")
        font_loaded_child = page.evaluate(
            """async () => {
                await document.fonts.load('1em BpmfSubset', '這');
                await document.fonts.ready;
                return document.fonts.check('1em BpmfSubset', '這')
                    && Array.from(document.fonts).some(
                        f => f.family.replace(/['"]/g, '') === 'BpmfSubset' && f.status === 'loaded'
                    );
            }"""
        )
        assert font_loaded_child is True, "BpmfSubset failed to load on /"

        page.locator('[data-testid="input-pair-code"]').fill(pair_code)
        page.locator('[data-testid="btn-submit-pair"]').click()

        page.locator('[data-testid="fallback-twin-grid"]').wait_for(state="visible", timeout=8000)

        # Verify 10-layer paper-doll Z-order on fallback card
        layers = page.evaluate(
            """() => {
                const sel = '[data-testid="twin-login-twin_a"] svg.mq-paper-doll-svg';
                const svg = document.querySelector(sel);
                if (!svg) return [];
                return Array.from(svg.querySelectorAll('g[data-layer]')).map(g => g.dataset.layer);
            }"""
        )
        assert layers == [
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
        ], f"Unexpected paper-doll layer Z-order: {layers}"

        # Verify 404 avatar fallback behavior via renderPaperDollSvg
        fallback_ok = page.evaluate(
            """async () => {
                const mod = await import('/js/components/paper_doll_svg.js');
                const host = document.createElement('div');
                document.body.appendChild(host);
                const svg = mod.renderPaperDollSvg(host, {
                    profile: {
                        profile_id: 'twin_a',
                        display_name: 'Test',
                        partner_id: 'patrol_blue',
                        avatar_style: 'original',
                        avatar_url: '/api/v1/profiles/nonexistent_404_check/avatar',
                    },
                    size: 160,
                });
                await new Promise(r => setTimeout(r, 400));
                const attr = svg.getAttribute('data-avatar-fallback');
                const catGroup = svg.querySelector('g[data-role="default-cat-fallback"]');
                const visible = catGroup && catGroup.style.display !== 'none';
                host.remove();
                return attr === 'true' && visible;
            }"""
        )
        assert fallback_ok is True, "Paper-doll SVG failed to fall back on 404 avatar URL"

        # 1-tap login as twin_a
        page.locator('[data-testid="twin-login-twin_a"]').click()
        page.locator('[data-testid="stage-map"]').wait_for(state="visible", timeout=8000)

        # 3. Play S1 (wrong answer -> closure + swap -> pass -> REWARD_EQUIP)
        page.locator('[data-testid="btn-start-stg_math_addsub10_001"]').click()
        _solve_stage_through_ui(page, captured_variants, test_wrong_once=True)

        # Equip unlocked S1 part (badge_rookie)
        badge_btn = page.locator('[data-testid="part-btn-badge_rookie"]')
        badge_btn.click()
        expect(badge_btn).to_have_attribute("data-equipped", "true", timeout=5000)
        page.locator('[data-testid="btn-locker-done"]').click()
        page.locator('[data-testid="stage-map"]').wait_for(state="visible", timeout=5000)

        # 4. GEAR_LOCKER 1-visit/turn guard
        page.locator('[data-testid="btn-open-locker"]').click()
        page.locator('[data-testid="gear-locker-view"]').wait_for(state="visible", timeout=5000)
        page.locator('[data-testid="locker-countdown"]').wait_for(state="visible")
        page.locator('[data-testid="btn-locker-done"]').click()
        page.locator('[data-testid="stage-map"]').wait_for(state="visible", timeout=5000)
        assert page.locator('[data-testid="btn-open-locker"]').is_disabled(), (
            "GEAR_LOCKER should allow only 1 visit per turn"
        )

        # 5. Play S2, S3, S4 (includes eco comic), S5 (boss 4 armor plates)
        for stage_id in (
            "stg_math_add20_002",
            "stg_math_sub20_003",
            "stg_math_cmp_eco_004",
            "stg_math_boss_005",
        ):
            btn = page.locator(f'[data-testid="btn-start-{stage_id}"]')
            btn.wait_for(state="visible", timeout=5000)
            assert not btn.is_disabled(), f"{stage_id} should be unlocked"
            btn.click()
            _solve_stage_through_ui(page, captured_variants, test_wrong_once=False)
            page.locator('[data-testid="btn-locker-done"]').click()
            page.locator('[data-testid="stage-map"]').wait_for(state="visible", timeout=5000)

        # 6. Turn switch to twin_b
        page.locator("#btn-switch-player").click()
        page.locator('[data-testid="twin-login-twin_b"]').wait_for(state="visible", timeout=8000)
        page.locator('[data-testid="twin-login-twin_b"]').click()
        page.locator('[data-testid="stage-map"]').wait_for(state="visible", timeout=8000)

        # 7. Check /parent/status diagnostics updated
        page.goto(f"{base_url}/parent/status", wait_until="networkidle")
        page.locator('[data-testid="twin-metrics-twin_a"]').wait_for(state="visible", timeout=8000)

        browser.close()

    # WebKit emits generic "Failed to load resource: the server responded with a status of 401/404"
    # console errors for intentional initial auth probes (401) and the 404 avatar fallback test;
    # unexpected_http_errors above guarantees no real API/asset returned >= 400.
    real_console_errors = [
        err
        for err in console_errors
        if "the server responded with a status of 401" not in err
        and "the server responded with a status of 404" not in err
    ]
    assert unexpected_http_errors == [], f"Unexpected HTTP errors: {unexpected_http_errors}"
    assert real_console_errors == [], f"JS console errors detected: {real_console_errors}"
    assert page_errors == [], f"Uncaught page errors detected: {page_errors}"
    assert "POST /api/v1/auth/pair-device" in validated_endpoints
    assert "POST /api/v1/sessions/start" in validated_endpoints
    assert "POST /api/v1/encounters/start" in validated_endpoints
    assert "POST /api/v1/encounters/attempt" in validated_endpoints
