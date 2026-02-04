# tools/run_tenant_run_local.py
"""
TEMPORARY local launcher.

- Sets env vars from static config
- Calls tenant_scheduler.main()
- Will be deleted once tenant_scheduler is launched by aws cron thing with lambda
"""

import os
from backend.jobs import tenant_scheduler


# -----------------------
# Static config (edit freely)
# -----------------------

PIPE = "dev"
JOB_TYPE = "scheduler"
RUN_MODE = "manual"
# CONNECT_KEY = 'dev' # not needed; for global schema, derived from pipe
# SCHEMA = 'g_sw' # not needed; for global schema, derived from pipe


# -----------------------
# Env injection
# -----------------------

os.environ["TENANT_RUN_PIPE"] = PIPE
os.environ["TENANT_RUN_JOB_TYPE"] = JOB_TYPE
os.environ["TENANT_RUN_RUN_MODE"] = RUN_MODE
# os.environ["TENANT_RUN_CONNECT_KEY"] = CONNECT_KEY # not needed; for global schema, derived from pipe
# os.environ["TENANT_RUN_SCHEMA"] = SCHEMA # not needed; for global schema, derived from pipe

if __name__ == "__main__":
    raise SystemExit(tenant_scheduler.main())
