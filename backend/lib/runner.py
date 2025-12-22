#!/usr/bin/env python3
"""
Job runner boundary.

- Creates run_id
- Configures logger
- Emits start + hero end lines
- Returns exit code (caller does SystemExit)

NEW:
- Error taxonomy + bounded retries (Retryable/Skippable/Abortable/Fatal)

CONFIG:
- Dict-only runner config (runner=RUNNER). Unknown keys rejected.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from uuid import uuid4
from typing import Callable, Optional, Mapping, Any, Dict

from backend.lib.logging import BoundLogger, get_logger
from backend.lib.errors import (
    AbortJobError,
    ErrorPolicy,
    RetryableError,
    SkipItemError,
)

# Exit codes (keep boring + stable)
EXIT_OK = 0
EXIT_FAILED = 2
EXIT_SKIPPED = 10
EXIT_ABORTED = 20


@dataclass(frozen=True)
class RunContext:
    service: str
    env: str
    pipe: str
    tenant: Optional[str]
    run_id: str


# -----------------------------------------------------------------------------
# Runner dict contract
# -----------------------------------------------------------------------------

_RUNNER_REQUIRED = {"service", "env", "pipe"}
_RUNNER_OPTIONAL = {"tenant", "json_logs"}
_RUNNER_ALLOWED = _RUNNER_REQUIRED | _RUNNER_OPTIONAL


def _validate_runner_dict(runner: Mapping[str, Any]) -> Dict[str, Any]:
    if not isinstance(runner, Mapping):
        raise TypeError("runner must be a mapping (dict-like)")

    unknown = sorted(set(runner.keys()) - _RUNNER_ALLOWED)
    if unknown:
        raise ValueError(f"runner has unknown keys: {', '.join(unknown)}")

    missing = sorted(_RUNNER_REQUIRED - set(runner.keys()))
    if missing:
        raise ValueError(f"runner missing required keys: {', '.join(missing)}")

    service = runner.get("service")
    env = runner.get("env")
    pipe = runner.get("pipe")
    tenant = runner.get("tenant", None)
    json_logs = runner.get("json_logs", False)

    if not isinstance(service, str) or not service.strip():
        raise ValueError("runner['service'] must be a non-empty string")
    if not isinstance(env, str) or not env.strip():
        raise ValueError("runner['env'] must be a non-empty string")
    if not isinstance(pipe, str) or not pipe.strip():
        raise ValueError("runner['pipe'] must be a non-empty string")

    if tenant is not None and (not isinstance(tenant, str) or not tenant.strip()):
        raise ValueError("runner['tenant'] must be None or a non-empty string")

    if not isinstance(json_logs, bool):
        raise ValueError("runner['json_logs'] must be a bool")

    return {
        "service": service,
        "env": env,
        "pipe": pipe,
        "tenant": tenant,
        "json_logs": json_logs,
    }


def run_job(
    *,
    runner: Mapping[str, Any],
    job_fn: Callable[[BoundLogger, RunContext], int],
    error_policy: Optional[ErrorPolicy] = None,
) -> int:
    """
    Execute a job inside the SentinelWAF boundary.

    Dict-only runner config:
      Required keys: service, env, pipe
      Optional keys: tenant, json_logs
      Unknown keys rejected (fat-finger protection).

    - No env vars (by policy).
    - Never catches BaseException (KeyboardInterrupt/SystemExit pass through).
    - Retries ONLY RetryableError (bounded by ErrorPolicy).
    """
    cfg = _validate_runner_dict(runner)

    run_id = uuid4().hex[:10]
    log = get_logger(
        service=cfg["service"],
        env=cfg["env"],
        pipe=cfg["pipe"],
        tenant=cfg["tenant"],
        run_id=run_id,  # IMPORTANT: keep one run_id; do not let get_logger generate a different one
        json_logs=cfg["json_logs"],
    )

    ctx = RunContext(
        service=cfg["service"],
        env=cfg["env"],
        pipe=cfg["pipe"],
        tenant=cfg["tenant"],
        run_id=run_id,
    )
    policy = error_policy or ErrorPolicy()

    t0 = time.time()
    log.info("job start")

    # Initialize to stable failure code so the hero line can't emit a mystery "1"
    exit_code = EXIT_FAILED
    ok = False
    attempts = 0
    retries = 0
    category: Optional[str] = None

    try:
        while True:
            attempts += 1
            try:
                exit_code = int(job_fn(log, ctx))
                ok = (exit_code == EXIT_OK)
                category = "OK" if ok else "NonZeroExit"
                return exit_code

            except RetryableError as e:
                # retryable control flow: WARNING, no stack trace
                if attempts >= policy.max_attempts:
                    category = "Retryable"
                    exit_code = EXIT_FAILED
                    ok = False
                    log.error(
                        "job retryable exhausted",
                        category=category,
                        attempts=attempts,
                        retries=retries,
                        max_attempts=policy.max_attempts,
                        exc_type=type(e).__name__,
                        exc_msg=str(e),
                        exc_detail=getattr(e, "detail", None),
                    )
                    return exit_code

                retries += 1
                delay_s = policy.backoff_delay_s(retries)
                category = "Retryable"
                log.warning(
                    "job retrying",
                    category=category,
                    attempts=attempts,
                    retries=retries,
                    max_attempts=policy.max_attempts,
                    delay_s=round(delay_s, 3),
                    exc_type=type(e).__name__,
                    exc_msg=str(e),
                    exc_detail=getattr(e, "detail", None),
                )
                policy.sleep_fn(delay_s)
                continue

            except SkipItemError as e:
                # expected control flow: WARNING, no stack trace
                category = "Skippable"
                exit_code = EXIT_SKIPPED
                ok = True  # "safe outcome"
                log.warning(
                    "job skipped",
                    category=category,
                    exc_type=type(e).__name__,
                    exc_msg=str(e),
                    exc_detail=getattr(e, "detail", None),
                )
                return exit_code

            except AbortJobError as e:
                # expected control flow: ERROR, no stack trace by default
                category = "Abortable"
                exit_code = EXIT_ABORTED
                ok = False
                log.error(
                    "job aborted",
                    category=category,
                    exc_type=type(e).__name__,
                    exc_msg=str(e),
                    exc_detail=getattr(e, "detail", None),
                )
                return exit_code

            except Exception:
                # unexpected: stack trace
                category = "Fatal"
                exit_code = EXIT_FAILED
                ok = False
                log.exception("job failed", category=category)
                return exit_code

    finally:
        dur_ms = int((time.time() - t0) * 1000)
        log.info(
            "job complete",
            ok=ok,
            exit_code=exit_code,
            duration_ms=dur_ms,
            attempts=attempts,
            retries=retries,
            category=category,
        )
