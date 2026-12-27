-- Learning database initial schema (10 tables + indexes + CHECK constraints)
-- Included in daily 14-snapshot Online Backup; excluded: biometrics.db and avatars/

CREATE TABLE profiles (
    profile_id TEXT PRIMARY KEY,
    display_name TEXT NOT NULL,
    theme_color TEXT NOT NULL,
    partner_id TEXT NOT NULL,
    avatar_photo_path TEXT NULL,
    avatar_style TEXT NOT NULL DEFAULT 'default_partner' CHECK(avatar_style IN ('cartoon','original','default_partner')),
    avatar_anchor_json TEXT NULL,
    equipped_parts_json TEXT NOT NULL DEFAULT '{}',
    unlocked_parts_json TEXT NOT NULL DEFAULT '[]',
    created_at INTEGER NOT NULL
);

CREATE TABLE devices (
    device_id TEXT PRIMARY KEY,
    device_token_hash TEXT NOT NULL UNIQUE,
    preferred_profile_id TEXT NULL REFERENCES profiles(profile_id),
    ua_family TEXT NOT NULL,
    last_seen_at INTEGER NOT NULL,
    created_at INTEGER NOT NULL
);

CREATE TABLE sessions (
    session_id TEXT PRIMARY KEY,
    session_token_hash TEXT NOT NULL UNIQUE,
    profile_id TEXT NOT NULL REFERENCES profiles(profile_id),
    device_id TEXT NOT NULL REFERENCES devices(device_id),
    content_pack_version TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('active','ended','expired')),
    baseline_yaw REAL NULL,
    baseline_pitch REAL NULL,
    last_heartbeat_ts INTEGER NOT NULL,
    lease_expires_at INTEGER NOT NULL,
    created_at INTEGER NOT NULL
);
CREATE INDEX idx_sessions_profile_status ON sessions(profile_id, status);

CREATE TABLE attempt_receipts (
    attempt_id TEXT NOT NULL,
    session_id TEXT NOT NULL REFERENCES sessions(session_id),
    profile_id TEXT NOT NULL REFERENCES profiles(profile_id),
    turn_seq INTEGER NOT NULL,
    response_json TEXT NOT NULL,
    created_at INTEGER NOT NULL,
    PRIMARY KEY(profile_id, attempt_id)
);
CREATE INDEX idx_attempt_receipts_created ON attempt_receipts(created_at);

CREATE TABLE daily_usage_ledger (
    profile_id TEXT NOT NULL REFERENCES profiles(profile_id),
    local_date TEXT NOT NULL,
    turn_index INTEGER NOT NULL DEFAULT 0,
    active_seconds_used INTEGER NOT NULL DEFAULT 0,
    wall_seconds_used INTEGER NOT NULL DEFAULT 0,
    turn_active_seconds INTEGER NOT NULL DEFAULT 0,
    locker_visits_this_turn INTEGER NOT NULL DEFAULT 0,
    locker_opened_at_ts INTEGER NULL,
    grace_started_at_ts INTEGER NULL,
    turn_cooldown_until_ts INTEGER NULL,
    daily_locked_until_ts INTEGER NULL,
    status TEXT NOT NULL DEFAULT 'active' CHECK(status IN ('active','twilight','grace','turn_cooldown','single_rest','daily_locked')),
    PRIMARY KEY(profile_id, local_date)
);

CREATE TABLE active_encounter_checkpoint (
    profile_id TEXT PRIMARY KEY REFERENCES profiles(profile_id),
    checkpoint_schema_version INTEGER NOT NULL DEFAULT 1,
    content_pack_version TEXT NOT NULL,
    stage_id TEXT NOT NULL,
    phase TEXT NOT NULL,
    boss_hp_current INTEGER NOT NULL,
    boss_hp_max INTEGER NOT NULL,
    recharge_charges INTEGER NOT NULL DEFAULT 0,
    boss_frame_json TEXT NOT NULL,
    recharge_frame_json TEXT NULL,
    last_turn_seq INTEGER NOT NULL DEFAULT 0,
    updated_at INTEGER NOT NULL
);

CREATE TABLE variant_exposure (
    profile_id TEXT NOT NULL REFERENCES profiles(profile_id),
    pool_id TEXT NOT NULL,
    variant_id TEXT NOT NULL,
    seen_count INTEGER NOT NULL DEFAULT 0,
    pool_cycle INTEGER NOT NULL DEFAULT 0,
    last_seen_seq INTEGER NOT NULL DEFAULT 0,
    last_outcome TEXT NOT NULL DEFAULT 'unseen',
    PRIMARY KEY(profile_id, pool_id, variant_id)
);
CREATE INDEX idx_variant_exposure_pool ON variant_exposure(profile_id, pool_id, last_seen_seq);

CREATE TABLE stage_progress (
    profile_id TEXT NOT NULL REFERENCES profiles(profile_id),
    stage_id TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('locked','available','in_progress','cleared')),
    stars INTEGER NOT NULL DEFAULT 0 CHECK(stars BETWEEN 0 AND 3),
    independent_rate REAL NOT NULL DEFAULT 0.0,
    cleared_at INTEGER NULL,
    updated_at INTEGER NOT NULL,
    PRIMARY KEY(profile_id, stage_id)
);

CREATE TABLE telemetry_events (
    event_uuid TEXT PRIMARY KEY,
    ts_ms INTEGER NOT NULL,
    profile_id TEXT NULL REFERENCES profiles(profile_id),
    device_id TEXT NOT NULL,
    session_id TEXT NULL,
    content_version TEXT NOT NULL,
    stage_id TEXT NULL,
    slot_id TEXT NULL,
    variant_id TEXT NULL,
    event_type TEXT NOT NULL CHECK(event_type IN ('face_scan_audit','attempt_lock1','attempt_lock2','rapid_tap_burst','position_bias','attention_summary','client_health')),
    payload_json TEXT NOT NULL
);
CREATE INDEX idx_telemetry_profile_ts ON telemetry_events(profile_id, ts_ms);
CREATE INDEX idx_telemetry_type_ts ON telemetry_events(event_type, ts_ms);

CREATE TABLE parent_settings (
    key TEXT PRIMARY KEY,
    value_json TEXT NOT NULL
);
