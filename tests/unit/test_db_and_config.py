"""Unit tests for M1 configuration, shared schemas, dual SQLite DB, backups, seeding & CLI."""

from __future__ import annotations

import json
import os
import sqlite3
import stat
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from app import cli
from app.config import (
    BACKUP_RETENTION_COUNT,
    DAILY_ACTIVE_QUOTA_SEC,
    DAILY_WALL_CAP_SEC,
    LUMA_MIN,
    NUDGE_AWAY_SEC,
    NUDGE_COOLDOWN_SEC,
    SFACE_MARGIN,
    SFACE_TOP1,
    SINGLE_REST_SEC,
    TOUCH_OVERRIDE_SEC,
    TURN_COOLDOWN_SEC,
    TURN_SOFT_CAP_SEC,
    YAW_OFF_AXIS_DEG,
    Settings,
)
from app.db.connection import (
    backup_learning_db,
    init_databases,
    open_learning_db,
    purge_expired_records,
    run_migrations,
    transaction,
)
from app.db.seed import hash_pin_scrypt, seed_database, verify_pin_scrypt
from app.schemas import (
    AvatarAnchor,
    CharacterNameOverride,
    ContentPackManifest,
    EncounterAttemptResponse,
    LocalNameOverrides,
    ProfileSummary,
    UnlockTodayRequest,
)


def _make_settings(tmp_path: Path, **overrides: object) -> Settings:
    defaults: dict[str, object] = {
        "learning_db_path": tmp_path / "data" / "learning.db",
        "biometrics_db_path": tmp_path / "data" / "biometrics.db",
        "backup_dir": tmp_path / "backups",
        "avatar_dir": tmp_path / "data" / "avatars",
        "models_dir": tmp_path / "models",
        "active_pack_path": tmp_path / "content_packs" / "active_pack.json",
        "world_registry_local_dir": tmp_path / "world_registry" / "local",
        "vision_enabled": False,
        "parent_pin_initial": "",
    }
    defaults.update(overrides)
    return Settings(**defaults)  # type: ignore[arg-type]


def test_settings_extra_ignore_and_locked_constants(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "\n".join(
            [
                "APP_HOST=127.0.0.1",
                "APP_PORT=8123",
                "TLS_CERT_FILE=",
                "TLS_KEY_FILE=",
                "GEMINI_API_KEY_FILE=",
                "UNKNOWN_BUILD_TIME_VAR=some_value",
                "EXTRA_DEPLOY_FLAG=true",
            ]
        ),
        encoding="utf-8",
    )
    monkeypatch.chdir(tmp_path)
    settings = Settings(_env_file=env_file)  # type: ignore[call-arg]

    assert settings.app_port == 8123
    assert settings.tls_cert_file is None
    assert settings.tls_key_file is None
    assert settings.gemini_api_key_file is None
    assert settings.is_tls_enabled() is False

    # Locked constants check
    assert pytest.approx(0.43) == SFACE_TOP1
    assert pytest.approx(0.10) == SFACE_MARGIN
    assert TOUCH_OVERRIDE_SEC == 20
    assert LUMA_MIN == 35
    assert pytest.approx(42.0) == YAW_OFF_AXIS_DEG
    assert NUDGE_AWAY_SEC == 22
    assert NUDGE_COOLDOWN_SEC == 105
    assert TURN_SOFT_CAP_SEC == 600
    assert TURN_COOLDOWN_SEC == 600
    assert SINGLE_REST_SEC == 180
    assert DAILY_ACTIVE_QUOTA_SEC == 1800
    assert DAILY_WALL_CAP_SEC == 2700
    assert BACKUP_RETENTION_COUNT == 14


def test_schemas_smoke_validation() -> None:
    anchor = AvatarAnchor(cx=0.5, cy=0.48, scale=1.0, rot_deg=0.0)
    assert anchor.cx == pytest.approx(0.5)

    unlock = UnlockTodayRequest(profile_id="twin_a", extra_active_seconds=600, reset_cooldown=True)
    assert unlock.extra_active_seconds == 600

    overrides = LocalNameOverrides(
        characters={
            "patrol_blue": CharacterNameOverride(display_name="波波", zh_ivs="波波"),
        },
        hq_name="喵喵樹屋",
    )
    assert overrides.characters["patrol_blue"].display_name == "波波"

    manifest = ContentPackManifest(
        content_schema_version="1.0",
        pack_version="v1.0.0",
        font_file="bpmf_subset.12345678.woff2",
        font_sha256="abc",
        font_source="fallback_stub",
        ivs_verified=False,
        base_codepoints=[0x4E00],
        ivs_pairs=[(0x6578, 0xE01E1)],
        files_sha256={},
        created_at="2026-12-27T00:00:00Z",
    )
    assert manifest.pack_version == "v1.0.0"


def test_dual_db_migration_pragmas_and_chmod_600(tmp_path: Path) -> None:
    settings = _make_settings(tmp_path)
    learning_conn, biometrics_conn = init_databases(settings)
    try:
        assert stat.S_IMODE(settings.learning_db_path.stat().st_mode) == 0o600
        assert stat.S_IMODE(settings.biometrics_db_path.stat().st_mode) == 0o600

        for conn, expected_ver in ((learning_conn, 6), (biometrics_conn, 2)):
            journal_mode = str(conn.execute("PRAGMA journal_mode;").fetchone()[0]).lower()
            fk_enabled = int(conn.execute("PRAGMA foreign_keys;").fetchone()[0])
            user_version = int(conn.execute("PRAGMA user_version;").fetchone()[0])
            assert journal_mode == "wal"
            assert fk_enabled == 1
            assert user_version == expected_ver

        learning_tables = {
            row["name"]
            for row in learning_conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table';"
            ).fetchall()
        }
        expected_learning = {
            "profiles",
            "devices",
            "sessions",
            "attempt_receipts",
            "daily_usage_ledger",
            "active_encounter_checkpoint",
            "variant_exposure",
            "stage_progress",
            "telemetry_events",
            "parent_settings",
        }
        assert expected_learning.issubset(learning_tables)

        biometrics_tables = {
            row["name"]
            for row in biometrics_conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table';"
            ).fetchall()
        }
        assert "face_embeddings" in biometrics_tables

        # Check 512-byte vector CHECK constraint on face_embeddings
        with pytest.raises(sqlite3.IntegrityError):
            biometrics_conn.execute(
                """
                INSERT INTO face_embeddings (
                    embedding_id, profile_id, vector_blob_512b, lighting_tag, created_at
                ) VALUES ('e1', 'twin_a', ?, 'daylight', 1000);
                """,
                (b"\x00" * 16,),
            )

        # Re-running migrations is idempotent
        assert run_migrations(learning_conn, "learning") == 6
        assert run_migrations(biometrics_conn, "biometrics") == 2
    finally:
        learning_conn.close()
        biometrics_conn.close()


def test_isolated_backup_excludes_biometrics_and_avatars_and_rotates_14(
    tmp_path: Path,
) -> None:
    settings = _make_settings(tmp_path)
    learning_conn, biometrics_conn = init_databases(settings)
    try:
        seed_database(learning_conn, settings)

        # Populate biometrics.db and avatars/ to prove backup excludes both
        biometrics_conn.execute(
            """
            INSERT INTO face_embeddings (
                embedding_id, profile_id, vector_blob_512b, lighting_tag, created_at
            ) VALUES ('emb_1', 'twin_a', ?, 'daylight', 1000);
            """,
            (b"\x01" * 512,),
        )
        settings.avatar_dir.mkdir(parents=True, exist_ok=True)
        (settings.avatar_dir / "twin_a.webp").write_bytes(b"WEBP_DUMMY_AVATAR")

        # Startup backup creates today's snapshot; second non-forced call skips
        first_snap = backup_learning_db(learning_conn, settings.backup_dir, force=False)
        assert first_snap is not None and first_snap.is_file()
        assert stat.S_IMODE(first_snap.stat().st_mode) == 0o600
        assert backup_learning_db(learning_conn, settings.backup_dir, force=False) is None

        # Verify backup contains profiles from learning.db, and NO biometrics/avatars in backup_dir
        backup_files = list(settings.backup_dir.iterdir())
        assert all("biometrics" not in p.name and "avatar" not in p.name for p in backup_files)

        snap_conn = sqlite3.connect(str(first_snap))
        try:
            tables = {
                r[0]
                for r in snap_conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table';"
                ).fetchall()
            }
            assert "profiles" in tables
            assert "face_embeddings" not in tables
        finally:
            snap_conn.close()

        # Verify 14-snapshot rotation across 18 forced unique snapshots
        for i in range(18):
            snap = backup_learning_db(
                learning_conn,
                settings.backup_dir,
                retention_count=14,
                force=True,
                unique=True,
                now_ts=1_700_000_000 + i * 86400,
            )
            assert snap is not None
            # Bump mtime explicitly for deterministic ordering across filesystems
            mtime_ns = (1_700_000_000 + i) * 1_000_000_000
            os.utime(snap, ns=(mtime_ns, mtime_ns))

        # Re-run one more backup with latest mtime and assert exact retention of 14 snapshots
        latest = backup_learning_db(
            learning_conn,
            settings.backup_dir,
            retention_count=14,
            force=True,
            unique=True,
            now_ts=1_700_000_000 + 20 * 86400,
        )
        assert latest is not None
        remaining = list(settings.backup_dir.glob("learning_*.db"))
        assert len(remaining) == 14
    finally:
        learning_conn.close()
        biometrics_conn.close()


def test_purge_expired_records(tmp_path: Path) -> None:
    settings = _make_settings(tmp_path)
    learning_conn = open_learning_db(settings.learning_db_path)
    try:
        run_migrations(learning_conn, "learning")
        seed_database(learning_conn, settings)

        now = 1_750_000_000
        old_tel_ms = (now - 65 * 86400) * 1000
        fresh_tel_ms = (now - 5 * 86400) * 1000
        old_rec_ts = now - 10 * 86400
        fresh_rec_ts = now - 1 * 86400

        learning_conn.execute(
            """
            INSERT INTO devices (device_id, device_token_hash, ua_family, last_seen_at, created_at)
            VALUES ('dev_1', 'hash_1', 'chromium', ?, ?);
            """,
            (now, now),
        )
        learning_conn.execute(
            """
            INSERT INTO sessions (
                session_id, session_token_hash, profile_id, device_id,
                content_pack_version, status, last_heartbeat_ts, lease_expires_at, created_at
            ) VALUES ('sess_1', 'shash_1', 'twin_a', 'dev_1', 'v1.0.0', 'active', ?, ?, ?);
            """,
            (now, now + 45, now),
        )
        learning_conn.execute(
            """
            INSERT INTO telemetry_events (
                event_uuid, ts_ms, profile_id, device_id, session_id,
                content_version, event_type, payload_json
            ) VALUES
                ('ev_old', ?, 'twin_a', 'dev_1', 'sess_1', 'v1.0.0', 'client_health', '{}'),
                ('ev_new', ?, 'twin_a', 'dev_1', 'sess_1', 'v1.0.0', 'client_health', '{}');
            """,
            (old_tel_ms, fresh_tel_ms),
        )
        learning_conn.execute(
            """
            INSERT INTO attempt_receipts (
                attempt_id, session_id, profile_id, turn_seq, response_json, created_at
            ) VALUES
                ('att_old', 'sess_1', 'twin_a', 1, '{}', ?),
                ('att_new', 'sess_1', 'twin_a', 2, '{}', ?);
            """,
            (old_rec_ts, fresh_rec_ts),
        )

        del_tel, del_rec = purge_expired_records(learning_conn, now_ts=now)
        assert del_tel == 1
        assert del_rec == 1

        remaining_ev = [
            r["event_uuid"]
            for r in learning_conn.execute("SELECT event_uuid FROM telemetry_events;").fetchall()
        ]
        remaining_att = [
            r["attempt_id"]
            for r in learning_conn.execute("SELECT attempt_id FROM attempt_receipts;").fetchall()
        ]
        assert remaining_ev == ["ev_new"]
        assert remaining_att == ["att_new"]
    finally:
        learning_conn.close()


def test_seed_idempotency_and_scrypt_pin(tmp_path: Path) -> None:
    settings = _make_settings(tmp_path, parent_pin_initial="2468")
    learning_conn = open_learning_db(settings.learning_db_path)
    try:
        run_migrations(learning_conn, "learning")
        seed_database(learning_conn, settings)

        profiles = {
            r["profile_id"]: dict(r)
            for r in learning_conn.execute("SELECT * FROM profiles;").fetchall()
        }
        assert set(profiles.keys()) == {"twin_a", "twin_b"}
        assert profiles["twin_a"]["partner_id"] == "patrol_blue"
        assert profiles["twin_b"]["partner_id"] == "fire_red"

        stored_pin_row = learning_conn.execute(
            "SELECT value_json FROM parent_settings WHERE key = 'pin_hash_scrypt';"
        ).fetchone()
        assert stored_pin_row is not None
        stored_pin = json.loads(stored_pin_row["value_json"])
        assert verify_pin_scrypt("2468", stored_pin) is True
        assert verify_pin_scrypt("9999", stored_pin) is False

        # Mutate profile display_name and parent setting, then re-seed
        learning_conn.execute(
            "UPDATE profiles SET display_name = '哥哥改名' WHERE profile_id = 'twin_a';"
        )
        learning_conn.execute(
            "UPDATE parent_settings SET value_json = '900' WHERE key = 'turn_soft_cap_seconds';"
        )
        different_pin_settings = _make_settings(tmp_path, parent_pin_initial="9999")
        seed_database(learning_conn, different_pin_settings)

        updated_name = learning_conn.execute(
            "SELECT display_name FROM profiles WHERE profile_id = 'twin_a';"
        ).fetchone()["display_name"]
        updated_cap = learning_conn.execute(
            "SELECT value_json FROM parent_settings WHERE key = 'turn_soft_cap_seconds';"
        ).fetchone()["value_json"]
        still_pin = json.loads(
            learning_conn.execute(
                "SELECT value_json FROM parent_settings WHERE key = 'pin_hash_scrypt';"
            ).fetchone()["value_json"]
        )
        assert updated_name == "哥哥改名"
        assert json.loads(updated_cap) == 900
        # Existing PIN hash is NOT overwritten by re-seeding
        assert verify_pin_scrypt("2468", still_pin) is True

        # Verify standalone hash_pin_scrypt
        manual = hash_pin_scrypt("1357")
        assert verify_pin_scrypt("1357", manual) is True
    finally:
        learning_conn.close()


def test_cli_init_reset_pin_backup_and_preflight(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    settings = _make_settings(tmp_path)

    assert cli.main(["init-db"], settings=settings) == 0
    capsys.readouterr()

    # Simulate failed PIN attempts & lockout, then reset via CLI
    conn = open_learning_db(settings.learning_db_path)
    try:
        conn.execute(
            "UPDATE parent_settings SET value_json = '5' WHERE key = 'pin_failed_attempts';"
        )
        conn.execute(
            "UPDATE parent_settings SET value_json = '9999999999' "
            "WHERE key = 'pin_locked_until_ts';"
        )
    finally:
        conn.close()

    assert cli.main(["reset-pin", "--pin", "4321"], settings=settings) == 0
    capsys.readouterr()

    conn = open_learning_db(settings.learning_db_path)
    try:
        stored_pin = json.loads(
            conn.execute(
                "SELECT value_json FROM parent_settings WHERE key = 'pin_hash_scrypt';"
            ).fetchone()["value_json"]
        )
        failed = json.loads(
            conn.execute(
                "SELECT value_json FROM parent_settings WHERE key = 'pin_failed_attempts';"
            ).fetchone()["value_json"]
        )
        locked = json.loads(
            conn.execute(
                "SELECT value_json FROM parent_settings WHERE key = 'pin_locked_until_ts';"
            ).fetchone()["value_json"]
        )
        assert verify_pin_scrypt("4321", stored_pin) is True
        assert failed == 0
        assert locked == 0
    finally:
        conn.close()

    assert cli.main(["backup-now"], settings=settings) == 0
    backup_out = json.loads(capsys.readouterr().out)
    assert backup_out["status"] == "ok"
    assert Path(backup_out["snapshot_path"]).is_file()

    assert cli.main(["preflight"], settings=settings) == 0
    preflight_out = json.loads(capsys.readouterr().out)
    assert preflight_out["core_ready"] is True
    assert preflight_out["pin_configured"] is True

    # Non-loopback without TLS must fail preflight
    lan_settings = _make_settings(tmp_path, app_host="0.0.0.0")
    assert cli.main(["preflight"], settings=lan_settings) == 1
    lan_out = json.loads(capsys.readouterr().out)
    assert lan_out["core_ready"] is False


def test_attempt_receipts_composite_pk_per_twin(tmp_path: Path) -> None:
    settings = _make_settings(tmp_path)
    learning_conn, biometrics_conn = init_databases(settings)
    try:
        seed_database(learning_conn, settings)
        now = 1_750_000_000
        learning_conn.execute(
            """
            INSERT INTO devices (device_id, device_token_hash, ua_family, last_seen_at, created_at)
            VALUES ('dev_1', 'hash_1', 'chromium', ?, ?);
            """,
            (now, now),
        )
        learning_conn.execute(
            """
            INSERT INTO sessions (
                session_id, session_token_hash, profile_id, device_id,
                content_pack_version, status, last_heartbeat_ts, lease_expires_at, created_at
            ) VALUES
                ('s_a', 'sh_a', 'twin_a', 'dev_1', 'v1.0.0', 'active', ?, ?, ?),
                ('s_b', 'sh_b', 'twin_b', 'dev_1', 'v1.0.0', 'active', ?, ?, ?);
            """,
            (now, now + 45, now, now, now + 45, now),
        )

        # Same attempt_id across twin_a and twin_b MUST succeed
        learning_conn.execute(
            """
            INSERT INTO attempt_receipts (
                attempt_id, session_id, profile_id, turn_seq, response_json, created_at
            ) VALUES
                ('att_shared', 's_a', 'twin_a', 1, '{"ok":true}', ?),
                ('att_shared', 's_b', 'twin_b', 1, '{"ok":false}', ?);
            """,
            (now, now),
        )

        # Duplicate (profile_id, attempt_id) MUST fail
        with pytest.raises(sqlite3.IntegrityError):
            learning_conn.execute(
                """
                INSERT INTO attempt_receipts (
                    attempt_id, session_id, profile_id, turn_seq, response_json, created_at
                ) VALUES ('att_shared', 's_a', 'twin_a', 2, '{}', ?);
                """,
                (now,),
            )
    finally:
        learning_conn.close()
        biometrics_conn.close()


def test_transaction_serialization_nested_and_rollback(tmp_path: Path) -> None:
    settings = _make_settings(tmp_path)
    learning_conn, biometrics_conn = init_databases(settings)
    try:
        seed_database(learning_conn, settings)

        # Re-entrant nested transaction + rollback on exception
        with pytest.raises(RuntimeError), transaction(learning_conn):
            learning_conn.execute(
                "INSERT INTO parent_settings (key, value_json) VALUES ('temp_k', '1');"
            )
            with transaction(learning_conn):
                learning_conn.execute(
                    "INSERT INTO parent_settings (key, value_json) VALUES ('temp_k2', '2');"
                )
            raise RuntimeError("boom")

        assert (
            learning_conn.execute(
                "SELECT 1 FROM parent_settings WHERE key = 'temp_k';"
            ).fetchone()
            is None
        )

        # Concurrent writes on the same shared connection serialize without OperationalError
        def _worker_shared(idx: int) -> None:
            with transaction(learning_conn):
                learning_conn.execute(
                    "INSERT INTO parent_settings (key, value_json) VALUES (?, ?);",
                    (f"shared_{idx}", str(idx)),
                )

        with ThreadPoolExecutor(max_workers=6) as pool:
            list(pool.map(_worker_shared, range(24)))

        shared_count = learning_conn.execute(
            "SELECT COUNT(*) FROM parent_settings WHERE key LIKE 'shared_%';"
        ).fetchone()[0]
        assert shared_count == 24

        # Concurrent writes across distinct connections to the same DB path
        def _worker_separate(idx: int) -> None:
            conn = open_learning_db(settings.learning_db_path)
            try:
                with transaction(conn):
                    conn.execute(
                        "INSERT INTO parent_settings (key, value_json) VALUES (?, ?);",
                        (f"sep_{idx}", str(idx)),
                    )
            finally:
                conn.close()

        with ThreadPoolExecutor(max_workers=6) as pool:
            list(pool.map(_worker_separate, range(24)))

        sep_count = learning_conn.execute(
            "SELECT COUNT(*) FROM parent_settings WHERE key LIKE 'sep_%';"
        ).fetchone()[0]
        assert sep_count == 24
    finally:
        learning_conn.close()
        biometrics_conn.close()


def test_db_connection_and_seed_edge_cases(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Invalid migration kind
    mem_conn = sqlite3.connect(":memory:")
    try:
        with pytest.raises(ValueError, match="Unsupported migration kind"):
            run_migrations(mem_conn, "unknown")
    finally:
        mem_conn.close()

    # Migration rollback when SQL fails
    bad_mig_dir = tmp_path / "bad_migrations"
    bad_mig_dir.mkdir()
    (bad_mig_dir / "001_learning_bad.sql").write_text(
        "CREATE TABLE ok_tbl (id INT);\nINVALID SQL SYNTAX;",
        encoding="utf-8",
    )
    monkeypatch.setattr("app.db.connection.MIGRATIONS_DIR", bad_mig_dir)
    bad_conn = open_learning_db(tmp_path / "bad.db")
    try:
        with pytest.raises(sqlite3.OperationalError):
            run_migrations(bad_conn, "learning")
        assert int(bad_conn.execute("PRAGMA user_version;").fetchone()[0]) == 0
    finally:
        bad_conn.close()

    # Missing migrations dir returns current version cleanly
    monkeypatch.setattr("app.db.connection.MIGRATIONS_DIR", tmp_path / "no_dir")
    empty_conn = open_learning_db(tmp_path / "empty.db")
    try:
        assert run_migrations(empty_conn, "learning") == 0
    finally:
        empty_conn.close()

    # Restore real migrations dir and test backup with invalid timezone + retention < 1
    from app.db import connection as conn_mod

    monkeypatch.undo()
    settings = _make_settings(tmp_path)
    learning_conn, biometrics_conn = init_databases(settings)
    try:
        seed_database(learning_conn, settings)
        with transaction(learning_conn):
            learning_conn.execute(
                "UPDATE parent_settings SET value_json = '\"Invalid/Zone\"' "
                "WHERE key = 'timezone';"
            )
        snap = backup_learning_db(
            learning_conn,
            settings.backup_dir,
            retention_count=0,
            force=True,
        )
        assert snap is not None and snap.is_file()
    finally:
        learning_conn.close()
        biometrics_conn.close()

    # init_databases closes learning_conn if biometrics migration fails
    def _fail_bio(conn: sqlite3.Connection, kind: str) -> int:
        if kind == "biometrics":
            raise RuntimeError("bio fail")
        return 1

    monkeypatch.setattr(conn_mod, "run_migrations", _fail_bio)
    with pytest.raises(RuntimeError, match="bio fail"):
        init_databases(_make_settings(tmp_path / "fail_bio"))

    # Seed PIN edge cases
    with pytest.raises(ValueError, match="must not be empty"):
        hash_pin_scrypt("")
    assert verify_pin_scrypt("", {"salt": "00", "hash": "00"}) is False
    assert verify_pin_scrypt("1234", {"salt": "not_hex", "hash": "00"}) is False


def test_cli_edge_cases_and_config_model_resolution(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    settings = _make_settings(tmp_path)

    # Preflight before init-db warns cleanly while loopback core_ready remains True
    assert cli.main(["preflight"], settings=settings) == 0
    pre_out = json.loads(capsys.readouterr().out)
    assert pre_out["learning_db_exists"] is False
    assert pre_out["warnings"]

    # Interactive reset-pin mismatch and invalid length
    inputs = iter(["1234", "5678"])
    monkeypatch.setattr("getpass.getpass", lambda _prompt: next(inputs))
    assert cli.main(["reset-pin"], settings=settings) == 1
    capsys.readouterr()

    assert cli.main(["reset-pin", "--pin", "12"], settings=settings) == 1
    capsys.readouterr()

    # Interactive reset-pin matching
    match_inputs = iter(["2580", "2580"])
    monkeypatch.setattr("getpass.getpass", lambda _prompt: next(match_inputs))
    assert cli.main(["reset-pin"], settings=settings) == 0
    capsys.readouterr()

    # Preflight with missing TLS files fails
    tls_settings = _make_settings(
        tmp_path,
        tls_cert_file=tmp_path / "missing.crt",
        tls_key_file=tmp_path / "missing.key",
    )
    assert cli.main(["preflight"], settings=tls_settings) == 1
    tls_out = json.loads(capsys.readouterr().out)
    assert tls_out["core_ready"] is False

    # Preflight with VISION_ENABLED=true and missing models fails vision_ready
    vision_settings = _make_settings(tmp_path, vision_enabled=True)
    assert cli.main(["preflight"], settings=vision_settings) == 1
    vis_out = json.loads(capsys.readouterr().out)
    assert vis_out["vision_ready"] is False

    # Dynamic vision model resolution from assets_manifest.json vs env override
    manifest_path = tmp_path / "assets_manifest.json"
    manifest_path.write_text(
        json.dumps({"vision_models": {"yunet": {"filename": "manifest_yunet.onnx"}}}),
        encoding="utf-8",
    )
    dyn_settings = _make_settings(tmp_path, assets_manifest_path=manifest_path)
    assert dyn_settings.resolve_vision_model_path("yunet") == (
        tmp_path / "models" / "manifest_yunet.onnx"
    )
    override_settings = _make_settings(
        tmp_path,
        assets_manifest_path=manifest_path,
        yunet_model_file="env_yunet.onnx",
    )
    assert override_settings.resolve_vision_model_path("yunet") == (
        tmp_path / "models" / "env_yunet.onnx"
    )
    assert override_settings.resolve_vision_model_path("unknown") is None


def test_updated_schema_fields() -> None:
    anchor = AvatarAnchor(cx=0.5, cy=0.45, scale=1.1, rot_deg=-5.0)
    summary = ProfileSummary(
        profile_id="twin_a",
        display_name="哥哥",
        theme_color="#3B82F6",
        partner_id="patrol_blue",
        avatar_style="cartoon",
        avatar_url="/api/v1/profiles/twin_a/avatar",
        avatar_anchor=anchor,
        status="available",
    )
    assert summary.avatar_anchor is not None
    assert summary.avatar_anchor.rot_deg == pytest.approx(-5.0)

    attempt_resp = EncounterAttemptResponse(
        is_correct=True,
        ledger_status="grace",
        rest_remaining_sec=120,
    )
    assert attempt_resp.ledger_status == "grace"
    assert attempt_resp.rest_remaining_sec == 120


def test_learning_v1_to_v2_reasoning_telemetry_migration(tmp_path: Path) -> None:
    """Verify upgrading a v1 learning.db preserves existing telemetry rows and allows v2 events."""
    from app.db.connection import (
        MIGRATIONS_DIR,
        _split_sql_statements,
        open_learning_db,
        run_migrations,
    )

    db_path = tmp_path / "legacy_v1.db"
    conn = open_learning_db(db_path)
    try:
        v1_sql = (MIGRATIONS_DIR / "001_learning_init.sql").read_text(encoding="utf-8")
        for stmt in _split_sql_statements(v1_sql):
            conn.execute(stmt)
        conn.execute("PRAGMA user_version = 1;")
        conn.execute(
            "INSERT INTO profiles (profile_id, display_name, theme_color, partner_id, created_at) "
            "VALUES ('twin_a', '哥哥', '#3B82F6', 'patrol_blue', 1000);"
        )
        conn.execute(
            "INSERT INTO telemetry_events (event_uuid, ts_ms, profile_id, device_id, session_id, "
            "content_version, stage_id, slot_id, variant_id, event_type, payload_json) "
            "VALUES ('ev-v1-1', 1000, 'twin_a', 'dev-1', 'sess-1', 'v1.2.0', "
            "'stg_math_addsub10_001', 'slot_1', 'var_1', 'attempt_lock1', "
            "'{\"is_correct\": true}');"
        )

        # Upgrade to latest (v6)
        new_ver = run_migrations(conn, "learning")
        assert new_ver == 6
        row = conn.execute(
            "SELECT event_type, content_version FROM telemetry_events WHERE event_uuid = 'ev-v1-1';"
        ).fetchone()
        assert row is not None
        assert row["event_type"] == "attempt_lock1"
        assert row["content_version"] == "v1.2.0"

        # New reasoning event types pass CHECK constraint
        for idx, ev_type in enumerate(
            ("puzzle_step_violation", "puzzle_rule_check", "puzzle_loop_rescue"), start=1
        ):
            conn.execute(
                "INSERT INTO telemetry_events (event_uuid, ts_ms, profile_id, device_id, "
                "session_id, content_version, stage_id, slot_id, variant_id, event_type, "
                "payload_json) "
                "VALUES (?, ?, 'twin_a', 'dev-1', 'sess-1', 'v1.3.0', "
                "'stg_logic_hanoi2_01', 'slot_1', 'var_1', ?, '{}');",
                (f"ev-v2-{idx}", 2000 + idx, ev_type),
            )
        count = int(conn.execute("SELECT COUNT(*) FROM telemetry_events;").fetchone()[0])
        assert count == 4

        # Existing indexes preserved
        indexes = {
            r["name"]
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='index' AND tbl_name='telemetry_events';"
            ).fetchall()
        }
        assert {"idx_telemetry_profile_ts", "idx_telemetry_type_ts"}.issubset(indexes)
    finally:
        conn.close()


def test_settings_service_standalone_import_no_circular_error() -> None:
    """Ensure standalone import of app.services.settings_service has no circular import."""
    repo_root = Path(__file__).resolve().parents[2]
    for stmt in (
        "import app.services.settings_service",
        "import app.services.locale_service, app.services.settings_service",
    ):
        proc = subprocess.run(
            [sys.executable, "-c", stmt],
            cwd=str(repo_root),
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc.returncode == 0, (
            f"Standalone import {stmt!r} failed (rc={proc.returncode}):\n"
            f"stdout={proc.stdout}\nstderr={proc.stderr}"
        )
