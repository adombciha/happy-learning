"""Database package for Meow Quest V1 (dual isolated SQLite WAL stores)."""

from app.db.connection import (
    backup_learning_db,
    init_databases,
    open_biometrics_db,
    open_learning_db,
    purge_expired_records,
    run_migrations,
    transaction,
)
from app.db.seed import (
    hash_pin_scrypt,
    seed_database,
    set_parent_pin,
    verify_pin_scrypt,
)

__all__ = [
    "backup_learning_db",
    "hash_pin_scrypt",
    "init_databases",
    "open_biometrics_db",
    "open_learning_db",
    "purge_expired_records",
    "run_migrations",
    "seed_database",
    "set_parent_pin",
    "transaction",
    "verify_pin_scrypt",
]
