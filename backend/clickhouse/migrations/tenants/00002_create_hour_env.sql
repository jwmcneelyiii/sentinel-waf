/* 00002_create_hour_env.sql
   Hourly environment totals derived from waf_raw.
*/

CREATE TABLE IF NOT EXISTS hour_env
(
    hour_utc        DateTime('UTC'),

    -- basic traffic totals
    requests        UInt64,
    blocked         UInt64,

    -- diversity signals
    distinct_ips    UInt64,
    distinct_ip24s  UInt64,
    distinct_uas    UInt64,
    distinct_uris   UInt64
)
ENGINE = SummingMergeTree
PARTITION BY toYYYYMM(hour_utc)
ORDER BY hour_utc
SETTINGS index_granularity = 8192;

CREATE MATERIALIZED VIEW IF NOT EXISTS mv_hour_env
TO hour_env
AS
SELECT
    hour_utc,
    count() AS requests,
    sum(action = 'BLOCK') AS blocked,
    uniqExact(client_ip) AS distinct_ips,
    uniqExact(substring(client_ip, 1, 3)) AS distinct_ip24s,
    uniqExact(user_agent) AS distinct_uas,
    uniqExact(uri) AS distinct_uris
FROM waf_raw
GROUP BY hour_utc;
