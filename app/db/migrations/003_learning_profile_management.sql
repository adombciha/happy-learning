-- Dynamic child profile management & per-profile display/speech overrides.
-- Upgrades learning.db to PRAGMA user_version = 3 without altering existing rows.

ALTER TABLE profiles ADD COLUMN is_active INTEGER NOT NULL DEFAULT 1 CHECK(is_active IN (0, 1));
ALTER TABLE profiles ADD COLUMN sort_order INTEGER NOT NULL DEFAULT 0;
ALTER TABLE profiles ADD COLUMN show_zhuyin INTEGER NULL CHECK(show_zhuyin IN (0, 1));
ALTER TABLE profiles ADD COLUMN zh_speech_mode TEXT NULL CHECK(zh_speech_mode IN ('off', 'on_tap', 'auto'));

CREATE INDEX idx_profiles_active_sort ON profiles(is_active, sort_order, created_at);
