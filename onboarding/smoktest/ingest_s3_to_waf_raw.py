#!/usr/bin/env python3
"""
Ingest AWS WAF logs from S3 into MySQL table waf_raw.

- Assumes role (IAM role access is already worked out).
- Lists S3 objects under a prefix and filters by LastModified >= cutoff.
- Supports .gz (typical Firehose delivery) and plain text.
- Parses newline-delimited JSON records.
- Inserts into waf_raw with idempotency using event_hash (SHA-256).
- No CLI args: configure via variables below.

Requirements:
  pip install boto3 mysql-connector-python

Notes on WAF log structure:
  Typical fields used here:
    - record["timestamp"] (epoch ms)
    - record["action"]
    - record["httpRequest"]["clientIp"]
    - record["httpRequest"]["httpMethod"]
    - record["httpRequest"]["uri"]
    - record["httpRequest"]["country"]
    - record["httpRequest"]["headers"] -> find Host/User-Agent
    - record["terminatingRuleId"] (if present)
"""

from __future__ import annotations

import boto3
import gzip
import io
import ipaddress
import json
import hashlib
import sys
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Iterable, List, Optional, Tuple

import mysql.connector


# =========================
# CONFIG (edit these)
# =========================

AWS_REGION = "us-east-1"  # region of the S3 bucket / Firehose destination
ASSUME_ROLE_ARN = "arn:aws:iam::396014416601:role/SentinelWAF-Integration"
ASSUME_ROLE_SESSION_NAME = "sentinelwaf-wafraw-ingest"
ASSUME_ROLE_EXTERNAL_ID = "sentinelwaf-envisiondata-dev-Rj1iIeJ3ZTBJC0JWgQRoOlXB"   # if you are using external id (recommended)

S3_BUCKET = "your-waf-logs-bucket"
S3_PREFIX = "AWSLogs/youracct/WAFLogs/us-east-1/"  # example; set to your real prefix

# Ingest window control
HOURS_BACK = 24               # only ingest objects last-modified within this many hours
MAX_OBJECTS = 5000            # hard stop to prevent accidental bucket-wide ingestion
MAX_BYTES_PER_OBJECT = 250_000_000  # 250MB safety limit (compressed size); adjust if needed

# MySQL connection
MYSQL_HOST = "127.0.0.1"
MYSQL_PORT = 3306
MYSQL_USER = "root"
MYSQL_PASSWORD = "changeme"
MYSQL_DATABASE = "t_env"  # or whatever tenant DB/schema holds waf_raw for envisiondata

BATCH_SIZE = 2000

DRY_RUN = False              # True: parse + count only; no DB inserts
VERBOSE_EVERY_N = 20000       # progress log every N parsed records

# =========================
# End config
# =========================


@dataclass
class WafRawRow:
    log_timestamp: datetime
    client_ip_packed: bytes
    http_method: str
    host: Optional[str]
    uri: str
    user_agent: Optional[str]
    rule_id: Optional[str]
    action: str
    country_code: Optional[str]
    raw_json: str
    event_hash: bytes  # 32 bytes


def assume_role_session(region: str, role_arn: str, session_name: str) -> boto3.session.Session:
    sts = boto3.client("sts", region_name=region)
    resp = sts.assume_role(RoleArn=role_arn, RoleSessionName=session_name)
    creds = resp["Credentials"]
    return boto3.session.Session(
        aws_access_key_id=creds["AccessKeyId"],
        aws_secret_access_key=creds["SecretAccessKey"],
        aws_session_token=creds["SessionToken"],
        region_name=region,
    )


def list_recent_objects(
    s3_client,
    bucket: str,
    prefix: str,
    cutoff_utc: datetime,
    max_objects: int
) -> List[Dict[str, Any]]:
    paginator = s3_client.get_paginator("list_objects_v2")
    objects: List[Dict[str, Any]] = []

    for page in paginator.paginate(Bucket=bucket, Prefix=prefix):
        for obj in page.get("Contents", []):
            # LastModified is timezone-aware (UTC)
            if obj["LastModified"] >= cutoff_utc:
                objects.append(obj)
                if len(objects) >= max_objects:
                    return objects

    return objects


def iter_lines_from_s3_object(s3_client, bucket: str, key: str, max_bytes: int) -> Iterable[bytes]:
    head = s3_client.head_object(Bucket=bucket, Key=key)
    size = int(head.get("ContentLength", 0))
    if size > max_bytes:
        raise RuntimeError(f"Object too large (compressed size={size}): s3://{bucket}/{key}")

    resp = s3_client.get_object(Bucket=bucket, Key=key)
    body = resp["Body"].read()

    # Detect gzip by magic header (or .gz extension)
    is_gz = key.endswith(".gz") or (len(body) >= 2 and body[0] == 0x1F and body[1] == 0x8B)
    if is_gz:
        with gzip.GzipFile(fileobj=io.BytesIO(body)) as gz:
            for line in gz:
                yield line
    else:
        for line in io.BytesIO(body):
            yield line


def find_header(headers: List[Dict[str, str]], name_lower: str) -> Optional[str]:
    for h in headers or []:
        n = (h.get("name") or "").strip().lower()
        if n == name_lower:
            return (h.get("value") or "").strip() or None
    return None


def pack_ip(ip_str: str) -> bytes:
    ip_obj = ipaddress.ip_address(ip_str)
    return ip_obj.packed  # 4 bytes IPv4, 16 bytes IPv6; MySQL VARBINARY(16) accepts both


def parse_waf_record_to_row(rec: Dict[str, Any]) -> Optional[WafRawRow]:
    # Basic sanity checks
    http_req = rec.get("httpRequest") or {}
    client_ip = http_req.get("clientIp")
    uri = http_req.get("uri")
    method = http_req.get("httpMethod")
    action = rec.get("action")

    if not client_ip or not uri or not method or not action:
        return None

    # timestamp is usually epoch ms in WAF logs
    ts_ms = rec.get("timestamp")
    if isinstance(ts_ms, (int, float)):
        log_ts = datetime.fromtimestamp(ts_ms / 1000.0, tz=timezone.utc)
    else:
        # fallback: try "time" string if present; otherwise drop
        return None

    headers = http_req.get("headers") or []
    host = find_header(headers, "host")
    user_agent = find_header(headers, "user-agent")

    country = http_req.get("country")
    if country is not None:
        country = str(country).strip() or None
        if country and len(country) != 2:
            # keep it, but don’t pretend it’s ISO2 if it isn’t
            pass

    rule_id = rec.get("terminatingRuleId") or rec.get("ruleId")
    if rule_id is not None:
        rule_id = str(rule_id).strip() or None

    # Canonical JSON for stable hashing + storage
    raw_json_str = json.dumps(rec, sort_keys=True, separators=(",", ":"), ensure_ascii=False)

    # event_hash: hash the canonical JSON. This is robust and simple.
    event_hash = hashlib.sha256(raw_json_str.encode("utf-8")).digest()

    return WafRawRow(
        log_timestamp=log_ts,  # stored as UTC; you can present in local later
        client_ip_packed=pack_ip(str(client_ip)),
        http_method=str(method)[:10],
        host=(str(host)[:255] if host else None),
        uri=str(uri)[:2048],
        user_agent=(str(user_agent)[:1024] if user_agent else None),
        rule_id=(str(rule_id)[:128] if rule_id else None),
        action=str(action)[:32],
        country_code=(str(country)[:2] if country else None),
        raw_json=raw_json_str,
        event_hash=event_hash,
    )


def mysql_connect():
    return mysql.connector.connect(
        host=MYSQL_HOST,
        port=MYSQL_PORT,
        user=MYSQL_USER,
        password=MYSQL_PASSWORD,
        database=MYSQL_DATABASE,
        autocommit=False,
    )


def insert_batch(conn, rows: List[WafRawRow]) -> Tuple[int, int]:
    """
    Returns (attempted, inserted_approx).
    With ON DUPLICATE KEY UPDATE as a no-op, rowcount behavior can vary by driver.
    We'll compute inserted_approx as cursor.rowcount when possible, but treat as best-effort.
    """
    if not rows:
        return (0, 0)

    sql = """
    INSERT INTO waf_raw
      (log_timestamp, client_ip, http_method, host, uri, user_agent, rule_id, action, country_code, raw_json, event_hash)
    VALUES
      (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
    ON DUPLICATE KEY UPDATE
      event_hash = event_hash
    """

    vals = [
        (
            r.log_timestamp.replace(tzinfo=None),  # store naive datetime in UTC
            r.client_ip_packed,
            r.http_method,
            r.host,
            r.uri,
            r.user_agent,
            r.rule_id,
            r.action,
            r.country_code,
            r.raw_json,
            r.event_hash,
        )
        for r in rows
    ]

    cur = conn.cursor()
    cur.executemany(sql, vals)
    conn.commit()
    inserted_approx = max(cur.rowcount, 0)
    cur.close()
    return (len(rows), inserted_approx)


def main() -> int:
    cutoff = datetime.now(timezone.utc) - timedelta(hours=HOURS_BACK)
    print(f"[info] cutoff_utc={cutoff.isoformat()} prefix=s3://{S3_BUCKET}/{S3_PREFIX}")

    sess = assume_role_session(AWS_REGION, ASSUME_ROLE_ARN, ASSUME_ROLE_SESSION_NAME)
    s3 = sess.client("s3")

    objs = list_recent_objects(s3, S3_BUCKET, S3_PREFIX, cutoff, MAX_OBJECTS)
    objs.sort(key=lambda o: o["LastModified"])

    print(f"[info] recent_objects={len(objs)} (MAX_OBJECTS={MAX_OBJECTS})")
    if not objs:
        return 0

    total_lines = 0
    total_parsed = 0
    total_dropped = 0
    total_attempted = 0
    total_inserted_approx = 0

    conn = None
    if not DRY_RUN:
        conn = mysql_connect()

    batch: List[WafRawRow] = []

    try:
        for i, obj in enumerate(objs, start=1):
            key = obj["Key"]
            lm = obj["LastModified"]
            print(f"[info] ({i}/{len(objs)}) reading {key} last_modified={lm.isoformat()}")

            for line in iter_lines_from_s3_object(s3, S3_BUCKET, key, MAX_BYTES_PER_OBJECT):
                total_lines += 1
                line = line.strip()
                if not line:
                    continue

                try:
                    rec = json.loads(line)
                except json.JSONDecodeError:
                    total_dropped += 1
                    continue

                row = parse_waf_record_to_row(rec)
                if row is None:
                    total_dropped += 1
                    continue

                total_parsed += 1
                batch.append(row)

                if VERBOSE_EVERY_N and (total_parsed % VERBOSE_EVERY_N == 0):
                    print(f"[progress] parsed={total_parsed} dropped={total_dropped} lines={total_lines}")

                if len(batch) >= BATCH_SIZE:
                    if DRY_RUN:
                        batch.clear()
                    else:
                        attempted, inserted_approx = insert_batch(conn, batch)
                        total_attempted += attempted
                        total_inserted_approx += inserted_approx
                        batch.clear()

        # flush remainder
        if batch:
            if DRY_RUN:
                batch.clear()
            else:
                attempted, inserted_approx = insert_batch(conn, batch)
                total_attempted += attempted
                total_inserted_approx += inserted_approx
                batch.clear()

    finally:
        if conn is not None:
            conn.close()

    print("[done]")
    print(f"  lines_seen:          {total_lines}")
    print(f"  parsed_ok:           {total_parsed}")
    print(f"  dropped:             {total_dropped}")
    if DRY_RUN:
        print("  dry_run:             True (no DB writes)")
    else:
        print(f"  attempted_inserts:   {total_attempted}")
        print(f"  inserted_approx:     {total_inserted_approx} (driver-dependent with ON DUP KEY)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
