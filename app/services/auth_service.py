"""Authentication, device pairing, session lease management, and parent PIN auth."""

from __future__ import annotations

import hashlib
import json
import secrets
import sqlite3
import threading
import time
from typing import Any

from app.config import (
    PAIR_CODE_TTL_SEC,
    PARENT_SESSION_TTL_SEC,
    PIN_LOCKOUT_SEC,
    PIN_MAX_FAILED_ATTEMPTS,
    SESSION_LEASE_SEC,
)
from app.db.connection import transaction
from app.db.seed import verify_pin_scrypt


class AuthError(Exception):
    """Domain authentication/authorization error mapped to HTTP status codes."""

    def __init__(
        self,
        status_code: int,
        detail: str,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail
        self.headers = headers or {}


def hash_token(token: str) -> str:
    """Return SHA-256 hex digest of an opaque bearer/cookie token."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


class AuthService:
    """Manages one-time pair codes, device tokens, session leases, and parent sessions."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._pair_codes: dict[str, int] = {}
        self._parent_sessions: dict[str, int] = {}

    def _prune_pair_codes(self, now: int) -> None:
        expired = [code for code, exp in self._pair_codes.items() if exp <= now]
        for code in expired:
            del self._pair_codes[code]

    def _prune_parent_sessions(self, now: int) -> None:
        expired = [tok for tok, exp in self._parent_sessions.items() if exp <= now]
        for tok in expired:
            del self._parent_sessions[tok]

    def generate_pair_code(self, now_ts: int | None = None) -> tuple[str, int]:
        """Generate a 6-digit single-use pairing code valid for 300s."""
        now = int(now_ts if now_ts is not None else time.time())
        code = f"{secrets.randbelow(1_000_000):06d}"
        with self._lock:
            self._prune_pair_codes(now)
            self._pair_codes[code] = now + PAIR_CODE_TTL_SEC
        return code, PAIR_CODE_TTL_SEC

    def pair_device(
        self,
        conn: sqlite3.Connection,
        pair_code: str,
        ua_family: str,
        now_ts: int | None = None,
    ) -> tuple[str, str]:
        """Consume a valid pair_code and register a new device row."""
        now = int(now_ts if now_ts is not None else time.time())
        normalized_code = pair_code.strip()
        with self._lock:
            self._prune_pair_codes(now)
            expires_at = self._pair_codes.get(normalized_code)
            if expires_at is None or expires_at <= now:
                raise AuthError(401, "Invalid or expired pair code.")
            del self._pair_codes[normalized_code]

        device_id = f"dev_{secrets.token_hex(8)}"
        raw_token = secrets.token_urlsafe(32)
        token_hash = hash_token(raw_token)
        clean_ua = ua_family.strip()[:128] or "unknown"

        with transaction(conn):
            conn.execute(
                """
                INSERT INTO devices (
                    device_id, device_token_hash, preferred_profile_id,
                    ua_family, last_seen_at, created_at
                ) VALUES (?, ?, NULL, ?, ?, ?);
                """,
                (device_id, token_hash, clean_ua, now, now),
            )

        return device_id, raw_token

    def authenticate_device(
        self,
        conn: sqlite3.Connection,
        device_token: str | None,
        now_ts: int | None = None,
    ) -> dict[str, Any]:
        """Validate device_token cookie and refresh device last_seen_at."""
        if not device_token:
            raise AuthError(401, "Missing device_token cookie.")
        now = int(now_ts if now_ts is not None else time.time())
        token_hash = hash_token(device_token)
        row = conn.execute(
            "SELECT * FROM devices WHERE device_token_hash = ?;",
            (token_hash,),
        ).fetchone()
        if row is None:
            raise AuthError(401, "Invalid device_token cookie.")

        with transaction(conn):
            conn.execute(
                "UPDATE devices SET last_seen_at = ? WHERE device_id = ?;",
                (now, row["device_id"]),
            )

        device = dict(row)
        device["last_seen_at"] = now
        return device

    def expire_stale_sessions(
        self,
        conn: sqlite3.Connection,
        now_ts: int | None = None,
    ) -> None:
        """Mark active sessions whose lease has elapsed as expired."""
        now = int(now_ts if now_ts is not None else time.time())
        with transaction(conn):
            conn.execute(
                """
                UPDATE sessions
                SET status = 'expired'
                WHERE status = 'active' AND lease_expires_at <= ?;
                """,
                (now,),
            )

    def create_session(
        self,
        conn: sqlite3.Connection,
        *,
        profile_id: str,
        device_id: str,
        content_pack_version: str,
        baseline_yaw: float | None = None,
        baseline_pitch: float | None = None,
        now_ts: int | None = None,
    ) -> tuple[str, str]:
        """Create a new active session with 45s lease.

        - Same device supersedes its own active session (preserving encounter checkpoints).
        - Active lease on a different device raises 409 Conflict.
        """
        now = int(now_ts if now_ts is not None else time.time())
        session_id = f"sess_{secrets.token_hex(12)}"
        raw_token = secrets.token_urlsafe(32)
        token_hash = hash_token(raw_token)
        lease_expires_at = now + SESSION_LEASE_SEC

        with transaction(conn):
            profile_row = conn.execute(
                "SELECT profile_id, is_active FROM profiles WHERE profile_id = ?;",
                (profile_id,),
            ).fetchone()
            if profile_row is None:
                raise AuthError(404, f"Profile '{profile_id}' not found.")
            if int(profile_row["is_active"]) == 0:
                raise AuthError(409, f"Profile '{profile_id}' is archived.")

            conn.execute(
                """
                UPDATE sessions
                SET status = 'expired'
                WHERE status = 'active' AND lease_expires_at <= ?;
                """,
                (now,),
            )

            other_active = conn.execute(
                """
                SELECT session_id, device_id
                FROM sessions
                WHERE profile_id = ? AND status = 'active' AND lease_expires_at > ?;
                """,
                (profile_id, now),
            ).fetchall()

            for active in other_active:
                if active["device_id"] != device_id:
                    raise AuthError(
                        409,
                        f"Profile '{profile_id}' already has an active session on another device.",
                    )

            # Supersede same-device active sessions for this profile or on this device
            conn.execute(
                """
                UPDATE sessions
                SET status = 'ended'
                WHERE status = 'active' AND (profile_id = ? OR device_id = ?);
                """,
                (profile_id, device_id),
            )

            conn.execute(
                """
                INSERT INTO sessions (
                    session_id, session_token_hash, profile_id, device_id,
                    content_pack_version, status, baseline_yaw, baseline_pitch,
                    last_heartbeat_ts, lease_expires_at, created_at
                ) VALUES (?, ?, ?, ?, ?, 'active', ?, ?, ?, ?, ?);
                """,
                (
                    session_id,
                    token_hash,
                    profile_id,
                    device_id,
                    content_pack_version,
                    baseline_yaw,
                    baseline_pitch,
                    now,
                    lease_expires_at,
                    now,
                ),
            )

            conn.execute(
                """
                UPDATE devices
                SET preferred_profile_id = ?, last_seen_at = ?
                WHERE device_id = ?;
                """,
                (profile_id, now, device_id),
            )

        return session_id, raw_token

    def authenticate_session(
        self,
        conn: sqlite3.Connection,
        session_token: str | None,
        *,
        expected_session_id: str | None = None,
        now_ts: int | None = None,
    ) -> dict[str, Any]:
        """Validate session_token cookie and active lease TTL."""
        if not session_token:
            raise AuthError(401, "Missing session_token cookie.")
        now = int(now_ts if now_ts is not None else time.time())
        token_hash = hash_token(session_token)
        row = conn.execute(
            "SELECT * FROM sessions WHERE session_token_hash = ?;",
            (token_hash,),
        ).fetchone()
        if row is None:
            raise AuthError(401, "Invalid session_token cookie.")
        if expected_session_id is not None and row["session_id"] != expected_session_id:
            raise AuthError(403, "Session token does not match requested session_id.")
        if row["status"] != "active":
            raise AuthError(401, "Session is no longer active.")
        if int(row["lease_expires_at"]) <= now:
            with transaction(conn):
                conn.execute(
                    "UPDATE sessions SET status = 'expired' WHERE session_id = ?;",
                    (row["session_id"],),
                )
            raise AuthError(401, "Session lease expired.")
        return dict(row)

    def end_session(self, conn: sqlite3.Connection, session_id: str) -> None:
        """Mark an active session as ended and release its lease."""
        with transaction(conn):
            conn.execute(
                "UPDATE sessions SET status = 'ended' WHERE session_id = ? AND status = 'active';",
                (session_id,),
            )

    def verify_parent_pin(
        self,
        conn: sqlite3.Connection,
        pin: str,
        now_ts: int | None = None,
    ) -> tuple[str, int]:
        """Verify parent PIN with scrypt, enforce 5-fail 60s lockout, issue 15-min token."""
        now = int(now_ts if now_ts is not None else time.time())

        def _get_setting(key: str, default: Any) -> Any:
            row = conn.execute(
                "SELECT value_json FROM parent_settings WHERE key = ?;",
                (key,),
            ).fetchone()
            if row is None:
                return default
            try:
                return json.loads(row["value_json"])
            except (ValueError, TypeError):
                return default

        locked_until = int(_get_setting("pin_locked_until_ts", 0) or 0)
        if locked_until > now:
            retry_after = locked_until - now
            raise AuthError(
                429,
                f"Too many failed PIN attempts. Locked for {retry_after}s.",
                headers={"Retry-After": str(retry_after)},
            )

        stored_pin = _get_setting("pin_hash_scrypt", {})
        if not isinstance(stored_pin, dict) or not stored_pin.get("hash"):
            raise AuthError(
                403,
                "Parent PIN is not configured; run 'python -m app.cli reset-pin'.",
            )

        is_valid = verify_pin_scrypt(pin, stored_pin)
        if not is_valid:
            failed = int(_get_setting("pin_failed_attempts", 0) or 0) + 1
            new_locked_until = now + PIN_LOCKOUT_SEC if failed >= PIN_MAX_FAILED_ATTEMPTS else 0
            with transaction(conn):
                conn.execute(
                    """
                    INSERT INTO parent_settings (key, value_json) VALUES ('pin_failed_attempts', ?)
                    ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json;
                    """,
                    (json.dumps(failed),),
                )
                conn.execute(
                    """
                    INSERT INTO parent_settings (key, value_json) VALUES ('pin_locked_until_ts', ?)
                    ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json;
                    """,
                    (json.dumps(new_locked_until),),
                )

            if new_locked_until > now:
                raise AuthError(
                    429,
                    f"Too many failed PIN attempts. Locked for {PIN_LOCKOUT_SEC}s.",
                    headers={"Retry-After": str(PIN_LOCKOUT_SEC)},
                )
            raise AuthError(401, "Invalid parent PIN.")

        with transaction(conn):
            for key, val in (("pin_failed_attempts", 0), ("pin_locked_until_ts", 0)):
                conn.execute(
                    """
                    INSERT INTO parent_settings (key, value_json) VALUES (?, ?)
                    ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json;
                    """,
                    (key, json.dumps(val)),
                )

        raw_token = secrets.token_urlsafe(32)
        with self._lock:
            self._prune_parent_sessions(now)
            self._parent_sessions[hash_token(raw_token)] = now + PARENT_SESSION_TTL_SEC
        return raw_token, PARENT_SESSION_TTL_SEC

    def authenticate_parent_session(
        self,
        parent_token: str | None,
        now_ts: int | None = None,
    ) -> None:
        """Verify parent_session cookie is present and unexpired."""
        if not parent_token:
            raise AuthError(401, "Missing parent_session cookie.")
        now = int(now_ts if now_ts is not None else time.time())
        token_h = hash_token(parent_token)
        with self._lock:
            self._prune_parent_sessions(now)
            expires_at = self._parent_sessions.get(token_h)
        if expires_at is None or expires_at <= now:
            raise AuthError(401, "Invalid or expired parent_session cookie.")

    def revoke_parent_session(self, parent_token: str | None) -> None:
        """Invalidate a parent_session cookie if present."""
        if parent_token:
            with self._lock:
                self._parent_sessions.pop(hash_token(parent_token), None)
