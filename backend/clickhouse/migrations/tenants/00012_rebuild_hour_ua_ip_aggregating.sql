/* 00012_rebuild_hour_ua_ip_aggregating.sql */

DROP VIEW IF EXISTS mv_hour_ua_ip;
DROP TABLE IF EXISTS hour_ua_ip;

CREATE TABLE IF NOT EXISTS hour_ua_ip
(
    hour_utc               DateTime('UTC'),

    user_agent             Nullable(String),
    user_agent_key         String MATERIALIZED ifNull(user_agent, ''),

    client_ip              FixedString(16),

    requests_state         AggregateFunction(count),
    blocked_state          AggregateFunction(sum, UInt64)
)
ENGINE = AggregatingMergeTree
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
    countState() AS requests_state,
    sumState(toUInt64(action = 'BLOCK')) AS blocked_state
FROM waf_raw
GROUP BY hour_utc, user_agent, client_ip;
