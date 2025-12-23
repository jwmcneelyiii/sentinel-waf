from __future__ import annotations

from typing import Any

import boto3
import botocore

from backend.lib.errors import RetryableError, AbortJobError


def assume_role_s3_client(
    *,
    aws_region: str,
    role_arn: str,
    external_id: str,
    session_name: str,
) -> Any:
    """
    Adapter boundary: STS AssumeRole -> S3 client using assumed credentials.

    Raises:
      - RetryableError for transient network-ish failures
      - AbortJobError for config/permissions issues (AccessDenied, malformed ARN, ExternalId mismatch, etc.)
    """
    sts = boto3.client("sts", region_name=aws_region)

    try:
        resp = sts.assume_role(
            RoleArn=role_arn,
            RoleSessionName=session_name,
            ExternalId=external_id,
        )
    except (
        botocore.exceptions.EndpointConnectionError,
        botocore.exceptions.ConnectionClosedError,
        botocore.exceptions.ReadTimeoutError,
    ) as e:
        raise RetryableError(f"sts assume_role transient failure: {e}") from e
    except botocore.exceptions.ClientError as e:
        code = e.response.get("Error", {}).get("Code", "")
        msg = e.response.get("Error", {}).get("Message", "")
        raise AbortJobError(f"sts assume_role failed: {code} {msg}") from e

    creds = resp["Credentials"]

    return boto3.client(
        "s3",
        region_name=aws_region,
        aws_access_key_id=creds["AccessKeyId"],
        aws_secret_access_key=creds["SecretAccessKey"],
        aws_session_token=creds["SessionToken"],
    )
