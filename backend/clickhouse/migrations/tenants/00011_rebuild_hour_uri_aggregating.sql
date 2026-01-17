/* 00011_rebuild_hour_uri_aggregating.sql */

DROP VIEW IF EXISTS mv_hour_uri;
DROP TABLE IF EXISTS hour_uri;

CREATE TABLE IF NOT EXISTS hour_uri
(
    hour_utc               DateTime('UTC'),

    host                   Nullable(String),
    host_key               String MATERIALIZED ifNull(host, ''),

    uri                    String,

    requests_state         AggregateFunction(count),
    blocked_state          AggregateFunction(sum, UInt64),

    distinct_ips_state     AggregateFunction(uniqExact, FixedString(16)),
    distinct_uas_state     AggregateFunction(uniqExact, Nullable(String))
)
ENGINE = AggregatingMergeTree
PARTITION BY toYYYYMM(hour_utc)
ORDER BY (hour_utc, host_key, uri)
SETTINGS index_granularity = 8192;

CREATE MATERIALIZED VIEW IF NOT EXISTS mv_hour_uri
TO hour_uri
AS
SELECT
    hour_utc,
    host,
    uri,
    countState() AS requests_state,
    sumState(toUInt64(action = 'BLOCK')) AS blocked_state,
    uniqExactState(client_ip) AS distinct_ips_state,
    uniqExactState(user_agent) AS distinct_uas_state
FROM waf_raw
GROUP BY hour_utc, host, uri;
