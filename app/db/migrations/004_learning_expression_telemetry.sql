-- Expand telemetry_events.event_type CHECK constraint for expression_reaction
-- Rebuilds telemetry_events in place (no other tables reference telemetry_events).
-- Runs inside BEGIN IMMEDIATE managed by app/db/connection.py:run_migrations().

CREATE TABLE telemetry_events_v4 (
    event_uuid TEXT PRIMARY KEY,
    ts_ms INTEGER NOT NULL,
    profile_id TEXT NULL REFERENCES profiles(profile_id),
    device_id TEXT NOT NULL,
    session_id TEXT NULL,
    content_version TEXT NOT NULL,
    stage_id TEXT NULL,
    slot_id TEXT NULL,
    variant_id TEXT NULL,
    event_type TEXT NOT NULL CHECK(event_type IN ('face_scan_audit','attempt_lock1','attempt_lock2','rapid_tap_burst','position_bias','attention_summary','client_health','puzzle_step_violation','puzzle_rule_check','puzzle_loop_rescue','expression_reaction')),
    payload_json TEXT NOT NULL
);

INSERT INTO telemetry_events_v4 (
    event_uuid, ts_ms, profile_id, device_id, session_id,
    content_version, stage_id, slot_id, variant_id,
    event_type, payload_json
)
SELECT
    event_uuid, ts_ms, profile_id, device_id, session_id,
    content_version, stage_id, slot_id, variant_id,
    event_type, payload_json
FROM telemetry_events;

DROP TABLE telemetry_events;

ALTER TABLE telemetry_events_v4 RENAME TO telemetry_events;

CREATE INDEX idx_telemetry_profile_ts ON telemetry_events(profile_id, ts_ms);
CREATE INDEX idx_telemetry_type_ts ON telemetry_events(event_type, ts_ms);
