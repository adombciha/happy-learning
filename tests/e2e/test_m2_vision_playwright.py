"""Playwright E2E tests for M2 vision media init order, face-scan & frame upload.

Covers both Chromium (--use-fake-device-for-media-stream) and WebKit (stubbed getUserMedia
via page.addInitScript) under simulated VISION_ENABLED=true mode, advancing past login
into an active session and validating /openapi.json compliance.
"""

from __future__ import annotations

import json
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

import httpx
import jsonschema
import pytest
from playwright.sync_api import sync_playwright

from app.config import Settings
from app.db.connection import init_databases
from app.db.seed import seed_database

pytestmark = pytest.mark.vision

MEDIA_ORDER_INIT_SCRIPT = """
(() => {
    window.__mediaInitOrder = [];

    if (!navigator.mediaDevices) {
        Object.defineProperty(navigator, 'mediaDevices', {
            value: {},
            configurable: true,
        });
    }

    const makeStubCanvas = () => {
        const canvas = document.createElement('canvas');
        canvas.width = 320;
        canvas.height = 240;
        const ctx = canvas.getContext('2d');
        if (ctx) {
            ctx.fillStyle = '#EBF6FF';
            ctx.fillRect(0, 0, 320, 240);
            ctx.fillStyle = '#3B82F6';
            ctx.beginPath();
            ctx.arc(160, 120, 50, 0, Math.PI * 2);
            ctx.fill();
        }
        return canvas;
    };

    const makeStubStream = () => {
        const canvas = makeStubCanvas();
        if (typeof canvas.captureStream === 'function') {
            try {
                const stream = canvas.captureStream(10);
                if (stream) {
                    stream.__stubCanvas = canvas;
                    return stream;
                }
            } catch (_err) {
                // Fall back to virtual stream below
            }
        }
        return {
            __stubCanvas: canvas,
            getTracks: () => [{ stop: () => {}, kind: 'video' }],
            getVideoTracks: () => [{ stop: () => {}, kind: 'video' }],
        };
    };

    // Ensure stub streams work smoothly with HTMLVideoElement & Canvas drawImage in WebKit
    const origPlay = HTMLMediaElement.prototype.play;
    HTMLMediaElement.prototype.play = function (...args) {
        if (this.srcObject && this.srcObject.__stubCanvas) {
            try {
                if (this.readyState < 2) {
                    Object.defineProperty(this, 'readyState', { value: 4, configurable: true });
                    Object.defineProperty(this, 'videoWidth', { value: 320, configurable: true });
                    Object.defineProperty(this, 'videoHeight', { value: 240, configurable: true });
                }
            } catch (_err) {}
            return Promise.resolve();
        }
        return origPlay ? origPlay.apply(this, args) : Promise.resolve();
    };

    const origDrawImage = CanvasRenderingContext2D.prototype.drawImage;
    CanvasRenderingContext2D.prototype.drawImage = function (source, ...rest) {
        if (source && source.srcObject && source.srcObject.__stubCanvas) {
            return origDrawImage.call(this, source.srcObject.__stubCanvas, ...rest);
        }
        return origDrawImage.call(this, source, ...rest);
    };

    const origGetUserMedia = navigator.mediaDevices.getUserMedia
        ? navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices)
        : null;

    navigator.mediaDevices.getUserMedia = async (constraints) => {
        window.__mediaInitOrder.push('getUserMedia');
        if (origGetUserMedia) {
            try {
                return await origGetUserMedia(constraints);
            } catch (_err) {
                return makeStubStream();
            }
        }
        return makeStubStream();
    };

    const OrigAudioCtx = window.AudioContext || window.webkitAudioContext;
    if (OrigAudioCtx) {
        const origStateDesc = Object.getOwnPropertyDescriptor(OrigAudioCtx.prototype, 'state');
        const WrappedAudioCtx = function (...args) {
            const ctx = new OrigAudioCtx(...args);
            let forcedSuspended = true;
            try {
                Object.defineProperty(ctx, 'state', {
                    configurable: true,
                    get() {
                        if (forcedSuspended) return 'suspended';
                        if (origStateDesc && origStateDesc.get) {
                            return origStateDesc.get.call(ctx);
                        }
                        return 'running';
                    },
                });
            } catch (_err) {}
            const origResume = ctx.resume.bind(ctx);
            ctx.resume = async function (...rArgs) {
                window.__mediaInitOrder.push('AudioContext.resume');
                forcedSuspended = false;
                return origResume(...rArgs);
            };
            return ctx;
        };
        WrappedAudioCtx.prototype = OrigAudioCtx.prototype;
        if (window.AudioContext) window.AudioContext = WrappedAudioCtx;
        if (window.webkitAudioContext) window.webkitAudioContext = WrappedAudioCtx;
    }

    const audioSessionProxy = {
        _type: 'auto',
        get type() {
            return this._type;
        },
        set type(val) {
            this._type = val;
            window.__mediaInitOrder.push('audioSession');
        },
    };
    try {
        Object.defineProperty(navigator, 'audioSession', {
            value: audioSessionProxy,
            configurable: true,
        });
    } catch (_err) {
        // Ignore if non-configurable in target browser
    }

    // Playwright WebKit page.route omits Blob post_data_buffer; materialize Blob -> ArrayBuffer
    const origFetch = window.fetch.bind(window);
    window.fetch = async (input, init) => {
        if (init && init.body instanceof Blob) {
            const buf = await init.body.arrayBuffer();
            return origFetch(input, { ...init, body: buf });
        }
        return origFetch(input, init);
    };
})();
"""


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _wait_for_server(
    proc: subprocess.Popen[bytes], base_url: str, timeout_sec: float = 20.0
) -> None:
    deadline = time.monotonic() + timeout_sec
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            out = proc.stdout.read().decode("utf-8", errors="replace") if proc.stdout else ""
            raise RuntimeError(f"Test server exited early:\n{out}")
        try:
            with urlopen(f"{base_url}/healthz", timeout=1.0) as resp:
                if resp.status == 200:
                    return
        except Exception:
            pass
        time.sleep(0.25)
    raise RuntimeError(f"Test server at {base_url} did not become ready within {timeout_sec}s")


def _resolve_openapi_schema(
    openapi: dict[str, Any], method: str, path: str
) -> dict[str, Any] | None:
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
    return ok_resp.get("content", {}).get("application/json", {}).get("schema")


def _validate_against_openapi(
    openapi: dict[str, Any], method: str, path: str, payload: Any
) -> None:
    schema = _resolve_openapi_schema(openapi, method, path)
    if schema is None:
        return
    resolver = jsonschema.RefResolver.from_schema(openapi)
    jsonschema.validate(instance=payload, schema=schema, resolver=resolver)


@pytest.fixture(scope="module")
def m2_live_server(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    """Boot an isolated M2-simulated Uvicorn test server on a random localhost port."""
    repo_root = Path(__file__).resolve().parents[2]
    active_pack = repo_root / "content_packs" / "active_pack.json"
    if (
        not (repo_root / "app" / "main.py").is_file()
        or not (repo_root / "web" / "index.html").is_file()
    ):
        pytest.skip("M3/M4 runtime or frontend files are not present yet.")
    if not active_pack.is_file():
        pytest.skip("Content pack not built yet; run tools.build_pack --mock-silence first.")

    tmp_path = tmp_path_factory.mktemp("m2_e2e_server")
    learning_db = tmp_path / "data" / "learning.db"
    biometrics_db = tmp_path / "data" / "biometrics.db"
    backup_dir = tmp_path / "backups"
    avatar_dir = tmp_path / "data" / "avatars"

    settings = Settings(
        learning_db_path=learning_db,
        biometrics_db_path=biometrics_db,
        backup_dir=backup_dir,
        avatar_dir=avatar_dir,
        active_pack_path=active_pack,
        vision_enabled=False,
        parent_pin_initial="2468",
    )
    l_conn, b_conn = init_databases(settings)
    try:
        seed_database(l_conn, settings)
        l_conn.execute(
            "UPDATE parent_settings SET value_json = 'true' WHERE key = 'vision_enabled';"
        )
    finally:
        l_conn.close()
        b_conn.close()

    port = _find_free_port()
    base_url = f"http://127.0.0.1:{port}"
    env = os.environ.copy()
    env.update(
        {
            "APP_HOST": "127.0.0.1",
            "APP_PORT": str(port),
            "LEARNING_DB_PATH": str(learning_db),
            "BIOMETRICS_DB_PATH": str(biometrics_db),
            "BACKUP_DIR": str(backup_dir),
            "AVATAR_DIR": str(avatar_dir),
            "ACTIVE_PACK_PATH": str(active_pack),
            "PARENT_PIN_INITIAL": "2468",
            "VISION_ENABLED": "false",
            "PYTHONUNBUFFERED": "1",
        }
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
        cwd=str(repo_root),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    try:
        _wait_for_server(proc, base_url)
        yield base_url
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5.0)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=2.0)


@pytest.mark.parametrize("engine_name", ["chromium", "webkit"])
def test_m2_media_init_order_facescan_session_and_vision_frame(
    engine_name: str,
    m2_live_server: str,
) -> None:
    """Verify init order, simulated VISION_ENABLED=true face-scan -> session -> vision/frame."""
    base_url = m2_live_server
    target_profile_id = "twin_a" if engine_name == "chromium" else "twin_b"
    with httpx.Client(base_url=base_url, timeout=5.0) as client:
        login = client.post("/api/v1/parent/login", json={"pin": "2468"})
        assert login.status_code == 200
        pair = client.post("/api/v1/parent/devices/pair-code")
        assert pair.status_code == 200
        pair_code = pair.json()["pair_code"]

    with urlopen(f"{base_url}/openapi.json", timeout=5.0) as resp:
        openapi_schema = json.loads(resp.read().decode("utf-8"))

    with sync_playwright() as pw:
        browser_launcher = getattr(pw, engine_name)
        launch_kwargs: dict[str, Any] = {"headless": True}
        if engine_name == "chromium":
            launch_kwargs["args"] = [
                "--use-fake-device-for-media-stream",
                "--use-fake-ui-for-media-stream",
            ]
        browser = browser_launcher.launch(**launch_kwargs)
        context = browser.new_context(viewport={"width": 1280, "height": 800})
        try:
            page = context.new_page()
            console_errors: list[str] = []
            page_errors: list[str] = []
            validated_paths: set[str] = set()

            page.on(
                "console",
                lambda msg: console_errors.append(msg.text)
                if msg.type == "error"
                else None,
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
                    return
                if "application/json" not in response.headers.get("content-type", ""):
                    return
                try:
                    body = response.json()
                except Exception:
                    return
                method = response.request.method.upper()
                _validate_against_openapi(openapi_schema, method, path, body)
                validated_paths.add(f"{method} {path}")

            page.on("response", on_response)

            # Pair device cookie inside browser context
            page.goto(base_url, wait_until="networkidle")
            pair_status = page.evaluate(
                """async ({ code, ua }) => {
                    const res = await fetch('/api/v1/auth/pair-device', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({ pair_code: code, ua_family: ua }),
                    });
                    return res.status;
                }""",
                {"code": pair_code, "ua": engine_name},
            )
            assert pair_status == 200
            console_errors.clear()
            page_errors.clear()

            # Instrument media init order on reload
            page.add_init_script(MEDIA_ORDER_INIT_SCRIPT)

            # Simulate M2 VISION_ENABLED=true readiness on /healthz
            def handle_healthz(route: Any) -> None:
                resp = route.fetch()
                data = resp.json()
                data["vision_ready"] = True
                _validate_against_openapi(openapi_schema, "GET", "/healthz", data)
                route.fulfill(
                    status=200,
                    content_type="application/json",
                    body=json.dumps(data),
                )

            face_scan_calls: list[dict[str, Any]] = []
            vision_frame_calls: list[dict[str, Any]] = []

            def handle_face_scan(route: Any) -> None:
                req = route.request
                body = req.post_data_buffer or b""
                ctype = req.headers.get("content-type", "")
                assert ctype.startswith("application/octet-stream")
                assert 0 < len(body) <= 102400
                assert body[:3] == b"\xff\xd8\xff"
                face_scan_calls.append({"content_type": ctype, "size": len(body)})

                # 1st frame ambiguous -> 2nd & 3rd frames match (ui_workspace requires 2 matches)
                payload = (
                    {
                        "decision": "ambiguous",
                        "matched_profile_id": None,
                        "top1_cosine": 0.31,
                        "margin": 0.05,
                        "faces_count": 1,
                        "baseline_yaw": None,
                        "baseline_pitch": None,
                        "luma": 120.0,
                    }
                    if len(face_scan_calls) == 1
                    else {
                        "decision": "match",
                        "matched_profile_id": target_profile_id,
                        "top1_cosine": 0.78,
                        "margin": 0.25,
                        "faces_count": 1,
                        "baseline_yaw": 0.0,
                        "baseline_pitch": 0.0,
                        "luma": 120.0,
                    }
                )
                _validate_against_openapi(openapi_schema, "POST", "/api/v1/auth/face-scan", payload)
                route.fulfill(
                    status=200,
                    content_type="application/json",
                    body=json.dumps(payload),
                )

            def handle_vision_frame(route: Any) -> None:
                req = route.request
                body = req.post_data_buffer or b""
                ctype = req.headers.get("content-type", "")
                assert ctype.startswith("application/octet-stream")
                assert 0 < len(body) <= 102400
                assert body[:3] == b"\xff\xd8\xff"
                vision_frame_calls.append({"content_type": ctype, "size": len(body)})

                payload = {
                    "ml_available": True,
                    "attention_state": "ENGAGED",
                    "retry_after_sec": None,
                }
                _validate_against_openapi(openapi_schema, "POST", "/api/v1/vision/frame", payload)
                route.fulfill(
                    status=200,
                    content_type="application/json",
                    body=json.dumps(payload),
                )

            page.route("**/healthz", handle_healthz)
            page.route("**/api/v1/auth/face-scan", handle_face_scan)
            page.route("**/api/v1/vision/frame**", handle_vision_frame)

            page.goto(base_url, wait_until="networkidle")

            # 1. Trigger media initialization & face scan
            start_btn = page.locator('[data-testid="btn-start-mission"]')
            start_btn.wait_for(state="visible", timeout=6000)
            start_btn.click()

            # 2. Verify strict init order: getUserMedia -> AudioContext.resume -> audioSession
            page.wait_for_function(
                "() => (window.__mediaInitOrder || []).length >= 2", timeout=6000
            )
            init_order = page.evaluate("() => window.__mediaInitOrder")
            assert "getUserMedia" in init_order
            assert "AudioContext.resume" in init_order
            assert init_order.index("getUserMedia") < init_order.index("AudioContext.resume")
            if "audioSession" in init_order:
                assert init_order.index("AudioContext.resume") < init_order.index("audioSession")

            # 3. Advance past face-scan CONFIRM into active STAGE_MAP session
            confirm_btn = page.locator('[data-testid="btn-confirm-go"]')
            confirm_btn.wait_for(state="visible", timeout=8000)
            assert len(face_scan_calls) >= 2
            confirm_btn.click()

            page.locator('[data-testid="stage-map"]').wait_for(state="visible", timeout=8000)

            # 4. Wait for at least one 0.5 FPS POST /api/v1/vision/frame upload
            deadline = time.monotonic() + 8.0
            while len(vision_frame_calls) == 0 and time.monotonic() < deadline:
                page.wait_for_timeout(250)

            assert len(face_scan_calls) >= 2
            assert len(vision_frame_calls) >= 1
            assert "POST /api/v1/sessions/start" in validated_paths
            assert console_errors == []
            assert page_errors == []
        finally:
            context.close()
            browser.close()
