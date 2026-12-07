"""Deterministic budgets: tokens, cost, wall time."""

from __future__ import annotations

import time
from dataclasses import dataclass, field


class BudgetExceeded(RuntimeError):
    pass


@dataclass
class TokenBudget:
    limit: int
    used: int = 0

    def charge(self, tokens: int) -> bool:
        self.used += max(0, int(tokens))
        return self.used <= self.limit

    @property
    def remaining(self) -> int:
        return max(0, self.limit - self.used)

    @property
    def exhausted(self) -> bool:
        return self.used >= self.limit


@dataclass
class CostBudget:
    limit_usd: float
    used_usd: float = 0.0

    def charge(self, usd: float) -> bool:
        self.used_usd += max(0.0, float(usd))
        return self.used_usd <= self.limit_usd

    @property
    def exhausted(self) -> bool:
        return self.used_usd >= self.limit_usd


@dataclass
class Deadline:
    seconds: float
    started: float = field(default_factory=time.monotonic)

    @property
    def expired(self) -> bool:
        return time.monotonic() - self.started > self.seconds

    @property
    def remaining(self) -> float:
        return max(0.0, self.seconds - (time.monotonic() - self.started))
