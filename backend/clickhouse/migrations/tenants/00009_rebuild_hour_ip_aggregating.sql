/* 00009_rebuild_hour_ip_aggregating.sql */

DROP VIEW IF EXISTS mv_hour_ip;
DROP TABLE IF EXISTS hour_ip;

CREATE TABLE IF NOT EXISTS hour_ip
(
    hour_utc               DateTime('UTC'),
    client_ip              FixedString(16),

    requests_state         AggregateFunction(count),
    blocked_state          AggregateFunction(sum, UInt64),

    distinct_uas_state     AggregateFunction(uniqExact, Nullable(String)),
    distinct_uris_state    AggregateFunction(uniqExact, String),
    distinct_rules_state   AggregateFunction(uniqExact, Nullable(String))
)
ENGINE = AggregatingMergeTree
PARTITION BY toYYYYMM(hour_utc)
ORDER BY (hour_utc, client_ip)
SETTINGS index_granularity = 8192;

CREATE MATERIALIZED VIEW IF NOT EXISTS mv_hour_ip
TO hour_ip
AS
SELECT
    hour_utc,
    client_ip,
    countState() AS requests_state,
    sumState(toUInt64(action = 'BLOCK')) AS blocked_state,
    uniqExactState(user_agent) AS distinct_uas_state,
    uniqExactState(uri) AS distinct_uris_state,
    uniqExactState(rule_id) AS distinct_rules_state
FROM waf_raw
GROUP BY hour_utc, client_ip;
