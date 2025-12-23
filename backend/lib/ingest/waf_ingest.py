"""
SentinelWAF WAF ingest helpers.

Scope:
- Hour planning (compute_target_hours)
- Ingest one environment: list S3 objects, stream WAF events, write waf_raw
- Update ingest_hours for observability

Conventions:
- Helpers do not use broad try/except for classification.
- Narrow translation at adapter boundaries only (boto3/botocore, gzip/json per-record).
- Runner boundary classifies Retryable/Abortable/Fatal.
- UTC: ingest_hours.hour_utc stored as MySQL DATETIME hour start (naive in DB, treated as UTC).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import gzip
import ipaddress
import json
from typing import Any, Dict, Iterable, Iterator, List, Optional, Sequence, Set, Tuple

import boto3
import botocore

from backend.lib.errors import RetryableError, AbortJobError, SkipItemError
from backend.lib.aws_auth import assume_role_s3_client


# -----------------------------------------------------------------------------
# Environment config (t_env.environments)
# -----------------------------------------------------------------------------

@dataclass(frozen=True)
class EnvironmentCfg:
    environment_id: int
    slug: Optional[str]
    aws_region: str
    waf_s3_bucket: str
    waf_s3_prefix_template: str
    waf_role_arn: str
    waf_role_external_id: str


def load_active_environment_cfgs(*, db_conn) -> List[EnvironmentCfg]:
    sql = """
        SELECT
      id, slug, aws_region,
      waf_s3_bucket, waf_s3_prefix_template,
      waf_role_arn, waf_role_external_id
    FROM environments
    WHERE is_active = 1
    ORDER BY id
    """.strip()

    cur = db_conn.cursor()
    cur.execute(sql)
    rows = cur.fetchall()

    out: List[EnvironmentCfg] = []
    for (env_id, slug, aws_region, bucket, prefix_tmpl, role_arn, external_id) in rows:
        out.append(
            EnvironmentCfg(
                environment_id=int(env_id),
                slug=slug if slug not in ("", None) else None,
                aws_region=str(aws_region),
                waf_s3_bucket=str(bucket),
                waf_s3_prefix_template=str(prefix_tmpl),
                waf_role_arn=str(role_arn),
                waf_role_external_id=str(external_id),
            )
        )
    return out


# -----------------------------------------------------------------------------
# Metrics / results
# -----------------------------------------------------------------------------

@dataclass
class HourMetrics:
    objects_seen: int = 0
    objects_ok: int = 0
    objects_failed: int = 0
    records_seen: int = 0
    records_parsed_ok: int = 0
    records_skipped: int = 0
    rows_written: int = 0  # approx; relies on INSERT IGNORE rowcount


# -----------------------------------------------------------------------------
# Public entry: ingest one environment
# -----------------------------------------------------------------------------

def ingest_environment(
    *,
    db_conn,
    env_cfg: EnvironmentCfg,
    now_utc: datetime,
    lookback_hours: int,
    max_hours_per_run: int,
    max_objects_per_hour: int,
    max_bytes_per_object: int,
    batch_size_rows: int,
) -> Dict[str, Any]:
    """
    Ingest for a single environment across computed target hours.

    Returns a dict summary for logging.
    """
    s3 = assume_role_s3_client(
        aws_region=env_cfg.aws_region,
        role_arn=env_cfg.waf_role_arn,
        external_id=env_cfg.waf_role_external_id,
        session_name=f"sw-ingest-env-{env_cfg.environment_id}",
    )

    hours = compute_target_hours(
        db_conn=db_conn,
        environment_id=env_cfg.environment_id,
        now_utc=now_utc,
        lookback_hours=lookback_hours,
        max_hours_per_run=max_hours_per_run,
    )

    env_summary = {
        "environment_id": env_cfg.environment_id,
        "hours_planned": [h.isoformat() for h in hours],
        "hours_count": len(hours),
        "hours": [],
    }

    for hour_dt in hours:
        hour_utc = _assume_naive_is_utc_hour(hour_dt)
        hm = ingest_one_hour(
            db_conn=db_conn,
            s3_client=s3,
            env_cfg=env_cfg,
            hour_utc=hour_utc,
            max_objects=max_objects_per_hour,
            max_bytes_per_object=max_bytes_per_object,
            batch_size_rows=batch_size_rows,
        )
        env_summary["hours"].append(
            {
                "hour_utc": hour_utc.replace(tzinfo=None).isoformat(sep=" "),
                "objects_seen": hm.objects_seen,
                "objects_ok": hm.objects_ok,
                "objects_failed": hm.objects_failed,
                "records_seen": hm.records_seen,
                "records_parsed_ok": hm.records_parsed_ok,
                "records_skipped": hm.records_skipped,
                "rows_written": hm.rows_written,
            }
        )

    return env_summary


# -----------------------------------------------------------------------------
# Ingest one hour
# -----------------------------------------------------------------------------

def ingest_one_hour(
    *,
    db_conn,
    s3_client,
    env_cfg: EnvironmentCfg,
    hour_utc: datetime,
    max_objects: int,
    max_bytes_per_object: int,
    batch_size_rows: int,
) -> HourMetrics:
    """
    Ingest a single UTC hour.

    - Writes/updates ingest_hours row (started -> complete/partial).
    - Lists objects for the hour prefix.
    - Streams WAF events, parses to waf_raw rows, batch inserts (INSERT IGNORE).
    """
    _assert_utc_hour(hour_utc)

    # Mark started (attempt_count++)
    _ingest_hours_mark_started(db_conn=db_conn, environment_id=env_cfg.environment_id, hour_utc=hour_utc)

    metrics = HourMetrics()
    bucket = env_cfg.waf_s3_bucket
    prefix = render_hourly_prefix(env_cfg.waf_s3_prefix_template, hour_utc)

    # LIST (adapter boundary: translate known transient S3 failures -> RetryableError)
    keys = list_objects_for_hour(
        s3_client=s3_client,
        bucket=bucket,
        prefix=prefix,
        max_objects=max_objects,
    )
    metrics.objects_seen = len(keys)

    # Process each object
    for key in keys:
        ok = ingest_one_object(
            db_conn=db_conn,
            s3_client=s3_client,
            bucket=bucket,
            key=key,
            max_bytes=max_bytes_per_object,
            batch_size_rows=batch_size_rows,
            metrics=metrics,  # accumulate
        )
        if ok:
            metrics.objects_ok += 1
        else:
            metrics.objects_failed += 1

    # Status:
    # - complete if no object failures
    # - partial if any object failed
    status = "complete" if metrics.objects_failed == 0 else "partial"
    _ingest_hours_mark_finished(
        db_conn=db_conn,
        environment_id=env_cfg.environment_id,
        hour_utc=hour_utc,
        status=status,
        metrics=metrics,
        last_error_kind=None,
        last_error_msg=None,
    )
    return metrics


def ingest_one_object(
    *,
    db_conn,
    s3_client,
    bucket: str,
    key: str,
    max_bytes: int,
    batch_size_rows: int,
    metrics: HourMetrics,
) -> bool:
    """
    Returns True if object processed without object-level failure.
    Record-level parse problems are counted as skipped and do NOT fail the object.
    """
    try:
        raw_bytes = read_s3_object_bytes(
            s3_client=s3_client,
            bucket=bucket,
            key=key,
            max_bytes=max_bytes,
        )
    except RetryableError:
        # Let runner decide overall retry/abort; but we do want per-hour partial vs complete,
        # and we already handle that by marking partial when object_failed increments.
        # Here we treat this object as failed and continue processing other objects.
        return False
    except AbortJobError:
        # Bad config/permissions are not “object-level”; abort the job.
        raise

    # Decompress if needed (WAF firehose often gz)
    if key.endswith(".gz"):
        # gzip errors are object-level failures (rare; usually corruption)
        try:
            raw_bytes = gzip.decompress(raw_bytes)
        except OSError as e:
            # object failed; keep going
            return False

    # Stream JSON lines (Firehose style)
    rows_batch: List[Tuple[Any, ...]] = []
    for event in stream_records(raw_bytes):
        metrics.records_seen += 1

        parsed = parse_log_event(event)
        if parsed is None:
            metrics.records_skipped += 1
            continue

        metrics.records_parsed_ok += 1
        rows_batch.append(parsed)

        if len(rows_batch) >= batch_size_rows:
            metrics.rows_written += write_rows_batch(db_conn=db_conn, rows=rows_batch)
            rows_batch.clear()

    if rows_batch:
        metrics.rows_written += write_rows_batch(db_conn=db_conn, rows=rows_batch)
        rows_batch.clear()

    return True


# -----------------------------------------------------------------------------
# S3 listing / reading (adapter boundaries)
# -----------------------------------------------------------------------------

def list_objects_for_hour(
    *,
    s3_client,
    bucket: str,
    prefix: str,
    max_objects: int,
) -> List[str]:
    """
    List S3 keys under prefix, bounded.
    """
    if max_objects <= 0:
        return []

    keys: List[str] = []
    continuation: Optional[str] = None

    while True:
        try:
            kwargs = {"Bucket": bucket, "Prefix": prefix, "MaxKeys": min(1000, max_objects - len(keys))}
            if continuation:
                kwargs["ContinuationToken"] = continuation
            resp = s3_client.list_objects_v2(**kwargs)
        except (
            botocore.exceptions.EndpointConnectionError,
            botocore.exceptions.ConnectionClosedError,
            botocore.exceptions.ReadTimeoutError,
        ) as e:
            raise RetryableError(f"s3 list_objects_v2 transient failure: {e}") from e
        except botocore.exceptions.ClientError as e:
            code = e.response.get("Error", {}).get("Code", "")
            # AccessDenied / InvalidBucketName / etc should abort
            raise AbortJobError(f"s3 list_objects_v2 failed: {code} bucket={bucket} prefix={prefix}") from e

        contents = resp.get("Contents", []) or []
        for obj in contents:
            k = obj.get("Key")
            if isinstance(k, str):
                keys.append(k)
                if len(keys) >= max_objects:
                    return keys

        if resp.get("IsTruncated"):
            continuation = resp.get("NextContinuationToken")
            if not continuation:
                return keys
        else:
            return keys


def read_s3_object_bytes(
    *,
    s3_client,
    bucket: str,
    key: str,
    max_bytes: int,
) -> bytes:
    """
    Read full object bytes with a safety cap.
    """
    try:
        head = s3_client.head_object(Bucket=bucket, Key=key)
    except (
        botocore.exceptions.EndpointConnectionError,
        botocore.exceptions.ConnectionClosedError,
        botocore.exceptions.ReadTimeoutError,
    ) as e:
        raise RetryableError(f"s3 head_object transient failure: {e}") from e
    except botocore.exceptions.ClientError as e:
        code = e.response.get("Error", {}).get("Code", "")
        raise AbortJobError(f"s3 head_object failed: {code} s3://{bucket}/{key}") from e

    size = int(head.get("ContentLength", 0) or 0)
    if max_bytes > 0 and size > max_bytes:
        # Treat as abortable: config too loose / unexpected object size
        raise AbortJobError(f"s3 object too large ({size} bytes) s3://{bucket}/{key}")

    try:
        resp = s3_client.get_object(Bucket=bucket, Key=key)
        body = resp["Body"].read()
        return body
    except (
        botocore.exceptions.EndpointConnectionError,
        botocore.exceptions.ConnectionClosedError,
        botocore.exceptions.ReadTimeoutError,
    ) as e:
        raise RetryableError(f"s3 get_object transient failure: {e}") from e
    except botocore.exceptions.ClientError as e:
        code = e.response.get("Error", {}).get("Code", "")
        raise AbortJobError(f"s3 get_object failed: {code} s3://{bucket}/{key}") from e


# -----------------------------------------------------------------------------
# Record streaming + parsing
# -----------------------------------------------------------------------------

def stream_records(raw_bytes: bytes) -> Iterator[Dict[str, Any]]:
    """
    Firehose delivers newline-delimited JSON. Yield dict events.
    Bad lines are skipped (counted upstream via parse_log_event returning None).
    """
    # Decode as UTF-8 with replacement to avoid hard failure on a single bad byte
    text = raw_bytes.decode("utf-8", errors="replace")
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            # skip bad record line
            yield {"__skip__": True, "__reason__": "json_decode_error"}
            continue
        if isinstance(obj, dict):
            yield obj
        else:
            yield {"__skip__": True, "__reason__": "non_dict_json"}


def parse_log_event(event: Dict[str, Any]) -> Optional[Tuple[Any, ...]]:
    """
    Map an AWS WAF log event dict -> waf_raw insert tuple.

    Returns None to indicate skippable record.
    """
    if event.get("__skip__"):
        return None

    # Timestamp: AWS WAF logs commonly use 'timestamp' (ms since epoch)
    ts_ms = event.get("timestamp")
    if not isinstance(ts_ms, (int, float)):
        return None

    dt_utc = datetime.fromtimestamp(float(ts_ms) / 1000.0, tz=timezone.utc)

    http_req = event.get("httpRequest")
    if not isinstance(http_req, dict):
        return None

    client_ip_s = http_req.get("clientIp")
    if not isinstance(client_ip_s, str) or not client_ip_s:
        return None

    try:
        ip_packed = ipaddress.ip_address(client_ip_s).packed  # 4 or 16 bytes
    except ValueError:
        return None

    http_method = http_req.get("httpMethod")
    uri = http_req.get("uri")
    if not isinstance(http_method, str) or not http_method:
        return None
    if not isinstance(uri, str) or not uri:
        return None

    country = http_req.get("country")
    country_code = country if isinstance(country, str) and len(country) == 2 else None

    # headers: list of {name,value}
    host = None
    ua = None
    headers = http_req.get("headers")
    if isinstance(headers, list):
        for h in headers:
            if not isinstance(h, dict):
                continue
            name = h.get("name")
            value = h.get("value")
            if not isinstance(name, str) or not isinstance(value, str):
                continue
            lname = name.lower()
            if lname == "host" and host is None:
                host = value[:255]
            elif lname == "user-agent" and ua is None:
                ua = value[:1024]

    action = event.get("action")
    action_s = str(action) if action is not None else "UNKNOWN"

    rule_id = event.get("terminatingRuleId")
    rule_id_s = str(rule_id) if rule_id is not None else None
    if rule_id_s and len(rule_id_s) > 128:
        rule_id_s = rule_id_s[:128]

    # Stable event hash for idempotency:
    # Canonical JSON (sorted keys) -> sha256 bytes
    canon = json.dumps(event, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    eh = sha256(canon).digest()  # 32 bytes

    raw_json_str = json.dumps(event, separators=(",", ":"), ensure_ascii=False)

    # waf_raw columns:
    # log_timestamp, client_ip, http_method, host, uri, user_agent, rule_id, action, country_code, raw_json, event_hash
    return (
        dt_utc.replace(tzinfo=None),  # MySQL DATETIME(6) naive, treated as UTC
        ip_packed,
        http_method[:10],
        host,
        uri[:2048],
        ua,
        rule_id_s,
        action_s[:32],
        country_code,
        raw_json_str,
        eh,
    )


# -----------------------------------------------------------------------------
# DB writes (idempotent)
# -----------------------------------------------------------------------------

def write_rows_batch(*, db_conn, rows: List[Tuple[Any, ...]]) -> int:
    """
    Idempotent insert using UNIQUE(event_hash).

    Uses INSERT IGNORE so duplicates are ignored (no churn, stable id).
    Returns cursor.rowcount (approx new rows inserted).
    """
    if not rows:
        return 0

    sql = """
        INSERT IGNORE INTO waf_raw
        (log_timestamp, client_ip, http_method, host, uri, user_agent, rule_id, action, country_code, raw_json, event_hash)
        VALUES
        (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
    """.strip()

    cur = db_conn.cursor()
    cur.executemany(sql, rows)
    db_conn.commit()
    return int(cur.rowcount or 0)


# -----------------------------------------------------------------------------
# ingest_hours updates
# -----------------------------------------------------------------------------

def _ingest_hours_mark_started(*, db_conn, environment_id: int, hour_utc: datetime) -> None:
    _assert_utc_hour(hour_utc)

    # Upsert-style: if exists, increment attempt_count and set status started.
    # If missing, create with attempt_count=1.
    sql = """
        INSERT INTO ingest_hours
        (environment_id, hour_utc, status, attempt_count, started_at_utc, updated_at_utc)
        VALUES
        (%s, %s, 'started', 1, UTC_TIMESTAMP(6), UTC_TIMESTAMP(6))
        ON DUPLICATE KEY UPDATE
          status='started',
          attempt_count=attempt_count+1,
          started_at_utc=UTC_TIMESTAMP(6),
          updated_at_utc=UTC_TIMESTAMP(6)
    """.strip()

    cur = db_conn.cursor()
    cur.execute(sql, (environment_id, hour_utc.replace(tzinfo=None)))
    db_conn.commit()


def _ingest_hours_mark_finished(
    *,
    db_conn,
    environment_id: int,
    hour_utc: datetime,
    status: str,
    metrics: HourMetrics,
    last_error_kind: Optional[str],
    last_error_msg: Optional[str],
) -> None:
    _assert_utc_hour(hour_utc)
    if status not in ("complete", "partial", "error", "started"):
        raise ValueError(f"invalid ingest_hours status: {status}")

    sql = """
        UPDATE ingest_hours
        SET
          status=%s,
          objects_seen=%s,
          objects_ok=%s,
          objects_failed=%s,
          records_seen=%s,
          records_parsed_ok=%s,
          records_skipped=%s,
          rows_written=%s,
          last_error_kind=%s,
          last_error_msg=%s,
          finished_at_utc=UTC_TIMESTAMP(6),
          updated_at_utc=UTC_TIMESTAMP(6)
        WHERE environment_id=%s AND hour_utc=%s
    """.strip()

    cur = db_conn.cursor()
    cur.execute(
        sql,
        (
            status,
            metrics.objects_seen,
            metrics.objects_ok,
            metrics.objects_failed,
            metrics.records_seen,
            metrics.records_parsed_ok,
            metrics.records_skipped,
            metrics.rows_written,
            (last_error_kind[:40] if isinstance(last_error_kind, str) else None),
            (last_error_msg[:500] if isinstance(last_error_msg, str) else None),
            environment_id,
            hour_utc.replace(tzinfo=None),
        ),
    )
    db_conn.commit()


# -----------------------------------------------------------------------------
# Hour planning (compute_target_hours) + helpers
# -----------------------------------------------------------------------------

def compute_target_hours(
    *,
    db_conn,
    environment_id: int,
    now_utc: datetime,
    lookback_hours: int,
    max_hours_per_run: int,
) -> List[datetime]:
    if max_hours_per_run < 2:
        raise ValueError("max_hours_per_run must be >= 2 (needs prev + current hour)")
    if lookback_hours < 1:
        raise ValueError("lookback_hours must be >= 1")

    now_hour = _to_utc_hour_start(now_utc)
    prev_hour = now_hour - timedelta(hours=1)

    window_start = now_hour - timedelta(hours=lookback_hours)

    present_hours, noncomplete_hours = _fetch_ingest_hours_snapshot(
        db_conn=db_conn,
        environment_id=environment_id,
        start_hour_utc=window_start,
        end_hour_utc=now_hour,
    )

    planned = _plan_target_hours(
        now_hour=now_hour,
        prev_hour=prev_hour,
        window_start=window_start,
        window_end=now_hour,
        present_hours=present_hours,
        noncomplete_hours=noncomplete_hours,
        max_hours=max_hours_per_run,
    )

    return [dt.replace(tzinfo=None) for dt in planned]


def _plan_target_hours(
    *,
    now_hour: datetime,
    prev_hour: datetime,
    window_start: datetime,
    window_end: datetime,
    present_hours: Set[datetime],
    noncomplete_hours: Set[datetime],
    max_hours: int,
) -> List[datetime]:
    _assert_utc_hour(now_hour)
    _assert_utc_hour(prev_hour)
    _assert_utc_hour(window_start)
    _assert_utc_hour(window_end)

    expected: List[datetime] = []
    h = window_start
    while h <= window_end:
        expected.append(h)
        h = h + timedelta(hours=1)

    missing_hours = {h for h in expected if h not in present_hours}

    candidates: Set[datetime] = {prev_hour, now_hour}
    candidates |= noncomplete_hours
    candidates |= missing_hours

    base: List[datetime] = []
    for fixed in (prev_hour, now_hour):
        if fixed not in base:
            base.append(fixed)

    remaining = sorted([h for h in candidates if h not in set(base)])
    out = base + remaining

    if len(out) <= max_hours:
        return out

    fixed_set = {prev_hour, now_hour}
    fixed = [h for h in out if h in fixed_set]
    others = [h for h in out if h not in fixed_set]

    room = max_hours - len(fixed)
    trimmed = others[:room]
    return fixed + trimmed


def _fetch_ingest_hours_snapshot(
    *,
    db_conn,
    environment_id: int,
    start_hour_utc: datetime,
    end_hour_utc: datetime,
) -> Tuple[Set[datetime], Set[datetime]]:
    _assert_utc_hour(start_hour_utc)
    _assert_utc_hour(end_hour_utc)

    sql = """
        SELECT hour_utc, status
        FROM ingest_hours
        WHERE environment_id = %s
          AND hour_utc >= %s
          AND hour_utc <= %s
    """.strip()

    cur = db_conn.cursor()
    cur.execute(sql, (environment_id, start_hour_utc.replace(tzinfo=None), end_hour_utc.replace(tzinfo=None)))
    rows: Sequence[Tuple[datetime, str]] = cur.fetchall()

    present: Set[datetime] = set()
    noncomplete: Set[datetime] = set()

    for (hour_dt, status) in rows:
        hour_utc = _assume_naive_is_utc_hour(hour_dt)
        present.add(hour_utc)
        # Treat started as noncomplete so stale starts get gap-filled
        if status in ("partial", "error", "started"):
            noncomplete.add(hour_utc)

    return present, noncomplete


# -----------------------------------------------------------------------------
# Prefix rendering
# -----------------------------------------------------------------------------

def render_hourly_prefix(prefix_template: str, hour_utc: datetime) -> str:
    _assert_utc_hour(hour_utc)

    yyyy = f"{hour_utc.year:04d}"
    mm = f"{hour_utc.month:02d}"
    dd = f"{hour_utc.day:02d}"
    hh = f"{hour_utc.hour:02d}"

    out = (
        prefix_template
        .replace("{yyyy}", yyyy)
        .replace("{mm}", mm)
        .replace("{dd}", dd)
        .replace("{hh}", hh)
    )

    # Ensure it ends with "/" so listing works predictably
    if not out.endswith("/"):
        out += "/"
    return out


# -----------------------------------------------------------------------------
# Time helpers
# -----------------------------------------------------------------------------

def _to_utc_hour_start(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    else:
        dt = dt.astimezone(timezone.utc)
    return dt.replace(minute=0, second=0, microsecond=0)


def _assume_naive_is_utc_hour(dt: datetime) -> datetime:
    if dt.tzinfo is not None:
        dt = dt.astimezone(timezone.utc)
    else:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.replace(minute=0, second=0, microsecond=0)


def _assert_utc_hour(dt: datetime) -> None:
    if dt.tzinfo is None:
        raise ValueError("datetime must be tz-aware UTC")
    if dt.tzinfo != timezone.utc:
        raise ValueError("datetime must be in UTC timezone")
    if (dt.minute, dt.second, dt.microsecond) != (0, 0, 0):
        raise ValueError("datetime must be truncated to hour start")
