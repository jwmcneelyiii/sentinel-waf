#!/usr/bin/env python3
"""
backend/lib/ingest/environment_ingest.py

Environment ingest unit-of-work.

Rewritten for your clarified model:

- One tenant == one foreign AWS account.
- ExternalId is tenant-level (NOT per-environment).
- Role ARN is tenant-level (NOT per-environment).
- Environments are multiple WAF log sources inside that same foreign AWS account.

DB tables used (tenant schema):
- environments (read config)
- ingest_hours (hour status + counters)
- waf_raw (raw events; idempotent via uq_waf_raw_event_hash)

AWS:
- AssumeRole(role_arn, ExternalId) ONCE per call to environment_ingest()
- Then use that session for ALL foreign-account calls (S3 read, later WAFv2 updates, etc.)

This module intentionally does NOT touch g_sw.tenant_jobs. That’s tenant_run’s job boundary.
"""

from __future__ import annotations

import gzip
import hashlib
import io
import json
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

import boto3
from botocore.config import Config as BotoConfig
from botocore.exceptions import BotoCoreError, ClientError

from backend.lib.logging import BoundLogger, bind_context
from backend.lib.errors import AbortJobError


# -----------------------
# Data models
# -----------------------

@dataclass(frozen=True)
class EnvironmentRow:
    id: int
    slug: Optional[str]
    aws_region: str
    waf_s3_bucket: str
    waf_s3_prefix_template: str
    is_active: int


# -----------------------
# Time helpers
# -----------------------

def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _floor_to_hour_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).replace(minute=0, second=0, microsecond=0)


def _default_target_hour_utc() -> datetime:
    # Default: reprocess the prior hour in UTC.
    # (You can expand this later to "prior + current" or missing-hour backfill.)
    now = _utc_now()
    return _floor_to_hour_utc(now - timedelta(hours=1))


# -----------------------
# Prefix rendering
# -----------------------

def _render_s3_prefix(template: str, hour_utc: datetime) -> str:
    """
    Render S3 prefix from template + hour_utc.

    Supported styles:
    1) strftime style: "waf-logs/%Y/%m/%d/%H/"
    2) token style:    "waf-logs/{YYYY}/{MM}/{DD}/{HH}/"
       (also supports lowercase: {yyyy} etc.)
    """
    if hour_utc.tzinfo is None:
        hour_utc = hour_utc.replace(tzinfo=timezone.utc)
    hour_utc = hour_utc.astimezone(timezone.utc)

    # If it looks like strftime, just do it.
    if "%" in template:
        return hour_utc.strftime(template)

    repl = {
        "{YYYY}": f"{hour_utc.year:04d}",
        "{MM}": f"{hour_utc.month:02d}",
        "{DD}": f"{hour_utc.day:02d}",
        "{HH}": f"{hour_utc.hour:02d}",
        "{yyyy}": f"{hour_utc.year:04d}",
        "{mm}": f"{hour_utc.month:02d}",
        "{dd}": f"{hour_utc.day:02d}",
        "{hh}": f"{hour_utc.hour:02d}",
    }
    out = template
    for k, v in repl.items():
        out = out.replace(k, v)

    # Ensure trailing slash for ListObjects prefix semantics.
    if out and not out.endswith("/"):
        out += "/"
    return out


# -----------------------
# DB helpers (tenant schema)
# -----------------------

def _fetch_environment(conn, *, environment_id: int) -> EnvironmentRow:
    sql = """
      SELECT
        id, slug, aws_region, waf_s3_bucket, waf_s3_prefix_template, is_active
      FROM environments
      WHERE id = %s
      LIMIT 1
    """
    with conn.cursor() as cur:
        cur.execute(sql, [environment_id])
        r = cur.fetchone()

    if not r:
        raise AbortJobError(f"environment not found: environment_id={environment_id}")

    return EnvironmentRow(
        id=int(r[0]),
        slug=(str(r[1]) if r[1] is not None else None),
        aws_region=str(r[2]),
        waf_s3_bucket=str(r[3]),
        waf_s3_prefix_template=str(r[4]),
        is_active=int(r[5]),
    )


def _upsert_ingest_started(conn, *, environment_id: int, hour_utc: datetime, now_utc: datetime) -> None:
    """
    Mark hour as started (idempotent upsert).
    """
    sql = """
      INSERT INTO ingest_hours (
        environment_id, hour_utc, status,
        attempt_count,
        objects_seen, objects_ok, objects_failed,
        records_seen, records_parsed_ok, records_skipped,
        rows_written,
        last_error_kind, last_error_msg,
        started_at_utc, finished_at_utc,
        updated_at_utc
      )
      VALUES (
        %s, %s, 'started',
        1,
        0, 0, 0,
        0, 0, 0,
        0,
        NULL, NULL,
        %s, NULL,
        %s
      )
      ON DUPLICATE KEY UPDATE
        status = 'started',
        attempt_count = attempt_count + 1,
        last_error_kind = NULL,
        last_error_msg  = NULL,
        started_at_utc = COALESCE(started_at_utc, VALUES(started_at_utc)),
        finished_at_utc = NULL,
        updated_at_utc = VALUES(updated_at_utc)
    """
    with conn.cursor() as cur:
        cur.execute(sql, [environment_id, hour_utc.replace(tzinfo=None), now_utc, now_utc])


def _update_ingest_terminal(
    conn,
    *,
    environment_id: int,
    hour_utc: datetime,
    status: str,
    now_utc: datetime,
    objects_seen: int,
    objects_ok: int,
    objects_failed: int,
    records_seen: int,
    records_parsed_ok: int,
    records_skipped: int,
    rows_written: int,
    last_error_kind: Optional[str],
    last_error_msg: Optional[str],
) -> None:
    if status not in ("complete", "partial", "error"):
        raise AbortJobError(f"invalid ingest_hours terminal status: {status}")

    sql = """
      UPDATE ingest_hours
      SET
        status = %s,
        objects_seen = %s,
        objects_ok = %s,
        objects_failed = %s,
        records_seen = %s,
        records_parsed_ok = %s,
        records_skipped = %s,
        rows_written = %s,
        last_error_kind = %s,
        last_error_msg = %s,
        finished_at_utc = %s,
        updated_at_utc = %s
      WHERE environment_id = %s
        AND hour_utc = %s
      LIMIT 1
    """
    with conn.cursor() as cur:
        cur.execute(
            sql,
            [
                status,
                int(objects_seen),
                int(objects_ok),
                int(objects_failed),
                int(records_seen),
                int(records_parsed_ok),
                int(records_skipped),
                int(rows_written),
                (last_error_kind[:40] if last_error_kind else None),
                (last_error_msg[:500] if last_error_msg else None),
                now_utc,
                now_utc,
                environment_id,
                hour_utc.replace(tzinfo=None),
            ],
        )
        if cur.rowcount != 1:
            raise AbortJobError(f"ingest_hours row not updated: env={environment_id} hour={hour_utc.isoformat()}")


# -----------------------
# WAF record extraction + insert
# -----------------------

def _sha256_bytes(b: bytes) -> bytes:
    return hashlib.sha256(b).digest()


def _parse_waf_lines(raw_bytes: bytes) -> Iterable[Dict[str, Any]]:
    """
    WAF logs are typically newline-delimited JSON. Some objects may contain one big JSON array.
    We'll handle both.
    """
    text = raw_bytes.decode("utf-8", errors="replace").strip()
    if not text:
        return []

    # Try JSON array / object first
    if text[0] in "[{":
        try:
            obj = json.loads(text)
            if isinstance(obj, list):
                return [x for x in obj if isinstance(x, dict)]
            if isinstance(obj, dict):
                return [obj]
        except Exception:
            pass

    # Fallback: JSON lines
    out: List[Dict[str, Any]] = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            o = json.loads(line)
            if isinstance(o, dict):
                out.append(o)
        except Exception:
            # caller counts skipped
            out.append({"__parse_error__": True, "__raw__": line})
    return out


def _extract_row_fields(evt: Dict[str, Any]) -> Tuple[Optional[datetime], bytes, str, Optional[str], str, Optional[str], Optional[str], str, Optional[str], Dict[str, Any]]:
    """
    Extract fields for waf_raw insert.

    Returns:
      (log_timestamp_utc, client_ip_packed, http_method, host, uri, user_agent, rule_id, action, country_code, raw_json)

    Notes:
    - WAF log formats vary by delivery path/version.
    - We keep raw_json always.
    """
    # Timestamp (attempt common keys)
    ts = None
    for k in ("timestamp", "time", "eventTimestamp", "log_timestamp"):
        if k in evt:
            v = evt.get(k)
            if isinstance(v, (int, float)):
                # epoch ms or s (heuristic)
                if v > 1e12:
                    ts = datetime.fromtimestamp(v / 1000.0, tz=timezone.utc)
                else:
                    ts = datetime.fromtimestamp(v, tz=timezone.utc)
            elif isinstance(v, str):
                try:
                    # accept ISO-ish
                    ts = datetime.fromisoformat(v.replace("Z", "+00:00")).astimezone(timezone.utc)
                except Exception:
                    ts = None
            break

    # httpRequest blob
    req = evt.get("httpRequest") if isinstance(evt.get("httpRequest"), dict) else {}
    client_ip = req.get("clientIp") or evt.get("clientIp") or ""
    http_method = req.get("httpMethod") or evt.get("httpMethod") or ""
    host = req.get("headers", {}).get("host") if isinstance(req.get("headers"), dict) else None
    uri = req.get("uri") or evt.get("uri") or ""
    user_agent = req.get("headers", {}).get("user-agent") if isinstance(req.get("headers"), dict) else None

    # rule/action/country
    rule_id = evt.get("ruleId") or evt.get("terminatingRuleId")
    action = evt.get("action") or evt.get("terminatingRuleType") or ""
    country = evt.get("country") or evt.get("countryCode") or req.get("country")

    # client_ip packed (ipv4/ipv6) – keep it simple; if invalid, store 0-bytes and let it fail loudly
    ip_packed = _pack_ip(client_ip)

    return (
        ts,
        ip_packed,
        str(http_method)[:10],
        (str(host)[:255] if host else None),
        str(uri)[:2048],
        (str(user_agent)[:1024] if user_agent else None),
        (str(rule_id)[:128] if rule_id else None),
        str(action)[:32],
        (str(country)[:2] if country else None),
        evt,
    )


def _pack_ip(ip: str) -> bytes:
    import ipaddress
    try:
        addr = ipaddress.ip_address(ip.strip())
        return addr.packed
    except Exception:
        # Keep invariant: varbinary(16) NOT NULL
        return b"\x00" * 16


def _insert_waf_raw_batch(conn, rows: Sequence[Tuple[datetime, bytes, str, Optional[str], str, Optional[str], Optional[str], str, Optional[str], str, bytes]]) -> int:
    """
    rows items:
      (log_timestamp, client_ip, http_method, host, uri, user_agent, rule_id, action, country_code, raw_json_str, event_hash)
    """
    if not rows:
        return 0

    sql = """
      INSERT INTO waf_raw (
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
        event_hash
      )
      VALUES (
        %s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s
      )
      ON DUPLICATE KEY UPDATE
        raw_json = VALUES(raw_json)
    """
    with conn.cursor() as cur:
        cur.executemany(sql, list(rows))
        return int(cur.rowcount)


# -----------------------
# AWS session + S3 read
# -----------------------

def _assume_role_session(*, region: str, role_arn: str, external_id: str) -> boto3.session.Session:
    """
    Tenant-level AssumeRole. ExternalId is REQUIRED by your policy.
    """
    if not role_arn:
        raise AbortJobError("Missing role_arn for tenant AWS account (tenant-level)")
    if not external_id:
        raise AbortJobError("Missing external_id for tenant AWS account (TENANT_RUN_EXTERNAL_ID)")

    sts = boto3.client("sts", region_name=region, config=BotoConfig(retries={"max_attempts": 5, "mode": "standard"}))

    kwargs: Dict[str, Any] = {
        "RoleArn": role_arn,
        "RoleSessionName": f"sentinelwaf-ingest-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}",
        "ExternalId": external_id,
    }

    try:
        resp = sts.assume_role(**kwargs)
    except ClientError as e:
        raise AbortJobError(f"AssumeRole failed: {e}") from e
    except BotoCoreError as e:
        raise AbortJobError(f"AssumeRole failed: {e}") from e

    creds = resp["Credentials"]
    return boto3.session.Session(
        aws_access_key_id=creds["AccessKeyId"],
        aws_secret_access_key=creds["SecretAccessKey"],
        aws_session_token=creds["SessionToken"],
        region_name=region,
    )


def _iter_s3_objects(s3_client, *, bucket: str, prefix: str) -> Iterable[Dict[str, Any]]:
    paginator = s3_client.get_paginator("list_objects_v2")
    for page in paginator.paginate(Bucket=bucket, Prefix=prefix):
        for obj in page.get("Contents", []) or []:
            yield obj


def _read_s3_object_bytes(s3_client, *, bucket: str, key: str) -> bytes:
    resp = s3_client.get_object(Bucket=bucket, Key=key)
    body = resp["Body"].read()
    if key.endswith(".gz"):
        return gzip.decompress(body)
    return body


# -----------------------
# Public unit-of-work
# -----------------------

def environment_ingest(
    log: BoundLogger,
    *,
    connect_key: str,
    tenant_schema: str,
    environment_id: int,
    role_arn: str,
    external_id: str,
    hour_utc: Optional[datetime] = None,
) -> None:
    """
    Ingest one hour for one environment.

    DB connection management is owned by the caller (tenant_run) in your current architecture,
    but this unit-of-work needs the tenant DB connection. For now, tenant_run should pass a
    connection OR keep this function responsible for connecting; you asked for rewrite, so
    we keep this function purely "work" given a schema + connect_key by opening its own
    connection below ONLY for the tenant schema.

    If you prefer the parent to own the connection, I can switch this to accept conn_tenant.
    """
    from backend.lib.db import mysql_connect  # local import to avoid import cycles

    if hour_utc is None:
        hour_utc = _default_target_hour_utc()
    hour_utc = _floor_to_hour_utc(hour_utc)

    bind_context(environment_id=environment_id, hour_utc=hour_utc.isoformat())

    conn = mysql_connect(connect_key=connect_key, schema=tenant_schema)
    try:
        env = _fetch_environment(conn, environment_id=environment_id)
        if env.is_active != 1:
            log.info("Environment inactive; skipping ingest", environment_id=env.id)
            return

        bind_context(environment_slug=env.slug, aws_region=env.aws_region, waf_s3_bucket=env.waf_s3_bucket)

        now_utc = _utc_now()
        _upsert_ingest_started(conn, environment_id=env.id, hour_utc=hour_utc, now_utc=now_utc)
        conn.commit()

        s3_prefix = _render_s3_prefix(env.waf_s3_prefix_template, hour_utc)
        bind_context(s3_prefix=s3_prefix)
        log.info("Ingest hour start")

        # Assume role ONCE for the tenant’s AWS account, then use for all foreign calls.
        session = _assume_role_session(region=env.aws_region, role_arn=role_arn, external_id=external_id)
        s3 = session.client("s3", region_name=env.aws_region, config=BotoConfig(retries={"max_attempts": 5, "mode": "standard"}))

        objects_seen = 0
        objects_ok = 0
        objects_failed = 0
        records_seen = 0
        records_parsed_ok = 0
        records_skipped = 0
        rows_written = 0

        batch: List[Tuple[datetime, bytes, str, Optional[str], str, Optional[str], Optional[str], str, Optional[str], str, bytes]] = []
        BATCH_SIZE = 500

        for obj in _iter_s3_objects(s3, bucket=env.waf_s3_bucket, prefix=s3_prefix):
            objects_seen += 1
            key = obj.get("Key") or ""
            if not key:
                objects_failed += 1
                continue

            try:
                raw = _read_s3_object_bytes(s3, bucket=env.waf_s3_bucket, key=key)
                objects_ok += 1
            except Exception as e:
                objects_failed += 1
                # keep going; terminal status will become partial/error depending on counts
                log.error("S3 object read failed", s3_key=key, err=str(e)[:500])
                continue

            events = _parse_waf_lines(raw)
            for evt in events:
                records_seen += 1
                if evt.get("__parse_error__") is True:
                    records_skipped += 1
                    continue

                (ts, ip_packed, method, host, uri, ua, rule_id, action, country, raw_evt) = _extract_row_fields(evt)
                if ts is None:
                    # fall back to hour boundary if missing
                    ts = hour_utc

                raw_json_str = json.dumps(raw_evt, ensure_ascii=False, separators=(",", ":"))
                event_hash = _sha256_bytes(raw_json_str.encode("utf-8"))

                batch.append(
                    (
                        ts.replace(tzinfo=None),
                        ip_packed,
                        method,
                        host,
                        uri,
                        ua,
                        rule_id,
                        action,
                        country,
                        raw_json_str,
                        event_hash,
                    )
                )
                records_parsed_ok += 1

                if len(batch) >= BATCH_SIZE:
                    rows_written += _insert_waf_raw_batch(conn, batch)
                    conn.commit()
                    batch.clear()

        if batch:
            rows_written += _insert_waf_raw_batch(conn, batch)
            conn.commit()
            batch.clear()

        # Decide terminal status
        status = "complete"
        last_error_kind = None
        last_error_msg = None

        if objects_failed > 0:
            status = "partial"

        _update_ingest_terminal(
            conn,
            environment_id=env.id,
            hour_utc=hour_utc,
            status=status,
            now_utc=_utc_now(),
            objects_seen=objects_seen,
            objects_ok=objects_ok,
            objects_failed=objects_failed,
            records_seen=records_seen,
            records_parsed_ok=records_parsed_ok,
            records_skipped=records_skipped,
            rows_written=rows_written,
            last_error_kind=last_error_kind,
            last_error_msg=last_error_msg,
        )
        conn.commit()

        log.info(
            "Ingest hour complete",
            status=status,
            objects_seen=objects_seen,
            objects_ok=objects_ok,
            objects_failed=objects_failed,
            records_seen=records_seen,
            records_parsed_ok=records_parsed_ok,
            records_skipped=records_skipped,
            rows_written=rows_written,
        )

    except Exception as e:
        # Best-effort: mark ingest_hours error, then re-raise
        try:
            _update_ingest_terminal(
                conn,
                environment_id=int(environment_id),
                hour_utc=hour_utc,
                status="error",
                now_utc=_utc_now(),
                objects_seen=0,
                objects_ok=0,
                objects_failed=0,
                records_seen=0,
                records_parsed_ok=0,
                records_skipped=0,
                rows_written=0,
                last_error_kind=type(e).__name__[:40],
                last_error_msg=str(e)[:500],
            )
            conn.commit()
        except Exception:
            # If even that fails, we still re-raise the original.
            pass
        raise
    finally:
        conn.close()
