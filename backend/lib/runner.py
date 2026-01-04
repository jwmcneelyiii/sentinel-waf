#!/usr/bin/env python3
"""
Job runner boundary.

RULES (single source of truth):
- var.get_runner_defaults() defines ALL runner keys, required flags, defaults, and types.
- runner.py must not have static lists of runner keys (no "service/pipe/env/tenant" enumerations).
- Caller supplies overrides via runner input dict; runner materializes ctx using spec defaults + overrides.
- ctx is a single dict: materialized runner values + run_id (added by runner).
- Logging is confined to this runner boundary; jobs never set up logging.
- Retries/skip/abort semantics live here; jobs raise typed errors.
"""

from __future__ import annotations

import sys
import time
import traceback
from uuid import uuid4
from typing import Any, Callable, Dict, Mapping, Optional

from backend.lib import var
from backend.lib.logging import get_logger  # jobs should not import logging
from backend.lib.errors import AbortJobError, ErrorPolicy, RetryableError, SkipItemError

# Exit codes (keep boring + stable)
EXIT_OK = 0
EXIT_FAILED = 2
EXIT_SKIPPED = 10
EXIT_ABORTED = 20


def _normalize_value(val: Any) -> Any:
    """Normalize empty/whitespace strings to None."""
    if isinstance(val, str) and not val.strip():
        return None
    return val


class _FallbackLogger:
    """
    Last-resort logger used if backend.lib.logging.get_logger() fails.

    - Avoids masking the original exception (especially in finally).
    - Does NOT enumerate ctx keys; it prints a merged dict.
    """

    def __init__(self, *, ctx: Mapping[str, Any], why: str):
        self._ctx = dict(ctx)
        self._why = why

    def _emit(self, level: str, msg: str, **fields: Any) -> None:
        base: Dict[str, Any] = {
            "level": level,
            "msg": msg,
            "why": self._why,
        }
        # Merge ctx and fields without enumerating keys.
        base.update(self._ctx)
        base.update(fields)
        print(base, file=sys.stderr)

    def info(self, msg: str, **fields: Any) -> None:
        self._emit("INFO", msg, **fields)

    def warning(self, msg: str, **fields: Any) -> None:
        self._emit("WARNING", msg, **fields)

    def error(self, msg: str, **fields: Any) -> None:
        self._emit("ERROR", msg, **fields)

    def exception(self, msg: str, **fields: Any) -> None:
        fields = dict(fields)
        fields.setdefault("traceback", traceback.format_exc())
        self._emit("ERROR", msg, **fields)


def _materialize_ctx(*, runner_input: Mapping[str, Any]) -> Dict[str, Any]:
    """
    Materialize ctx from var.get_runner_defaults() + caller overrides.

    Algorithm (same for all keys, no special cases):
    - Unknown keys rejected.
    - Start from spec defaults.
    - Overlay runner_input values.
    - Normalize empty strings -> None.
    - Validate required: required=True => value must not be None after normalization.
    - Validate type: if value is not None, must match spec["type"].
    - Add run_id (runner-owned).
    """
    if not isinstance(runner_input, Mapping):
        raise TypeError("runner must be a mapping (dict-like)")

    spec = var.get_runner_defaults()
    if not isinstance(spec, Mapping):
        raise TypeError("var.get_runner_defaults() must return a mapping")

    allowed = set(spec.keys())
    unknown = sorted(set(runner_input.keys()) - allowed)
    if unknown:
        raise ValueError(f"runner has unknown keys: {', '.join(unknown)}")

    # Start from defaults
    ctx: Dict[str, Any] = {}
    for key, meta in spec.items():
        if not isinstance(meta, Mapping):
            raise TypeError(f"runner defaults for key '{key}' must be a mapping")
        ctx[key] = _normalize_value(meta.get("default", None))

    # Overlay caller overrides
    for key, val in runner_input.items():
        ctx[key] = _normalize_value(val)

    # Validate required + type (driven solely by spec)
    missing_required = []
    for key, meta in spec.items():
        required = bool(meta.get("required", False))
        expected_type = meta.get("type", object)

        val = ctx.get(key)

        if required and val is None:
            missing_required.append(key)
            continue

        if val is None:
            continue

        if expected_type is not object and not isinstance(val, expected_type):
            exp = getattr(expected_type, "__name__", str(expected_type))
            got = type(val).__name__
            raise ValueError(f"runner['{key}'] must be {exp}, got {got}")

    if missing_required:
        # Make it immediately actionable.
        raise ValueError(
            f"runner missing required values: {', '.join(sorted(missing_required))} | runner={ctx}"
        )

    # Runner-owned execution identity
    ctx["run_id"] = uuid4().hex[:10]
    return ctx


def run_job(
    *,
    runner: Mapping[str, Any],
    job_fn: Callable[[Any, Dict[str, Any]], int],
    error_policy: Optional[ErrorPolicy] = None,
) -> int:
    """
    Execute a job inside the SentinelWAF runner boundary.

    - ctx is materialized from var.get_runner_defaults() + runner overrides + run_id
    - logger is created here (jobs do not set up logging)
    - retries ONLY RetryableError (bounded by ErrorPolicy)
    - SkipItemError => EXIT_SKIPPED
    - AbortJobError => EXIT_ABORTED
    - Any other Exception => EXIT_FAILED (with exception logging)
    - Always emits a final "job complete" line
    """
    # Materialize ctx (this is the only place defaults/required/type are applied).
    ctx = _materialize_ctx(runner_input=runner)

    # Logger is owned by runner boundary. Fallback if logger init fails.
    spec = var.get_runner_defaults()
    try:
        log = get_logger(ctx=ctx, runner_defaults=spec)
    except Exception as e:
        log = _FallbackLogger(ctx=ctx, why=f"logger_init_failed:{type(e).__name__}:{e}")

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
                category = "Retryable"
                if attempts >= policy.max_attempts:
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
