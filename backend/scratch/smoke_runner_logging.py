#!/usr/bin/env python3
"""
Smoketest: runner + logging

Run from repo root:
  python scripts/smoke_runner_logging.py
"""

from __future__ import annotations

import time

from backend.lib.runner import run_job
from backend.lib.logging import bind_context, clear_context


# -----------------------------
# CONFIG (no CLI args)
# -----------------------------
SERVICE = "sentinelwaf"
ENV = "dev"
PIPE = "smoketest"
TENANT = None
JSON_LOGS = True


def _job(log, ctx) -> int:
    log.info("inside job", run_id=ctx.run_id)

    bind_context(tenant="acme")
    log.info("bound tenant context")

    for i in range(3):
        log.debug("loop tick", i=i)
        time.sleep(0.05)

    clear_context()

    # Demonstrate per-event fields on hero-ish line
    log.info("work summary", records_seen=3, records_inserted=3)
    return 0


def main() -> int:
    return run_job(
        service=SERVICE,
        env=ENV,
        pipe=PIPE,
        tenant=TENANT,
        json_logs=JSON_LOGS,
        job_fn=_job,
    )


if __name__ == "__main__":
    raise SystemExit(main())
