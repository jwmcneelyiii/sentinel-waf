#!/usr/bin/env python3
"""
SentinelWAF customer integration smoketest (assume-role + S3 logs + WAF reads).

Safe by default:
- Only READ operations unless DO_WRITE_NOOP_UPDATES = True

What it tests:
1) STS AssumeRole into customer role (ExternalId)
2) S3: list newest object under prefix; download + show first N lines (handles .gz)
3) WAF: GetLoggingConfiguration for WebACL ARN
4) WAF: GetIPSet (v4 + v6) and optionally no-op UpdateIPSet to prove perms
5) WAF: GetRegexPatternSet and optionally no-op UpdateRegexPatternSet to prove perms
"""

import json
import gzip
import io
import sys
from datetime import datetime, timezone

import boto3
from botocore.exceptions import ClientError


# =========================
# CONFIG (EDIT THESE)
# =========================

# Customer role to assume (in customer account)
CUSTOMER_ROLE_ARN = "arn:aws:iam::123456789012:role/SentinelWAF-Integration"
EXTERNAL_ID = "sentinelwaf-envisiondata-dev-Rj1iIeJ3ZTBJC0JWgQRoOlXB"

# Your EnvisionData pilot WebACL (CloudFront scope => region must be us-east-1 for WAFv2 API calls)
WEB_ACL_ARN = "arn:aws:wafv2:us-east-1:396014416601:global/webacl/envision_waf/1bfa848e-ebee-4b1b-9126-0534ebd2f69b"

# S3 location where WAF logs land
S3_BUCKET = "logs-waf-envision"
S3_PREFIX = "waf-logs/waf-logs-envision/"  # trailing slash recommended

# Optional: if you already have these ARNs, put them here to test directly.
IPSET_V4_ARN = "arn:aws:wafv2:us-east-1:396014416601:global/ipset/Sentinel-env-IPSet-v4/440854d7-84aa-433e-9415-5854268f5941"   # e.g. arn:aws:wafv2:us-east-1:...:global/ipset/....
IPSET_V6_ARN = "arn:aws:wafv2:us-east-1:396014416601:global/ipset/Sentinel-env-IPSet-v6/f3e2fdcb-0222-4b61-ac0c-61764b8e8a6e"   # e.g. arn:aws:wafv2:us-east-1:...:global/ipset/....
REGEX_SET_ARN = "arn:aws:wafv2:us-east-1:396014416601:global/regexpatternset/Sentinel-env-RegexSet/8585607e-5e37-48b1-bf70-b19cba9cf9a1"  # e.g. arn:aws:wafv2:us-east-1:...:global/regexpatternset/....

# Safety switches
DO_WRITE_NOOP_UPDATES = False  # flip True only when you're ready to prove Update permissions
MAX_LOG_LINES_TO_PRINT = 40
S3_LIST_MAX_KEYS = 200  # keep small to reduce cost/noise

# Session name for STS
STS_SESSION_NAME = "sentinelwaf-smoketest"


# =========================
# Helpers
# =========================

def die(msg: str, code: int = 2) -> None:
    print(f"\nFATAL: {msg}\n", file=sys.stderr)
    sys.exit(code)


def assume_customer_session() -> boto3.Session:
    sts = boto3.client("sts")
    try:
        resp = sts.assume_role(
            RoleArn=CUSTOMER_ROLE_ARN,
            RoleSessionName=STS_SESSION_NAME,
            ExternalId=EXTERNAL_ID,
        )
    except ClientError as e:
        die(f"AssumeRole failed: {e}")

    creds = resp["Credentials"]
    sess = boto3.Session(
        aws_access_key_id=creds["AccessKeyId"],
        aws_secret_access_key=creds["SecretAccessKey"],
        aws_session_token=creds["SessionToken"],
    )
    return sess


def get_caller_identity(sess: boto3.Session) -> dict:
    sts = sess.client("sts")
    return sts.get_caller_identity()


def parse_wafv2_arn(arn: str) -> dict:
    # Example:
    # arn:aws:wafv2:us-east-1:396014416601:global/webacl/envision_waf/<id>
    parts = arn.split(":")
    if len(parts) < 6:
        die(f"Unrecognized ARN: {arn}")

    service = parts[2]
    region = parts[3]
    account_id = parts[4]
    resource = parts[5]  # e.g. global/webacl/name/id

    if service != "wafv2":
        die(f"ARN is not wafv2: {arn}")

    res_parts = resource.split("/")
    if len(res_parts) < 4:
        die(f"Unrecognized wafv2 resource format: {resource}")

    scope_part = res_parts[0]  # "global" or "regional"
    res_type = res_parts[1]    # webacl, ipset, regexpatternset, etc.
    name = res_parts[2]
    res_id = res_parts[3]

    scope = "CLOUDFRONT" if scope_part == "global" else "REGIONAL"
    return {
        "region": region,
        "account_id": account_id,
        "scope": scope,
        "scope_part": scope_part,
        "type": res_type,
        "name": name,
        "id": res_id,
    }


def s3_list_newest_object(sess: boto3.Session) -> dict | None:
    s3 = sess.client("s3")
    try:
        resp = s3.list_objects_v2(
            Bucket=S3_BUCKET,
            Prefix=S3_PREFIX,
            MaxKeys=S3_LIST_MAX_KEYS,
        )
    except ClientError as e:
        die(f"S3 list_objects_v2 failed: {e}")

    contents = resp.get("Contents", [])
    if not contents:
        return None

    # Newest by LastModified
    newest = max(contents, key=lambda o: o["LastModified"])
    return newest


def s3_get_object_bytes(sess: boto3.Session, key: str) -> bytes:
    s3 = sess.client("s3")
    try:
        resp = s3.get_object(Bucket=S3_BUCKET, Key=key)
        return resp["Body"].read()
    except ClientError as e:
        die(f"S3 get_object failed for {key}: {e}")


def print_log_preview(raw_bytes: bytes, key: str) -> None:
    # WAF via Firehose typically lands .gz objects, but don’t assume.
    data = raw_bytes
    is_gz = key.endswith(".gz") or raw_bytes[:2] == b"\x1f\x8b"

    if is_gz:
        try:
            data = gzip.decompress(raw_bytes)
        except Exception as e:
            die(f"Failed to gunzip object {key}: {e}")

    # Most WAF logs are JSON lines; print first N lines safely
    text = data.decode("utf-8", errors="replace")
    lines = text.splitlines()

    print(f"\n--- Log preview: first {min(MAX_LOG_LINES_TO_PRINT, len(lines))} lines ---")
    for i, line in enumerate(lines[:MAX_LOG_LINES_TO_PRINT], start=1):
        print(f"{i:02d}: {line}")
    print("--- End preview ---\n")


def waf_get_logging_config(sess: boto3.Session, web_acl_arn: str, waf_region: str) -> dict:
    waf = sess.client("wafv2", region_name=waf_region)
    try:
        resp = waf.get_logging_configuration(ResourceArn=web_acl_arn)
        return resp.get("LoggingConfiguration", {})
    except ClientError as e:
        die(f"WAF get_logging_configuration failed: {e}")


def waf_get_ipset(sess: boto3.Session, ipset_arn: str) -> dict:
    info = parse_wafv2_arn(ipset_arn)
    waf = sess.client("wafv2", region_name=info["region"])
    try:
        resp = waf.get_ip_set(
            Name=info["name"],
            Scope=info["scope"],
            Id=info["id"],
        )
        return resp
    except ClientError as e:
        die(f"WAF get_ip_set failed for {ipset_arn}: {e}")


def waf_noop_update_ipset(sess: boto3.Session, ipset_arn: str) -> None:
    resp = waf_get_ipset(sess, ipset_arn)
    ipset = resp["IPSet"]
    lock = resp["LockToken"]

    info = parse_wafv2_arn(ipset_arn)
    waf = sess.client("wafv2", region_name=info["region"])

    # no-op update: write same addresses back
    try:
        waf.update_ip_set(
            Name=ipset["Name"],
            Scope=info["scope"],
            Id=ipset["Id"],
            Addresses=ipset["Addresses"],
            LockToken=lock,
        )
    except ClientError as e:
        die(f"WAF update_ip_set (no-op) failed for {ipset_arn}: {e}")


def waf_get_regex_set(sess: boto3.Session, regex_arn: str) -> dict:
    info = parse_wafv2_arn(regex_arn)
    waf = sess.client("wafv2", region_name=info["region"])
    try:
        resp = waf.get_regex_pattern_set(
            Name=info["name"],
            Scope=info["scope"],
            Id=info["id"],
        )
        return resp
    except ClientError as e:
        die(f"WAF get_regex_pattern_set failed for {regex_arn}: {e}")


def waf_noop_update_regex_set(sess: boto3.Session, regex_arn: str) -> None:
    resp = waf_get_regex_set(sess, regex_arn)
    rps = resp["RegexPatternSet"]
    lock = resp["LockToken"]

    info = parse_wafv2_arn(regex_arn)
    waf = sess.client("wafv2", region_name=info["region"])

    # no-op update: write same patterns back
    try:
        waf.update_regex_pattern_set(
            Name=rps["Name"],
            Scope=info["scope"],
            Id=rps["Id"],
            RegularExpressionList=rps.get("RegularExpressionList", []),
            LockToken=lock,
        )
    except ClientError as e:
        die(f"WAF update_regex_pattern_set (no-op) failed for {regex_arn}: {e}")


# =========================
# Main
# =========================

def main() -> None:
    print("== SentinelWAF smoketest starting ==")

    # 0) Basic config sanity
    if not CUSTOMER_ROLE_ARN or "role/" not in CUSTOMER_ROLE_ARN:
        die("Set CUSTOMER_ROLE_ARN at top of file.")
    if not EXTERNAL_ID or "PUT_" in EXTERNAL_ID:
        die("Set EXTERNAL_ID at top of file.")
    if not WEB_ACL_ARN.startswith("arn:aws:wafv2:"):
        die("Set WEB_ACL_ARN to a valid WAFv2 ARN.")
    if not S3_BUCKET or not S3_PREFIX:
        die("Set S3_BUCKET and S3_PREFIX.")

    web_acl_info = parse_wafv2_arn(WEB_ACL_ARN)
    waf_region = web_acl_info["region"]
    print(f"- WebACL scope: {web_acl_info['scope']} (region for API calls: {waf_region})")

    # 1) AssumeRole
    sess = assume_customer_session()
    ident = get_caller_identity(sess)
    print(f"- AssumeRole OK. CallerIdentity: Account={ident['Account']} Arn={ident['Arn']}")

    # 2) S3 newest log object preview
    newest = s3_list_newest_object(sess)
    if newest is None:
        print(f"- S3: No objects found under s3://{S3_BUCKET}/{S3_PREFIX}")
        print("  (This could be normal if logs haven’t arrived yet. Check WAF traffic + Firehose delivery.)")
    else:
        key = newest["Key"]
        lm = newest["LastModified"]
        size = newest["Size"]
        print(f"- S3: Newest object: s3://{S3_BUCKET}/{key}")
        print(f"  LastModified={lm} Size={size} bytes")
        obj_bytes = s3_get_object_bytes(sess, key)
        print_log_preview(obj_bytes, key)

    # 3) WAF logging configuration
    log_cfg = waf_get_logging_config(sess, WEB_ACL_ARN, waf_region)
    print("- WAF: get_logging_configuration OK.")
    if log_cfg:
        # Keep output short but useful
        dsts = log_cfg.get("LogDestinationConfigs", [])
        red = log_cfg.get("RedactedFields", [])
        filt = log_cfg.get("LoggingFilter", {})
        print(f"  Destinations: {len(dsts)}")
        for d in dsts[:5]:
            print(f"   - {d}")
        print(f"  RedactedFields: {len(red)}")
        print(f"  LoggingFilter present: {'yes' if filt else 'no'}")
    else:
        print("  NOTE: LoggingConfiguration was empty/unexpected; verify WAF logging is enabled for this WebACL.")

    # 4) WAF IPSet get (+ optional no-op update)
    for label, arn in [("IPv4", IPSET_V4_ARN), ("IPv6", IPSET_V6_ARN)]:
        if not arn:
            print(f"- WAF: {label} IPSet ARN not provided; skipping get/update test.")
            continue
        r = waf_get_ipset(sess, arn)
        ipset = r["IPSet"]
        print(f"- WAF: GetIPSet OK ({label}). Name={ipset['Name']} Addresses={len(ipset['Addresses'])}")
        if DO_WRITE_NOOP_UPDATES:
            waf_noop_update_ipset(sess, arn)
            print(f"  WAF: UpdateIPSet no-op OK ({label}).")

    # 5) WAF RegexPatternSet get (+ optional no-op update)
    if not REGEX_SET_ARN:
        print("- WAF: RegexPatternSet ARN not provided; skipping get/update test.")
    else:
        r = waf_get_regex_set(sess, REGEX_SET_ARN)
        rps = r["RegexPatternSet"]
        patterns = rps.get("RegularExpressionList", [])
        print(f"- WAF: GetRegexPatternSet OK. Name={rps['Name']} Patterns={len(patterns)}")
        if DO_WRITE_NOOP_UPDATES:
            waf_noop_update_regex_set(sess, REGEX_SET_ARN)
            print("  WAF: UpdateRegexPatternSet no-op OK.")

    print("\n== Smoketest complete ==")
    if not DO_WRITE_NOOP_UPDATES:
        print("(Read-only mode. Flip DO_WRITE_NOOP_UPDATES=True to prove Update permissions.)")


if __name__ == "__main__":
    main()
