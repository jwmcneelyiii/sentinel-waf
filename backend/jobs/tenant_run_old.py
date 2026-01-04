#!/usr/bin/env python3
"""
tenant_run.py — per-tenant executor (heart of system)

Contracts (authoritative from your current infrastructure):
- run_job() passes ctx as Dict[str,Any] = validated runner cfg + {"run_id": ...}
- logging uses module-level bind_context(**fields) (contextvars)
- DB connect uses mysql_connect(connect_key: str, schema: str) with connect_key == pipeline (dev|stg|prd)
- tenant_jobs.status enum: queued|running|succeeded|failed
- tenant_run inputs come ONLY from var.get_tenant_run_inputs()

MVD responsibilities:
- Given (tenant_id, job_id, job_type), mark tenant_jobs.running, then do work, then mark succeeded/failed.
- Resolve tenant schema_name from g_sw.tenants.
- Loop active environments (tenant schema table environments) and call ingest unit-of-work (stubbed).

NOTE:
- We intentionally do NOT implement leasing/locking here yet (scheduler responsibility + later hardening).
- We do NOT swallow exceptions: we update tenant_jobs failed and re-raise so run_job owns classification.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Dict, Optional, Sequence

from backend.lib.runner import run_job, EXIT_OK, EXIT_SKIPPED
from backend.lib.logging import BoundLogger, bind_context
from backend.lib.errors import AbortJobError, SkipItemError
from backend.lib.db import mysql_connect, get_mysql_connect_global
from backend.lib import var

from backend.lib.ingest.environment_ingest import environment_ingest


# -----------------------
# Runner config (materialize from var.get_runner_defaults() SPEC)
# -----------------------

def connect_db_global():
    # Guaranteed g_sw for pipeline (dev|stg|prd)
    return get_mysql_connect_global()

def connect_db_tenant(inputs: TenantInputs):
    # Tenant routing comes from env vars (scheduler/run_task)
    return mysql_connect(connect_key=inputs.connect_key, schema=inputs.schema)


def _runner_spec_default(spec: Dict[str, Any], key: str) -> Any:
    if key not in spec:
        raise ValueError(f"runner spec missing key: {key}")
    meta = spec[key]
    if not isinstance(meta, dict) or "default" not in meta:
        raise ValueError(f"runner spec malformed for key: {key}")
    return meta["default"]


def build_runner_cfg(*, service: str, pipe: str) -> Dict[str, Any]:
    """
    var.get_runner_defaults() returns a SPEC:
      {key: {"required": bool, "default": Any, "type": type}, ...}

    run_job() requires an INSTANCE dict:
      {"service": str, "pipe": str, "json_logs": bool, ...}
    """
    spec = var.get_runner_defaults()

    cfg: Dict[str, Any] = {
        "service": service,
        "pipe": pipe,  # pipeline connect_key for mysql_connect()
        "json_logs": bool(_runner_spec_default(spec, "json_logs")),
    }

    # include optional keys only if default is not None
    for k in ("tenant", "env", "connect_key"):
        v = _runner_spec_default(spec, k)
        if v is not None:
            cfg[k] = v

    return cfg


RUNNER: Dict[str, Any] = build_runner_cfg(
    service="tenant_run",
    pipe=var.get_pipeline(),  # dev|stg|prd
)


# -----------------------
# Data
# -----------------------

@dataclass(frozen=True)
class TenantInputs:
    tenant_id: int            # g_sw.tenants.id
    job_type: str             # e.g. "ingest"
    job_id: int               # g_sw.tenant_jobs.id
    run_mode: str             # "manual"|"scheduled" (informational)
    connect_key: str
    schema: str
    external_id: str


@dataclass(frozen=True)
class TenantRow:
    id: int
    tenant_slug: str
    schema_name: str
    db_profile: str
    is_active: int


@dataclass(frozen=True)
class EnvironmentRow:
    id: int
    slug: Optional[str]
    aws_region: str
    waf_s3_bucket: str
    waf_s3_prefix_template: str
    waf_role_arn: Optional[str]
    waf_role_external_id: Optional[str]
    is_active: int


# -----------------------
# Helpers
# -----------------------

def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _ctx_req(ctx: Dict[str, Any], key: str) -> Any:
    if key not in ctx or ctx[key] in (None, ""):
        raise AbortJobError(f"Missing ctx['{key}'] from runner")
    return ctx[key]


def read_inputs_from_var() -> TenantInputs:
    d = var.get_tenant_run_inputs()

    tenant_id = d.get("tenant_id")
    job_type = (d.get("job_type") or "").strip()
    job_id = d.get("job_id")
    run_mode = (d.get("run_mode") or "manual").strip()
    connect_key = (d.get("connect_key") or "").strip()
    schema = (d.get("schema") or "").strip()
    external_id = d.get("external_id").strip()

    if tenant_id is None:
        raise AbortJobError("Missing TENANT_RUN_TENANT_ID")
    if not job_type:
        job_type = 'ingest'
    if job_id is None:
        raise AbortJobError("Missing TENANT_RUN_JOB_ID")
    if not connect_key:
        raise AbortJobError("Missing TENANT_RUN_CONNECT_KEY")
    if not schema:
        raise AbortJobError("Missing TENANT_RUN_SCHEMA")
    if not external_id:
        raise AbortJobError("Missing TENANT_RUN_EXTERNAL_ID")

    return TenantInputs(
        tenant_id=int(tenant_id),
        job_type=str(job_type),
        job_id=int(job_id),
        run_mode=str(run_mode),
        connect_key=str(connect_key),
        schema=str(schema),
        external_id=external_id
    )


def fetch_tenant_row(conn, *, tenant_id: int) -> TenantRow:
    sql = """
      SELECT id, tenant_slug, schema_name, db_profile, is_active
      FROM g_sw.tenants
      WHERE id = %s
      LIMIT 1
    """
    with conn.cursor() as cur:
        cur.execute(sql, [tenant_id])
        r = cur.fetchone()

    if not r:
        raise AbortJobError(f"tenant not found: tenant_id={tenant_id}")

    return TenantRow(
        id=int(r[0]),
        tenant_slug=str(r[1]),
        schema_name=str(r[2]),
        db_profile=str(r[3]),
        is_active=int(r[4]),
    )


def fetch_active_environments(conn) -> Sequence[EnvironmentRow]:
    sql = """
      SELECT
        id, slug, aws_region, waf_s3_bucket, waf_s3_prefix_template,
        waf_role_arn, waf_role_external_id, is_active
      FROM environments
      WHERE is_active = 1
      ORDER BY id ASC
    """
    with conn.cursor() as cur:
        cur.execute(sql)
        rows = cur.fetchall()

    out: list[EnvironmentRow] = []
    for r in rows:
        out.append(EnvironmentRow(
            id=int(r[0]),
            slug=(str(r[1]) if r[1] is not None else None),
            aws_region=str(r[2]),
            waf_s3_bucket=str(r[3]),
            waf_s3_prefix_template=str(r[4]),
            waf_role_arn=(str(r[5]) if r[5] is not None else None),
            waf_role_external_id=(str(r[6]) if r[6] is not None else None),
            is_active=int(r[7]),
        ))
    return out


def mark_job_running(conn, *, job_id: int, run_id: str, now_utc: datetime) -> None:
    """
    Set status=running and attach this run_id.
    Also increments try_count for MVD visibility (no leasing/locking yet).
    """
    sql = """
      UPDATE g_sw.tenant_jobs
      SET
        status = 'running',
        run_id = %s,
        try_count = try_count + 1,
        started_at_utc = COALESCE(started_at_utc, %s),
        updated_at_utc = %s,
        error_kind = NULL,
        error_msg = NULL
      WHERE id = %s
      LIMIT 1
    """
    with conn.cursor() as cur:
        cur.execute(sql, [run_id, now_utc, now_utc, job_id])
        if cur.rowcount != 1:
            raise AbortJobError(f"tenant_jobs row not updated (running): id={job_id}")


def mark_job_done(
    conn,
    *,
    job_id: int,
    status: str,
    now_utc: datetime,
    run_ms: Optional[int] = None,
    error_kind: Optional[str] = None,
    error_msg: Optional[str] = None,
) -> None:
    if status not in ("succeeded", "failed"):
        raise AbortJobError(f"Invalid terminal status: {status}")

    sql = """
      UPDATE g_sw.tenant_jobs
      SET
        status = %s,
        finished_at_utc = %s,
        run_ms = %s,
        updated_at_utc = %s,
        error_kind = %s,
        error_msg = %s
      WHERE id = %s
      LIMIT 1
    """
    with conn.cursor() as cur:
        cur.execute(sql, [status, now_utc, run_ms, now_utc, error_kind, error_msg, job_id])
        if cur.rowcount != 1:
            raise AbortJobError(f"tenant_jobs row not updated ({status}): id={job_id}")


# -----------------------
# Job
# -----------------------

def job_main(log: BoundLogger, ctx: Dict[str, Any]) -> int:
    start = utcnow()
    inputs = read_inputs_from_var()

    pipe = str(_ctx_req(ctx, "pipe"))      # pipeline dev|stg|prd
    run_id = str(_ctx_req(ctx, "run_id"))  # correlation invariant

    # Job-scoped context binding (contextvars; applies to all subsequent log lines)
    bind_context(
        tenant_id=inputs.tenant_id,
        job_id=inputs.job_id,
        job_type=inputs.job_type,
        run_mode=inputs.run_mode,
        pipeline=pipe,
        tenant_env=ctx.get("env"),
    )

    conn_gsw = connect_db_global()
    conn_tenant = None
    try:
        mark_job_running(conn_gsw, job_id=inputs.job_id, run_id=run_id, now_utc=utcnow())
        conn_gsw.commit()

        tenant = fetch_tenant_row(conn_gsw, tenant_id=inputs.tenant_id)

        bind_context(
            tenant_slug=tenant.tenant_slug,
            tenant_schema=inputs.schema,           # authoritative from env
            tenant_db_profile=tenant.db_profile,
            tenant_connect_key=inputs.connect_key,
        )

        if tenant.is_active != 1:
            mark_job_done(
                conn_gsw,
                job_id=inputs.job_id,
                status="succeeded",
                now_utc=utcnow(),
                run_ms=int((utcnow() - start).total_seconds() * 1000),
            )
            conn_gsw.commit()
            log.info("Tenant inactive; skipping")
            return EXIT_SKIPPED

        conn_tenant = connect_db_tenant(inputs)

        envs = fetch_active_environments(conn_tenant)
        log.info("Loaded active environments", environments=len(envs))

        for e in envs:
            bind_context(
                environment_id=e.id,
                environment_slug=e.slug,
                aws_region=e.aws_region,
                waf_s3_bucket=e.waf_s3_bucket,
            )
            log.info("Environment ingest starting")
            environment_ingest(
                log,
                connect_key=inputs.connect_key,
                tenant_schema=inputs.schema,
                environment_id=e.id,
                external_id=inputs.external_id
            )
            log.info("Environment ingest finished")

    except Exception as ex:
        mark_job_done(
            conn_gsw,
            job_id=inputs.job_id,
            status="failed",
            now_utc=utcnow(),
            run_ms=int((utcnow() - start).total_seconds() * 1000),
            error_kind=type(ex).__name__[:40],
            error_msg=str(ex)[:500],
        )
        conn_gsw.commit()
        raise

    finally:
        if conn_tenant is not None:
            conn_tenant.close()
        conn_gsw.close()


    log.info("tenant_run finished (ingest loop completed)")
    return EXIT_OK


def main() -> int:
    return run_job(runner=RUNNER, job_fn=job_main)


if __name__ == "__main__":
    raise SystemExit(main())
