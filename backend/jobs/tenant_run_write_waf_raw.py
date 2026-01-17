# tenant_run_write_waf_raw.py
#
# ClickHouse-native writer for waf_raw
# Uses RowBinary for FixedString + DateTime64 correctness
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


import json
import hashlib
import ipaddress
import struct
from datetime import datetime, timezone
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from urllib.error import HTTPError

from backend.lib.var import get_ch_connect_map


# =========================
# Static Variables
# =========================

CH_INSERT_BATCH_SIZE = 200
CH_HTTP_TIMEOUT_SECS = 60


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
# ClickHouse RowBinary writer
# =========================

def _dt64_to_ch(dt: datetime) -> bytes:
    """
    Encode DateTime64(6, 'UTC') as RowBinary: Int64 microseconds since epoch.

    IMPORTANT:
      - Naive datetimes are treated as UTC (not local time).
    """
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    else:
        dt = dt.astimezone(timezone.utc)

    micros = int(dt.timestamp() * 1_000_000)
    return struct.pack("<q", micros)


def _uvarint(n: int) -> bytes:
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        if n:
            out.append(b | 0x80)
        else:
            out.append(b)
            break
    return bytes(out)


def _string(val: str) -> bytes:
    data = val.encode("utf-8")
    return _uvarint(len(data)) + data


def _nullable_string(val: str | None) -> bytes:
    if val is None:
        return b"\x01"
    data = val.encode("utf-8")
    return b"\x00" + _uvarint(len(data)) + data


def _fixed(val: bytes, size: int) -> bytes:
    if len(val) != size:
        raise AbortJobError(f"FixedString({size}) expects {size} bytes, got {len(val)}")
    return val


def _rowbinary_row(
    *,
    log_timestamp: datetime,
    ingested_at: datetime,
    client_ip: bytes,
    http_method: str,
    host: str | None,
    uri: str,
    user_agent: str | None,
    rule_id: str | None,
    action: str,
    country_code: str | None,
    raw_json: str,
    event_hash: bytes,
) -> bytes:
    buf = bytearray()

    # Column order MUST match table order.
    buf += _dt64_to_ch(log_timestamp)     # log_timestamp
    buf += _dt64_to_ch(ingested_at)       # ingested_at
    buf += _fixed(client_ip, 16)          # client_ip
    buf += _string(http_method)           # http_method
    buf += _nullable_string(host)         # host
    buf += _string(uri)                   # uri
    buf += _nullable_string(user_agent)   # user_agent
    buf += _nullable_string(rule_id)      # rule_id
    buf += _string(action)                # action

    # country_code Nullable(FixedString(2))
    if country_code is None:
        buf += b"\x01"
    else:
        cc = country_code.strip().upper()
        if len(cc) != 2:
            raise AbortJobError(f"country_code must be 2 chars, got {country_code!r}")
        buf += b"\x00" + cc.encode("ascii")

    buf += _string(raw_json)              # raw_json
    buf += _fixed(event_hash, 32)         # event_hash

    return bytes(buf)


def _ch_http_insert(*, host, port, user, password, database, query: str, payload: bytes):
    """
    POST RowBinary data to ClickHouse HTTP interface with an explicit query.
    """
    params = {
        "database": database,
        "user": user,
        "query": query,
    }
    if password:
        params["password"] = password

    url = f"http://{host}:{port}/?{urlencode(params)}"
    req = Request(url=url, data=payload, method="POST")
    req.add_header("Content-Type", "application/octet-stream")

    try:
        with urlopen(req, timeout=CH_HTTP_TIMEOUT_SECS) as resp:
            resp.read()
    except HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")
        raise AbortJobError(f"ClickHouse insert failed {e.code}: {body}") from e


# =========================
# Public entrypoint
# =========================

def write_waf_raw(*, ch_connect_key: str, ch_schema: str, lines):
    """
    NDJSON → flatten → ClickHouse waf_raw via RowBinary.

    Returns (attempted_rows, sent_rows)
    """
    ch_map = get_ch_connect_map()
    if ch_connect_key not in ch_map:
        raise AbortJobError(f"Unknown ch_connect_key={ch_connect_key!r}")

    ch_vars = ch_map[ch_connect_key]
    insert_query = "INSERT INTO waf_raw FORMAT RowBinary"

    attempted = 0
    sent = 0
    batch = []

    def flush():
        nonlocal batch, attempted, sent
        if not batch:
            return

        payload = b"".join(batch)

        _ch_http_insert(
            host=ch_vars["host"],
            port=ch_vars["port"],
            user=ch_vars["user"],
            password=ch_vars["password"],
            database=ch_schema,
            query=insert_query,
            payload=payload,
        )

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

        # Use a single ingested_at for all rows in this batch iteration for consistency.
        ingested_at = datetime.now(timezone.utc)

        rb = _rowbinary_row(
            log_timestamp=log_timestamp,   # UTC-naive from epoch_ms (treated as UTC in encoder)
            ingested_at=ingested_at,
            client_ip=client_ip,           # always 16 bytes now
            http_method=http_method,
            host=host,
            uri=uri,
            user_agent=user_agent,
            rule_id=rule_id,
            action=action,
            country_code=country_code,
            raw_json=raw_json,
            event_hash=event_hash,         # 32 bytes SHA256 digest
        )

        batch.append(rb)

        if len(batch) >= CH_INSERT_BATCH_SIZE:
            flush()

    flush()
    return attempted, sent
