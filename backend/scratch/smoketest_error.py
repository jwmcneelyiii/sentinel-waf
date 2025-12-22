#!/usr/bin/env python3
"""
Smoketest for runner + error handling.

Run in terminal (recommended):
  python3.12 backend/scratch/smoketest_error.py

Run in VS Code debugger:
  same file, just press Run
"""

from __future__ import annotations

from backend.lib.runner import run_job
from backend.lib.errors import RetryableError, SkipItemError, AbortJobError


# Toggle one of these modes to see behavior.
MODE = "retry_then_ok"
# MODE = "skip"
# MODE = "abort"
# MODE = "fatal"


_state = {"n": 0}


def job(log, ctx) -> int:
    log.info("job entered", mode=MODE)

    if MODE == "retry_then_ok":
        _state["n"] += 1
        log.info("attempt", n=_state["n"])
        if _state["n"] < 3:
            raise RetryableError("transient demo failure")
        return 0

    if MODE == "skip":
        raise SkipItemError("nothing to do")

    if MODE == "abort":
        raise AbortJobError("missing required config")

    if MODE == "fatal":
        raise ValueError("boom")

    raise AbortJobError(f"unknown MODE={MODE!r}")


def main() -> int:
    return run_job(
        service="sentinelwaf",
        env="dev",
        pipe="local",
        tenant="envision",
        json_logs=False,     # human logs
        job_fn=job,
    )


if __name__ == "__main__":
    raise SystemExit(main())
