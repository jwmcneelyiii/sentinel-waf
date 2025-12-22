#!/usr/bin/env python3
"""
smoketest_errors.py

Exercise SentinelWAF runner + error taxonomy + retry policy.

What this does:
- Runs the same "job" multiple times in different modes to prove:
  - OK return path
  - NonZeroExit return path
  - RetryableError retries with backoff + jitter, then succeeds
  - RetryableError exhausts and returns EXIT_FAILED
  - SkipItemError exits cleanly with EXIT_SKIPPED
  - AbortJobError exits with EXIT_ABORTED
  - Unexpected exception logs stack trace and returns EXIT_FAILED

Design rules (per conventions):
- NO CLI args. Config via variables below.
- All executable work happens inside functions.
- Runner supervises exactly one function invocation per run.
"""

from __future__ import annotations

import sys
import time
from dataclasses import dataclass
from typing import Callable, Optional, Dict, Any

# Your repo libs
from backend.lib.runner import (
    run_job,
    EXIT_OK,
    EXIT_FAILED,
    EXIT_SKIPPED,
    EXIT_ABORTED,
    RunContext,
)
from backend.lib.errors import (
    AbortJobError,
    ErrorPolicy,
    RetryableError,
    SkipItemError,
)
from backend.lib.logging import BoundLogger

from backend.lib.var import RUNNER_DEFAULTS as RUNNER


# -----------------------------------------------------------------------------
# Config (edit here)
# -----------------------------------------------------------------------------

# Point at a real service/env/pipe that won't confuse your logs.
# RUNNER: Dict[str, Any] = {
#     # "service": "sentinelwaf",
#     # "env": "dev",
#     "pipe": "smoketest",
#     "tenant": None,
#     "json_logs": False,
# }
RUNNER['pipe'] = 'smoketest'
RUNNER['json_logs'] = False

# Which scenario to run (single run per invocation).
# Options:
#   "ok", "nonzero", "retry_then_ok", "retry_exhaust",
#   "skip", "abort", "fatal"
SCENARIO = "skip"

# For retry scenarios only
RETRY_THEN_OK_FAILS = 2        # number of RetryableError failures before success
RETRY_EXHAUST_MAX_ATTEMPTS = 4 # policy cap (total attempts)

# Make the demo quick (override default policy)
ERROR_POLICY = ErrorPolicy(
    max_attempts=RETRY_EXHAUST_MAX_ATTEMPTS,
    base_delay_s=0.05,
    max_delay_s=0.25,
    jitter_ratio=0.0,  # set >0.0 if you want to see jitter
)


# -----------------------------------------------------------------------------
# Scenario jobs
# -----------------------------------------------------------------------------

def job_ok(log: BoundLogger, ctx: RunContext) -> int:
    log.info("scenario", scenario="ok")
    return EXIT_OK


def job_nonzero(log: BoundLogger, ctx: RunContext) -> int:
    log.info("scenario", scenario="nonzero")
    return EXIT_FAILED


@dataclass
class RetryState:
    remaining_failures: int


def make_job_retry_then_ok(state: RetryState) -> Callable[[BoundLogger, RunContext], int]:
    def job(log: BoundLogger, ctx: RunContext) -> int:
        log.info(
            "scenario",
            scenario="retry_then_ok",
            remaining_failures=state.remaining_failures,
        )
        if state.remaining_failures > 0:
            state.remaining_failures -= 1
            raise RetryableError("simulated transient failure", detail="smoketest retry_then_ok")
        return EXIT_OK
    return job


def job_retry_exhaust(log: BoundLogger, ctx: RunContext) -> int:
    log.info("scenario", scenario="retry_exhaust")
    raise RetryableError("simulated transient failure (will exhaust)", detail="smoketest retry_exhaust")


def job_skip(log: BoundLogger, ctx: RunContext) -> int:
    log.info("scenario", scenario="skip")
    raise SkipItemError("nothing to do (smoketest)", detail="smoketest skip")


def job_abort(log: BoundLogger, ctx: RunContext) -> int:
    log.info("scenario", scenario="abort")
    raise AbortJobError("known unrecoverable (smoketest)", detail="smoketest abort")


def job_fatal(log: BoundLogger, ctx: RunContext) -> int:
    log.info("scenario", scenario="fatal")
    raise RuntimeError("unexpected bug (smoketest)")


# -----------------------------------------------------------------------------
# Entrypoint
# -----------------------------------------------------------------------------

def choose_job() -> Callable[[BoundLogger, RunContext], int]:
    if SCENARIO == "ok":
        return job_ok
    if SCENARIO == "nonzero":
        return job_nonzero
    if SCENARIO == "retry_then_ok":
        return make_job_retry_then_ok(RetryState(remaining_failures=RETRY_THEN_OK_FAILS))
    if SCENARIO == "retry_exhaust":
        return job_retry_exhaust
    if SCENARIO == "skip":
        return job_skip
    if SCENARIO == "abort":
        return job_abort
    if SCENARIO == "fatal":
        return job_fatal
    raise ValueError(f"Unknown SCENARIO: {SCENARIO!r}")


def main() -> int:
    job_fn = choose_job()
    return run_job(
        runner=RUNNER,
        job_fn=job_fn,
        error_policy=ERROR_POLICY,
    )


if __name__ == "__main__":
    raise SystemExit(main())
