-- Cute paper-doll rewards, daily missions, outfits, and secret base tables.
-- Runs inside BEGIN IMMEDIATE managed by app/db/connection.py:run_migrations().

CREATE TABLE daily_missions (
    profile_id TEXT NOT NULL REFERENCES profiles(profile_id),
    local_date TEXT NOT NULL,
    missions_json TEXT NOT NULL,
    completed_count INTEGER NOT NULL DEFAULT 0,
    gift_earned INTEGER NOT NULL DEFAULT 0,
    gift_claimed_at INTEGER NULL,
    gift_part_id TEXT NULL,
    created_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL,
    PRIMARY KEY(profile_id, local_date)
);

CREATE TABLE profile_reward_meta (
    profile_id TEXT PRIMARY KEY REFERENCES profiles(profile_id),
    reward_days_completed INTEGER NOT NULL DEFAULT 0,
    last_reward_date TEXT NULL,
    unclaimed_gift_dates_json TEXT NOT NULL DEFAULT '[]'
);

CREATE TABLE profile_outfits (
    profile_id TEXT NOT NULL REFERENCES profiles(profile_id),
    slot_index INTEGER NOT NULL CHECK(slot_index BETWEEN 1 AND 3),
    label TEXT NOT NULL,
    partner_id TEXT NOT NULL,
    equipped_parts_json TEXT NOT NULL DEFAULT '{}',
    updated_at INTEGER NOT NULL,
    PRIMARY KEY(profile_id, slot_index)
);

CREATE TABLE profile_secret_base (
    profile_id TEXT PRIMARY KEY REFERENCES profiles(profile_id),
    scene_bg_part_id TEXT NULL,
    placed_items_json TEXT NOT NULL DEFAULT '[]',
    updated_at INTEGER NOT NULL
);
