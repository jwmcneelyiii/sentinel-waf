"""
global variables for Sentinel WAF.
"""
import os
from typing import Any, Dict, Optional
from backend.lib.ssm_secrets import get_ch_pw, get_mysql_pw


####################
# environment variable parser functions
####################
def _env_str(name: str, default: str = "") -> str:
    v = os.environ.get(name, default)
    return (v or "").strip()

def _env_int(name: str) -> Optional[int]:
    v = _env_str(name, "")
    return int(v) if v else None

# pipeline / identity
def get_pipeline() -> str:
    return _env_str("TENANT_RUN_PIPE", "dev")  # dev|stg|prd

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
    pipe = get_pipeline()
    DB_CONNECT_MAP = {
        "dev": {
            "driver": "mysql+pymysql",
            "host": "dev-sw.db.internal",
            "port": 3306,
            "user": "admin",
            "password": get_mysql_pw(pipe=pipe),
        },
        "stg": {
            "driver": "mysql+pymysql",
            "host": "stg-sw.db.internal",
            "port": 3306,
            "user": "admin",
            "password": get_mysql_pw(pipe=pipe),
        },
        "prd": {
            "driver": "mysql+pymysql",
            "host": "prd-sw.db.internal",
            "port": 3306,
            "user": "admin",
            "password": get_mysql_pw(pipe=pipe),
        },
    }
    
    return DB_CONNECT_MAP
    
    
def get_db_connect(connect_key: str) -> dict:          # common: narrow
    m = get_db_connect_map()
    if connect_key not in m:
        raise ValueError(f"Unknown DB connect_key: {connect_key}")
    return dict(m[connect_key])

####################
# ClickHost variables
####################

def get_ch_connect_map(connect_key):
    pipe = get_pipeline()
    CH_CONNECT_MAP = {
        'dev': {
            'host': '172.31.32.250',
            'port': '9000',
            'user': 'default',
            'password': get_ch_pw(pipe=pipe)
        },
        'stg': {
            'host': '',
            'port': '',
            'user': '',
            'password': get_ch_pw(pipe=pipe)
        },
        'prd': {
            'host': '',
            'port': '',
            'user': '',
            'password': get_ch_pw(pipe=pipe)
        },
    }
    return CH_CONNECT_MAP[connect_key]

def get_ch_settings(connect_key):
    CH_SETTINGS = {
        'dev': {
            'top_n_per_type': 25,
            'discovery_hours': 2,
            'history_hours': 168, # 7 days
            'exclude_statuses': ('applied', 'active'),
            'rejected_statuses': ('rejected'),
            'rejected_cooldown_days': 7,
            'ch_http_timeout_secs': 60
        },
        'stg': {
            'top_n_per_type': 25,
            'discovery_hours': 2,
            'history_hours': 168, # 7 days
            'exclude_statuses': ('applied', 'active'),
            'rejected_statuses': ('rejected'),
            'rejected_cooldown_days': 7,
            'ch_http_timeout_secs': 60
        },
        'prd': {
            'top_n_per_type': 25,
            'discovery_hours': 2,
            'history_hours': 168, # 7 days
            'exclude_statuses': ('applied', 'active'),
            'rejected_statuses': ('rejected'),
            'rejected_cooldown_days': 7,
            'ch_http_timeout_secs': 60
        },
    }
    return CH_SETTINGS[connect_key]

####################
# tenant_run variables, retrieved from OS environment variables
####################

def get_tenant_run_inputs() -> Dict[str, Any]: # values the tenant_run needs to operate; not meant to be logged
    i = {
        "pipe": get_pipeline(),
        "tenant_id": _env_int("TENANT_RUN_TENANT_ID"),
        "job_type": _env_str("TENANT_RUN_JOB_TYPE", ""),
        "job_id": _env_int("TENANT_RUN_JOB_ID"),
        "run_mode": _env_str("TENANT_RUN_MODE", "manual"),
        "connect_key": _env_str("TENANT_RUN_CONNECT_KEY", ""),
        "schema": _env_str("TENANT_RUN_SCHEMA", ""),
        "external_id" : get_tenant_run_external_id(),
        "write_candidates_file": True,
        "bedrock_region": "us-west-2",
        "bedrock_model_id": "anthropic.claude-3-5-sonnet-20240620-v1:0",
        "bedrock_max_output_tokens": 1200,
        "bedrock_temperature": 0.0,
    }
    return i

def get_tenant_run_external_id() -> str:
    pipe = get_pipeline()
    return get_external_id(pipe=pipe)