"""Playwright E2E Suite for V1.9.0 Parent-Only Expression Diagnostics & Calibration."""

from __future__ import annotations

import json
import os
import re
import socket
import sqlite3
import struct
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
def isolated_v19_server(tmp_path_factory: pytest.TempPathFactory) -> Iterator[dict[str, Any]]:
    tmp_dir = tmp_path_factory.mktemp("expr_v19_e2e")
    packs_root = tmp_dir / "packs"
    active_pack_path = build_fast_v15_test_pack(packs_root, version="v1.9.0-e2e")
    learning_db = tmp_dir / "learning.db"
    bio_db = tmp_dir / "biometrics.db"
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
            "BIOMETRICS_DB_PATH": str(bio_db),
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

    now_ms = int(time.time() * 1000)
    with sqlite3.connect(str(learning_db)) as conn:
        for i, lbl in enumerate(("FOCUSED", "HAPPY", "PUZZLED", "PUZZLED", "DISCOURAGED")):
            conn.execute(
                """
                INSERT INTO telemetry_events (
                    event_uuid, ts_ms, profile_id, device_id, session_id,
                    content_version, stage_id, slot_id, variant_id,
                    event_type, payload_json
                ) VALUES (?, ?, 'twin_a', 'dev_e2e', 'sess_e2e', 'v1.9.0-e2e',
                          'stg_zh_01', 'slot_zh_01_01', 'v_1', 'expression_reaction', ?);
                """,
                (f"ev_expr_{i}", now_ms + i * 1000, json.dumps({"label": lbl, "confidence": 0.72})),
            )
    blob_208 = struct.pack("<52f", *([0.1] * 52))
    with sqlite3.connect(str(bio_db)) as bconn:
        bconn.execute(
            """
            INSERT INTO expression_prototypes (
                sample_id, profile_id, label, vector_blob_208b, created_at
            ) VALUES ('exp_e2e_1', 'twin_a', 'PUZZLED', ?, ?);
            """,
            (blob_208, int(time.time())),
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
        raise RuntimeError("Isolated V1.9.0 server failed to start.")

    try:
        yield {"base_url": base_url}
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


def test_parent_expression_diagnostics_calibration_and_child_isolation(
    isolated_v19_server: dict[str, Any],
) -> None:
    base_url = isolated_v19_server["base_url"]

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 1280, "height": 800})
        page = context.new_page()

        # 1. Parent /parent/status displays expression diagnostics & hotspot
        page.goto(f"{base_url}/parent/status", wait_until="networkidle")
        page.locator('[data-testid="input-parent-pin"]').fill("1234")
        page.locator('[data-testid="btn-parent-login"]').click()
        card = page.locator('[data-testid="expression-diagnostics-card"]')
        expect(card).to_be_visible(timeout=8000)
        expect(page.locator('[data-testid="expr-cal-badge"]')).to_contain_text("已校準 1 筆")
        expect(page.locator('[data-testid="expr-bar-PUZZLED"]')).to_contain_text("40%")
        expect(page.locator('[data-testid="expr-hotspot-stg_zh_01"]')).to_be_visible()

        # 2. Pair code for child check
        page.locator('[data-testid="btn-gen-pair-code"]').click()
        code_el = page.locator('[data-testid="pair-code-display"]')
        expect(code_el).to_contain_text(re.compile(r"\d{6}"), timeout=5000)
        m = re.search(r"\d{6}", code_el.inner_text())
        assert m is not None
        pair_code = m.group(0)

        # 3. Parent /parent/enroll displays 4-label calibration card & reset works
        page.locator('[data-testid="nav-parent-enroll"]').click()
        cal_card = page.locator('[data-testid="expression-calibration-card"]')
        expect(cal_card).to_be_visible(timeout=8000)
        expect(page.locator('[data-testid="expr-cal-count-PUZZLED"]')).to_contain_text("1 筆")
        page.locator('[data-testid="btn-reset-expressions"]').click()
        expect(page.locator('[data-testid="expr-cal-count-PUZZLED"]')).to_contain_text(
            "0 筆", timeout=5000
        )

        # 4. Child UI shows ZERO expression labels or diagnostics
        page.goto(f"{base_url}/", wait_until="networkidle")
        page.locator('[data-testid="input-pair-code"]').fill(pair_code)
        page.locator('[data-testid="btn-submit-pair"]').click()
        page.wait_for_selector('[data-testid="twin-login-twin_a"]', timeout=8000)
        page.locator('[data-testid="twin-login-twin_a"]').click()
        page.wait_for_selector('[data-testid="stage-map"]', timeout=8000)
        assert page.locator('[data-testid="expression-diagnostics-card"]').count() == 0
        assert page.locator('[data-testid="expression-calibration-card"]').count() == 0

        browser.close()
