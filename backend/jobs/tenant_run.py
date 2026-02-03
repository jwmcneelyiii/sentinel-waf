#!/usr/bin/env python3
"""
Tenant job entrypoint (thin).

- Reads run inputs via var.get_tenant_run_inputs() (env-var boundary).
- Builds runner_input strictly from var.get_runner_defaults() contract.
- Dispatches by job_type to a specialized module.
- Calls run_job(); runner owns run_id + logging + error taxonomy.
"""

from backend.lib.runner import run_job
from backend.lib import var
from backend.lib.db import mysql_connect
from backend.lib.runner import run_job, EXIT_OK, EXIT_FAILED
import uuid

from backend.jobs.tenant_run_ingest import ingest_environment
# from backend.jobs.tenant_run_rollups import rollup_environment
from backend.jobs.tenant_run_ai_recommend import run_ai_recommend


##############################
# STATIC VARIABLES
##############################

SERVICE = "tenant_run"

##############################
# LOCAL HELPER FUNCTIONS
##############################

def new_env_run_id() -> str:
    return str(uuid.uuid4())

def get_environments(connect_key,schema): # query the tenant database for a list of environments
    sql = """
        SELECT
            id,
            slug,
            aws_region,
            waf_s3_bucket,
            waf_s3_prefix_template,
            waf_role_arn,
            waf_role_external_id,
            created_at_utc,
            updated_at_utc,
            mysql_connect_key,
            mysql_schema,
            ch_connect_key,
            ch_schema
        FROM environments
        WHERE is_active = 1
        ORDER BY id
    """

    conn = mysql_connect(connect_key=connect_key, schema=schema)
    try:
        with conn.cursor() as cur:
            cur.execute(sql)
            rows = cur.fetchall()
            columns = [desc[0] for desc in cur.description]
            return [dict(zip(columns, row)) for row in rows]
    finally:
        conn.close()

def run_one_environment(log, ctx, environment):
    rc = ingest_environment(log, ctx, environment)
    if rc is None:
        rc = 0
    if rc != 0:
        return rc

    rc = run_ai_recommend(log, ctx, environment)
    if rc != 0:
        return rc

    return 0



def run_tenant_job(log, ctx) -> int:
    log.info("tenant_job.start")
    inputs = var.get_tenant_run_inputs()
    connect_key = var.get_pipeline() # will not need to be split out and needs to be established pre-environment query here
    schema = inputs['schema']
    environments = get_environments(connect_key=connect_key, schema=schema)
    for env in environments:
        env_id = env['id']
        env_log = log.bind(
            env_id=env_id,
            env_run_id=new_env_run_id()
        )
        run_one_environment(log, ctx, env)
    return 0

def main() -> int:
    return run_job(
        runner={"service": "tenant_run"},
        job_fn=run_tenant_job
    )

if __name__ == "__main__":
    raise SystemExit(main())
