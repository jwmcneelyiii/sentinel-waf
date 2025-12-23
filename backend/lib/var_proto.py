"""prototype file with no dangerous data to be pushed to github.
This file should be copied to var.py and filled in with actual working values"""

# backend/lib/var_proto.py

# Canonical pipeline identity for this process
PIPELINE = "dev"  # dev | stg | prd

PIPELINE_CONFIG = {
    "dev": {
        "global_db_host": "dev-sw.db.internal",
    },
    "stg": {
        "global_db_host": "stg-sw.db.internal",
    },
    "prd": {
        "global_db_host": "prd-sw.db.internal",
    },
}

DB_CONNECT = {
    "dev-sw.db.internal": {
        "driver": "mysql+pymysql",
        "host": "127.0.0.1",
        "port": 3307,
        "user": "admin",
        "password": "password",
    },
    "stg-sw.db.internal": {
        "driver": "mysql+pymysql",
        "host": "127.0.0.1",
        "port": 3308,
        "user": "admin",
        "password": "password",
    },
    "prd-sw.db.internal": {
        "driver": "mysql+pymysql",
        "host": "127.0.0.1",
        "port": 3309,
        "user": "admin",
        "password": "password",
    },
}

# Runner identity defaults.
# Required keys: service, env, pipe
# Optional keys: tenant, json_logs
# NOTE: Unknown keys are rejected by run_job() (fat-finger protection).
RUNNER_DEFAULTS = {
    "service": "sentinelwaf",
    "env": "dev",
    "pipe": "local",
    "tenant": None,
    "json_logs": False,
}