"""Deterministic budgets: tokens, cost, wall time."""

from __future__ import annotations

import time
from dataclasses import dataclass, field


class BudgetExceeded(RuntimeError):
    """Raised when a domain rule is violated."""
    pass


@dataclass
class TokenBudget:
    """Per-task token budget."""
    limit: int
    used: int = 0

    def charge(self, tokens: int) -> bool:
        """Charge."""
        self.used += max(0, int(tokens))
        return self.used <= self.limit

    @property
    def remaining(self) -> int:
        """Remaining."""
        return max(0, self.limit - self.used)

    @property
    def exhausted(self) -> bool:
        """Exhausted."""
        return self.used >= self.limit


@dataclass
class CostBudget:
    """Per-run cost budget."""
    limit_usd: float
    used_usd: float = 0.0

    def charge(self, usd: float) -> bool:
        """Charge."""
        self.used_usd += max(0.0, float(usd))
        return self.used_usd <= self.limit_usd

    @property
    def exhausted(self) -> bool:
        """Exhausted."""
        return self.used_usd >= self.limit_usd


@dataclass
class Deadline:
    """Wall-clock deadline helper."""
    seconds: float
    started: float = field(default_factory=time.monotonic)

    @property
    def expired(self) -> bool:
        """Expired."""
        return time.monotonic() - self.started > self.seconds

    @property
    def remaining(self) -> float:
        """Remaining."""
        return max(0.0, self.seconds - (time.monotonic() - self.started))
