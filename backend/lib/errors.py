#!/usr/bin/env python3
"""
SentinelWAF error taxonomy + retry policy.

Goals:
- Categorize failures by safe action: Retryable / Skippable / Abortable / Fatal.
- Provide bounded backoff with jitter in ONE place (ErrorPolicy).
- Never catch BaseException.
- Keep calling code boring.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
import random
import time
from typing import Callable, Optional, TypeVar


T = TypeVar("T")


class ActionCategory(str, Enum):
    RETRYABLE = "Retryable"
    SKIPPABLE = "Skippable"
    ABORTABLE = "Abortable"
    FATAL = "Fatal"


class SentinelError(Exception):
    """
    Base class for SentinelWAF domain errors.
    Each subclass maps to one safe action category.
    """

    category: ActionCategory = ActionCategory.FATAL

    def __init__(self, message: str, *, detail: Optional[str] = None):
        super().__init__(message)
        self.detail = detail


class RetryableError(SentinelError):
    category = ActionCategory.RETRYABLE


class SkipItemError(SentinelError):
    category = ActionCategory.SKIPPABLE


class AbortJobError(SentinelError):
    category = ActionCategory.ABORTABLE


class FatalError(SentinelError):
    category = ActionCategory.FATAL


@dataclass(frozen=True)
class ErrorPolicy:
    """
    Central retry policy.

    - bounded retries with exponential backoff
    - bounded jitter
    """

    max_attempts: int = 4          # total attempts, including the first
    base_delay_s: float = 0.5      # initial delay
    max_delay_s: float = 8.0       # cap
    jitter_ratio: float = 0.2      # +/- 20% jitter
    sleep_fn: Callable[[float], None] = time.sleep
    rng: random.Random = field(default_factory=random.Random)

    def __post_init__(self) -> None:
        if self.max_attempts < 1:
            raise ValueError("max_attempts must be >= 1")
        if self.base_delay_s < 0:
            raise ValueError("base_delay_s must be >= 0")
        if self.max_delay_s < 0:
            raise ValueError("max_delay_s must be >= 0")
        if self.max_delay_s < self.base_delay_s:
            raise ValueError("max_delay_s must be >= base_delay_s")
        if not (0.0 <= self.jitter_ratio <= 1.0):
            raise ValueError("jitter_ratio must be between 0 and 1")

    def backoff_delay_s(self, retry_index: int) -> float:
        """
        retry_index: 1-based index for the retry attempt:
          first retry => 1 => base_delay
          second retry => 2 => 2*base_delay
        """
        if retry_index < 1:
            raise ValueError("retry_index must be >= 1")

        raw = self.base_delay_s * (2 ** (retry_index - 1))
        capped = min(raw, self.max_delay_s)

        mult = self.rng.uniform(
            1.0 - self.jitter_ratio,
            1.0 + self.jitter_ratio,
        )
        return max(0.0, capped * mult)

