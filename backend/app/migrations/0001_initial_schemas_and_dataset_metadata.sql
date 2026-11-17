CREATE SCHEMA IF NOT EXISTS raw;
CREATE SCHEMA IF NOT EXISTS staging;
CREATE SCHEMA IF NOT EXISTS analytics;
CREATE SCHEMA IF NOT EXISTS metadata;

CREATE TABLE IF NOT EXISTS metadata.uploaded_datasets (
    dataset_id TEXT PRIMARY KEY,
    filename TEXT NOT NULL,
    file_type TEXT NOT NULL,
    file_size_bytes BIGINT NOT NULL,
    sha256 TEXT NOT NULL,
    row_count BIGINT,
    column_count INTEGER,
    duplicate_rows BIGINT,
    missing_values BIGINT,
    completeness_percentage NUMERIC,
    semantic_mapping JSONB NOT NULL,
    raw_path TEXT NOT NULL,
    parquet_path TEXT NOT NULL,
    processing_status TEXT NOT NULL,
    uploaded_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);
