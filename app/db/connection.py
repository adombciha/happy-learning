"""Dual SQLite WAL connections, PRAGMA user_version migrations, Online Backup & TTL purge."""

from __future__ import annotations

import json
import os
import re
import sqlite3
import stat
import threading
import time
from collections import OrderedDict
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from app.config import (
    ATTEMPT_RECEIPT_TTL_DAYS,
    BACKUP_RETENTION_COUNT,
    DEFAULT_TIMEZONE,
    TELEMETRY_TTL_DAYS,
    Settings,
)

MIGRATIONS_DIR = Path(__file__).resolve().parent / "migrations"
_MIGRATION_PATTERN = re.compile(r"^(\d+)_(learning|biometrics)_.*\.sql$")
_BACKUP_PATTERN = re.compile(r"^learning_.*\.db$")
_DB_LOCKS_GUARD = threading.Lock()
_DB_LOCKS: dict[str, threading.RLock] = {}
_PLAIN_CONN_KEYS: OrderedDict[int, str] = OrderedDict()


class _ManagedConnection(sqlite3.Connection):
    """SQLite connection carrying its resolved lock key without extra PRAGMA queries."""

    _db_lock_key: str | None = None


def _get_db_lock(conn: sqlite3.Connection) -> threading.RLock:
    """Return a re-entrant lock keyed by the main database file path (or conn id)."""
    managed_key: str | None = getattr(conn, "_db_lock_key", None)
    with _DB_LOCKS_GUARD:
        if managed_key is not None:
            key = managed_key
        else:
            conn_id = id(conn)
            cached_key = _PLAIN_CONN_KEYS.get(conn_id)
            if cached_key is not None:
                _PLAIN_CONN_KEYS.move_to_end(conn_id)
                key = cached_key
            else:
                key = f"mem:{conn_id}"
                try:
                    rows = conn.execute("PRAGMA database_list;").fetchall()
                    for row in rows:
                        db_name = row["name"] if isinstance(row, sqlite3.Row) else row[1]
                        db_file = row["file"] if isinstance(row, sqlite3.Row) else row[2]
                        if db_name == "main" and db_file:
                            key = str(Path(str(db_file)).resolve())
                            break
                except sqlite3.Error:
                    pass
                _PLAIN_CONN_KEYS[conn_id] = key
                if len(_PLAIN_CONN_KEYS) > 256:
                    _PLAIN_CONN_KEYS.popitem(last=False)

        lock = _DB_LOCKS.get(key)
        if lock is None:
            lock = threading.RLock()
            _DB_LOCKS[key] = lock
        return lock


@contextmanager
def transaction(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    """Serialize concurrent writers per DB path and execute an atomic BEGIN IMMEDIATE block."""
    lock = _get_db_lock(conn)
    with lock:
        if conn.in_transaction:
            yield conn
            return
        conn.execute("BEGIN IMMEDIATE;")
        try:
            yield conn
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK;")
            raise
        else:
            if conn.in_transaction:
                conn.execute("COMMIT;")


def _chmod_600(path: Path) -> None:
    """Enforce owner-only read/write permissions (0600) on sensitive files."""
    if path.exists():
        current_mode = stat.S_IMODE(path.stat().st_mode)
        if current_mode != 0o600:
            os.chmod(path, 0o600)


def _configure_connection(db_path: Path) -> sqlite3.Connection:
    """Open SQLite connection with WAL mode, foreign keys, busy timeout, and 0600 permissions."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    # Use isolation_level=None (autocommit) so BEGIN IMMEDIATE / COMMIT / ROLLBACK are explicit
    conn = sqlite3.connect(
        str(db_path),
        timeout=5.0,
        isolation_level=None,
        check_same_thread=False,
        factory=_ManagedConnection,
    )
    conn._db_lock_key = str(db_path.resolve())
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode = WAL;")
    conn.execute("PRAGMA synchronous = NORMAL;")
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA busy_timeout = 5000;")
    _chmod_600(db_path)
    return conn


def open_learning_db(db_path: Path) -> sqlite3.Connection:
    """Open the main learning SQLite database with required PRAGMAs and chmod 600."""
    return _configure_connection(db_path)


def open_biometrics_db(db_path: Path) -> sqlite3.Connection:
    """Open the isolated biometrics SQLite database with required PRAGMAs and chmod 600."""
    return _configure_connection(db_path)


def _split_sql_statements(sql_text: str) -> list[str]:
    """Split SQL script into statements without triggering executescript() implicit commit."""
    cleaned_lines: list[str] = []
    for line in sql_text.splitlines():
        stripped = line.strip()
        if stripped.startswith("--") or not stripped:
            continue
        cleaned_lines.append(line)
    joined = "\n".join(cleaned_lines)
    return [stmt.strip() for stmt in joined.split(";") if stmt.strip()]


def _list_migrations(kind: str) -> list[tuple[int, Path]]:
    """Return sorted (version, path) migration files for 'learning' or 'biometrics'."""
    if not MIGRATIONS_DIR.is_dir():
        return []
    found: list[tuple[int, Path]] = []
    for entry in sorted(MIGRATIONS_DIR.iterdir()):
        if not entry.is_file():
            continue
        match = _MIGRATION_PATTERN.match(entry.name)
        if match and match.group(2) == kind:
            found.append((int(match.group(1)), entry))
    found.sort(key=lambda item: item[0])
    return found


def run_migrations(conn: sqlite3.Connection, kind: str) -> int:
    """Apply pending SQL migrations using PRAGMA user_version inside BEGIN IMMEDIATE."""
    if kind not in {"learning", "biometrics"}:
        raise ValueError(f"Unsupported migration kind: {kind}")

    current_version = int(conn.execute("PRAGMA user_version;").fetchone()[0])
    migrations = _list_migrations(kind)

    for version, sql_path in migrations:
        if version <= current_version:
            continue
        sql_text = sql_path.read_text(encoding="utf-8")
        statements = _split_sql_statements(sql_text)
        with transaction(conn):
            for stmt in statements:
                conn.execute(stmt)
            conn.execute(f"PRAGMA user_version = {version};")
        current_version = version

    return current_version


def init_databases(settings: Settings) -> tuple[sqlite3.Connection, sqlite3.Connection]:
    """Open and migrate both learning.db and biometrics.db."""
    learning_conn = open_learning_db(settings.learning_db_path)
    try:
        run_migrations(learning_conn, "learning")
    except Exception:
        learning_conn.close()
        raise

    biometrics_conn = open_biometrics_db(settings.biometrics_db_path)
    try:
        run_migrations(biometrics_conn, "biometrics")
    except Exception:
        learning_conn.close()
        biometrics_conn.close()
        raise

    return learning_conn, biometrics_conn


def _get_timezone_name(conn: sqlite3.Connection) -> str:
    """Read configured timezone from parent_settings if available."""
    try:
        row = conn.execute(
            "SELECT value_json FROM parent_settings WHERE key = 'timezone';"
        ).fetchone()
        if row is not None:
            tz_value = json.loads(row["value_json"])
            if isinstance(tz_value, str) and tz_value.strip():
                return tz_value
    except (sqlite3.Error, ValueError, TypeError):
        pass
    return DEFAULT_TIMEZONE


def _rotate_backups(backup_dir: Path, retention_count: int) -> list[Path]:
    """Delete oldest learning backup snapshots exceeding retention_count."""
    if retention_count < 1:
        retention_count = 1
    snapshots = [
        p
        for p in backup_dir.iterdir()
        if p.is_file() and _BACKUP_PATTERN.match(p.name) and not p.name.endswith(".tmp")
    ]
    # Sort oldest first by mtime, tie-breaking by filename
    snapshots.sort(key=lambda p: (p.stat().st_mtime_ns, p.name))
    removed: list[Path] = []
    while len(snapshots) > retention_count:
        oldest = snapshots.pop(0)
        oldest.unlink(missing_ok=True)
        removed.append(oldest)
    return removed


def backup_learning_db(
    learning_conn: sqlite3.Connection,
    backup_dir: Path,
    retention_count: int = BACKUP_RETENTION_COUNT,
    force: bool = False,
    unique: bool = False,
    now_ts: int | None = None,
) -> Path | None:
    """Run sqlite3 Online Backup of learning.db + wal_checkpoint(TRUNCATE) + 14-snapshot rotation.

    Explicitly excludes biometrics.db and avatars/.
    """
    backup_dir.mkdir(parents=True, exist_ok=True)
    ts = int(now_ts if now_ts is not None else time.time())
    tz_name = _get_timezone_name(learning_conn)
    try:
        tz = ZoneInfo(tz_name)
    except Exception:
        tz = ZoneInfo(DEFAULT_TIMEZONE)
    dt = datetime.fromtimestamp(ts, tz=tz)
    date_str = dt.strftime("%Y-%m-%d")

    existing_today = sorted(backup_dir.glob(f"learning_{date_str}*.db"))
    if not force and existing_today:
        return None

    if unique:
        stamp = dt.strftime("%Y-%m-%d_%H%M%S")
        target_path = backup_dir / f"learning_{stamp}.db"
        counter = 1
        while target_path.exists():
            target_path = backup_dir / f"learning_{stamp}_{counter:02d}.db"
            counter += 1
    else:
        target_path = backup_dir / f"learning_{date_str}.db"

    tmp_path = backup_dir / f".{target_path.name}.{os.getpid()}.tmp"
    tmp_path.unlink(missing_ok=True)

    dst_conn = sqlite3.connect(str(tmp_path), timeout=5.0)
    try:
        with _get_db_lock(learning_conn):
            learning_conn.backup(dst_conn)
        dst_conn.commit()
    finally:
        dst_conn.close()

    _chmod_600(tmp_path)
    os.replace(tmp_path, target_path)
    _chmod_600(target_path)

    # Checkpoint and truncate WAL on source learning.db
    with _get_db_lock(learning_conn):
        learning_conn.execute("PRAGMA wal_checkpoint(TRUNCATE);")

    _rotate_backups(backup_dir, retention_count)
    return target_path


def purge_expired_records(
    learning_conn: sqlite3.Connection,
    telemetry_ttl_days: int | None = None,
    attempt_receipt_ttl_days: int = ATTEMPT_RECEIPT_TTL_DAYS,
    now_ts: int | None = None,
) -> tuple[int, int]:
    """Delete expired telemetry_events (> telemetry_ttl_days) and attempt_receipts (> 7 days)."""
    now = int(now_ts if now_ts is not None else time.time())

    if telemetry_ttl_days is None:
        telemetry_ttl_days = TELEMETRY_TTL_DAYS
        try:
            row = learning_conn.execute(
                "SELECT value_json FROM parent_settings WHERE key = 'telemetry_ttl_days';"
            ).fetchone()
            if row is not None:
                parsed = json.loads(row["value_json"])
                if isinstance(parsed, int) and parsed > 0:
                    telemetry_ttl_days = parsed
        except (sqlite3.Error, ValueError, TypeError):
            pass

    telemetry_cutoff_ms = (now - telemetry_ttl_days * 86400) * 1000
    receipts_cutoff_ts = now - attempt_receipt_ttl_days * 86400

    with transaction(learning_conn):
        cur_tel = learning_conn.execute(
            "DELETE FROM telemetry_events WHERE ts_ms < ?;",
            (telemetry_cutoff_ms,),
        )
        cur_rec = learning_conn.execute(
            "DELETE FROM attempt_receipts WHERE created_at < ?;",
            (receipts_cutoff_ts,),
        )
        return (cur_tel.rowcount, cur_rec.rowcount)
