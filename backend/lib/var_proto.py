"""prototype file with no dangerous data to be pushed to github.
This file should be copied to var.py and filled in with actual working values"""

# backend/lib/var_proto.py

# backend/lib/var_proto.py
DB_CONNECT = {
    "dev": {
        "driver": "mysql+pymysql",
        "host": "127.0.0.1",
        "port": 3307,
        "user": "admin",
        "password": "password",
    },
    "stg": {
        "driver": "mysql+pymysql",
        "host": "127.0.0.1",
        "port": 3308,
        "user": "admin",
        "password": "password",
    },
    "prd": {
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