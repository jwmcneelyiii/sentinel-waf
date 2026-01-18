"""prototype file with no dangerous data to be pushed to github.
This file should be copied to var.py and filled in with actual working values"""

"""
global variables for Sentinel WAF.
"""
import os
from typing import Any, Dict, Optional

# pipeline / identity
def get_pipeline() -> str:
    return "dev" # dev | stg | prd

####################
# runner
####################
def get_runner_defaults() -> dict: # values the runner receives to be logged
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
            "default": True,
            "type": bool,
        },
        "tenant": {
            "required": False,
            "default": None,
            "type": str,
        },
        "env": { # equal to environments.slug in the tenant database
            "required": False,
            "default": None,
            "type": str,
        },
        "env_id": { # equal to environments.id in the tenant database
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

####################
# mysql db variables
####################
def get_db_connect_map() -> dict:
    DB_CONNECT_MAP = {
        "dev": {
            "driver": "mysql+pymysql",
            "host": "127.0.0.1",
            "port": 3307,
            "user": "admin",
            "password": "passwordhere",
        },
        "stg": {
            "driver": "mysql+pymysql",
            "host": "stg-sw.db.internal",
            "port": 3306,
            "user": "admin",
            "password": "passwordhere",
        },
        "prd": {
            "driver": "mysql+pymysql",
            "host": "prd-sw.db.internal",
            "port": 3306,
            "user": "admin",
            "password": "passwordhere",
        },
    }
    return DB_CONNECT_MAP

def get_ch_connect_map():
    CH_CONNECT_MAP = {
        'dev': {
            'host': '127.0.0.1',
            'port': '8123',
            'user': 'sw',
            'password': 'sw'
        },
        'stg': {
            'host': '',
            'port': '',
            'user': '',
            'password': ''
        },
        'prd': {
            'host': '',
            'port': '',
            'user': '',
            'password': ''
        },
    }
    return CH_CONNECT_MAP
    
    
def get_db_connect(connect_key: str) -> dict:          # common: narrow
    m = get_db_connect_map()
    if connect_key not in m:
        raise ValueError(f"Unknown DB connect_key: {connect_key}")
    return dict(m[connect_key])

####################
# ClickHost variables
####################

# CH_HOSTS = {
#   "local": {
#     "host": "localhost",
#     "port": 9000,
#     "secure": False,
#     "auth_ref": None,  # or "ssm:/path"
#     "user": "default", # optional default
#   },
#   "prod-a": {
#     "host": "ch-prod-a.db.internal",
#     "port": 9440,
#     "secure": True,
#     "auth_ref": "ssm:/sentinelwaf/ch/prod-a/auth",
#     "user": "sw_ingest",
#   },
# }

####################
# tenant_run variables, retrieved from OS environment variables
####################

def _env_str(name: str, default: str = "") -> str:
    v = os.environ.get(name, default)
    return (v or "").strip()

def _env_int(name: str) -> Optional[int]:
    v = _env_str(name, "")
    return int(v) if v else None

def get_tenant_run_inputs() -> Dict[str, Any]: # values the tenant_run needs to operate; not meant to be logged
    i = {
        "tenant_id": _env_int("TENANT_RUN_TENANT_ID"),
        "job_type": _env_str("TENANT_RUN_JOB_TYPE", ""),
        "job_id": _env_int("TENANT_RUN_JOB_ID"),
        "run_mode": _env_str("TENANT_RUN_MODE", "manual"),
        "connect_key": _env_str("TENANT_RUN_CONNECT_KEY", ""),
        "schema": _env_str("TENANT_RUN_SCHEMA", ""),
        "external_id" : get_tenant_run_external_id()
    }
    return i

def get_tenant_run_external_id() -> str:
    return "big_long_string"


