# backend/tests/conftest.py
from __future__ import annotations

from dataclasses import dataclass
import pytest


class FakeLog:
    """Minimal logger stub for unit/contract tests."""
    def info(self, msg: str, **fields):  # noqa: D401
        pass

    def warning(self, msg: str, **fields):
        pass

    def error(self, msg: str, **fields):
        pass

    def exception(self, msg: str, **fields):
        pass


@dataclass(frozen=True)
class FakeCtx:
    """
    Minimal stand-in for RunContext.
    Adjust fields only if your job/runner requires more.
    """
    service: str = "sentinelwaf"
    env: str = "test"
    pipe: str = "pytest"
    tenant: str | None = None


@pytest.fixture()
def log() -> FakeLog:
    return FakeLog()


@pytest.fixture()
def ctx() -> FakeCtx:
    return FakeCtx()
