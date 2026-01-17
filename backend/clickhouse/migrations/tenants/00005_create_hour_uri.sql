/* 00005_create_hour_uri.sql
   Hourly per-URI rollup (host + uri).
*/

CREATE TABLE IF NOT EXISTS hour_uri
(
    hour_utc        DateTime('UTC'),

    host            Nullable(String),
    host_key        String MATERIALIZED ifNull(host, ''),

    uri             String,

    requests        UInt64,
    blocked         UInt64,

    distinct_ips    UInt64,
    distinct_uas    UInt64
)
ENGINE = SummingMergeTree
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
    count() AS requests,
    sum(action = 'BLOCK') AS blocked,
    uniqExact(client_ip) AS distinct_ips,
    uniqExact(user_agent) AS distinct_uas
FROM waf_raw
GROUP BY hour_utc, host, uri;
