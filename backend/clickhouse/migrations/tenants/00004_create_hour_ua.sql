/* 00004_create_hour_ua.sql
   Hourly per-User-Agent rollup.
*/

CREATE TABLE IF NOT EXISTS hour_ua
(
    hour_utc        DateTime('UTC'),
    user_agent      Nullable(String),
    user_agent_key  String MATERIALIZED ifNull(user_agent, ''),

    requests        UInt64,
    blocked         UInt64,

    distinct_ips    UInt64,
    distinct_uris   UInt64
)
ENGINE = SummingMergeTree
PARTITION BY toYYYYMM(hour_utc)
ORDER BY (hour_utc, user_agent_key)
SETTINGS index_granularity = 8192;

CREATE MATERIALIZED VIEW IF NOT EXISTS mv_hour_ua
TO hour_ua
AS
SELECT
    hour_utc,
    user_agent,
    count() AS requests,
    sum(action = 'BLOCK') AS blocked,
    uniqExact(client_ip) AS distinct_ips,
    uniqExact(uri) AS distinct_uris
FROM waf_raw
GROUP BY hour_utc, user_agent;

