"""
tenant_run_get_candidates.py

Milestone 1 helper:
- Discover bounded candidates (Top N per type) from ClickHouse rollups ONLY.
- Enrich only kept candidates with history stats (p50/p95/min/max/peak_hour).
- Consult MySQL recommendation ledger to decide create|update|exclude.
- Build a strict, bounded JSON document for human review.

Hard rules (see conventions doc):
- No logging configuration here; runner owns logging. :contentReference[oaicite:1]{index=1}
- Helpers MUST NOT catch broad exceptions. :contentReference[oaicite:2]{index=2}
- AI inputs must come ONLY from rollups: hour_ip/hour_ua/hour_uri (+ optional *_ip join rollups for later followups). :contentReference[oaicite:3]{index=3}
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple
from urllib.parse import urlencode
from urllib.request import Request, urlopen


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
# ClickHouse HTTP helpers
# -------------------------

def _ch_http_select_json_each_row(
    *,
    ch_host: str,
    ch_port: int,
    ch_user: str,
    ch_password: str,
    ch_database: str,
    sql: str,
    timeout_secs: int,
) -> List[Dict[str, Any]]:
    """
    Executes SELECT via ClickHouse HTTP interface.
    Returns list of dict rows (FORMAT JSONEachRow).

    Note: This helper does not log and does not catch broad exceptions.
    """
    base_url = f"http://{ch_host}:{ch_port}/"
    # Ensure database selected and JSONEachRow output.
    query = f"USE {ch_database};\n{sql}\nFORMAT JSONEachRow"
    params = {"query": query}
    body = urlencode(params).encode("utf-8")

    req = Request(
        base_url,
        data=body,
        method="POST",
        headers={
            "Content-Type": "application/x-www-form-urlencoded; charset=utf-8",
        },
    )
    # Basic auth can be passed via URL params in ClickHouse; we do it via headers if desired.
    # ClickHouse supports user/password params too, but keep it simple and explicit:
    # Append user/password as query string parameters in the POST body:
    # (ClickHouse accepts user/password in request params.)
    # We include them in the same body to avoid logging credentials in URLs.
    body_with_auth = urlencode(
        {"query": query, "user": ch_user, "password": ch_password}
    ).encode("utf-8")
    req.data = body_with_auth

    rows: List[Dict[str, Any]] = []
    with urlopen(req, timeout=timeout_secs) as resp:
        # JSONEachRow is line-delimited JSON objects
        for line in resp:
            line = line.strip()
            if not line:
                continue
            rows.append(json.loads(line.decode("utf-8")))
    return rows


# -------------------------
# Canonicalization
# -------------------------

def canonicalize_ip_hex(ip_hex_32: str) -> str:
    """
    Canonical IP key for ledger and JSON: 32 hex chars (lowercase).
    ClickHouse: hour_ip.client_ip is FixedString(16).
    We query lower(hex(client_ip)) as ip_hex.
    """
    v = ip_hex_32.strip().lower()
    if len(v) != 32:
        raise ValueError(f"ip hex must be 32 chars, got {len(v)}")
    return v


def canonicalize_ua_key(user_agent_key: str) -> str:
    return user_agent_key.strip()


def canonicalize_uri_key(host_key: str, uri: str) -> str:
    # space separator per your plan: "host_key + ' ' + uri"
    return f"{host_key.strip()} {uri.strip()}"


# -------------------------
# Discovery queries (Top N)
# -------------------------

def discover_top_ips(
    *,
    ch: Mapping[str, Any],
    windows: TimeWindows,
    limit_n: int,
    timeout_secs: int,
) -> List[Dict[str, Any]]:
    sql = f"""
SELECT
  lower(hex(client_ip)) AS ip_hex,
  sum(finalizeAggregation(requests_state)) AS requests,
  sum(finalizeAggregation(blocked_state))  AS blocked,
  uniqExactMerge(distinct_uas_state)       AS distinct_uas,
  uniqExactMerge(distinct_uris_state)      AS distinct_uris,
  uniqExactMerge(distinct_rules_state)     AS distinct_rules
FROM hour_ip
WHERE hour_utc >= toDateTime('{_fmt_ch_dt(windows.discovery_start_utc)}', 'UTC')
  AND hour_utc <  toDateTime('{_fmt_ch_dt(windows.discovery_end_utc)}', 'UTC')
GROUP BY ip_hex
ORDER BY requests DESC
LIMIT {int(limit_n)}
"""
    return _ch_http_select_json_each_row(
        ch_host=ch["host"],
        ch_port=int(ch["port"]),
        ch_user=ch["user"],
        ch_password=ch["password"],
        ch_database=ch["database"],
        sql=sql,
        timeout_secs=timeout_secs,
    )


def discover_top_uas(
    *,
    ch: Mapping[str, Any],
    windows: TimeWindows,
    limit_n: int,
    timeout_secs: int,
) -> List[Dict[str, Any]]:
    sql = f"""
SELECT
  user_agent_key AS ua_key,
  any(user_agent) AS ua_sample,
  sum(finalizeAggregation(requests_state)) AS requests,
  sum(finalizeAggregation(blocked_state))  AS blocked,
  uniqExactMerge(distinct_ips_state)       AS distinct_ips,
  uniqExactMerge(distinct_uris_state)      AS distinct_uris
FROM hour_ua
WHERE hour_utc >= toDateTime('{_fmt_ch_dt(windows.discovery_start_utc)}', 'UTC')
  AND hour_utc <  toDateTime('{_fmt_ch_dt(windows.discovery_end_utc)}', 'UTC')
GROUP BY ua_key
ORDER BY requests DESC
LIMIT {int(limit_n)}
"""
    return _ch_http_select_json_each_row(
        ch_host=ch["host"],
        ch_port=int(ch["port"]),
        ch_user=ch["user"],
        ch_password=ch["password"],
        ch_database=ch["database"],
        sql=sql,
        timeout_secs=timeout_secs,
    )


def discover_top_uris(
    *,
    ch: Mapping[str, Any],
    windows: TimeWindows,
    limit_n: int,
    timeout_secs: int,
) -> List[Dict[str, Any]]:
    sql = f"""
SELECT
  host_key AS host_key,
  any(host) AS host_sample,
  uri AS uri,
  sum(finalizeAggregation(requests_state)) AS requests,
  sum(finalizeAggregation(blocked_state))  AS blocked,
  uniqExactMerge(distinct_ips_state)       AS distinct_ips,
  uniqExactMerge(distinct_uas_state)       AS distinct_uas
FROM hour_uri
WHERE hour_utc >= toDateTime('{_fmt_ch_dt(windows.discovery_start_utc)}', 'UTC')
  AND hour_utc <  toDateTime('{_fmt_ch_dt(windows.discovery_end_utc)}', 'UTC')
GROUP BY host_key, uri
ORDER BY requests DESC
LIMIT {int(limit_n)}
"""
    return _ch_http_select_json_each_row(
        ch_host=ch["host"],
        ch_port=int(ch["port"]),
        ch_user=ch["user"],
        ch_password=ch["password"],
        ch_database=ch["database"],
        sql=sql,
        timeout_secs=timeout_secs,
    )


# -------------------------
# History enrichment queries
# -------------------------

def _history_stats_sql_ip(ip_hex_values: Sequence[str], windows: TimeWindows) -> str:
    # Build an IN list. Values already canonical hex. Keep it simple for now.
    in_list = ",".join([f"'{v}'" for v in ip_hex_values])
    return f"""
WITH per_hour AS (
  SELECT
    lower(hex(client_ip)) AS ip_hex,
    hour_utc,
    sum(finalizeAggregation(requests_state)) AS req
  FROM hour_ip
  WHERE hour_utc >= toDateTime('{_fmt_ch_dt(windows.history_start_utc)}', 'UTC')
    AND hour_utc <  toDateTime('{_fmt_ch_dt(windows.history_end_utc)}', 'UTC')
    AND lower(hex(client_ip)) IN ({in_list})
  GROUP BY ip_hex, hour_utc
)
SELECT
  ip_hex,
  min(req) AS min_hour,
  max(req) AS max_hour,
  quantileExact(0.50)(req) AS p50_hour,
  quantileExact(0.95)(req) AS p95_hour,
  argMax(hour_utc, req) AS peak_hour_utc
FROM per_hour
GROUP BY ip_hex
"""

def _ch_quote_literal(s: str) -> str:
    """
    Safely quote a string for ClickHouse SQL as a single-quoted literal.
    (Not meant for arbitrary user input; this is for our own keys.)
    """
    return "'" + s.replace("\\", "\\\\").replace("'", "\\'") + "'"

def _history_stats_sql_ua(ua_keys: Sequence[str], windows: TimeWindows) -> str:
    in_list = ",".join(_ch_quote_literal(v) for v in ua_keys)
    return f"""
WITH per_hour AS (
  SELECT
    user_agent_key AS ua_key,
    hour_utc,
    sum(finalizeAggregation(requests_state)) AS req
  FROM hour_ua
  WHERE hour_utc >= toDateTime('{_fmt_ch_dt(windows.history_start_utc)}', 'UTC')
    AND hour_utc <  toDateTime('{_fmt_ch_dt(windows.history_end_utc)}', 'UTC')
    AND user_agent_key IN ({in_list})
  GROUP BY ua_key, hour_utc
)
SELECT
  ua_key,
  min(req) AS min_hour,
  max(req) AS max_hour,
  quantileExact(0.50)(req) AS p50_hour,
  quantileExact(0.95)(req) AS p95_hour,
  argMax(hour_utc, req) AS peak_hour_utc
FROM per_hour
GROUP BY ua_key
"""


def _history_stats_sql_uri(uri_keys: Sequence[Tuple[str, str]], windows: TimeWindows) -> str:
    clauses = []
    for hk, u in uri_keys:
        clauses.append(f"(host_key = {_ch_quote_literal(hk)} AND uri = {_ch_quote_literal(u)})")
    where_keys = " OR ".join(clauses) if clauses else "0"
    return f"""
WITH per_hour AS (
  SELECT
    host_key,
    uri,
    hour_utc,
    sum(finalizeAggregation(requests_state)) AS req
  FROM hour_uri
  WHERE hour_utc >= toDateTime('{_fmt_ch_dt(windows.history_start_utc)}', 'UTC')
    AND hour_utc <  toDateTime('{_fmt_ch_dt(windows.history_end_utc)}', 'UTC')
    AND ({where_keys})
  GROUP BY host_key, uri, hour_utc
)
SELECT
  host_key,
  uri,
  min(req) AS min_hour,
  max(req) AS max_hour,
  quantileExact(0.50)(req) AS p50_hour,
  quantileExact(0.95)(req) AS p95_hour,
  argMax(hour_utc, req) AS peak_hour_utc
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
    Returns mapping keyed by canonical target_value for each target type:
      - IP: key = ip_hex
      - UA: key = ua_key
      - URI: key = "host_key uri"
    """
    out: Dict[str, Dict[str, Any]] = {}

    if ip_hexes:
        rows = _ch_http_select_json_each_row(
            ch_host=ch["host"],
            ch_port=int(ch["port"]),
            ch_user=ch["user"],
            ch_password=ch["password"],
            ch_database=ch["database"],
            sql=_history_stats_sql_ip(list(ip_hexes), windows),
            timeout_secs=timeout_secs,
        )
        for r in rows:
            k = canonicalize_ip_hex(r["ip_hex"])
            out[k] = {
                "min_hour": int(r["min_hour"]),
                "max_hour": int(r["max_hour"]),
                "p50_hour": int(r["p50_hour"]),
                "p95_hour": int(r["p95_hour"]),
                "peak_hour_utc": r["peak_hour_utc"],
            }

    if ua_keys:
        rows = _ch_http_select_json_each_row(
            ch_host=ch["host"],
            ch_port=int(ch["port"]),
            ch_user=ch["user"],
            ch_password=ch["password"],
            ch_database=ch["database"],
            sql=_history_stats_sql_ua(list(ua_keys), windows),
            timeout_secs=timeout_secs,
        )
        for r in rows:
            k = canonicalize_ua_key(r["ua_key"])
            out[k] = {
                "min_hour": int(r["min_hour"]),
                "max_hour": int(r["max_hour"]),
                "p50_hour": int(r["p50_hour"]),
                "p95_hour": int(r["p95_hour"]),
                "peak_hour_utc": r["peak_hour_utc"],
            }

    if uri_pairs:
        rows = _ch_http_select_json_each_row(
            ch_host=ch["host"],
            ch_port=int(ch["port"]),
            ch_user=ch["user"],
            ch_password=ch["password"],
            ch_database=ch["database"],
            sql=_history_stats_sql_uri(list(uri_pairs), windows),
            timeout_secs=timeout_secs,
        )
        for r in rows:
            k = canonicalize_uri_key(r["host_key"], r["uri"])
            out[k] = {
                "min_hour": int(r["min_hour"]),
                "max_hour": int(r["max_hour"]),
                "p50_hour": int(r["p50_hour"]),
                "p95_hour": int(r["p95_hour"]),
                "peak_hour_utc": r["peak_hour_utc"],
            }

    return out


# -------------------------
# MySQL ledger filtering
# -------------------------

def load_ledger_existing(
    *,
    mysql_conn,  # DB-API connection (created/owned by job)
    target_keys: Sequence[CandidateKey],
) -> Dict[str, Dict[str, Any]]:
    """
    Returns mapping dedupe_key -> ledger row summary.

    NOTE: We do not guess the full status enum; callers decide exclude/update rules.
    """
    if not target_keys:
        return {}

    # Build parameter list and query in chunks if needed.
    # Using (target_type, target_value) IN (...) would be ideal, but MySQL parameterization
    # for row constructors varies; keep it simple with OR-chains.
    clauses: List[str] = []
    params: List[Any] = []
    for tk in target_keys:
        clauses.append("(target_type = %s AND target_value = %s)")
        params.append(tk.target_type)
        params.append(tk.target_value)

    where = " OR ".join(clauses)
    sql = f"""
SELECT
  id,
  target_type,
  target_value,
  status,
  created_at,
  approved_at,
  applied_at,
  last_error
FROM waf_recommendations
WHERE {where}
"""
    cur = mysql_conn.cursor(dictionary=True)
    cur.execute(sql, params)
    rows = cur.fetchall() or []
    out: Dict[str, Dict[str, Any]] = {}
    for r in rows:
        dedupe = f"{r['target_type']}|{r['target_value']}"
        out[dedupe] = r
    return out


def decide_operations(
    *,
    target_keys: Sequence[CandidateKey],
    ledger_rows_by_key: Mapping[str, Dict[str, Any]],
    exclude_statuses: Sequence[str],
    rejected_statuses: Sequence[str],
    rejected_cooldown_days: int,
    now_utc: datetime,
) -> Dict[str, str]:
    """
    Returns mapping dedupe_key -> operation in {'create','update','exclude'}.
    """
    ops: Dict[str, str] = {}
    exclude_set = {s.lower() for s in exclude_statuses}
    reject_set = {s.lower() for s in rejected_statuses}
    cooldown = timedelta(days=int(rejected_cooldown_days))

    for tk in target_keys:
        dedupe = f"{tk.target_type}|{tk.target_value}"
        row = ledger_rows_by_key.get(dedupe)

        if row is None:
            ops[dedupe] = "create"
            continue

        status = (row.get("status") or "").strip().lower()
        if status in exclude_set:
            ops[dedupe] = "exclude"
            continue

        if status in reject_set and rejected_cooldown_days > 0:
            # Use approved_at if present, else created_at as a coarse proxy.
            ts = row.get("approved_at") or row.get("created_at")
            # ts may already be datetime; if not, let it crash noisily.
            if ts and (now_utc - ts) < cooldown:
                ops[dedupe] = "exclude"
                continue

        ops[dedupe] = "update"

    return ops


# -------------------------
# JSON assembly
# -------------------------

def build_candidates_submission(
    *,
    ctx: Any,
    windows: TimeWindows,
    top_ip_rows: Sequence[Mapping[str, Any]],
    top_ua_rows: Sequence[Mapping[str, Any]],
    top_uri_rows: Sequence[Mapping[str, Any]],
    history_stats_by_target_value: Mapping[str, Mapping[str, Any]],
    ops_by_dedupe_key: Mapping[str, str],
    max_per_type: int,
) -> Dict[str, Any]:
    """
    Strict, bounded JSON structure.
    """
    generated_at = datetime.now(timezone.utc).isoformat()

    def pack_common(dedupe_key: str, operation: str, discovery: Mapping[str, Any], history: Optional[Mapping[str, Any]]) -> Dict[str, Any]:
        return {
            "dedupe_key": dedupe_key,
            "operation": operation,
            "discovery_window": {
                "requests": int(discovery.get("requests", 0)),
                "blocked": int(discovery.get("blocked", 0)),
            },
            "history_window": history or None,
        }

    # IP candidates
    ip_items: List[Dict[str, Any]] = []
    for r in list(top_ip_rows)[: int(max_per_type)]:
        ip_hex = canonicalize_ip_hex(r["ip_hex"])
        tk = CandidateKey("ip", ip_hex)
        dedupe = f"{tk.target_type}|{tk.target_value}"
        op = ops_by_dedupe_key.get(dedupe, "create")
        if op == "exclude":
            continue
        history = history_stats_by_target_value.get(ip_hex)
        item = pack_common(dedupe, op, r, history)
        item.update(
            {
                "target_type": "ip",
                "target_value": ip_hex,
                "discovery_window": {
                    **item["discovery_window"],
                    "distinct_uas": int(r.get("distinct_uas", 0)),
                    "distinct_uris": int(r.get("distinct_uris", 0)),
                    "distinct_rules": int(r.get("distinct_rules", 0)),
                },
                "followup_intents": [
                    # Later: the AI can request these, not raw SQL.
                    {"intent": "top_uris_for_ip", "source": "hour_uri_ip"},
                    {"intent": "top_uas_for_ip", "source": "hour_ua_ip"},
                ],
            }
        )
        ip_items.append(item)

    # UA candidates
    ua_items: List[Dict[str, Any]] = []
    for r in list(top_ua_rows)[: int(max_per_type)]:
        ua_key = canonicalize_ua_key(r["ua_key"])
        tk = CandidateKey("ua", ua_key)
        dedupe = f"{tk.target_type}|{tk.target_value}"
        op = ops_by_dedupe_key.get(dedupe, "create")
        if op == "exclude":
            continue
        history = history_stats_by_target_value.get(ua_key)
        item = pack_common(dedupe, op, r, history)
        item.update(
            {
                "target_type": "ua",
                "target_value": ua_key,
                "ua_sample": r.get("ua_sample"),
                "discovery_window": {
                    **item["discovery_window"],
                    "distinct_ips": int(r.get("distinct_ips", 0)),
                    "distinct_uris": int(r.get("distinct_uris", 0)),
                },
                "followup_intents": [
                    {"intent": "top_ips_for_ua", "source": "hour_ua_ip"},
                    {"intent": "top_uris_for_ua", "source": "hour_uri"},
                ],
            }
        )
        ua_items.append(item)

    # URI candidates
    uri_items: List[Dict[str, Any]] = []
    for r in list(top_uri_rows)[: int(max_per_type)]:
        host_key = r["host_key"]
        uri = r["uri"]
        uri_key = canonicalize_uri_key(host_key, uri)
        tk = CandidateKey("uri", uri_key)
        dedupe = f"{tk.target_type}|{tk.target_value}"
        op = ops_by_dedupe_key.get(dedupe, "create")
        if op == "exclude":
            continue
        history = history_stats_by_target_value.get(uri_key)
        item = pack_common(dedupe, op, r, history)
        item.update(
            {
                "target_type": "uri",
                "target_value": uri_key,
                "host_key": host_key,
                "host_sample": r.get("host_sample"),
                "uri": uri,
                "discovery_window": {
                    **item["discovery_window"],
                    "distinct_ips": int(r.get("distinct_ips", 0)),
                    "distinct_uas": int(r.get("distinct_uas", 0)),
                },
                "followup_intents": [
                    {"intent": "top_ips_for_uri", "source": "hour_uri_ip"},
                    {"intent": "top_uas_for_uri", "source": "hour_uri"},
                ],
            }
        )
        uri_items.append(item)

    # Stable ordering for review (highest discovery requests first)
    ip_items.sort(key=lambda x: x["discovery_window"]["requests"], reverse=True)
    ua_items.sort(key=lambda x: x["discovery_window"]["requests"], reverse=True)
    uri_items.sort(key=lambda x: x["discovery_window"]["requests"], reverse=True)

    submission: Dict[str, Any] = {
        "schema": "sentinelwaf.ai_candidates_submission.v1",
        "generated_at_utc": generated_at,
        "runner_ctx": {
            "service": getattr(ctx, "service", None),
            "pipe": getattr(ctx, "pipe", None),
            "env": getattr(ctx, "env", None),
            "tenant": getattr(ctx, "tenant", None),
            "run_id": getattr(ctx, "run_id", None),
        },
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
        "limits": {
            "max_per_type": int(max_per_type),
            "max_total": int(max_per_type) * 3,
        },
        "candidates": {
            "ip": ip_items[: int(max_per_type)],
            "ua": ua_items[: int(max_per_type)],
            "uri": uri_items[: int(max_per_type)],
        },
        "notes": {
            "ai_input_sources": ["hour_ip", "hour_ua", "hour_uri"],
            "raw_forbidden": ["waf_raw", "waf_raw_readable"],
            "ledger_dedupe_key": "target_type|target_value",
        },
    }
    return submission


# -------------------------
# Orchestrator used by the job
# -------------------------

def generate_candidates_submission(
    *,
    ctx: Any,
    var_module: Any,
    mysql_conn,
    discovery_hours: int,
    history_hours: int,
    top_n: int,
    exclude_statuses: Sequence[str],
    rejected_statuses: Sequence[str],
    rejected_cooldown_days: int,
    ch_http_timeout_secs: int,
) -> Dict[str, Any]:
    """
    The job calls this, then writes JSON to disk.
    """
    now_utc = datetime.now(timezone.utc)
    windows = compute_windows(now_utc=now_utc, discovery_hours=discovery_hours, history_hours=history_hours)

    # ClickHouse connection map lives in var.py per your conventions.
    # We do not read env vars here. :contentReference[oaicite:4]{index=4}
    ch_map = var_module.get_ch_connect_map()
    pipe = getattr(ctx, "pipe", None)
    if not pipe:
        raise ValueError("ctx.pipe is required to select ClickHouse connection")
    ch_cfg = dict(ch_map[pipe])
    # ClickHouse database name is fixed for rollups per your writeup ("t_env").
    # Keep it as a job-level config; we pass it through here:
    if "database" not in ch_cfg:
        ch_cfg["database"] = "t_env"

    top_ip_rows = discover_top_ips(ch=ch_cfg, windows=windows, limit_n=top_n, timeout_secs=ch_http_timeout_secs)
    top_ua_rows = discover_top_uas(ch=ch_cfg, windows=windows, limit_n=top_n, timeout_secs=ch_http_timeout_secs)
    top_uri_rows = discover_top_uris(ch=ch_cfg, windows=windows, limit_n=top_n, timeout_secs=ch_http_timeout_secs)

    # Candidate keys for ledger + history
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
    )


def write_submission_json(*, submission: Mapping[str, Any], output_path: str) -> None:
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(submission, f, indent=2, sort_keys=True)
        f.write("\n")
