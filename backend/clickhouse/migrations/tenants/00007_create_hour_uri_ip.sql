/* 00007_create_hour_uri_ip.sql
   Hourly URI↔IP correlation.
*/

CREATE TABLE IF NOT EXISTS hour_uri_ip
(
    hour_utc        DateTime('UTC'),
    host            Nullable(String),
    host_key String MATERIALIZED ifNull(host,''),
    uri             String,
    client_ip       FixedString(16),

    requests        UInt64,
    blocked         UInt64
)
ENGINE = SummingMergeTree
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
    count() AS requests,
    sum(action = 'BLOCK') AS blocked
FROM waf_raw
GROUP BY hour_utc, host, uri, client_ip;
