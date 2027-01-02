"""Application configuration and locked domain constants for Meow Quest V1."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# ---------------------------------------------------------------------------
# Locked M2 Vision & Attention Constants (SPEC.md §7)
# ---------------------------------------------------------------------------
SFACE_TOP1: float = 0.43
SFACE_MARGIN: float = 0.10
FACE_SCAN_TIMEOUT_SEC: float = 3.5
FACE_SCAN_VOTE_WINDOW_SEC: float = 2.0
FACE_SCAN_VOTE_REQUIRED: int = 2
FACE_SCAN_VOTE_FRAMES: int = 3

TOUCH_OVERRIDE_SEC: int = 20
LUMA_MIN: int = 35
YAW_OFF_AXIS_DEG: float = 42.0
PITCH_THINKING_DOWN_DEG: float = -12.0
NUDGE_AWAY_SEC: int = 22
NUDGE_COOLDOWN_SEC: int = 105
EMA_CONFIRM_SEC: int = 12
EMA_ALPHA: float = 0.25
ATTENTION_SCORE_INIT: int = 100

ATTENTION_STATE_SCORES: dict[str, int | None] = {
    "ENGAGED": 100,
    "THINKING_DOWN": 100,
    "OFF_AXIS": 30,
    "AWAY": 0,
    "SIGNAL_LOST": None,
}

VISION_WORKER_TIMEOUT_SEC: float = 1.0
VISION_CIRCUIT_BREAKER_SEC: int = 30
VISION_MAX_CONSECUTIVE_TIMEOUTS: int = 3

# ---------------------------------------------------------------------------
# Locked M1 Quota, Session, Security & Persistence Constants (SPEC.md §3-§5)
# ---------------------------------------------------------------------------
TURN_SOFT_CAP_SEC: int = 600
TURN_COOLDOWN_SEC: int = 600
SINGLE_REST_SEC: int = 180
DAILY_ACTIVE_QUOTA_SEC: int = 1800
DAILY_WALL_CAP_SEC: int = 2700
TWILIGHT_TURN_REMAINING_SEC: int = 120
TWILIGHT_DAILY_REMAINING_SEC: int = 300
GRACE_CAP_SEC: int = 90
HEARTBEAT_DELTA_MAX_SEC: int = 30
INACTIVE_PAUSE_SEC: int = 60

GEAR_LOCKER_MAX_VISITS_PER_TURN: int = 1
GEAR_LOCKER_MAX_SEC: int = 60

SESSION_LEASE_SEC: int = 45
PARENT_SESSION_TTL_SEC: int = 900
PIN_MAX_FAILED_ATTEMPTS: int = 5
PIN_LOCKOUT_SEC: int = 60
PAIR_CODE_TTL_SEC: int = 300
CALIBRATION_TTL_MAX_SEC: int = 60

TELEMETRY_TTL_DAYS: int = 60
ATTEMPT_RECEIPT_TTL_DAYS: int = 7
BACKUP_RETENTION_COUNT: int = 14

MAX_IMAGE_UPLOAD_BYTES: int = 100 * 1024  # 102,400 bytes
MAX_IMAGE_PIXELS: int = 4_000_000  # 4 MP decompression bomb guard

CLOSURE_DEMO_DURATION_MS: int = 2000
LOCK2_LATENCY_CAP_SEC: float = 30.0
DEFAULT_TIMEZONE: str = "Asia/Taipei"

SCRYPT_N: int = 16384
SCRYPT_R: int = 8
SCRYPT_P: int = 1


class Settings(BaseSettings):
    """Runtime and persistence settings loaded from environment / .env."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Network & TLS
    app_host: str = "127.0.0.1"
    app_port: int = 8000
    app_version: str = "1.0.0"
    tls_cert_file: Path | None = None
    tls_key_file: Path | None = None
    tls_san_ips: str = ""

    # M1 / M2 isolation toggle
    vision_enabled: bool = False

    # Storage paths
    learning_db_path: Path = Path("data/learning.db")
    biometrics_db_path: Path = Path("data/biometrics.db")
    backup_dir: Path = Path("backups")
    avatar_dir: Path = Path("data/avatars")
    models_dir: Path = Path("models")
    active_pack_path: Path = Path("content_packs/active_pack.json")
    world_registry_dir: Path = Path("world_registry")
    world_registry_local_dir: Path = Path("world_registry/local")
    assets_manifest_path: Path = Path("content_src/assets_manifest.json")

    # Initial parent PIN (optional; hashed with scrypt if DB has no PIN yet)
    parent_pin_initial: str = ""

    # Offline TTS build configuration (read via env; never hardcoded)
    gemini_api_key_file: Path | None = None
    gemini_tts_model: str = ""
    gemini_tts_voice: str = ""
    prompt_template_version: str = "v1"

    # Dynamic vision model filenames inside models_dir (or derived from assets_manifest.json)
    yunet_model_file: str = ""
    sface_model_file: str = ""
    landmarker_model_file: str = ""
    gesture_model_file: str = ""

    @field_validator("tls_cert_file", "tls_key_file", "gemini_api_key_file", mode="before")
    @classmethod
    def _empty_str_to_none(cls, value: Any) -> Any:
        if isinstance(value, str) and not value.strip():
            return None
        return value

    def is_tls_enabled(self) -> bool:
        """Return True when both TLS cert and key paths are configured."""
        return self.tls_cert_file is not None and self.tls_key_file is not None

    def resolve_vision_model_path(self, model_role: str) -> Path | None:
        """Resolve a vision model path dynamically from env or assets_manifest.json."""
        env_filename_map = {
            "yunet": self.yunet_model_file,
            "sface": self.sface_model_file,
            "landmarker": self.landmarker_model_file,
            "gesture": self.gesture_model_file,
        }
        filename = env_filename_map.get(model_role, "").strip()
        if not filename and self.assets_manifest_path.is_file():
            try:
                manifest_data = json.loads(self.assets_manifest_path.read_text(encoding="utf-8"))
                vision_assets = manifest_data.get("vision_models", {})
                if isinstance(vision_assets, dict):
                    entry = vision_assets.get(model_role, {})
                    if isinstance(entry, dict):
                        filename = str(entry.get("filename", "")).strip()
            except (OSError, ValueError, TypeError):
                filename = ""
        if not filename:
            return None
        return self.models_dir / filename


def get_settings() -> Settings:
    """Instantiate fresh Settings from current environment and .env."""
    return Settings()
