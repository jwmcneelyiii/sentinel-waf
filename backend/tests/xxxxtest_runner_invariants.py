# backend/tests/test_runner_invariants.py
from __future__ import annotations

from backend.lib.errors import SkipItemError
from backend.lib.runner import EXIT_SKIPPED, run_job


def _skip_job(_log, _ctx) -> int:
    raise SkipItemError("no work to do")


def test_runner_converts_skipitemerror_to_exit_skipped() -> None:
    """
    Invariant: jobs signal safe skip via SkipItemError,
    runner converts it to the stable SKIPPED exit code.
    """
    runner_cfg = {
        "service": "sentinelwaf",
        "env": "test",
        "pipe": "pytest",
        "tenant": None,
        "json_logs": False,
    }

    # --- One of these signatures will match your runner. ---
    try:
        rc = run_job(job=_skip_job, runner=runner_cfg)  # common
    except TypeError:
        rc = run_job(_skip_job, runner_cfg)  # alternate

    assert rc == EXIT_SKIPPED
