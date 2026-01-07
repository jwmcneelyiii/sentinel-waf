import gzip
import io
from datetime import datetime, timezone

def _hour_tokens(hour_utc: datetime) -> dict:
    """
    Convert hour_utc -> dict of tokens for waf_s3_prefix_template.

    IMPORTANT: hour_utc must be UTC.
    Your template decides what tokens exist. Adjust freely.
    """
    if hour_utc.tzinfo is None:
        # treat naive as UTC (your system uses UTC-naive in DB)
        hour_utc = hour_utc.replace(tzinfo=timezone.utc)
    else:
        hour_utc = hour_utc.astimezone(timezone.utc)

    return {
        "yyyy": f"{hour_utc.year:04d}",
        "mm": f"{hour_utc.month:02d}",
        "dd": f"{hour_utc.day:02d}",
        "hh": f"{hour_utc.hour:02d}",
        "YYYY": f"{hour_utc.year:04d}",
        "MM": f"{hour_utc.month:02d}",
        "DD": f"{hour_utc.day:02d}",
        "HH": f"{hour_utc.hour:02d}",
        "year": f"{hour_utc.year:04d}",
        "month": f"{hour_utc.month:02d}",
        "day": f"{hour_utc.day:02d}",
        "hour": f"{hour_utc.hour:02d}",
        # add more if your template needs it
    }

def _render_prefix(prefix_template: str, *, hour_utc: datetime) -> str:
    tokens = _hour_tokens(hour_utc)
    try:
        return prefix_template.format(**tokens)
    except KeyError as e:
        raise RuntimeError(f"waf_s3_prefix_template missing token: {e}") from e

def iter_s3_object_keys_for_hour(*, s3, bucket: str, prefix: str):
    paginator = s3.get_paginator("list_objects_v2")
    for page in paginator.paginate(Bucket=bucket, Prefix=prefix):
        for obj in page.get("Contents", []):
            yield obj["Key"]

def read_s3_object_bytes(*, s3, bucket: str, key: str) -> bytes:
    # streamed read; still ends up in memory because you said "ultra simple"
    resp = s3.get_object(Bucket=bucket, Key=key)
    return resp["Body"].read()

def iter_lines_from_s3_object(*, s3, bucket: str, key: str):
    raw = read_s3_object_bytes(s3=s3, bucket=bucket, key=key)

    # handle gzip-by-extension; if you prefer, sniff magic bytes instead
    if key.endswith(".gz"):
        raw = gzip.decompress(raw)

    # WAF logs are typically newline-delimited JSON (or sometimes a big JSON);
    # you’ll decide how you parse in the next step.
    for line in io.BytesIO(raw):
        line = line.strip()
        if line:
            yield line.decode("utf-8", errors="replace")

def iter_waf_log_lines_for_hour(*, aws_session, env_dict: dict, hour_utc: datetime):
    """
    env_dict must include:
      - waf_s3_bucket
      - waf_s3_prefix_template
    (Those are in your conventions doc.) :contentReference[oaicite:1]{index=1}
    """
    s3 = aws_session.client("s3")

    bucket = env_dict["waf_s3_bucket"]
    prefix = _render_prefix(env_dict["waf_s3_prefix_template"], hour_utc=hour_utc)

    for key in iter_s3_object_keys_for_hour(s3=s3, bucket=bucket, prefix=prefix):
        for line in iter_lines_from_s3_object(s3=s3, bucket=bucket, key=key):
            yield line
