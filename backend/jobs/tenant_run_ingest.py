#!/usr/bin/env python3
"""
Tenant run ingest.
- Reads log data from client account.
- interprets log data into waf_raw tenant table.
"""
import boto3
from backend.lib.var import get_tenant_run_inputs
from backend.lib.db import mysql_connect
from backend.jobs.tenant_run_ingest_hours import select_hours_to_ingest
from backend.jobs.tenant_run_get_s3_logs import iter_waf_log_lines_for_hour
from backend.jobs.tenant_run_write_waf_raw import write_waf_raw
from datetime import datetime, timezone

def _utc_now() -> datetime:
    # Use naive UTC datetimes consistently for MySQL DATETIME columns.
    return datetime.now(timezone.utc).replace(tzinfo=None)

def assume_role_session(
    *,
    role_arn: str,
    external_id: str,
    session_name: str,
    region: str
) -> boto3.Session:
    """
    Assume an AWS IAM role using an external ID and return a boto3 Session.
    """
    sts = boto3.client("sts", region_name=region)

    resp = sts.assume_role(
        RoleArn=role_arn,
        RoleSessionName=session_name,
        ExternalId=external_id,
    )

    creds = resp["Credentials"]

    return boto3.Session(
        aws_access_key_id=creds["AccessKeyId"],
        aws_secret_access_key=creds["SecretAccessKey"],
        aws_session_token=creds["SessionToken"],
        region_name=region,
    )

def ingest_hours_mark_started(*, conn, env_id: int, hour_utc: datetime, now_utc: datetime) -> None:
    sql = """
        INSERT INTO ingest_hours (
            environment_id,
            hour_utc,
            status,
            attempt_count,
            started_at_utc,
            updated_at_utc
        )
        VALUES (%s, %s, 'started', 1, %s, %s)
        ON DUPLICATE KEY UPDATE
            status = 'started',
            attempt_count = attempt_count + 1,
            started_at_utc = IFNULL(started_at_utc, VALUES(started_at_utc)),
            updated_at_utc = VALUES(updated_at_utc)
    """
    with conn.cursor() as cur:
        cur.execute(sql, (env_id, hour_utc, now_utc, now_utc))

def ingest_hours_finalize_success(
    *,
    conn,
    env_id: int,
    hour_utc: datetime,
    status: str,  # 'complete' | 'partial'
    now_utc: datetime,
    objects_seen: int,
    objects_ok: int,
    objects_failed: int,
    records_seen: int,
    records_parsed_ok: int,
    records_skipped: int,
    rows_written: int,
):
    assert status in ("complete", "partial")

    sql = """
        UPDATE ingest_hours
           SET status = %s,
               objects_seen = %s,
               objects_ok = %s,
               objects_failed = %s,
               records_seen = %s,
               records_parsed_ok = %s,
               records_skipped = %s,
               rows_written = %s,
               finished_at_utc = %s,
               updated_at_utc = %s
         WHERE environment_id = %s
           AND hour_utc = %s
    """
    with conn.cursor() as cur:
        cur.execute(sql, (
            status,
            objects_seen,
            objects_ok,
            objects_failed,
            records_seen,
            records_parsed_ok,
            records_skipped,
            rows_written,
            now_utc,
            now_utc,
            env_id,
            hour_utc,
        ))

def ingest_hours_finalize_error(
    *,
    conn,
    env_id: int,
    hour_utc: datetime,
    now_utc: datetime,
    error_kind: str,
    error_msg: str,
):
    sql = """
        UPDATE ingest_hours
           SET status = 'error',
               last_error_kind = %s,
               last_error_msg = %s,
               finished_at_utc = %s,
               updated_at_utc = %s
         WHERE environment_id = %s
           AND hour_utc = %s
    """
    with conn.cursor() as cur:
        cur.execute(sql, (
            error_kind,
            error_msg[:500],
            now_utc,
            now_utc,
            env_id,
            hour_utc,
        ))

def ingest_environment(log, ctx, env_dict):
    
    inputs = get_tenant_run_inputs()
    conn = mysql_connect(connect_key=env_dict['mysql_connect_key'], schema=env_dict['mysql_schema'])
    hour_segments = select_hours_to_ingest(conn=conn, env_id=env_dict['id'])

    aws_session = assume_role_session(
        role_arn=env_dict['waf_role_arn'],
        external_id=inputs['external_id'],
        session_name="tenant_env_ingest_MHH",  # later: make it include env run id
        region=env_dict['aws_region']
    )

    for hour_utc in hour_segments:
        now = _utc_now()
        ingest_hours_mark_started(conn=conn, env_id=env_dict["id"], hour_utc=hour_utc, now_utc=now)
        conn.commit()

        try:
            lines = iter_waf_log_lines_for_hour(
                aws_session=aws_session,
                env_dict=env_dict,
                hour_utc=hour_utc,
            )

            attempted, written = write_waf_raw(
                ch_connect_key=env_dict["ch_connect_key"],
                ch_schema=env_dict["ch_schema"],
                lines=lines,
            )

            ingest_hours_finalize_success(
                conn=conn,
                env_id=env_dict["id"],
                hour_utc=hour_utc,
                status="complete",   # later: decide partial vs complete
                now_utc=_utc_now(),
                objects_seen=0,
                objects_ok=0,
                objects_failed=0,
                records_seen=attempted,
                records_parsed_ok=attempted,
                records_skipped=0,
                rows_written=written,
            )
            conn.commit()

            print(f"hour={hour_utc:%Y-%m-%d %H:%M} attempted={attempted} written={written}")

        except Exception as e:
            try:
                ingest_hours_finalize_error(
                    conn=conn,
                    env_id=env_dict["id"],
                    hour_utc=hour_utc,
                    now_utc=_utc_now(),
                    error_kind=type(e).__name__,
                    error_msg=str(e),
                )
                conn.commit()
            except Exception:
                # Don't mask the original exception; runner will log it.
                pass
            raise

if __name__ == "__main__":
    raise SystemExit(ingest_environment())