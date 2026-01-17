/* 00001_create_waf_raw.sql
   One waf_raw table per ClickHouse schema (environment schema).
   Raw WAF event store with hour-aligned clustering for rollups and investigation.
*/

CREATE TABLE IF NOT EXISTS waf_raw
(
    -- Event time (from source log)
    log_timestamp   DateTime64(6, 'UTC'),

    -- Ingest time (used for ReplacingMergeTree dedupe)
    ingested_at     DateTime64(6, 'UTC'),

    -- Hour bucket (derived, UTC)
    hour_utc        DateTime('UTC') MATERIALIZED toStartOfHour(log_timestamp),

    -- Client identity
    client_ip       FixedString(16),

    -- Request fields
    http_method     String,
    host            Nullable(String),
    uri             String,
    user_agent      Nullable(String),

    -- WAF decision fields
    rule_id         Nullable(String),
    action          String,
    country_code    Nullable(FixedString(2)),

    -- Full source event
    raw_json        String,

    -- Idempotency key
    event_hash      FixedString(32)
)
ENGINE = ReplacingMergeTree(ingested_at)
PARTITION BY toYYYYMM(log_timestamp)
ORDER BY (hour_utc, client_ip, event_hash)
SETTINGS index_granularity = 8192;
