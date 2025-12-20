#!/usr/bin/env python3
"""
Job runner boundary.

- Creates run_id
- Configures logger
- Emits start + hero end lines
- Returns exit code (caller does SystemExit)
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from uuid import uuid4
from typing import Callable, Optional

from backend.lib.logging import BoundLogger, get_logger


@dataclass(frozen=True)
class RunContext:
    service: str
    env: str
    pipe: str
    tenant: Optional[str]
    run_id: str


def run_job(
    *,
    service: str,
    env: str,
    pipe: str,
    tenant: Optional[str] = None,
    json_logs: bool = False,
    job_fn: Callable[[BoundLogger, RunContext], int],
) -> int:
    run_id = uuid4().hex[:10]
    log = get_logger(
        service=service,
        env=env,
        pipe=pipe,
        tenant=tenant,
        run_id=run_id,
        json_logs=json_logs,
    )

    ctx = RunContext(service=service, env=env, pipe=pipe, tenant=tenant, run_id=run_id)

    t0 = time.time()
    log.info("job start")

    exit_code = 1
    ok = False
    try:
        exit_code = int(job_fn(log, ctx))
        ok = (exit_code == 0)
        return exit_code
    except Exception:
        log.exception("job failed")
        return 2
    finally:
        dur_ms = int((time.time() - t0) * 1000)
        log.info(
            "job complete",
            ok=ok,
            exit_code=exit_code,
            duration_ms=dur_ms,
        )
