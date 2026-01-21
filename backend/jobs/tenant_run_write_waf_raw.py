# tenant_run_write_waf_raw.py
#
# ClickHouse-native writer for waf_raw
#
# Minimal-change rewrite:
# - Keep existing NDJSON parsing + flattening + canonicalization
# - Replace HTTP RowBinary insert with clickhouse-driver native insert (port 9000)
# - Avoid spider refactors into other files
#
# Table shape (authoritative):
#
# CREATE TABLE <schema>.waf_raw
# (
#     log_timestamp  DateTime64(6, 'UTC'),
#     ingested_at    DateTime64(6, 'UTC'),
#     client_ip      FixedString(16),
#     http_method    String,
#     host           Nullable(String),
#     uri            String,
#     user_agent     Nullable(String),
#     rule_id        Nullable(String),
#     action         String,
#     country_code   Nullable(FixedString(2)),
#     raw_json       String,
#     event_hash     FixedString(32)
# )
# ENGINE = ReplacingMergeTree(ingested_at)
# PARTITION BY toYYYYMM(log_timestamp)
# ORDER BY event_hash

from __future__ import annotations

import json
import hashlib
import ipaddress
from datetime import datetime, timezone
from typing import Iterable, Optional, Tuple

from clickhouse_driver import Client as ClickHouseClient

from backend.lib.var import get_ch_connect_map


# =========================
# Static Variables
# =========================

CH_INSERT_BATCH_SIZE = 200
CH_NATIVE_TIMEOUT_SECS = 60


class AbortJobError(RuntimeError):
    pass


# =========================
# Event parsing helpers
# =========================

def _utc_naive_from_epoch_ms(epoch_ms: int) -> datetime:
    # Create a UTC-aware dt then strip tzinfo so it stays "UTC-naive" consistently.
    dt = datetime.fromtimestamp(epoch_ms / 1000.0, tz=timezone.utc)
    return dt.replace(tzinfo=None)


def _canonical_json_bytes(obj) -> bytes:
    s = json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return s.encode("utf-8")


def _event_hash(obj) -> bytes:
    return hashlib.sha256(_canonical_json_bytes(obj)).digest()


def _pack_ip_16(ip_str):
    """
    Return 16-byte representation for both IPv4 and IPv6.

    - IPv6: 16-byte packed
    - IPv4: IPv4-mapped IPv6 (::ffff:a.b.c.d) => 16 bytes
    """
    if not ip_str:
        return None

    try:
        ip = ipaddress.ip_address(ip_str)
    except ValueError:
        return None

    if isinstance(ip, ipaddress.IPv4Address):
        # ::ffff:0:0/96 prefix + 4-byte IPv4
        return b"\x00" * 10 + b"\xff\xff" + ip.packed

    return ip.packed  # IPv6 is already 16 bytes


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
    Return a tuple in waf_raw column order (excluding ingested_at, which we set at insert time):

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
    client_ip = _pack_ip_16(client_ip_str)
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


# =========================
# ClickHouse native writer
# =========================

def _ch_client(*, ch_connect_key: str, database: str) -> ClickHouseClient:
    ch_map = get_ch_connect_map(ch_connect_key)

    # IMPORTANT:
    # - This uses native protocol (port should be 9000 in your new regime).
    # - No HTTP port needed in this script anymore.
    return ClickHouseClient(
        host=str(ch_map["host"]),
        port=int(ch_map.get("port", 9000)),
        user=str(ch_map["user"]),
        password=str(ch_map.get("password") or ""),
        database=str(database),
        send_receive_timeout=int(CH_NATIVE_TIMEOUT_SECS),
    )


def _normalize_country_code(cc: str | None) -> str | None:
    if cc is None:
        return None

    cc = cc.strip()

    # Common sentinels for "unknown / not provided"
    if cc == "" or cc == "-" or cc.upper() in {"UNKNOWN", "N/A", "NULL"}:
        return None

    cc = cc.upper()

    # Some sources might send 3-char codes; decide if we want to map or drop.
    # For now: drop anything not ISO-3166-1 alpha-2.
    if len(cc) != 2:
        return None  # was: raise AbortJobError(...)

    # Optional: ensure A-Z only
    if not ("A" <= cc[0] <= "Z" and "A" <= cc[1] <= "Z"):
        return None

    return cc


    # Optional: ensure A-Z only
    if not ("A" <= cc[0] <= "Z" and "A" <= cc[1] <= "Z"):
        return None
    
    return cc


def write_waf_raw(*, ch_connect_key: str, ch_schema: str, lines):
    """
    NDJSON → flatten → ClickHouse waf_raw via native insert.

    Returns (attempted_rows, sent_rows)
    """
    client = _ch_client(ch_connect_key=ch_connect_key, database=ch_schema)

    # Keep this explicit and stable; matches the authoritative column order.
    insert_sql = """
INSERT INTO waf_raw
(
  log_timestamp,
  ingested_at,
  client_ip,
  http_method,
  host,
  uri,
  user_agent,
  rule_id,
  action,
  country_code,
  raw_json,
  event_hash
)
VALUES
"""

    attempted = 0
    sent = 0
    batch = []

    def flush():
        nonlocal batch, attempted, sent
        if not batch:
            return

        # clickhouse-driver will raise real exceptions here.
        client.execute(insert_sql, batch)

        attempted += len(batch)
        sent += len(batch)
        batch = []

    for row in iter_waf_raw_tuples(lines):
        (
            log_timestamp,
            client_ip,
            http_method,
            host,
            uri,
            user_agent,
            rule_id,
            action,
            country_code,
            raw_json,
            event_hash,
        ) = row

        ingested_at = datetime.now(timezone.utc)

        # DateTime64(6,'UTC'):
        # - clickhouse-driver handles aware/naive datetimes; we keep your existing convention:
        #   log_timestamp is UTC-naive (from epoch ms) and ingested_at is UTC-aware.
        # FixedString(16/32): pass bytes of exact length (already true here).
        batch.append(
            (
                log_timestamp,
                ingested_at,
                client_ip,                  # bytes len 16
                http_method,
                host,
                uri,
                user_agent,
                rule_id,
                action,
                _normalize_country_code(country_code),  # None or 'US'
                raw_json,
                event_hash,                 # bytes len 32
            )
        )

        if len(batch) >= CH_INSERT_BATCH_SIZE:
            flush()

    flush()
    return attempted, sent
