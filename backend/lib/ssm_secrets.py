# backend/lib/ssm_secrets.py

from __future__ import annotations

import os
from typing import Dict, Optional

import boto3
from botocore.exceptions import ClientError


# Cache secrets for the life of the process.
# Key is the fully-qualified SSM name, e.g. "prd/mysql/password"
_CACHE: Dict[str, str] = {}
_SSM_CLIENT = None


def _region() -> str:
    # SSM is regional. Prefer AWS-provided env vars; allow explicit override.
    return (
        os.environ.get("SSM_REGION", "").strip()
        or os.environ.get("AWS_REGION", "").strip()
        or os.environ.get("AWS_DEFAULT_REGION", "").strip()
        or "us-west-2"
    )


def _client():
    global _SSM_CLIENT
    if _SSM_CLIENT is None:
        _SSM_CLIENT = boto3.client("ssm", region_name=_region())
    return _SSM_CLIENT


def _validate_pipe(pipe: str) -> str:
    p = (pipe or "").strip().lower()
    if p not in ("dev", "stg", "prd"):
        raise ValueError(f"Invalid pipe: {pipe!r} (expected dev|stg|prd)")
    return p


def _name(pipe: str, key: str) -> str:
    # Canonical naming: {pipe}/{parameter}
    p = _validate_pipe(pipe)
    k = (key or "").strip().lstrip("/")
    if not k:
        raise ValueError("SSM key is empty")
    return f"{p}/{k}"


def _get_secure(pipe: str, key: str, *, required: bool = True) -> str:
    name = _name(pipe, key)

    cached = _CACHE.get(name)
    if cached is not None:
        return cached

    try:
        resp = _client().get_parameter(Name=name, WithDecryption=True)
        value = (resp.get("Parameter") or {}).get("Value")
        value = (value or "").strip()

        if not value:
            if required:
                raise ValueError(f"SSM parameter is empty: {name}")
            value = ""

        _CACHE[name] = value
        return value

    except ClientError as e:
        code = e.response.get("Error", {}).get("Code", "")

        if code == "ParameterNotFound":
            if required:
                raise ValueError(f"Missing required SSM parameter: {name}") from e
            _CACHE[name] = ""
            return ""

        if code in ("AccessDeniedException", "AccessDenied"):
            # Make this actionable; this is what you'll see before you attach IAM perms.
            msg = (
                f"Access denied reading SSM parameter {name} in region {_region()}. "
                "Role needs ssm:GetParameter (or ssm:GetParameters) for the parameter path "
                "and kms:Decrypt for the key protecting SecureString."
            )
            raise PermissionError(msg) from e

        raise


# -------------------------
# Public, intention-revealing helpers
# -------------------------

def get_mysql_pw(pipe: str) -> str:
    # Required: {pipe}/mysql/password
    return _get_secure(pipe, "mysql/password", required=True)


def get_external_id(pipe: str) -> str:
    # Required: {pipe}/tenant_run/external_id
    return _get_secure(pipe, "tenant_run/external_id", required=True)


def get_ch_pw(pipe: str, *, required: bool = False) -> str:
    # Optional: {pipe}/clickhouse/password
    return _get_secure(pipe, "clickhouse/password", required=required)


def clear_cache() -> None:
    """
    Test/support hook. Clears in-process cache.
    Avoid using in normal runtime.
    """
    _CACHE.clear()
