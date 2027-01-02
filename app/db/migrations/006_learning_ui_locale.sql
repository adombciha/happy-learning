-- Dual-axis UI language and voice locale overrides on profiles.
-- Upgrades learning.db to PRAGMA user_version = 6 without hardcoded SQL CHECK enums.

ALTER TABLE profiles ADD COLUMN ui_language TEXT NULL;
ALTER TABLE profiles ADD COLUMN voice_locale TEXT NULL;

-- One-time backfill for non-NULL legacy per-child overrides (NULL remains NULL for 'inherit').
UPDATE profiles
SET ui_language = CASE
    WHEN show_zhuyin = 1 THEN 'zh-TW-bpmf'
    WHEN show_zhuyin = 0 THEN 'zh-TW'
    ELSE NULL
END
WHERE ui_language IS NULL AND show_zhuyin IS NOT NULL;

UPDATE profiles
SET voice_locale = CASE
    WHEN zh_speech_mode = 'off' THEN 'en-US'
    WHEN zh_speech_mode = 'on_tap' THEN 'en-US+cmn-TW-tap'
    WHEN zh_speech_mode = 'auto' THEN 'en-US+cmn-TW-auto'
    ELSE NULL
END
WHERE voice_locale IS NULL AND zh_speech_mode IS NOT NULL;
