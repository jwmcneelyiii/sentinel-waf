#!/usr/bin/env python3
from __future__ import annotations

from backend.lib.runner import run_job, EXIT_OK
from backend.lib.var import RUNNER, PIPELINE_CONFIG
from backend.lib.db import mysql_connect
from backend.lib.repo_global import list_active_tenants

# import your per-tenant ingest callable (see next section)
from backend.jobs.ingest_waf_logs import ingest_for_tenant


def job_fn(log, ctx) -> int:
    # 1) connect to global registry (g_sw) using pipeline -> global_db_host
    global_db_host = PIPELINE_CONFIG[ctx.pipe]["global_db_host"]
    conn_global = mysql_connect(db_host=global_db_host, database="g_sw")

    # 2) discover tenants
    tenants = list_active_tenants(conn_global)

    # 3) loop tenants
    for t in tenants:
        log.info("tenant start", tenant_slug=t.tenant_slug, schema_name=t.schema_name, db_host=t.db_host)

        conn_tenant = mysql_connect(db_host=t.db_host, database=t.schema_name)

        # 4) run per-tenant ingest
        ingest_for_tenant(log=log, ctx=ctx, conn=conn_tenant, tenant=t)

        log.info("tenant complete", tenant_slug=t.tenant_slug)

    return EXIT_OK


def main() -> int:
    return run_job(runner=RUNNER, job_fn=job_fn)


if __name__ == "__main__":
    raise SystemExit(main())
