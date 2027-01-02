"""Unit tests for V1.7.0 dynamic child profile management."""

from __future__ import annotations

import struct
import time
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.db.connection import open_learning_db, run_migrations
from app.db.seed import seed_database
from app.services.quota_service import settle_grace_or_cap
from tests.conftest import login_parent, pair_device


def _pack_vec(val: float = 1.0) -> bytes:
    vec = [0.0] * 128
    vec[0] = val
    return struct.pack("<128f", *vec)


def test_seed_only_populates_empty_profiles_table(tmp_path: Path) -> None:
    db_path = tmp_path / "seed_test.db"
    settings = Settings(
        learning_db_path=db_path,
        biometrics_db_path=tmp_path / "bio.db",
        backup_dir=tmp_path / "backups",
        avatar_dir=tmp_path / "avatars",
        active_pack_path=tmp_path / "active_pack.json",
        parent_pin_initial="1234",
    )
    conn = open_learning_db(db_path)
    try:
        run_migrations(conn, "learning")
        seed_database(conn, settings)
        assert int(conn.execute("PRAGMA user_version;").fetchone()[0]) == 3
        assert int(conn.execute("SELECT COUNT(*) FROM profiles;").fetchone()[0]) == 2

        # Replace defaults with a single custom child and re-seed: must NOT resurrect twin_a/twin_b
        conn.execute("DELETE FROM profiles;")
        conn.execute(
            """
            INSERT INTO profiles (
                profile_id, display_name, theme_color, partner_id,
                is_active, sort_order, created_at
            ) VALUES ('solo_kid', '小晴', '#10B981', 'red_panda', 1, 0, ?);
            """,
            (int(time.time()),),
        )
        seed_database(conn, settings)
        rows = conn.execute("SELECT profile_id FROM profiles;").fetchall()
        assert [str(r["profile_id"]) for r in rows] == ["solo_kid"]
    finally:
        conn.close()


def test_profile_crud_archive_restore_and_guards(client: TestClient) -> None:
    pair_device(client)
    login_parent(client)

    # Validation: invalid partner -> 422
    bad_partner = client.post(
        "/api/v1/parent/profiles",
        json={"display_name": "小光", "theme_color": "#10B981", "partner_id": "no_such_cat"},
    )
    assert bad_partner.status_code == 422

    # Validation: empty trimmed name -> 422
    bad_name = client.post(
        "/api/v1/parent/profiles",
        json={"display_name": "   ", "theme_color": "#10B981", "partner_id": "red_panda"},
    )
    assert bad_name.status_code == 422

    # Create with auto-generated profile_id
    r_create = client.post(
        "/api/v1/parent/profiles",
        json={"display_name": "小晴", "theme_color": "#10B981", "partner_id": "fire_red"},
    )
    assert r_create.status_code == 201
    created = r_create.json()
    cid = created["profile_id"]
    assert cid.startswith("child_")
    assert created["display_name"] == "小晴"
    assert created["partner_id"] == "fire_red"
    assert created["is_active"] is True

    # Create with explicit slug + duplicate -> 409
    r_slug = client.post(
        "/api/v1/parent/profiles",
        json={
            "profile_id": "cousin_01",
            "display_name": "表弟",
            "theme_color": "#8B5CF6",
            "partner_id": "eco_green",
        },
    )
    assert r_slug.status_code == 201
    r_dup = client.post(
        "/api/v1/parent/profiles",
        json={
            "profile_id": "cousin_01",
            "display_name": "重複",
            "theme_color": "#8B5CF6",
            "partner_id": "eco_green",
        },
    )
    assert r_dup.status_code == 409

    # GET /api/v1/profiles includes all 4 active profiles
    profs = client.get("/api/v1/profiles").json()["profiles"]
    assert {p["profile_id"] for p in profs} == {"twin_a", "twin_b", cid, "cousin_01"}

    # Rename & change color/partner via PATCH
    r_patch = client.patch(
        f"/api/v1/parent/profiles/{cid}",
        json={"display_name": "晴晴隊長", "theme_color": "#F59E0B", "partner_id": "patrol_blue"},
    )
    assert r_patch.status_code == 200
    assert r_patch.json()["display_name"] == "晴晴隊長"
    assert r_patch.json()["theme_color"] == "#F59E0B"
    assert r_patch.json()["partner_id"] == "patrol_blue"

    # Seed stage_progress + active session + face embedding for cid, then archive it
    sess = client.post(
        "/api/v1/sessions/start",
        json={"profile_id": cid, "login_method": "fallback_tap"},
    )
    assert sess.status_code == 200
    sid = sess.json()["session_id"]

    learning_conn = client.app.state.learning_conn  # type: ignore[attr-defined]
    bio_conn = client.app.state.biometrics_conn  # type: ignore[attr-defined]
    learning_conn.execute(
        """
        INSERT INTO stage_progress (
            profile_id, stage_id, status, stars, independent_rate, cleared_at, updated_at
        ) VALUES (?, 'stg_s1', 'cleared', 3, 1.0, 1000, 1000);
        """,
        (cid,),
    )
    bio_conn.execute(
        """
        INSERT INTO face_embeddings (
            embedding_id, profile_id, vector_blob_512b, lighting_tag, created_at
        ) VALUES ('emb_arch_1', ?, ?, 'normal', 1000);
        """,
        (cid, _pack_vec(1.0)),
    )

    r_arch = client.delete(f"/api/v1/parent/profiles/{cid}")
    assert r_arch.status_code == 200
    assert r_arch.json()["is_active"] is False

    # Active session ended, hidden from /api/v1/profiles, blocked from /sessions/start
    sess_row = learning_conn.execute(
        "SELECT status FROM sessions WHERE session_id = ?;", (sid,)
    ).fetchone()
    assert str(sess_row["status"]) == "ended"
    active_ids = {p["profile_id"] for p in client.get("/api/v1/profiles").json()["profiles"]}
    assert cid not in active_ids
    blocked_start = client.post(
        "/api/v1/sessions/start",
        json={"profile_id": cid, "login_method": "fallback_tap"},
    )
    assert blocked_start.status_code == 409

    # Archived embeddings excluded from face-scan loader
    from app.routes.auth import _load_enrolled_embeddings

    grouped = _load_enrolled_embeddings(bio_conn, active_profile_ids=active_ids)
    assert cid not in grouped

    # History preserved & visible in parent overview archived_profiles
    sp_row = learning_conn.execute(
        "SELECT status, stars FROM stage_progress WHERE profile_id = ? AND stage_id = 'stg_s1';",
        (cid,),
    ).fetchone()
    assert sp_row is not None and sp_row["status"] == "cleared" and int(sp_row["stars"]) == 3

    ov = client.get("/api/v1/parent/overview").json()
    assert all(t["profile_id"] != cid for t in ov["twins"])
    assert any(a["profile_id"] == cid for a in ov["archived_profiles"])

    # Restore profile -> reappears in /profiles & /sessions/start succeeds
    r_restore = client.patch(f"/api/v1/parent/profiles/{cid}", json={"is_active": True})
    assert r_restore.status_code == 200 and r_restore.json()["is_active"] is True
    assert cid in {p["profile_id"] for p in client.get("/api/v1/profiles").json()["profiles"]}

    # Last-active-profile guard: archive all except one, then last attempt gets 409
    assert client.delete("/api/v1/parent/profiles/twin_b").status_code == 200
    assert client.delete("/api/v1/parent/profiles/cousin_01").status_code == 200
    assert client.delete(f"/api/v1/parent/profiles/{cid}").status_code == 200
    last_attempt = client.delete("/api/v1/parent/profiles/twin_a")
    assert last_attempt.status_code == 409


def test_single_active_profile_triggers_single_rest_not_turn_cooldown(client: TestClient) -> None:
    pair_device(client)
    login_parent(client)

    # Archive twin_b so only twin_a is active -> quota must choose single_rest
    assert client.delete("/api/v1/parent/profiles/twin_b").status_code == 200

    learning_conn = client.app.state.learning_conn  # type: ignore[attr-defined]
    now = int(time.time())
    from app.services.quota_service import ensure_today_ledger

    ledger, cfg = ensure_today_ledger(learning_conn, "twin_a", now_ts=now)
    learning_conn.execute(
        """
        UPDATE daily_usage_ledger
        SET turn_active_seconds = ?
        WHERE profile_id = 'twin_a' AND local_date = ?;
        """,
        (int(cfg["turn_soft_cap_seconds"]), ledger["local_date"]),
    )
    settled_ledger, _ = settle_grace_or_cap(learning_conn, "twin_a", now_ts=now)
    assert settled_ledger["status"] == "single_rest"
