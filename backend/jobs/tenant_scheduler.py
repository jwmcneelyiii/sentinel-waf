#!/usr/bin/env python3
"""
Tenant scheduler (global cron job).

- Queries g_sw.tenants for active tenants with schedule_cron (UTC).
- Evaluates which tenants are due.
- Writes g_sw.tenant_jobs rows (queued) OR logs in DRY_RUN.
- Emits an "MHH" placeholder log line where ECS launch will go soon.

Non-goals:
- No tenant-schema access
- No environment loops
- No ingest work
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import time
from typing import Any, Dict, List, Tuple

from backend.lib.runner import run_job, build_runner, EXIT_OK
from backend.lib.logging import BoundLogger
from backend.lib.db import mysql_connect
from backend.lib.errors import AbortJobError, RetryableError


# =============================================================================
# CONFIG (no CLI args)
# =============================================================================

DRY_RUN = False
JOB_TYPE = "tenant_run"
CRON_GRACE_SECONDS = 90  # tolerate scheduler jitter after the "prev" tick

RUNNER: Dict[str, Any] = build_runner(
    overrides={
        "service": "tenant_scheduler",
        "tenant": None,  # global job
        "env": None,     # reserved for tenant environment; global job
        # pipe/json_logs/connect_key default from var.get_runner_defaults()
    }
)


# =============================================================================
# SQL (adjust identifiers ONLY to match your canonical schema)
# =============================================================================

SQL_SELECT_ACTIVE_TENANTS = """
SELECT
  id,
  schema_name,
  schedule_cron
FROM g_sw.tenants
WHERE is_active = 1
  AND schedule_cron IS NOT NULL
"""

SQL_INSERT_TENANT_JOB = """
INSERT INTO g_sw.tenant_jobs (
  tenant_id,
  job_type,
  status,
  try_count,
  created_at_utc,
  updated_at_utc
) VALUES (
  %s, %s, %s, %s, %s, %s
)
"""


# =============================================================================
# Types
# =============================================================================

@dataclass(frozen=True)
class TenantRow:
    tenant_id: int
    schema_name: str
    schedule_cron: str


# =============================================================================
# Cron evaluation
# =============================================================================

def _cron_prev_next_due_utc(schedule_cron: str, now_utc: datetime) -> Tuple[datetime, datetime]:
    try:
        from croniter import croniter  # type: ignore
    except ImportError as e:
        raise AbortJobError(
            "croniter is required to evaluate schedule_cron. Add it to Poetry deps and retry."
        ) from e

    base = now_utc.replace(tzinfo=None)  # croniter expects naive dt
    it = croniter(schedule_cron, base)

    prev_due = it.get_prev(datetime).replace(tzinfo=timezone.utc)
    next_due = it.get_next(datetime).replace(tzinfo=timezone.utc)
    return prev_due, next_due


def is_due_now(*, schedule_cron: str, now_utc: datetime, grace_seconds: int) -> bool:
    prev_due, _next_due = _cron_prev_next_due_utc(schedule_cron, now_utc)
    delta_s = (now_utc - prev_due).total_seconds()
    return 0 <= delta_s <= grace_seconds


# =============================================================================
# DB helpers (no broad exception handling)
# =============================================================================

def load_active_tenants(log: BoundLogger, conn) -> List[TenantRow]:
    tenants: List[TenantRow] = []
    with conn.cursor() as cur:
        cur.execute(SQL_SELECT_ACTIVE_TENANTS)
        for (tenant_id, schema_name, schedule_cron) in cur.fetchall():
            if schedule_cron is None:
                continue
            tenants.append(
                TenantRow(
                    tenant_id=int(tenant_id),
                    schema_name=str(schema_name),
                    schedule_cron=str(schedule_cron),
                )
            )

    log.info("loaded tenants", tenants=len(tenants))
    return tenants


def enqueue_job(
    log: BoundLogger,
    conn,
    *,
    tenant: TenantRow,
    now_utc: datetime,
    dry_run: bool,
) -> None:
    status = "queued"
    try_count = 0

    if dry_run:
        log.info(
            "DRY_RUN enqueue tenant_job",
            tenant_id=tenant.tenant_id,
            schema_name=tenant.schema_name,
            job_type=JOB_TYPE,
            status=status,
        )
        return

    # DB stores UTC; pass a naive UTC datetime for DATETIME(6)
    now_db = now_utc.replace(tzinfo=None)

    with conn.cursor() as cur:
        cur.execute(
            SQL_INSERT_TENANT_JOB,
            (tenant.tenant_id, JOB_TYPE, status, try_count, now_db, now_db),
        )
    conn.commit()

    log.info(
        "enqueued tenant_job",
        tenant_id=tenant.tenant_id,
        schema_name=tenant.schema_name,
        job_type=JOB_TYPE,
        status=status,
    )


# =============================================================================
# Job
# =============================================================================

def scheduler_job(log: BoundLogger, ctx: Dict[str, Any]) -> int:
    now_utc = datetime.now(timezone.utc)

    pipe = ctx["pipe"]  # validated by runner

    # TEMPORARY DIAGNOSTIC — prove what mysql_connect we are calling
    import inspect
    import backend.lib.db as dbmod
    from backend.lib import var as varmod

    log.info(
        "db wiring",
        mysql_connect_module=dbmod.__file__,
        mysql_connect_func=inspect.getsourcefile(mysql_connect),
        var_file=varmod.__file__,
        connect_key=ctx.get("connect_key"),
    )

    try:
        conn = mysql_connect(connect_key=pipe, schema="g_sw")
        # t_db0 = time.time()
        # conn = mysql_connect(connect_key=pipe, schema="g_sw")
        # log.info("db connected", ms=int((time.time() - t_db0) * 1000))

        # t_q0 = time.time()
        # tenants = load_active_tenants(log, conn)
        # log.info("db tenants loaded", ms=int((time.time() - t_q0) * 1000), tenants=len(tenants))

    except Exception as e:
        raise RetryableError(f"DB connect failed for g_sw (pipe={pipe})") from e

    tenants_seen = 0
    tenants_due = 0
    jobs_written = 0

    try:
        tenants = load_active_tenants(log, conn)
        tenants_seen = len(tenants)

        for tenant in tenants:
            if not is_due_now(
                schedule_cron=tenant.schedule_cron,
                now_utc=now_utc,
                grace_seconds=CRON_GRACE_SECONDS,
            ):
                continue

            tenants_due += 1
            enqueue_job(log, conn, tenant=tenant, now_utc=now_utc, dry_run=DRY_RUN)
            jobs_written += 1

            # ECS launch placeholder (soon)
            log.info(
                "MHH",
                action="ecs_launch_placeholder",
                tenant_id=tenant.tenant_id,
                schema_name=tenant.schema_name,
                job_type=JOB_TYPE,
            )

        log.info(
            "scheduler summary",
            tenants_seen=tenants_seen,
            tenants_due=tenants_due,
            jobs_written=jobs_written,
            dry_run=DRY_RUN,
        )
        return EXIT_OK

    finally:
        try:
            conn.close()
        except Exception:
            pass


def main() -> int:
    runner = build_runner(
        overrides={
            "service": "tenant_scheduler",
            "tenant": None,
            "env": None,  # reserved for tenant environment; global job has none
            # pipe/json_logs default from var.get_runner_defaults()
        }
    )

    # Global DB convention: connect_key == pipe
    runner["connect_key"] = runner["pipe"]

    return run_job(runner=runner, job_fn=scheduler_job)



if __name__ == "__main__":
    raise SystemExit(main())
