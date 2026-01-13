/* 00001_create_waf_raw.sql
   One waf_raw table per ClickHouse schema (which you are using as “environment schema”).
*/

CREATE TABLE IF NOT EXISTS waf_raw
(
    log_timestamp   DateTime64(6, 'UTC'),
    ingested_at     DateTime64(6, 'UTC'),

    client_ip       FixedString(16),

    http_method     String,
    host            Nullable(String),
    uri             String,
    user_agent      Nullable(String),

    rule_id         Nullable(String),
    action          String,
    country_code    Nullable(FixedString(2)),

    raw_json        String,
    event_hash      FixedString(32)
)
ENGINE = ReplacingMergeTree(ingested_at)
PARTITION BY toYYYYMM(log_timestamp)
ORDER BY (event_hash);
