#!/usr/bin/env python3
"""
Job runner boundary.

- Validates runner input using var.get_runner_defaults() (single source of truth)
- Applies defaults, rejects unknown keys, enforces required/type
- Normalizes empty/whitespace strings to None
- Generates run_id (per execution) and builds ctx = validated_runner + run_id
- Initializes logger using ctx + runner defaults (no independent logger contract)
- Executes job with retry/skip/abort semantics
- Emits one final “hero” line

CONFIG:
- Dict-only runner config (runner=RUNNER). Unknown keys rejected.
"""

from __future__ import annotations

import time
from uuid import uuid4
from typing import Callable, Optional, Mapping, Any, Dict

from backend.lib import var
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


def _normalize_value(val: Any) -> Any:
    if isinstance(val, str) and not val.strip():
        return None
    return val


def build_runner(*, overrides: Optional[Mapping[str, Any]] = None) -> Dict[str, Any]:
    """
    Materialize a concrete runner dict from var.get_runner_defaults(), applying overrides.
    Does not validate; run_job() validates.
    """
    runner_defaults = var.get_runner_defaults()
    ov = dict(overrides or {})

    out: Dict[str, Any] = {}
    for key, meta in runner_defaults.items():
        value = ov[key] if key in ov else meta.get("default", None)
        out[key] = _normalize_value(value)

    return out


def _validate_runner_dict(runner_input: Mapping[str, Any]) -> Dict[str, Any]:
    """
    Validate + normalize runner input using runner defaults from var.get_runner_defaults().

    Rules:
    - Unknown keys rejected
    - Defaults applied from runner defaults
    - Empty strings -> None
    - required=True implies value must be non-None after normalization
    - If value is not None, type must match runner_defaults[key]["type"]
    """
    if not isinstance(runner_input, Mapping):
        raise TypeError("runner must be a mapping (dict-like)")

    runner_defaults = var.get_runner_defaults()
    if not isinstance(runner_defaults, Mapping):
        raise TypeError("var.get_runner_defaults() must return a mapping")

    allowed = set(runner_defaults.keys())
    unknown = sorted(set(runner_input.keys()) - allowed)
    if unknown:
        raise ValueError(f"runner has unknown keys: {', '.join(unknown)}")

    # Start from defaults
    cfg: Dict[str, Any] = {}
    for key, meta in runner_defaults.items():
        if not isinstance(meta, Mapping):
            raise TypeError(f"runner defaults for key '{key}' must be a mapping")
        cfg[key] = _normalize_value(meta.get("default", None))

    # Apply overrides
    for key, val in runner_input.items():
        cfg[key] = _normalize_value(val)

    # Validate required + type
    missing_required = []
    for key, meta in runner_defaults.items():
        required = bool(meta.get("required", False))
        expected_type = meta.get("type", object)
        val = cfg.get(key)

        if required and val is None:
            missing_required.append(key)
            continue

        if val is None:
            continue

        if not isinstance(val, expected_type):
            exp = getattr(expected_type, "__name__", str(expected_type))
            got = type(val).__name__
            raise ValueError(f"runner['{key}'] must be {exp}, got {got}")

    if missing_required:
        raise ValueError(f"runner missing required values: {', '.join(sorted(missing_required))}")

    return cfg


def run_job(
    *,
    runner: Mapping[str, Any],
    job_fn: Callable[[BoundLogger, Dict[str, Any]], int],
    error_policy: Optional[ErrorPolicy] = None,
) -> int:
    """
    Execute a job inside the SentinelWAF boundary.

    - Validates runner input using runner defaults from var.get_runner_defaults()
    - Produces ctx = validated runner + run_id
    - Logger is configured from ctx + runner defaults (no independent logger contract)
    - Retries ONLY RetryableError (bounded by ErrorPolicy)
    - Never catches BaseException (KeyboardInterrupt/SystemExit pass through)
    """
    runner_defaults = var.get_runner_defaults()
    cfg = _validate_runner_dict(runner)

    run_id = uuid4().hex[:10]
    ctx: Dict[str, Any] = dict(cfg)
    ctx["run_id"] = run_id

    log = get_logger(ctx=ctx, runner_defaults=runner_defaults)

    policy = error_policy or ErrorPolicy()

    t0 = time.time()
    log.info("job start")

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
                category = "Skippable"
                exit_code = EXIT_SKIPPED
                ok = True
                log.warning(
                    "job skipped",
                    category=category,
                    exc_type=type(e).__name__,
                    exc_msg=str(e),
                    exc_detail=getattr(e, "detail", None),
                )
                return exit_code

            except AbortJobError as e:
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
