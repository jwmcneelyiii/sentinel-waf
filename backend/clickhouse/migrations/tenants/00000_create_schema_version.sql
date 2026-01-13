/* 00000_schema_version.sql
   Per-environment-schema migration head registry (single row, Alembic-style).
*/

CREATE TABLE IF NOT EXISTS schema_version
(
    id          UInt8,
    version     String,
    updated_at  DateTime64(6, 'UTC')
)
ENGINE = ReplacingMergeTree(updated_at)
ORDER BY (id);
