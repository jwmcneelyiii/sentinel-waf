/* 00010_rebuild_hour_ua_aggregating.sql */

DROP VIEW IF EXISTS mv_hour_ua;
DROP TABLE IF EXISTS hour_ua;

CREATE TABLE IF NOT EXISTS hour_ua
(
    hour_utc               DateTime('UTC'),

    user_agent             Nullable(String),
    user_agent_key         String MATERIALIZED ifNull(user_agent, ''),

    requests_state         AggregateFunction(count),
    blocked_state          AggregateFunction(sum, UInt64),

    distinct_ips_state     AggregateFunction(uniqExact, FixedString(16)),
    distinct_uris_state    AggregateFunction(uniqExact, String)
)
ENGINE = AggregatingMergeTree
PARTITION BY toYYYYMM(hour_utc)
ORDER BY (hour_utc, user_agent_key)
SETTINGS index_granularity = 8192;

CREATE MATERIALIZED VIEW IF NOT EXISTS mv_hour_ua
TO hour_ua
AS
SELECT
    hour_utc,
    user_agent,
    countState() AS requests_state,
    sumState(toUInt64(action = 'BLOCK')) AS blocked_state,
    uniqExactState(client_ip) AS distinct_ips_state,
    uniqExactState(uri) AS distinct_uris_state
FROM waf_raw
GROUP BY hour_utc, user_agent;
