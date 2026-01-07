#!/usr/bin/env python3
"""
Tenant run ingest.
- Reads log data from client account.
- interprets log data into waf_raw tenant table.
"""
import boto3
from backend.lib.db import mysql_connect
from backend.jobs.tenant_run_ingest_hours import select_hours_to_ingest
from backend.jobs.tenant_run_get_s3_logs import iter_waf_log_lines_for_hour
from backend.jobs.tenant_run_write_waf_raw import write_waf_raw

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

def ingest_environment(inputs, env_dict):
    conn = mysql_connect(connect_key=inputs['connect_key'], schema=inputs['schema'])
    hour_segments = select_hours_to_ingest(conn=conn, environment_id=env_dict['id'])

    aws_session = assume_role_session(
        role_arn=env_dict['waf_role_arn'],
        external_id=inputs['external_id'],
        session_name="tenant_env_ingest_MHH",  # later: make it include env id + date
        region=env_dict['aws_region']
    )

    for hour_utc in hour_segments:
        lines = iter_waf_log_lines_for_hour(
            aws_session=aws_session,
            env_dict=env_dict,
            hour_utc=hour_utc,
        )

        attempted, written = write_waf_raw(conn=conn, lines=lines, batch_size=2000)
        conn.commit()

        print(f"hour={hour_utc} attempted={attempted} written={written}")

if __name__ == "__main__":
    raise SystemExit(ingest_environment())