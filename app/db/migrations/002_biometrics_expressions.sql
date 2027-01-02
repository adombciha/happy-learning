-- Biometrics database v2: personalized 52-d blendshape expression prototypes
-- Strictly stores pure 208-byte float32 vectors (zero photos).

CREATE TABLE expression_prototypes (
    sample_id TEXT PRIMARY KEY,
    profile_id TEXT NOT NULL,
    label TEXT NOT NULL CHECK(label IN ('FOCUSED', 'HAPPY', 'PUZZLED', 'DISCOURAGED')),
    vector_blob_208b BLOB NOT NULL CHECK(length(vector_blob_208b) = 208),
    created_at INTEGER NOT NULL
);
CREATE INDEX idx_expression_prototypes_profile_label
    ON expression_prototypes(profile_id, label);
