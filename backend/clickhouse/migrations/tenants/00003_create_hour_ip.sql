/* 00003_create_hour_ip.sql
   Hourly per-IP rollup.
*/

CREATE TABLE IF NOT EXISTS hour_ip
(
    hour_utc        DateTime('UTC'),
    client_ip       FixedString(16),

    requests        UInt64,
    blocked         UInt64,

    distinct_uas    UInt64,
    distinct_uris   UInt64,
    distinct_rules  UInt64
)
ENGINE = SummingMergeTree
PARTITION BY toYYYYMM(hour_utc)
ORDER BY (hour_utc, client_ip)
SETTINGS index_granularity = 8192;

CREATE MATERIALIZED VIEW IF NOT EXISTS mv_hour_ip
TO hour_ip
AS
SELECT
    hour_utc,
    client_ip,
    count() AS requests,
    sum(action = 'BLOCK') AS blocked,
    uniqExact(user_agent) AS distinct_uas,
    uniqExact(uri) AS distinct_uris,
    uniqExact(rule_id) AS distinct_rules
FROM waf_raw
GROUP BY hour_utc, client_ip;
