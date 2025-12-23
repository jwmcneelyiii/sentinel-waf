#!/usr/bin/env python3
"""
SentinelWAF job: ingest AWS WAF logs (S3 -> t_env.waf_raw).

Conventions:
- Thin entrypoint
- ALL_CAPS config (no CLI args)
- runner boundary handles error taxonomy + retries
- Per-environment scoped log context via bind_context()
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Mapping, Optional

from backend.lib.runner import run_job
from backend.lib.logging import BoundLogger, bind_context, clear_context
from backend.lib.db import mysql_connect

from backend.lib.ingest.waf_ingest import (
    load_active_environment_cfgs,
    ingest_environment,
)

# =========================
# STATIC VARIABLES
# =========================

RUNNER: Mapping[str, Any] = {
    "service": "ingest_waf_logs",
    "env": "dev",
    "pipe": "dev",
    # "tenant": None,
    # "json_logs": False,
}

TENANT_SCHEMA = "t_env" # will come from global tenants table passed to this from motherlode script

# Hour selection bounds
LOOKBACK_HOURS = 72
MAX_HOURS_PER_RUN = 8  # includes prev+current; remainder is gap-fill

# S3/ingest safety bounds (cost + risk guardrails)
MAX_OBJECTS_PER_HOUR = 2500
MAX_BYTES_PER_OBJECT = 50_000_000  # 50 MB cap per object (adjust later)
BATCH_SIZE_ROWS = 500

# =========================
# HELPER FUNCTIONS
# =========================

def job(log: BoundLogger, ctx) -> int:
    _ = ctx
    clear_context()

    now_utc = datetime.now(timezone.utc)

    db_conn = mysql_connect(env=str(RUNNER["env"]), database=TENANT_SCHEMA)
    envs = load_active_environment_cfgs(db_conn=db_conn)

    log.info("loaded environments", count=len(envs))

    env_count = 0
    for env_cfg in envs:
        env_count += 1
        clear_context()
        bind_context(environment_id=env_cfg.environment_id)

        log.info(
            "env ingest start",
            slug=env_cfg.slug,
            aws_region=env_cfg.aws_region,
            bucket=env_cfg.waf_s3_bucket,
            prefix_template=env_cfg.waf_s3_prefix_template,
            role_arn=env_cfg.waf_role_arn,
        )

        summary = ingest_environment(
            db_conn=db_conn,
            env_cfg=env_cfg,
            now_utc=now_utc,
            lookback_hours=LOOKBACK_HOURS,
            max_hours_per_run=MAX_HOURS_PER_RUN,
            max_objects_per_hour=MAX_OBJECTS_PER_HOUR,
            max_bytes_per_object=MAX_BYTES_PER_OBJECT,
            batch_size_rows=BATCH_SIZE_ROWS,
        )

        log.info("env ingest done", summary=summary)

    clear_context()
    log.info(
        "HERO ingest job complete",
        environments_processed=env_count,
        lookback_hours=LOOKBACK_HOURS,
        max_hours_per_run=MAX_HOURS_PER_RUN,
        max_objects_per_hour=MAX_OBJECTS_PER_HOUR,
        max_bytes_per_object=MAX_BYTES_PER_OBJECT,
        batch_size_rows=BATCH_SIZE_ROWS,
    )
    return 0


def main() -> int:
    return run_job(
        runner=RUNNER,
        job_fn=job,
    )


if __name__ == "__main__":
    raise SystemExit(main())
