"""Adversarial boundary & concurrency regression tests from Gate 2 empirical probing."""

from __future__ import annotations

import concurrent.futures
import contextlib
import io
import socket
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

import httpx
import pytest
import uvicorn
from fastapi.testclient import TestClient
from PIL import Image

from app.config import MAX_IMAGE_UPLOAD_BYTES, Settings
from app.db.connection import backup_learning_db
from app.main import create_app
from app.services.quota_service import ensure_today_ledger
from tests.conftest import build_test_pack_and_world, pair_device
from tools.compile_bpmf_font import (
    BpmfValidationError,
    load_bpmfvs_map,
    load_polyphone_watchlist,
    validate_ivs_text,
)


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _make_settings(ws: Path) -> Settings:
    return Settings(
        app_host="127.0.0.1",
        app_port=0,
        vision_enabled=False,
        learning_db_path=ws / "data" / "learning.db",
        biometrics_db_path=ws / "data" / "biometrics.db",
        backup_dir=ws / "backups",
        avatar_dir=ws / "data" / "avatars",
        models_dir=ws / "models",
        active_pack_path=ws / "content_packs" / "active_pack.json",
        world_registry_dir=ws / "world_registry",
        world_registry_local_dir=ws / "world_registry" / "local",
        assets_manifest_path=ws / "assets_manifest.json",
        parent_pin_initial="2468",
    )


def _make_exact_size_jpeg(target_size: int) -> bytes:
    """Create a valid JPEG padded with COM segments to an exact byte length."""
    buf = io.BytesIO()
    Image.new("RGB", (64, 64), (100, 150, 200)).save(buf, format="JPEG", quality=85)
    base = buf.getvalue()
    prefix = base[:-2]
    chunks: list[bytes] = []
    rem = target_size - len(base)
    while rem > 0:
        seg_total = min(rem, 65537)
        if rem - seg_total in (1, 2, 3):
            seg_total -= 4
        data_len = seg_total - 4
        length_field = data_len + 2
        chunks.append(b"\xff\xfe" + length_field.to_bytes(2, "big") + (b"X" * data_len))
        rem -= seg_total
    out = prefix + b"".join(chunks) + b"\xff\xd9"
    assert len(out) == target_size
    return out


def _send_chunked_http11(
    host: str,
    port: int,
    path: str,
    cookie_header: str,
    payload: bytes,
    chunk_size: int = 2048,
) -> int:
    """Send a genuine HTTP/1.1 Transfer-Encoding: chunked POST without Content-Length."""
    headers = (
        f"POST {path} HTTP/1.1\r\n"
        f"Host: {host}:{port}\r\n"
        f"Content-Type: application/octet-stream\r\n"
        f"Transfer-Encoding: chunked\r\n"
        f"Cookie: {cookie_header}\r\n"
        f"Connection: close\r\n\r\n"
    ).encode("ascii")

    with socket.create_connection((host, port), timeout=10.0) as sock:
        sock.sendall(headers)
        for i in range(0, len(payload), chunk_size):
            chunk = payload[i : i + chunk_size]
            frame = f"{len(chunk):x}\r\n".encode("ascii") + chunk + b"\r\n"
            try:
                sock.sendall(frame)
            except (BrokenPipeError, ConnectionResetError):
                break
        with contextlib.suppress(BrokenPipeError, ConnectionResetError):
            sock.sendall(b"0\r\n\r\n")

        resp_chunks: list[bytes] = []
        while True:
            try:
                data = sock.recv(4096)
            except (ConnectionResetError, OSError):
                break
            if not data:
                break
            resp_chunks.append(data)

    raw_resp = b"".join(resp_chunks).decode("utf-8", errors="replace")
    status_line = raw_resp.split("\r\n", 1)[0]
    return int(status_line.split(" ")[1])


def test_chunked_transfer_encoding_exact_102400_vs_102401_and_4mp_bomb(tmp_path: Path) -> None:
    """Verify real HTTP/1.1 chunked boundary (102400 vs 102401), fake magic bytes, and 4MP bomb."""
    build_test_pack_and_world(tmp_path, "v1.0.0")
    app = create_app(_make_settings(tmp_path))
    port = _find_free_port()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="critical"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)
    assert server.started

    try:
        with httpx.Client(base_url=f"http://127.0.0.1:{port}") as hc:
            assert hc.post("/api/v1/parent/login", json={"pin": "2468"}).status_code == 200
            parent_cookie = f"parent_session={hc.cookies['parent_session']}"
            code = hc.post("/api/v1/parent/devices/pair-code").json()["pair_code"]
            assert (
                hc.post(
                    "/api/v1/auth/pair-device",
                    json={"pair_code": code, "ua_family": "probe"},
                ).status_code
                == 200
            )
            device_cookie = f"device_token={hc.cookies['device_token']}"
            assert (
                hc.post(
                    "/api/v1/sessions/start",
                    json={"profile_id": "twin_a", "login_method": "fallback_tap"},
                ).status_code
                == 200
            )
            session_cookie = f"session_token={hc.cookies['session_token']}"

        exact_100k = _make_exact_size_jpeg(MAX_IMAGE_UPLOAD_BYTES)
        over_100k = _make_exact_size_jpeg(MAX_IMAGE_UPLOAD_BYTES + 1)

        assert (
            _send_chunked_http11(
                "127.0.0.1",
                port,
                "/api/v1/parent/avatar/twin_a?style=original",
                parent_cookie,
                exact_100k,
            )
            == 200
        )
        assert (
            _send_chunked_http11(
                "127.0.0.1",
                port,
                "/api/v1/parent/avatar/twin_a?style=original",
                parent_cookie,
                over_100k,
            )
            == 413
        )
        assert (
            _send_chunked_http11(
                "127.0.0.1", port, "/api/v1/auth/face-scan", device_cookie, over_100k
            )
            == 413
        )
        assert (
            _send_chunked_http11(
                "127.0.0.1", port, "/api/v1/vision/frame", session_cookie, over_100k
            )
            == 413
        )

        # Fake JPEG magic bytes -> 400
        fake_jpeg = b"\xff\xd8\xff\xe0" + b"NOT_A_JPEG" * 8
        with httpx.Client(
            base_url=f"http://127.0.0.1:{port}",
            headers={"Content-Type": "application/octet-stream"},
        ) as hc:
            assert (
                hc.post(
                    "/api/v1/auth/face-scan",
                    content=fake_jpeg,
                    headers={"Cookie": device_cookie},
                ).status_code
                == 400
            )
            assert (
                hc.post(
                    "/api/v1/vision/frame",
                    content=fake_jpeg,
                    headers={"Cookie": session_cookie},
                ).status_code
                == 400
            )

            # Exact 4 MP (2000x2000) -> 200, > 4 MP (2001x2000) -> 413
            buf_ok = io.BytesIO()
            Image.new("1", (2000, 2000), 0).save(buf_ok, format="PNG")
            buf_bomb = io.BytesIO()
            Image.new("1", (2001, 2000), 0).save(buf_bomb, format="PNG")
            assert (
                hc.post(
                    "/api/v1/parent/avatar/twin_a?style=original",
                    content=buf_ok.getvalue(),
                    headers={"Cookie": parent_cookie},
                ).status_code
                == 200
            )
            assert (
                hc.post(
                    "/api/v1/parent/avatar/twin_a?style=original",
                    content=buf_bomb.getvalue(),
                    headers={"Cookie": parent_cookie},
                ).status_code
                == 413
            )
    finally:
        server.should_exit = True
        thread.join(timeout=5.0)


def test_concurrent_multi_twin_requests_do_not_corrupt_sqlite_transactions(
    tmp_path: Path,
) -> None:
    """Regression: concurrent twin requests on shared SQLite conn must not fail with 500/401."""
    build_test_pack_and_world(tmp_path, "v1.0.0")
    app = create_app(_make_settings(tmp_path))
    port = _find_free_port()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="critical"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)
    assert server.started

    try:
        with httpx.Client(base_url=f"http://127.0.0.1:{port}") as hc:
            hc.post("/api/v1/parent/login", json={"pin": "2468"})
            code1 = hc.post("/api/v1/parent/devices/pair-code").json()["pair_code"]
            code2 = hc.post("/api/v1/parent/devices/pair-code").json()["pair_code"]

        c1 = httpx.Client(base_url=f"http://127.0.0.1:{port}")
        c2 = httpx.Client(base_url=f"http://127.0.0.1:{port}")
        c1.post("/api/v1/auth/pair-device", json={"pair_code": code1, "ua_family": "dev1"})
        c2.post("/api/v1/auth/pair-device", json={"pair_code": code2, "ua_family": "dev2"})

        sid_a = c1.post(
            "/api/v1/sessions/start",
            json={"profile_id": "twin_a", "login_method": "fallback_tap"},
        ).json()["session_id"]
        sid_b = c2.post(
            "/api/v1/sessions/start",
            json={"profile_id": "twin_b", "login_method": "fallback_tap"},
        ).json()["session_id"]
        enc_a = c1.post("/api/v1/encounters/start", json={"stage_id": "stg_s5"}).json()["variant"]
        enc_b = c2.post("/api/v1/encounters/start", json={"stage_id": "stg_s1"}).json()["variant"]

        failures: list[tuple[str, str]] = []

        def _hb(client_obj: httpx.Client, sid: str, idx: int) -> None:
            try:
                r = client_obj.post(
                    f"/api/v1/sessions/{sid}/heartbeat",
                    json={"last_touch_age_sec": 1.0, "client_state": "ENCOUNTER"},
                )
                if r.status_code != 200:
                    failures.append((f"hb_{idx}", f"HTTP {r.status_code}: {r.text[:100]}"))
            except Exception as exc:
                failures.append((f"hb_{idx}", repr(exc)))

        def _prof(client_obj: httpx.Client, idx: int) -> None:
            try:
                r = client_obj.get("/api/v1/profiles")
                if r.status_code != 200:
                    failures.append((f"prof_{idx}", f"HTTP {r.status_code}: {r.text[:100]}"))
            except Exception as exc:
                failures.append((f"prof_{idx}", repr(exc)))

        def _dup_att(client_obj: httpx.Client, v: dict[str, Any], stg: str, aid: str) -> None:
            try:
                r = client_obj.post(
                    "/api/v1/encounters/attempt",
                    json={
                        "attempt_id": aid,
                        "turn_seq": 1,
                        "stage_id": stg,
                        "slot_id": v["slot_id"],
                        "variant_id": v["variant_id"],
                        "lock_step": 1,
                        "answer_payload": v["payload"]["lock1_answer"],
                        "latency_ms": 500,
                    },
                )
                if r.status_code != 200:
                    failures.append((f"att_{aid}", f"HTTP {r.status_code}: {r.text[:100]}"))
            except Exception as exc:
                failures.append((f"att_{aid}", repr(exc)))

        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            futs = []
            for i in range(15):
                futs.append(pool.submit(_hb, c1, sid_a, i))
                futs.append(pool.submit(_hb, c2, sid_b, i))
                futs.append(pool.submit(_prof, c1, i))
            for _ in range(4):
                futs.append(pool.submit(_dup_att, c1, enc_a, "stg_s5", "conc_att_a"))
                futs.append(pool.submit(_dup_att, c2, enc_b, "stg_s1", "conc_att_b"))
            for fut in futs:
                fut.result()

        c1.close()
        c2.close()
        assert failures == [], f"Concurrent SQLite failures detected: {failures[:5]}"
    finally:
        server.should_exit = True
        thread.join(timeout=5.0)


def test_grace_lock1_preserves_question_and_idempotent_receipt_ui_phase(
    tmp_path: Path,
) -> None:
    """Regression: GRACE must let Lock 1 -> Lock 2 finish and keep attempt_receipts identical."""
    build_test_pack_and_world(tmp_path, "v1.0.0")
    app = create_app(_make_settings(tmp_path))
    with TestClient(app) as client:
        conn: sqlite3.Connection = app.state.learning_conn
        pair_device(client)
        client.post(
            "/api/v1/sessions/start",
            json={"profile_id": "twin_a", "login_method": "fallback_tap"},
        )
        v = client.post("/api/v1/encounters/start", json={"stage_id": "stg_s1"}).json()["variant"]

        ledger, _ = ensure_today_ledger(conn, "twin_a")
        conn.execute(
            "UPDATE daily_usage_ledger SET status = 'grace', turn_active_seconds = 600, "
            "active_seconds_used = 600, grace_started_at_ts = ? "
            "WHERE profile_id = 'twin_a' AND local_date = ?;",
            (int(time.time()), ledger["local_date"]),
        )

        req_l1 = {
            "attempt_id": "grace_lock1_att",
            "turn_seq": 1,
            "stage_id": "stg_s1",
            "slot_id": v["slot_id"],
            "variant_id": v["variant_id"],
            "lock_step": 1,
            "answer_payload": v["payload"]["lock1_answer"],
            "latency_ms": 400,
        }
        r1 = client.post("/api/v1/encounters/attempt", json=req_l1)
        r1_replay = client.post("/api/v1/encounters/attempt", json=req_l1)
        assert r1.status_code == 200 and r1_replay.status_code == 200
        # Replay must always be byte/JSON identical
        assert r1.json() == r1_replay.json()
        # Lock 1 during GRACE must allow finishing Lock 2 of the current question
        assert r1.json()["ui_phase"] == "ENCOUNTER"


def test_cross_profile_attempt_id_does_not_500(tmp_path: Path) -> None:
    """Regression: same attempt_id across twin_a and twin_b must not raise 500 IntegrityError."""
    build_test_pack_and_world(tmp_path, "v1.0.0")
    app = create_app(_make_settings(tmp_path))
    with TestClient(app) as client:
        pair_device(client)

        client.post(
            "/api/v1/sessions/start",
            json={"profile_id": "twin_a", "login_method": "fallback_tap"},
        )
        va = client.post("/api/v1/encounters/start", json={"stage_id": "stg_s1"}).json()["variant"]
        ra = client.post(
            "/api/v1/encounters/attempt",
            json={
                "attempt_id": "shared_id_across_twins",
                "turn_seq": 1,
                "stage_id": "stg_s1",
                "slot_id": va["slot_id"],
                "variant_id": va["variant_id"],
                "lock_step": 1,
                "answer_payload": va["payload"]["lock1_answer"],
                "latency_ms": 400,
            },
        )
        assert ra.status_code == 200

        client.post(
            "/api/v1/sessions/start",
            json={"profile_id": "twin_b", "login_method": "fallback_tap"},
        )
        vb = client.post("/api/v1/encounters/start", json={"stage_id": "stg_s1"}).json()["variant"]
        rb = client.post(
            "/api/v1/encounters/attempt",
            json={
                "attempt_id": "shared_id_across_twins",
                "turn_seq": 1,
                "stage_id": "stg_s1",
                "slot_id": vb["slot_id"],
                "variant_id": vb["variant_id"],
                "lock_step": 1,
                "answer_payload": vb["payload"]["lock1_answer"],
                "latency_ms": 400,
            },
        )
        assert rb.status_code in (200, 409)


def test_s5_recharge_guided_completion_combo_and_14_backup_exclusion(tmp_path: Path) -> None:
    """Verify S5 guided_completion combo reset, 14-backup rotation, and U+E01E0 rejection."""
    build_test_pack_and_world(tmp_path, "v1.0.0")
    settings = _make_settings(tmp_path)
    app = create_app(settings)
    with TestClient(app) as client:
        conn: sqlite3.Connection = app.state.learning_conn
        for i in range(16):
            backup_learning_db(
                conn,
                settings.backup_dir,
                retention_count=14,
                force=True,
                unique=True,
                now_ts=1_700_000_000 + i * 10,
            )
        files = [p.name for p in settings.backup_dir.iterdir()]
        assert len(files) == 14
        assert all(f.startswith("learning_") and "biometrics" not in f for f in files)

        pair_device(client)
        client.post(
            "/api/v1/sessions/start",
            json={"profile_id": "twin_a", "login_method": "fallback_tap"},
        )
        v = client.post("/api/v1/encounters/start", json={"stage_id": "stg_s5"}).json()["variant"]
        seq = 1
        for _ in range(2):
            r = client.post(
                "/api/v1/encounters/attempt",
                json={
                    "attempt_id": f"s5_g_{seq}",
                    "turn_seq": seq,
                    "stage_id": "stg_s5",
                    "slot_id": v["slot_id"],
                    "variant_id": v["variant_id"],
                    "lock_step": 1,
                    "answer_payload": "cmp_diff",
                    "latency_ms": 300,
                },
            ).json()
            seq += 1
            v = r["next_variant"]
        assert v["slot_kind"] == "diagnostic_recharge"

        for ls in (1, 2):
            ans = v["payload"]["lock1_answer"] if ls == 1 else v["payload"]["lock2_answer"]
            r = client.post(
                "/api/v1/encounters/attempt",
                json={
                    "attempt_id": f"s5_g_{seq}",
                    "turn_seq": seq,
                    "stage_id": "stg_s5",
                    "slot_id": v["slot_id"],
                    "variant_id": v["variant_id"],
                    "lock_step": ls,
                    "answer_payload": ans,
                    "latency_ms": 300,
                },
            ).json()
            seq += 1
            if ls == 1:
                v = r["next_variant"]
        assert r["recharge_charges"] == 1
        v = r["next_variant"]

        for _ in range(3):
            r = client.post(
                "/api/v1/encounters/attempt",
                json={
                    "attempt_id": f"s5_g_{seq}",
                    "turn_seq": seq,
                    "stage_id": "stg_s5",
                    "slot_id": v["slot_id"],
                    "variant_id": v["variant_id"],
                    "lock_step": 1,
                    "answer_payload": "cmp_diff",
                    "latency_ms": 300,
                },
            ).json()
            seq += 1
            v = r["next_variant"]
        assert r["scaffold_level"] == "guided_completion"

        for ls in (1, 2):
            ans = v["payload"]["lock1_answer"] if ls == 1 else v["payload"]["lock2_answer"]
            r = client.post(
                "/api/v1/encounters/attempt",
                json={
                    "attempt_id": f"s5_g_{seq}",
                    "turn_seq": seq,
                    "stage_id": "stg_s5",
                    "slot_id": v["slot_id"],
                    "variant_id": v["variant_id"],
                    "lock_step": ls,
                    "answer_payload": ans,
                    "latency_ms": 300,
                },
            ).json()
            seq += 1
            if ls == 1:
                v = r["next_variant"]
        assert r["boss_hp_current"] == 3
        assert r["recharge_charges"] == 0
        assert r["next_variant"]["scaffold_level"] == "L0"

    dict_dir = Path("content_src/dict")
    if dict_dir.is_dir():
        bmap = load_bpmfvs_map(dict_dir)
        wl = load_polyphone_watchlist(dict_dir)
        with pytest.raises(BpmfValidationError):
            validate_ivs_text(
                "波波數\U000E01E0一個餅乾呀",
                context="regression_e01e0",
                bpmfvs_map=bmap,
                watchlist=wl,
                enforce_visible_len=True,
                zh_display_mode="ivs_required",
            )
