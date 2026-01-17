/* 00008_rebuild_hour_env_aggregating.sql
   Rebuild hour_env as AggregatingMergeTree (merge-correct distincts).
*/

DROP VIEW IF EXISTS mv_hour_env;
DROP TABLE IF EXISTS hour_env;

CREATE TABLE IF NOT EXISTS hour_env
(
    hour_utc               DateTime('UTC'),

    requests_state         AggregateFunction(count),
    blocked_state          AggregateFunction(sum, UInt64),

    distinct_ips_state     AggregateFunction(uniqExact, FixedString(16)),
    distinct_uas_state     AggregateFunction(uniqExact, Nullable(String)),
    distinct_uris_state    AggregateFunction(uniqExact, String)
)
ENGINE = AggregatingMergeTree
PARTITION BY toYYYYMM(hour_utc)
ORDER BY hour_utc
SETTINGS index_granularity = 8192;

CREATE MATERIALIZED VIEW IF NOT EXISTS mv_hour_env
TO hour_env
AS
SELECT
    hour_utc,
    countState() AS requests_state,
    sumState(toUInt64(action = 'BLOCK')) AS blocked_state,
    uniqExactState(client_ip) AS distinct_ips_state,
    uniqExactState(user_agent) AS distinct_uas_state,
    uniqExactState(uri) AS distinct_uris_state
FROM waf_raw
GROUP BY hour_utc;
