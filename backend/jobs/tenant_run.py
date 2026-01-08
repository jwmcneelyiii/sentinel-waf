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

from backend.jobs.tenant_run_ingest import ingest_environment
# from backend.jobs.tenant_run_rollups import rollup_environment
# from backend.jobs.tenant_run_ai_recommend import recommend_environment


##############################
# STATIC VARIABLES
##############################

SERVICE = "tenant_run"

##############################
# LOCAL HELPER FUNCTIONS
##############################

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
            updated_at_utc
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

def run_one_environment(inputs, environment):
    ingest_environment(inputs, environment)
    
    # rollup_environment()
    # recommend_environment()

def main() -> int:
    inputs = var.get_tenant_run_inputs()
    base_runner = var.get_tenant_run_inputs()
    environments = get_environments(connect_key=inputs['connect_key'], schema=inputs['schema'])
    
    final_exit = EXIT_OK
    for env in environments:
        runner = {
            "env": env['slug'],
            "env_id": env.get("id")
        }

        def job_fn(log, ctx):
            ingest_environment(
                log=log,
                ctx=ctx,
                inputs=inputs,
                environment=env,
            )
            return 0
        
        exit_code = run_job(runner=runner, job_fn=job_fn)
        if exit_code != EXIT_OK:
            final_exit = EXIT_FAILED
    return final_exit

if __name__ == "__main__":
    raise SystemExit(main())
