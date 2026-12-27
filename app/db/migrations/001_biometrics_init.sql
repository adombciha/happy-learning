-- Biometrics database initial schema (1 table; strictly excluded from backups)

CREATE TABLE face_embeddings (
    embedding_id TEXT PRIMARY KEY,
    profile_id TEXT NOT NULL,
    vector_blob_512b BLOB NOT NULL CHECK(length(vector_blob_512b) = 512),
    lighting_tag TEXT NOT NULL,
    created_at INTEGER NOT NULL
);
CREATE INDEX idx_face_embeddings_profile ON face_embeddings(profile_id);
