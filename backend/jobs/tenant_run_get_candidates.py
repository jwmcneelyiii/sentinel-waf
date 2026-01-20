"""
tenant_run_get_candidates.py

Milestone 1 helper:
- Discover bounded candidates (Top N per type) from ClickHouse rollups ONLY.
- Enrich only kept candidates with history stats (p50/p95/min/max/peak_hour).
- Consult MySQL recommendation ledger to decide create|update|exclude.
- Build a strict, bounded JSON document for human review.

Hard rules (see conventions doc):
- No logging configuration here; runner owns logging.
- Helpers MUST NOT catch broad exceptions.
- AI inputs must come ONLY from rollups: hour_ip/hour_ua/hour_uri (+ optional *_ip join rollups for later followups).
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from clickhouse_driver import Client as ClickHouseClient

from backend.lib.var import get_ch_settings, get_tenant_run_inputs, get_ch_connect_map


# -------------------------
# Small value objects
# -------------------------

@dataclass(frozen=True)
class TimeWindows:
    discovery_start_utc: datetime
    discovery_end_utc: datetime
    history_start_utc: datetime
    history_end_utc: datetime  # typically == discovery_end_utc


@dataclass(frozen=True)
class CandidateKey:
    target_type: str
    target_value: str  # canonical string form


# -------------------------
# Time helpers
# -------------------------

def _floor_to_hour_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        raise ValueError("dt must be timezone-aware UTC")
    dt_utc = dt.astimezone(timezone.utc)
    return dt_utc.replace(minute=0, second=0, microsecond=0)


def compute_windows(*, now_utc: datetime, discovery_hours: int, history_hours: int) -> TimeWindows:
    if now_utc.tzinfo is None:
        raise ValueError("now_utc must be timezone-aware UTC")
    end_hour = _floor_to_hour_utc(now_utc)
    start_hour = end_hour - timedelta(hours=discovery_hours)
    history_start = end_hour - timedelta(hours=history_hours)
    return TimeWindows(
        discovery_start_utc=start_hour,
        discovery_end_utc=end_hour,
        history_start_utc=history_start,
        history_end_utc=end_hour,
    )


def _fmt_ch_dt(dt: datetime) -> str:
    # ClickHouse parses "YYYY-MM-DD HH:MM:SS" safely for DateTime('UTC')
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


# -------------------------
# ClickHouse native SELECT helper
# -------------------------

def ch_quote(value: str) -> str:
    return "'" + value.replace("'", "\\'") + "'"

def _ch_native_client(*, ch: Mapping[str, Any]) -> ClickHouseClient:
    """
    Native protocol client (clickhouse-driver).
    ch keys: host, port, user, password, database
    """
    return ClickHouseClient(
        host=str(ch["host"]),
        port=int(ch.get("port", 9000)),  # this is now native port
        user=str(ch["user"]),
        password=str(ch.get("password") or ""),
        database=str(ch["database"]),
        send_receive_timeout=int(ch.get("timeout_secs", 60)),
    )


def _ch_select_rows(*, ch: Mapping[str, Any], sql: str) -> List[Tuple]:
    """
    Execute a SELECT and return native Python rows (tuples).
    """
    client = _ch_native_client(ch=ch)
    return list(client.execute(sql))


# -------------------------
# Canonicalization helpers
# -------------------------

def canonicalize_ip_hex(ip_hex: str) -> str:
    v = (ip_hex or "").strip().lower()
    if len(v) != 32:
        raise ValueError(f"ip_hex must be 32 hex chars (FixedString(16) hex), got {ip_hex!r}")
    return v


def canonicalize_ua_key(ua_key: str) -> str:
    v = (ua_key or "").strip()
    if not v:
        raise ValueError("ua_key is empty")
    return v


def canonicalize_uri_key(host_key: str, uri: str) -> str:
    hk = (host_key or "").strip()
    u = (uri or "").strip()
    if not hk:
        raise ValueError("host_key is empty")
    if not u:
        raise ValueError("uri is empty")
    return f"{hk} {u}"


# -------------------------
# Discovery queries (rollups only)
# -------------------------

def discover_top_ips(*, ch: Mapping[str, Any], windows: TimeWindows, limit_n: int, timeout_secs: int) -> List[Dict[str, Any]]:
    """
    Returns list of dicts:
      { ip_hex, requests, blocked, distinct_uas, distinct_uris, distinct_rules }
    """
    _ = timeout_secs  # preserved signature; native timeout is on client

    sql = f"""
SELECT
    lower(hex(client_ip)) AS ip_hex,
    countMerge(requests_state) AS requests,
    sumMerge(blocked_state) AS blocked,
    uniqExactMerge(distinct_uas_state) AS distinct_uas,
    uniqExactMerge(distinct_uris_state) AS distinct_uris,
    uniqExactMerge(distinct_rules_state) AS distinct_rules
FROM hour_ip
WHERE hour_utc >= toDateTime('{_fmt_ch_dt(windows.discovery_start_utc)}', 'UTC')
  AND hour_utc <  toDateTime('{_fmt_ch_dt(windows.discovery_end_utc)}', 'UTC')
GROUP BY ip_hex
ORDER BY requests DESC
LIMIT {int(limit_n)}
"""
    rows = _ch_select_rows(ch=ch, sql=sql)
    out: List[Dict[str, Any]] = []
    for (ip_hex, requests, blocked, distinct_uas, distinct_uris, distinct_rules) in rows:
        out.append(
            {
                "ip_hex": str(ip_hex),
                "requests": int(requests),
                "blocked": int(blocked),
                "distinct_uas": int(distinct_uas),
                "distinct_uris": int(distinct_uris),
                "distinct_rules": int(distinct_rules),
            }
        )
    return out


def discover_top_uas(*, ch: Mapping[str, Any], windows: TimeWindows, limit_n: int, timeout_secs: int) -> List[Dict[str, Any]]:
    """
    Returns list of dicts:
      { ua_key, requests, blocked, distinct_ips, distinct_uris, distinct_rules }
    """
    _ = timeout_secs

    sql = f"""
SELECT
  user_agent_key AS ua_key,
  countMerge(requests_state) AS requests,
  sumMerge(blocked_state) AS blocked,
  uniqExactMerge(distinct_ips_state) AS distinct_ips,
  uniqExactMerge(distinct_uris_state) AS distinct_uris
FROM hour_ua
WHERE hour_utc >= toDateTime('{_fmt_ch_dt(windows.discovery_start_utc)}', 'UTC')
  AND hour_utc <  toDateTime('{_fmt_ch_dt(windows.discovery_end_utc)}', 'UTC')
  AND user_agent_key != ''
GROUP BY ua_key
ORDER BY requests DESC
LIMIT {int(limit_n)}
"""
    rows = _ch_select_rows(ch=ch, sql=sql)
    out: List[Dict[str, Any]] = []
    for (ua_key, requests, blocked, distinct_ips, distinct_uris) in rows:
        out.append(
            {
                "ua_key": str(ua_key),
                "requests": int(requests),
                "blocked": int(blocked),
                "distinct_ips": int(distinct_ips),
                "distinct_uris": int(distinct_uris),
                # "distinct_rules": int(distinct_rules),
            }
        )
    return out


def discover_top_uris(*, ch: Mapping[str, Any], windows: TimeWindows, limit_n: int, timeout_secs: int) -> List[Dict[str, Any]]:
    """
    Returns list of dicts:
      { host_key, uri, requests, blocked, distinct_ips, distinct_uas, distinct_rules }
    """
    _ = timeout_secs

    sql = f"""
SELECT
  host_key,
  uri,
  countMerge(requests_state) AS requests,
  sumMerge(blocked_state) AS blocked,
  uniqExactMerge(distinct_ips_state) AS distinct_ips,
  uniqExactMerge(distinct_uas_state) AS distinct_uas
FROM hour_uri
WHERE hour_utc >= toDateTime('{_fmt_ch_dt(windows.discovery_start_utc)}', 'UTC')
  AND hour_utc <  toDateTime('{_fmt_ch_dt(windows.discovery_end_utc)}', 'UTC')
GROUP BY host_key, uri
ORDER BY requests DESC
LIMIT {int(limit_n)}
"""
    rows = _ch_select_rows(ch=ch, sql=sql)
    out: List[Dict[str, Any]] = []
    for (host_key, uri, requests, blocked, distinct_ips, distinct_uas) in rows:
        out.append(
            {
                "host_key": str(host_key),
                "uri": str(uri),
                "requests": int(requests),
                "blocked": int(blocked),
                "distinct_ips": int(distinct_ips),
                "distinct_uas": int(distinct_uas),
                # "distinct_rules": int(distinct_rules),
            }
        )
    return out


# -------------------------
# History enrichment SQL builders
# -------------------------

def _history_stats_sql_ip(ip_hex_values: Sequence[str], windows: TimeWindows, ch_database: str) -> str:
    if not ip_hex_values:
        return "SELECT '' AS ip_hex, 0, 0, 0, 0, 0, 0 WHERE 1=0"

    in_list = ", ".join([f"unhex('{canonicalize_ip_hex(v)}')" for v in ip_hex_values])

    return f"""
WITH per_hour AS (
  SELECT
    lower(hex(client_ip)) AS ip_hex,
    hour_utc,
    finalizeAggregation(requests_state) AS requests
  FROM {ch_database}.hour_ip
  WHERE hour_utc >= toDateTime('{_fmt_ch_dt(windows.history_start_utc)}', 'UTC')
    AND hour_utc <  toDateTime('{_fmt_ch_dt(windows.history_end_utc)}', 'UTC')
    AND client_ip IN ({in_list})
)
SELECT
  ip_hex,
  min(hour_utc) AS min_hour_utc,
  max(hour_utc) AS max_hour_utc,
  quantileExact(0.50)(requests) AS p50_requests_per_hour,
  quantileExact(0.95)(requests) AS p95_requests_per_hour,
  argMax(hour_utc, requests) AS peak_hour_utc,
  max(requests) AS peak_requests_per_hour
FROM per_hour
GROUP BY ip_hex
"""


def _history_stats_sql_ua(ua_keys: Sequence[str], windows: TimeWindows, ch_database: str) -> str:
    if not ua_keys:
        return "SELECT '' AS ua_key, 0, 0, 0, 0, 0, 0 WHERE 1=0"

    # Safe string quoting for ClickHouse.
    in_list = ", ".join([ch_quote(canonicalize_ua_key(v)) for v in ua_keys])


    return f"""
WITH per_hour AS (
  SELECT
    user_agent_key AS ua_key,
    hour_utc,
    finalizeAggregation(requests_state) AS requests
  FROM {ch_database}.hour_ua
  WHERE hour_utc >= toDateTime('{_fmt_ch_dt(windows.history_start_utc)}', 'UTC')
    AND hour_utc <  toDateTime('{_fmt_ch_dt(windows.history_end_utc)}', 'UTC')
    AND user_agent_key IN ({in_list})
)
SELECT
  ua_key,
  min(hour_utc) AS min_hour_utc,
  max(hour_utc) AS max_hour_utc,
  quantileExact(0.50)(requests) AS p50_requests_per_hour,
  quantileExact(0.95)(requests) AS p95_requests_per_hour,
  argMax(hour_utc, requests) AS peak_hour_utc,
  max(requests) AS peak_requests_per_hour
FROM per_hour
GROUP BY ua_key
"""


def _history_stats_sql_uri(uri_pairs: Sequence[Tuple[str, str]], windows: TimeWindows, ch_database: str) -> str:
    if not uri_pairs:
        return "SELECT '' AS host_key, '' AS uri, 0, 0, 0, 0, 0, 0 WHERE 1=0"

    # Build tuple IN list: ('host','/path')
    vals = []
    for (hk, u) in uri_pairs:
        hk2 = (hk or "").replace("'", "\\'")
        u2 = (u or "").replace("'", "\\'")
        vals.append(f"('{hk2}','{u2}')")
    in_list = ", ".join(vals)

    return f"""
WITH per_hour AS (
  SELECT
    host_key,
    uri,
    hour_utc,
    finalizeAggregation(requests_state) AS requests
  FROM {ch_database}.hour_uri
  WHERE hour_utc >= toDateTime('{_fmt_ch_dt(windows.history_start_utc)}', 'UTC')
    AND hour_utc <  toDateTime('{_fmt_ch_dt(windows.history_end_utc)}', 'UTC')
    AND (host_key, uri) IN ({in_list})
)
SELECT
  host_key,
  uri,
  min(hour_utc) AS min_hour_utc,
  max(hour_utc) AS max_hour_utc,
  quantileExact(0.50)(requests) AS p50_requests_per_hour,
  quantileExact(0.95)(requests) AS p95_requests_per_hour,
  argMax(hour_utc, requests) AS peak_hour_utc,
  max(requests) AS peak_requests_per_hour
FROM per_hour
GROUP BY host_key, uri
"""


def fetch_history_stats(
    *,
    ch: Mapping[str, Any],
    windows: TimeWindows,
    ip_hexes: Sequence[str],
    ua_keys: Sequence[str],
    uri_pairs: Sequence[Tuple[str, str]],
    timeout_secs: int,
) -> Dict[str, Dict[str, Any]]:
    """
    Returns stats keyed by canonical target_value (ip_hex / ua_key / "host uri"):

    Each value:
      {
        min_hour_utc, max_hour_utc,
        p50_requests_per_hour, p95_requests_per_hour,
        peak_hour_utc, peak_requests_per_hour
      }
    """
    _ = timeout_secs

    stats: Dict[str, Dict[str, Any]] = {}

    # IP
    sql_ip = _history_stats_sql_ip(ip_hexes, windows, ch["database"])
    rows_ip = _ch_select_rows(ch=ch, sql=sql_ip)
    for (ip_hex, min_hour, max_hour, p50, p95, peak_hour, peak_requests) in rows_ip:
        k = canonicalize_ip_hex(str(ip_hex))
        stats[k] = {
            "min_hour_utc": str(min_hour),
            "max_hour_utc": str(max_hour),
            "p50_requests_per_hour": int(p50),
            "p95_requests_per_hour": int(p95),
            "peak_hour_utc": str(peak_hour),
            "peak_requests_per_hour": int(peak_requests),
        }

    # UA
    sql_ua = _history_stats_sql_ua(ua_keys, windows, ch["database"])
    rows_ua = _ch_select_rows(ch=ch, sql=sql_ua)
    for (ua_key, min_hour, max_hour, p50, p95, peak_hour, peak_requests) in rows_ua:
        k = canonicalize_ua_key(str(ua_key))
        stats[k] = {
            "min_hour_utc": str(min_hour),
            "max_hour_utc": str(max_hour),
            "p50_requests_per_hour": int(p50),
            "p95_requests_per_hour": int(p95),
            "peak_hour_utc": str(peak_hour),
            "peak_requests_per_hour": int(peak_requests),
        }

    # URI
    sql_uri = _history_stats_sql_uri(uri_pairs, windows, ch["database"])
    rows_uri = _ch_select_rows(ch=ch, sql=sql_uri)
    for (host_key, uri, min_hour, max_hour, p50, p95, peak_hour, peak_requests) in rows_uri:
        k = canonicalize_uri_key(str(host_key), str(uri))
        stats[k] = {
            "min_hour_utc": str(min_hour),
            "max_hour_utc": str(max_hour),
            "p50_requests_per_hour": int(p50),
            "p95_requests_per_hour": int(p95),
            "peak_hour_utc": str(peak_hour),
            "peak_requests_per_hour": int(peak_requests),
        }

    return stats


# -------------------------
# Ledger + operations
# -------------------------

def _dedupe_key(key: CandidateKey) -> str:
    return f"{key.target_type}|{key.target_value}"


def load_ledger_existing(*, mysql_conn, target_keys: Sequence[CandidateKey]) -> Dict[str, Dict[str, Any]]:
    """
    Read-only helper. Expects a MySQL connection/adapter passed in from tenant_run.py.

    NOTE: This is intentionally conservative:
    - uses only fields that already exist in your current file's SQL.
    """
    if not target_keys:
        return {}

    # Build IN list of dedupe keys
    dedupe_keys = [_dedupe_key(k) for k in target_keys]

    # The original file already had some query here; keep the same approach:
    placeholders = ", ".join(["%s"] * len(dedupe_keys))
    sql = f"""
SELECT
  target_type,
  target_value,
  status,
  updated_at
FROM waf_recommendations
WHERE CONCAT(target_type, '|', target_value) IN ({placeholders})
"""

    cur = mysql_conn.cursor()
    cur.execute(sql, dedupe_keys)
    rows = cur.fetchall()

    out: Dict[str, Dict[str, Any]] = {}
    for (target_type, target_value, status, updated_at) in rows:
        k = f"{str(target_type)}|{str(target_value)}"
        out[k] = {
            "target_type": str(target_type),
            "target_value": str(target_value),
            "status": str(status) if status is not None else None,
            "updated_at": updated_at,
        }
    return out


def decide_operations(
    *,
    target_keys: Sequence[CandidateKey],
    ledger_rows_by_key: Mapping[str, Mapping[str, Any]],
    exclude_statuses: Tuple[str, ...],
    rejected_statuses: Tuple[str, ...],
    rejected_cooldown_days: int,
    now_utc: datetime,
) -> Dict[str, str]:
    """
    Decide create|update|exclude per dedupe_key.
    """
    ops: Dict[str, str] = {}

    for k in target_keys:
        dk = _dedupe_key(k)
        existing = ledger_rows_by_key.get(dk)

        if not existing:
            ops[dk] = "create"
            continue

        status = str(existing.get("status") or "").strip().lower()
        updated_at = existing.get("updated_at")

        if status in {s.lower() for s in exclude_statuses}:
            ops[dk] = "exclude"
            continue

        if status in {s.lower() for s in rejected_statuses}:
            # cooldown
            if updated_at is not None and rejected_cooldown_days > 0:
                # updated_at is assumed UTC from DB (per your conventions)
                delta = now_utc - updated_at.replace(tzinfo=timezone.utc)
                if delta < timedelta(days=rejected_cooldown_days):
                    ops[dk] = "exclude"
                    continue
            ops[dk] = "update"
            continue

        ops[dk] = "update"

    return ops


# -------------------------
# Submission builder
# -------------------------

def build_candidates_submission(
    *,
    ctx: Mapping[str, Any],
    windows: TimeWindows,
    top_ip_rows: Sequence[Mapping[str, Any]],
    top_ua_rows: Sequence[Mapping[str, Any]],
    top_uri_rows: Sequence[Mapping[str, Any]],
    history_stats_by_target_value: Mapping[str, Mapping[str, Any]],
    ops_by_dedupe_key: Mapping[str, str],
    max_per_type: int,
    environment: Mapping[str, Any],
) -> Dict[str, Any]:
    """
    Build strict bounded JSON document.

    NOTE: This preserves the existing submission shape from your file.
    """

    def _with_stats(target_value: str) -> Dict[str, Any]:
        return dict(history_stats_by_target_value.get(target_value, {}))

    ip_items: List[Dict[str, Any]] = []
    for r in top_ip_rows:
        ip_hex = canonicalize_ip_hex(str(r["ip_hex"]))
        dk = f"ip|{ip_hex}"
        ip_items.append(
            {
                "target_type": "ip",
                "target_value": ip_hex,
                "dedupe_key": dk,
                "op": ops_by_dedupe_key.get(dk, "create"),
                "discovery": dict(r),
                "history": _with_stats(ip_hex),
            }
        )

    ua_items: List[Dict[str, Any]] = []
    for r in top_ua_rows:
        ua_key = canonicalize_ua_key(str(r["ua_key"]))
        dk = f"ua|{ua_key}"
        ua_items.append(
            {
                "target_type": "ua",
                "target_value": ua_key,
                "dedupe_key": dk,
                "op": ops_by_dedupe_key.get(dk, "create"),
                "discovery": dict(r),
                "history": _with_stats(ua_key),
            }
        )

    uri_items: List[Dict[str, Any]] = []
    for r in top_uri_rows:
        hk = str(r["host_key"])
        u = str(r["uri"])
        uri_key = canonicalize_uri_key(hk, u)
        dk = f"uri|{uri_key}"
        uri_items.append(
            {
                "target_type": "uri",
                "target_value": uri_key,
                "dedupe_key": dk,
                "op": ops_by_dedupe_key.get(dk, "create"),
                "discovery": dict(r),
                "history": _with_stats(uri_key),
            }
        )

    # Bounded slices
    ip_items = ip_items[: int(max_per_type)]
    ua_items = ua_items[: int(max_per_type)]
    uri_items = uri_items[: int(max_per_type)]

    submission = {
        "meta": {
            "generated_at_utc": datetime.now(timezone.utc).isoformat(),
            "pipe": str(ctx.get("pipe")),
            "env_id": environment.get("id"),
            "env_slug": environment.get("slug"),
            "ch_schema": environment.get("ch_schema"),
            "windows": {
                "discovery": {
                    "start_hour_utc": windows.discovery_start_utc.isoformat(),
                    "end_hour_utc": windows.discovery_end_utc.isoformat(),
                    "hours": int((windows.discovery_end_utc - windows.discovery_start_utc).total_seconds() // 3600),
                },
                "history": {
                    "start_hour_utc": windows.history_start_utc.isoformat(),
                    "end_hour_utc": windows.history_end_utc.isoformat(),
                    "hours": int((windows.history_end_utc - windows.history_start_utc).total_seconds() // 3600),
                },
            },
        },
        "limits": {
            "max_per_type": int(max_per_type),
            "max_total": int(max_per_type) * 3,
        },
        "candidates": {
            "ip": ip_items,
            "ua": ua_items,
            "uri": uri_items,
        },
        "notes": {
            "ai_input_sources": ["hour_ip", "hour_ua", "hour_uri"],
            "raw_forbidden": ["waf_raw", "waf_raw_readable"],
            "ledger_dedupe_key": "target_type|target_value",
        },
    }
    return submission


# -------------------------
# Public helpers / exports (DO NOT RENAME)
# -------------------------

def write_submission_json(*, submission: Mapping[str, Any], output_path: str) -> None:
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(submission, f, indent=2, sort_keys=True)
        f.write("\n")


def generate_candidates_submission(
    *,
    ctx: Mapping[str, Any],
    mysql_conn,
    environment: Mapping[str, Any],
) -> Dict[str, Any]:
    """
    The job calls this, then writes JSON to disk.

    Rules:
    - ctx is identity/logging only; operational routing comes from environment and var.py.
    - Settings come from get_ch_settings(environment['ch_connect_key']).
    - ClickHouse connection comes from get_ch_connect_map(environment["ch_connect_key"]).
    - ClickHouse database/schema comes from environment["ch_schema"].
    """

    inputs = get_tenant_run_inputs()
    pipe = str(inputs["pipe"] or "").strip()  # dev|stg|prd
    if not pipe:
        raise ValueError("tenant_run_inputs.pipe is required")

    settings = get_ch_settings(environment['ch_connect_key'])

    top_n = int(settings["top_n_per_type"])
    discovery_hours = int(settings["discovery_hours"])
    history_hours = int(settings["history_hours"])
    exclude_statuses = tuple(settings["exclude_statuses"])
    rejected_statuses = tuple(settings["rejected_statuses"])
    rejected_cooldown_days = int(settings["rejected_cooldown_days"])
    ch_http_timeout_secs = int(settings.get("ch_http_timeout_secs", 60))  # kept for signature compatibility

    now_utc = datetime.now(timezone.utc)
    windows = compute_windows(
        now_utc=now_utc,
        discovery_hours=discovery_hours,
        history_hours=history_hours,
    )

    ch_conn = get_ch_connect_map(environment["ch_connect_key"])
    ch_cfg = {
        "host": ch_conn["host"],
        "port": ch_conn.get("port", 9000),
        "user": ch_conn["user"],
        "password": ch_conn.get("password", ""),
        "database": environment["ch_schema"],
        "timeout_secs": ch_http_timeout_secs,  # reused as native send_receive_timeout
    }

    top_ip_rows = discover_top_ips(
        ch=ch_cfg,
        windows=windows,
        limit_n=top_n,
        timeout_secs=ch_http_timeout_secs,
    )
    top_ua_rows = discover_top_uas(
        ch=ch_cfg,
        windows=windows,
        limit_n=top_n,
        timeout_secs=ch_http_timeout_secs,
    )
    top_uri_rows = discover_top_uris(
        ch=ch_cfg,
        windows=windows,
        limit_n=top_n,
        timeout_secs=ch_http_timeout_secs,
    )

    ip_hexes = [canonicalize_ip_hex(r["ip_hex"]) for r in top_ip_rows]
    ua_keys = [canonicalize_ua_key(r["ua_key"]) for r in top_ua_rows]
    uri_pairs = [(r["host_key"], r["uri"]) for r in top_uri_rows]

    history_stats = fetch_history_stats(
        ch=ch_cfg,
        windows=windows,
        ip_hexes=ip_hexes,
        ua_keys=ua_keys,
        uri_pairs=uri_pairs,
        timeout_secs=ch_http_timeout_secs,
    )

    target_keys: List[CandidateKey] = []
    target_keys += [CandidateKey("ip", v) for v in ip_hexes]
    target_keys += [CandidateKey("ua", v) for v in ua_keys]
    target_keys += [CandidateKey("uri", canonicalize_uri_key(hk, u)) for hk, u in uri_pairs]

    ledger_rows = load_ledger_existing(mysql_conn=mysql_conn, target_keys=target_keys)
    ops_by_key = decide_operations(
        target_keys=target_keys,
        ledger_rows_by_key=ledger_rows,
        exclude_statuses=exclude_statuses,
        rejected_statuses=rejected_statuses,
        rejected_cooldown_days=rejected_cooldown_days,
        now_utc=now_utc,
    )

    return build_candidates_submission(
        ctx=ctx,
        windows=windows,
        top_ip_rows=top_ip_rows,
        top_ua_rows=top_ua_rows,
        top_uri_rows=top_uri_rows,
        history_stats_by_target_value=history_stats,
        ops_by_dedupe_key=ops_by_key,
        max_per_type=top_n,
        environment=environment,
    )
