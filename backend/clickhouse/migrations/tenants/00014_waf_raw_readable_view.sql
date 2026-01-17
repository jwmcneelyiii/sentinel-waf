CREATE VIEW t_env.waf_raw_readable AS
WITH
    hex(client_ip) AS h,
    substring(h, 1, 24) AS prefix,
    substring(h, 25, 8) AS v4hex,
    if(
        prefix = '00000000000000000000FFFF',
        IPv4NumToString(reinterpretAsUInt32(reverse(unhex(v4hex)))),
        IPv6NumToString(client_ip)
    ) AS client_ip_text
SELECT
    log_timestamp,
    ingested_at,
    hour_utc,
    http_method,
    host,
    uri,
    user_agent,
    rule_id,
    action,
    country_code,
    raw_json,
    event_hash,
    client_ip_text AS client_ip
FROM t_env.waf_raw;
