/* 00006_create_hour_ua_ip.sql
   Hourly UA↔IP correlation.
*/

CREATE TABLE IF NOT EXISTS hour_ua_ip
(
    hour_utc        DateTime('UTC'),
    user_agent      Nullable(String),
    user_agent_key  String MATERIALIZED ifNull(user_agent, ''),
    client_ip       FixedString(16),

    requests        UInt64,
    blocked         UInt64
)
ENGINE = SummingMergeTree
PARTITION BY toYYYYMM(hour_utc)
ORDER BY (hour_utc, user_agent_key, client_ip)
SETTINGS index_granularity = 8192;

CREATE MATERIALIZED VIEW IF NOT EXISTS mv_hour_ua_ip
TO hour_ua_ip
AS
SELECT
    hour_utc,
    user_agent,
    client_ip,
    count() AS requests,
    sum(action = 'BLOCK') AS blocked
FROM waf_raw
GROUP BY hour_utc, user_agent, client_ip;
