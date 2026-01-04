"""prototype file with no dangerous data to be pushed to github.
This file should be copied to var.py and filled in with actual working values"""

# backend/lib/var_proto.py

import os
from typing import Any, Dict, Optional

# pipeline / identity
def get_pipeline() -> str:
    return "dev" # dev | stg | prd

# runner
def get_runner_defaults() -> dict:
    # Runner identity defaults.
    # Required keys: service, env, pipe
    # Optional keys: tenant, json_logs
    # NOTE: Unknown keys are rejected by run_job() (fat-finger protection).
    # Canonical runner spec (single source of truth)
    return {
        "service": {
            "required": True,
            "default": "sentinelwaf",
            "type": str,
        },
        "pipe": {
            "required": True,
            "default": get_pipeline(),
            "type": str,
        },
        "json_logs": {
            "required": True,
            "default": False,
            "type": bool,
        },
        "tenant": {
            "required": False,
            "default": None,
            "type": str,
        },
        "env": {
            "required": False,
            "default": None,
            "type": str,
        },
        "connect_key": {
            "required": False,
            "default": None,
            "type": str,
        },
    }

# def get_runner_cfg(*, service: str | None = None, env: str | None = None, pipe: str | None = None,
#                    tenant: str | None = None, json_logs: bool | None = None) -> dict

# db
def get_db_connect_map() -> dict:                  # if something needs the full map (rare)
    DB_CONNECT_MAP = {
        "dev": {
            "driver": "mysql+pymysql",
            "host": "127.0.0.1",
            "port": 3307,
            "user": "admin",
            "password": "password",
        },
        "stg": {
            "driver": "mysql+pymysql",
            "host": "stg-sw.db.internal",
            "port": 3306,
            "user": "admin",
            "password": "password",
        },
        "prd": {
            "driver": "mysql+pymysql",
            "host": "prd-sw.db.internal",
            "port": 3306,
            "user": "admin",
            "password": "password",
        },
    }
    return DB_CONNECT_MAP
    
    
def get_db_connect(connect_key: str) -> dict:          # common: narrow
    m = get_db_connect_map()
    if connect_key not in m:
        raise ValueError(f"Unknown DB connect_key: {connect_key}")
    return dict(m[connect_key])

####################
# tenant_run variables, retrieved from OS environment variables
####################

def _env_str(name: str, default: str = "") -> str:
    v = os.environ.get(name, default)
    return (v or "").strip()

def _env_int(name: str) -> Optional[int]:
    v = _env_str(name, "")
    return int(v) if v else None

def get_tenant_run_inputs() -> Dict[str, Any]:
    return {
        "tenant_id": _env_int("TENANT_RUN_TENANT_ID"),
        "job_type": _env_str("TENANT_RUN_JOB_TYPE", ""),
        "job_id": _env_int("TENANT_RUN_JOB_ID"),
        "run_mode": _env_str("TENANT_RUN_MODE", "manual"),
    }


