#!/usr/bin/env python3
"""
Tenant run ingest.
- Reads log data from client account.
- interprets log data into waf_raw tenant table.
"""
import boto3
from backend.jobs.tenant_run_ingest_hours import select_hours_to_ingest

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
    print("=======================================")
    print("hello tenant_run_ingest")
    print("=======================================")
    print(inputs)
    print(env_dict)
    aws_session = assume_role_session(
        role_arn=env_dict['waf_role_arn'],
        external_id=inputs['external_id'],
        session_name=f"tenant_env_ingest_MHH", # figure out a better session name here
        region=env_dict['aws_region']
    )
    sts = aws_session.client("sts")

    # download s3 files
    # flatten and write logs to waf_raw

if __name__ == "__main__":
    raise SystemExit(ingest_environment())