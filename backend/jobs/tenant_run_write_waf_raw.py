# tenant_run_write_waf_raw.py

import json
import hashlib
import ipaddress
from datetime import datetime, timezone


def _utc_naive_from_epoch_ms(epoch_ms: int) -> datetime:
    dt = datetime.fromtimestamp(epoch_ms / 1000.0, tz=timezone.utc)
    return dt.replace(tzinfo=None)  # DB stores UTC-naive DATETIME(6)


def _canonical_json_bytes(obj) -> bytes:
    s = json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return s.encode("utf-8")


def _event_hash(obj) -> bytes:
    return hashlib.sha256(_canonical_json_bytes(obj)).digest()


def _pack_ip(ip_str):
    if not ip_str:
        return None
    try:
        return ipaddress.ip_address(ip_str).packed
    except ValueError:
        return None


def _get_header(headers, name):
    if not headers:
        return None

    target = name.lower()

    if isinstance(headers, list):
        for h in headers:
            if isinstance(h, dict) and str(h.get("name", "")).lower() == target:
                v = h.get("value")
                return str(v) if v is not None else None
        return None

    if isinstance(headers, dict):
        # direct match or case-insensitive scan
        if name in headers:
            return str(headers[name])
        for k, v in headers.items():
            if str(k).lower() == target:
                return str(v)
        return None

    return None


def iter_json_events_from_lines(lines):
    """
    Yield event dicts from NDJSON lines.

    Supports:
      - line is an event dict
      - line is an envelope with "records" or "logEvents"
      - line is {"record": {...}}
      - line is a list of events
    """
    for line in lines:
        line = (line or "").strip()
        if not line:
            continue

        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            continue

        if isinstance(obj, dict):
            if isinstance(obj.get("records"), list):
                for rec in obj["records"]:
                    if isinstance(rec, dict):
                        yield rec
                continue

            if isinstance(obj.get("logEvents"), list):
                for rec in obj["logEvents"]:
                    if isinstance(rec, dict):
                        yield rec
                continue

            if isinstance(obj.get("record"), dict):
                yield obj["record"]
                continue

            yield obj
            continue

        if isinstance(obj, list):
            for rec in obj:
                if isinstance(rec, dict):
                    yield rec
            continue


def flatten_event_to_waf_raw_tuple(event):
    """
    Return a tuple in waf_raw column order:

      (log_timestamp, client_ip, http_method, host, uri, user_agent,
       rule_id, action, country_code, raw_json, event_hash)

    Return None if we can't reliably extract required fields.
    """
    ts = event.get("timestamp")
    if isinstance(ts, (int, float)):
        log_timestamp = _utc_naive_from_epoch_ms(int(ts))
    else:
        return None

    req = event.get("httpRequest") if isinstance(event.get("httpRequest"), dict) else {}

    client_ip_str = req.get("clientIp") or event.get("clientIp")
    client_ip = _pack_ip(client_ip_str)
    if client_ip is None:
        return None

    http_method = req.get("httpMethod") or event.get("httpMethod")
    if not http_method:
        return None
    http_method = str(http_method)

    uri = req.get("uri") or event.get("uri")
    if not uri:
        return None
    uri = str(uri)

    headers = req.get("headers") or event.get("headers")
    host = _get_header(headers, "host")
    user_agent = _get_header(headers, "user-agent")

    # best-effort rule/action (you may tweak once you see your exact log shape)
    rule_id = event.get("terminatingRuleId") or event.get("ruleId") or event.get("rule_id")
    rule_id = str(rule_id) if rule_id is not None else None

    action = event.get("action")
    if action is None:
        action = event.get("terminatingRuleType") or "UNKNOWN"
    action = str(action)

    country_code = req.get("country") or event.get("country")
    country_code = str(country_code) if country_code is not None else None

    raw_json_text = json.dumps(event, ensure_ascii=False, separators=(",", ":"))
    event_hash = _event_hash(event)

    return (
        log_timestamp,
        client_ip,
        http_method,
        host,
        uri,
        user_agent,
        rule_id,
        action,
        country_code,
        raw_json_text,
        event_hash,
    )


def iter_waf_raw_tuples(lines):
    for event in iter_json_events_from_lines(lines):
        row = flatten_event_to_waf_raw_tuple(event)
        if row is not None:
            yield row


INSERT_WAF_RAW_SQL = """
INSERT INTO waf_raw
  (log_timestamp, client_ip, http_method, host, uri, user_agent, rule_id, action, country_code, raw_json, event_hash)
VALUES
  (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
ON DUPLICATE KEY UPDATE id = id
""".strip()


def write_waf_raw(*, conn, lines, batch_size=2000):
    """
    Reads NDJSON lines -> flattens -> batch inserts into waf_raw.
    Returns (attempted, mysql_rowcount_sum).
    """
    cur = conn.cursor()
    batch = []
    attempted = 0
    written = 0

    def flush():
        nonlocal batch, attempted, written
        if not batch:
            return
        cur.executemany(INSERT_WAF_RAW_SQL, batch)
        attempted += len(batch)
        written += cur.rowcount
        batch = []

    for row in iter_waf_raw_tuples(lines):
        batch.append(row)
        if len(batch) >= batch_size:
            flush()

    flush()
    return attempted, written
