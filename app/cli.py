"""Local CLI entrypoint for database initialization, PIN reset, backups, and preflight."""

from __future__ import annotations

import argparse
import getpass
import importlib.util
import ipaddress
import json
import sys
from pathlib import Path
from typing import Any

from app.config import BACKUP_RETENTION_COUNT, Settings, get_settings
from app.db.connection import (
    backup_learning_db,
    init_databases,
    open_learning_db,
    purge_expired_records,
    run_migrations,
)
from app.db.seed import seed_database, set_parent_pin


def _is_loopback_host(host: str) -> bool:
    """Return True if host resolves to a loopback address or localhost."""
    normalized = host.strip().lower()
    if normalized in {"localhost", "127.0.0.1", "::1"}:
        return True
    try:
        return ipaddress.ip_address(normalized).is_loopback
    except ValueError:
        return False


def run_preflight(settings: Settings) -> dict[str, Any]:
    """Check core and optional vision readiness without importing [vision] packages."""
    checks: dict[str, Any] = {
        "core_ready": True,
        "vision_ready": False,
        "vision_enabled": settings.vision_enabled,
        "learning_db_exists": settings.learning_db_path.is_file(),
        "biometrics_db_exists": settings.biometrics_db_path.is_file(),
        "active_pack_exists": settings.active_pack_path.is_file(),
        "pin_configured": False,
        "tls_required": not _is_loopback_host(settings.app_host),
        "tls_configured": settings.is_tls_enabled(),
        "warnings": [],
        "errors": [],
    }

    if settings.learning_db_path.is_file():
        conn = open_learning_db(settings.learning_db_path)
        try:
            row = conn.execute(
                "SELECT value_json FROM parent_settings WHERE key = 'pin_hash_scrypt';"
            ).fetchone()
            if row is not None:
                parsed = json.loads(row["value_json"])
                checks["pin_configured"] = bool(isinstance(parsed, dict) and parsed.get("hash"))
        except Exception as exc:
            checks["errors"].append(f"Failed to read learning DB: {exc}")
            checks["core_ready"] = False
        finally:
            conn.close()
    else:
        checks["warnings"].append(
            "learning.db does not exist yet; run 'python -m app.cli init-db'."
        )

    if not checks["active_pack_exists"]:
        checks["warnings"].append(
            f"Active content pack pointer missing at {settings.active_pack_path}."
        )

    if checks["tls_required"] and not checks["tls_configured"]:
        checks["errors"].append(
            f"Non-loopback APP_HOST={settings.app_host} requires TLS_CERT_FILE and TLS_KEY_FILE."
        )
        checks["core_ready"] = False

    if checks["tls_configured"]:
        assert settings.tls_cert_file is not None and settings.tls_key_file is not None
        if not settings.tls_cert_file.is_file() or not settings.tls_key_file.is_file():
            checks["errors"].append("Configured TLS cert/key file is missing on disk.")
            checks["core_ready"] = False

    if settings.vision_enabled:
        missing_pkgs = [
            pkg
            for pkg in ("cv2", "mediapipe", "numpy")
            if importlib.util.find_spec(pkg) is None
        ]
        missing_models: list[str] = []
        for role in ("yunet", "sface", "landmarker"):
            model_path = settings.resolve_vision_model_path(role)
            if model_path is None or not model_path.is_file():
                missing_models.append(role)
        if missing_pkgs or missing_models:
            if missing_pkgs:
                checks["errors"].append(f"Missing [vision] packages: {', '.join(missing_pkgs)}")
            if missing_models:
                checks["errors"].append(
                    f"Missing vision model files for roles: {', '.join(missing_models)}"
                )
            checks["vision_ready"] = False
        else:
            checks["vision_ready"] = True

    return checks


def _cmd_init_db(settings: Settings) -> int:
    learning_conn, biometrics_conn = init_databases(settings)
    try:
        seed_database(learning_conn, settings)
    finally:
        learning_conn.close()
        biometrics_conn.close()
    print(
        json.dumps(
            {
                "status": "ok",
                "learning_db": str(settings.learning_db_path),
                "biometrics_db": str(settings.biometrics_db_path),
            }
        )
    )
    return 0


def _cmd_reset_pin(settings: Settings, pin: str | None) -> int:
    resolved_pin = pin
    if resolved_pin is None:
        first = getpass.getpass("Enter new parent PIN (4-32 chars): ")
        confirm = getpass.getpass("Confirm new parent PIN: ")
        if first != confirm:
            print("Error: PIN entries do not match.", file=sys.stderr)
            return 1
        resolved_pin = first

    if len(resolved_pin) < 4 or len(resolved_pin) > 32:
        print("Error: PIN length must be between 4 and 32 characters.", file=sys.stderr)
        return 1

    learning_conn = open_learning_db(settings.learning_db_path)
    try:
        run_migrations(learning_conn, "learning")
        seed_database(learning_conn, settings)
        set_parent_pin(learning_conn, resolved_pin)
    finally:
        learning_conn.close()

    print(json.dumps({"status": "ok", "pin_reset": True}))
    return 0


def _cmd_backup_now(settings: Settings) -> int:
    learning_conn = open_learning_db(settings.learning_db_path)
    try:
        run_migrations(learning_conn, "learning")
        seed_database(learning_conn, settings)
        deleted_tel, deleted_rec = purge_expired_records(learning_conn)
        snapshot_path: Path | None = backup_learning_db(
            learning_conn,
            settings.backup_dir,
            retention_count=BACKUP_RETENTION_COUNT,
            force=True,
            unique=True,
        )
    finally:
        learning_conn.close()

    print(
        json.dumps(
            {
                "status": "ok",
                "snapshot_path": str(snapshot_path) if snapshot_path else None,
                "purged_telemetry": deleted_tel,
                "purged_receipts": deleted_rec,
            }
        )
    )
    return 0


def _cmd_preflight(settings: Settings) -> int:
    report = run_preflight(settings)
    print(json.dumps(report, indent=2))
    if not report["core_ready"]:
        return 1
    if settings.vision_enabled and not report["vision_ready"]:
        return 1
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m app.cli", description="Meow Quest admin CLI")
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("init-db", help="Initialize and seed learning.db and biometrics.db")

    reset_parser = subparsers.add_parser("reset-pin", help="Reset parent dashboard PIN (scrypt)")
    reset_parser.add_argument(
        "--pin",
        type=str,
        default=None,
        help="New parent PIN (4-32 characters). Prompts securely if omitted.",
    )

    subparsers.add_parser("backup-now", help="Run learning.db online backup and TTL purge")
    subparsers.add_parser("preflight", help="Check runtime readiness for M1/M2")
    return parser


def main(argv: list[str] | None = None, settings: Settings | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    resolved_settings = settings if settings is not None else get_settings()

    if args.command == "init-db":
        return _cmd_init_db(resolved_settings)
    if args.command == "reset-pin":
        return _cmd_reset_pin(resolved_settings, args.pin)
    if args.command == "backup-now":
        return _cmd_backup_now(resolved_settings)
    if args.command == "preflight":
        return _cmd_preflight(resolved_settings)

    parser.print_help()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
