#!/usr/bin/env python3
"""
Ingest AWS WAF logs from S3 into MySQL waf_raw (SentinelWAF).

Design rules:
- NO embedded DB credentials. Always use backend/lib/var.py DB_CONNECT via lib.db.mysql_connect().
- NO CLI args. All config via variables below.
- Intended to run on EC2 inside sentinelwaf VPC (instance profile creds).

Cross-account:
- EC2 runs in sentinelwaf account using instance profile role.
- Script assumes the client's integration role (ASSUME_ROLE_ARN) to access client S3 bucket.

Cost-conscious:
- Prefer hourly prefix listing using S3_PREFIX_TEMPLATE (recommended).
- Hard caps on objects and size.
"""

from __future__ import annotations

import gzip
import hashlib
import io
import ipaddress
import json
import sys
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

# ---- Make sure we can import backend/lib/* consistently ----
repo_root = Path(__file__).resolve().parents[2]
backend_dir = repo_root / "backend"
sys.path.insert(0, str(backend_dir))

from backend.lib.var import get_pipeline
from backend.lib.db import mysql_connect  # uses DB_CONNECT from backend.lib.var


# =========================
# CONFIG (edit these)
# =========================

# Which DB connection profile to use from DB_CONNECT
PIPE = get_pipeline()          # "dev" | "stg" | "prd"
DB_SCHEMA = "t_env"   # schema containing waf_raw

AWS_REGION = "us-east-1"
S3_BUCKET = "logs-waf-envision"

# Recommended: hourly prefix mode (cheap LISTs).
S3_PREFIX_TEMPLATE = "waf-logs/waf-logs-envision/%Y/%m/%d/%H/"  # set non-empty to enable hourly mode
TEMPLATE_VARS = {}

# Fallback: broad prefix root (more LIST cost). Used only if TEMPLATE is empty.
S3_PREFIX_ROOT = "waf-logs/waf-logs-envision/"

# Cross-account assume role (client integration role in the client's account)
ASSUME_ROLE_ARN = "arn:aws:iam::396014416601:role/SentinelWAF-Integration"
ASSUME_ROLE_SESSION_NAME = "sentinelwaf-wafraw-ingest"
ASSUME_ROLE_EXTERNAL_ID = "sentinelwaf-envisiondata-dev-Rj1iIeJ3ZTBJC0JWgQRoOlXB"   # set to None if not used

# Smoketest window
HOURS_BACK = 6

# Guardrails
MAX_OBJECTS_TOTAL = 2000
MAX_OBJECTS_PER_PREFIX = 250
MAX_BYTES_PER_OBJECT = 250_000_000  # compressed bytes safety cap (250MB)

# Insert behavior
BATCH_SIZE = 1000
DRY_RUN = False
VERBOSE_EVERY_N = 20000

# Debugging
PRINT_CALLER_IDENTITY = True

# =========================
# END CONFIG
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


def assumed_session(region_name: str) -> boto3.session.Session:
    """
    Build a boto3 Session using assumed-role credentials (cross-account).
    If ASSUME_ROLE_ARN is empty, returns a normal Session using instance profile creds.
    """
    base_sess = boto3.session.Session(region_name=region_name)

    if not ASSUME_ROLE_ARN or not ASSUME_ROLE_ARN.strip():
        return base_sess

    sts = base_sess.client("sts")
    kwargs: Dict[str, Any] = {
        "RoleArn": ASSUME_ROLE_ARN,
        "RoleSessionName": ASSUME_ROLE_SESSION_NAME,
    }
    if ASSUME_ROLE_EXTERNAL_ID:
        kwargs["ExternalId"] = ASSUME_ROLE_EXTERNAL_ID

    resp = sts.assume_role(**kwargs)
    c = resp["Credentials"]

    return boto3.session.Session(
        aws_access_key_id=c["AccessKeyId"],
        aws_secret_access_key=c["SecretAccessKey"],
        aws_session_token=c["SessionToken"],
        region_name=region_name,
    )


def s3_client():
    """
    Returns an S3 client using assumed-role creds (if configured).
    """
    sess = assumed_session(AWS_REGION)

    # Slightly more resilient/efficient network behavior; no retries explosion
    cfg = Config(retries={"max_attempts": 5, "mode": "standard"})

    return sess.client("s3", config=cfg)


def print_identity(label: str, sess: boto3.session.Session) -> None:
    try:
        arn = sess.client("sts").get_caller_identity().get("Arn")
        print(f"[info] {label} caller_arn={arn}")
    except Exception as e:
        print(f"[warn] unable to get caller identity for {label}: {e}")


def list_objects_limited(s3, bucket: str, prefix: str, max_keys: int) -> List[Dict[str, Any]]:
    """List up to max_keys objects under prefix."""
    out: List[Dict[str, Any]] = []
    token = None

    while True:
        remaining = max_keys - len(out)
        if remaining <= 0:
            return out

        kwargs = dict(Bucket=bucket, Prefix=prefix, MaxKeys=min(1000, remaining))
        if token:
            kwargs["ContinuationToken"] = token

        resp = s3.list_objects_v2(**kwargs)
        out.extend(resp.get("Contents", []))

        if not resp.get("IsTruncated"):
            return out

        token = resp.get("NextContinuationToken")
        if not token:
            return out


def list_recent_objects_fallback(
    s3,
    bucket: str,
    prefix_root: str,
    cutoff_utc: datetime,
    max_total: int,
) -> List[Dict[str, Any]]:
    """Fallback: paginator under a broad prefix; keep only LastModified >= cutoff; capped."""
    out: List[Dict[str, Any]] = []
    paginator = s3.get_paginator("list_objects_v2")

    for page in paginator.paginate(Bucket=bucket, Prefix=prefix_root):
        for obj in page.get("Contents", []):
            if obj["LastModified"] >= cutoff_utc:
                out.append(obj)
                if len(out) >= max_total:
                    return out

    return out


def build_hourly_prefixes(now_utc: datetime, hours_back: int) -> List[str]:
    prefixes: List[str] = []
    for i in range(hours_back, -1, -1):
        t = now_utc - timedelta(hours=i)
        p = t.strftime(S3_PREFIX_TEMPLATE)
        if TEMPLATE_VARS:
            p = p.format(**TEMPLATE_VARS)
        prefixes.append(p)

    # de-dupe preserving order
    seen = set()
    out: List[str] = []
    for p in prefixes:
        if p not in seen:
            out.append(p)
            seen.add(p)
    return out


def iter_lines_from_s3_object(s3, bucket: str, key: str, max_bytes: int) -> Iterable[bytes]:
    head = s3.head_object(Bucket=bucket, Key=key)
    size = int(head.get("ContentLength", 0))
    if size > max_bytes:
        raise RuntimeError(f"Object too large (compressed={size} bytes): s3://{bucket}/{key}")

    resp = s3.get_object(Bucket=bucket, Key=key)
    body = resp["Body"].read()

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
            v = (h.get("value") or "").strip()
            return v or None
    return None


def pack_ip(ip_str: str) -> bytes:
    return ipaddress.ip_address(ip_str).packed


def parse_waf_record_to_row(rec: Dict[str, Any]) -> Optional[WafRawRow]:
    http_req = rec.get("httpRequest") or {}

    client_ip = http_req.get("clientIp")
    uri = http_req.get("uri")
    method = http_req.get("httpMethod")
    action = rec.get("action")

    if not client_ip or not uri or not method or not action:
        return None

    ts_ms = rec.get("timestamp")
    if not isinstance(ts_ms, (int, float)):
        return None

    log_ts = datetime.fromtimestamp(ts_ms / 1000.0, tz=timezone.utc)

    headers = http_req.get("headers") or []
    host = find_header(headers, "host")
    user_agent = find_header(headers, "user-agent")

    country = http_req.get("country")
    country_code = (str(country).strip()[:2] if country else None)

    rule_id = rec.get("terminatingRuleId") or rec.get("ruleId")
    rule_id = (str(rule_id).strip()[:128] if rule_id else None)

    raw_json_str = json.dumps(rec, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    event_hash = hashlib.sha256(raw_json_str.encode("utf-8")).digest()

    return WafRawRow(
        log_timestamp=log_ts,
        client_ip_packed=pack_ip(str(client_ip)),
        http_method=str(method)[:10],
        host=(str(host)[:255] if host else None),
        uri=str(uri)[:2048],
        user_agent=(str(user_agent)[:1024] if user_agent else None),
        rule_id=rule_id,
        action=str(action)[:32],
        country_code=country_code,
        raw_json=raw_json_str,
        event_hash=event_hash,
    )


def insert_batch(conn, rows: List[WafRawRow]) -> Tuple[int, int]:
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
            r.log_timestamp.replace(tzinfo=None),  # store UTC as naive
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
    rc = max(cur.rowcount, 0)
    cur.close()
    return (len(rows), rc)


def main() -> int:
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(hours=HOURS_BACK)

    print(f"[info] PIPE={PIPE} DB_SCHEMA={DB_SCHEMA}")
    print(f"[info] now_utc={now.isoformat()} cutoff_utc={cutoff.isoformat()}")
    print(f"[info] bucket=s3://{S3_BUCKET} region={AWS_REGION}")
    print(f"[info] prefix_template={'(set)' if S3_PREFIX_TEMPLATE.strip() else '(empty)'} prefix_root={S3_PREFIX_ROOT}")
    print(f"[info] assume_role_arn={ASSUME_ROLE_ARN or '(none)'} external_id={'(set)' if ASSUME_ROLE_EXTERNAL_ID else '(none)'}")

    # Identity prints (base vs assumed)
    if PRINT_CALLER_IDENTITY:
        base_sess = boto3.session.Session(region_name=AWS_REGION)
        print_identity("base", base_sess)
        assumed_sess = assumed_session(AWS_REGION)
        print_identity("assumed", assumed_sess)

    s3 = s3_client()

    objects: List[Dict[str, Any]] = []

    try:
        if S3_PREFIX_TEMPLATE.strip():
            prefixes = build_hourly_prefixes(now, HOURS_BACK)
            print(f"[info] hourly_prefix_mode enabled; prefixes={len(prefixes)}")

            total_listed = 0
            for p in prefixes:
                if total_listed >= MAX_OBJECTS_TOTAL:
                    break

                objs = list_objects_limited(
                    s3,
                    S3_BUCKET,
                    p,
                    max_keys=min(MAX_OBJECTS_PER_PREFIX, MAX_OBJECTS_TOTAL - total_listed),
                )
                total_listed += len(objs)

                for obj in objs:
                    if obj["LastModified"] >= cutoff:
                        objects.append(obj)

            print(f"[info] listed_total={total_listed} kept_after_cutoff={len(objects)}")
        else:
            print("[warn] S3_PREFIX_TEMPLATE empty; using fallback root listing (higher S3 LIST cost).")
            objects = list_recent_objects_fallback(
                s3, S3_BUCKET, S3_PREFIX_ROOT, cutoff, MAX_OBJECTS_TOTAL
            )
            print(f"[info] kept_recent_objects={len(objects)} (cap={MAX_OBJECTS_TOTAL})")
    except ClientError as e:
        code = e.response.get("Error", {}).get("Code")
        msg = e.response.get("Error", {}).get("Message")
        print(f"[error] AWS ClientError during S3 listing: {code}: {msg}")
        raise

    if not objects:
        print("[done] no recent objects found")
        return 0

    objects.sort(key=lambda o: o["LastModified"])

    total_lines = 0
    total_parsed = 0
    total_dropped = 0
    total_attempted = 0
    total_inserted_approx = 0

    conn = None
    if not DRY_RUN:
        conn = mysql_connect(PIPE, DB_SCHEMA)

    batch: List[WafRawRow] = []

    try:
        for i, obj in enumerate(objects, start=1):
            key = obj["Key"]
            lm = obj["LastModified"]
            print(f"[info] ({i}/{len(objects)}) get {key} last_modified={lm.isoformat()}")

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
    print(f"  lines_seen:        {total_lines}")
    print(f"  parsed_ok:         {total_parsed}")
    print(f"  dropped:           {total_dropped}")
    if DRY_RUN:
        print("  dry_run:           True (no DB writes)")
    else:
        print(f"  attempted_inserts: {total_attempted}")
        print(f"  inserted_approx:   {total_inserted_approx} (driver-dependent with ON DUP KEY)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
