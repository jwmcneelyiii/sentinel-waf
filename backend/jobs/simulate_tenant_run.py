# tools/run_tenant_run_local.py
"""
TEMPORARY local launcher.

- Sets env vars from static config
- Calls tenant_run.main()
- Will be deleted once tenant_scheduler launches ECS tasks
"""

import os
from backend.jobs import tenant_run


# -----------------------
# Static config (edit freely)
# -----------------------

PIPE = "dev"
TENANT_ID = "3"
JOB_TYPE = "ingest"
JOB_ID = "5"
RUN_MODE = "manual"
# CONNECT_KEY = 'dev'
SCHEMA = 't_env'
# ClickHouse (server-level; not per-tenant/per-env)
# CH_CONNECT_KEY = 'dev'
# CH_HOST = "localhost"
# CH_PORT = "9000"
# CH_USER = "default"
# CH_PASSWORD = ""
# CH_SECURE = "0"   # "1" or "0"



# -----------------------
# Env injection
# -----------------------

os.environ["TENANT_RUN_PIPE"] = PIPE
os.environ["TENANT_RUN_TENANT_ID"] = TENANT_ID
os.environ["TENANT_RUN_JOB_TYPE"] = JOB_TYPE
os.environ["TENANT_RUN_JOB_ID"] = JOB_ID
os.environ["TENANT_RUN_RUN_MODE"] = RUN_MODE
# os.environ["TENANT_RUN_CONNECT_KEY"] = CONNECT_KEY #comes from the t_nnn.environments table
os.environ["TENANT_RUN_SCHEMA"] = SCHEMA
# os.environ["CH_CONNECT_KEY"] = CH_CONNECT_KEY #comes from the t_nnn.environments table

# os.environ["CH_HOST"] = CH_HOST
# os.environ["CH_PORT"] = CH_PORT
# os.environ["CH_USER"] = CH_USER
# os.environ["CH_PASSWORD"] = CH_PASSWORD
# os.environ["CH_SECURE"] = CH_SECURE

# -----------------------
# Run
# -----------------------

if __name__ == "__main__":
    raise SystemExit(tenant_run.main())
