/* 00013_rebuild_hour_uri_ip_aggregating.sql */

DROP VIEW IF EXISTS mv_hour_uri_ip;
DROP TABLE IF EXISTS hour_uri_ip;

CREATE TABLE IF NOT EXISTS hour_uri_ip
(
    hour_utc               DateTime('UTC'),

    host                   Nullable(String),
    host_key               String MATERIALIZED ifNull(host, ''),

    uri                    String,
    client_ip              FixedString(16),

    requests_state         AggregateFunction(count),
    blocked_state          AggregateFunction(sum, UInt64)
)
ENGINE = AggregatingMergeTree
PARTITION BY toYYYYMM(hour_utc)
ORDER BY (hour_utc, host_key, uri, client_ip)
SETTINGS index_granularity = 8192;

CREATE MATERIALIZED VIEW IF NOT EXISTS mv_hour_uri_ip
TO hour_uri_ip
AS
SELECT
    hour_utc,
    host,
    uri,
    client_ip,
    countState() AS requests_state,
    sumState(toUInt64(action = 'BLOCK')) AS blocked_state
FROM waf_raw
GROUP BY hour_utc, host, uri, client_ip;
