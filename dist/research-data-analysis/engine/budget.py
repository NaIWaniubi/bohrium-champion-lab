"""Hard runtime budgets for model requests and wall-clock time."""

from __future__ import annotations

import time
from dataclasses import dataclass, field


class BudgetExceeded(RuntimeError):
    pass


@dataclass
class Budget:
    max_requests: int = 64
    max_seconds: float = 900.0
    started_at: float = field(default_factory=time.monotonic)
    requests_used: int = 0

    @property
    def elapsed_seconds(self) -> float:
        return time.monotonic() - self.started_at

    @property
    def remaining_seconds(self) -> float:
        return max(0.0, self.max_seconds - self.elapsed_seconds)

    @property
    def remaining_requests(self) -> int:
        return max(0, self.max_requests - self.requests_used)

    def consume_request(self, amount: int = 1) -> None:
        if amount < 0:
            raise ValueError("amount must be non-negative")
        if self.requests_used + amount > self.max_requests:
            raise BudgetExceeded(
                f"request budget exceeded: used={self.requests_used}, requested={amount}, max={self.max_requests}"
            )
        self.requests_used += amount

    def check(self) -> None:
        if self.elapsed_seconds > self.max_seconds:
            raise BudgetExceeded(
                f"time budget exceeded: elapsed={self.elapsed_seconds:.3f}s, max={self.max_seconds:.3f}s"
            )
        if self.remaining_requests <= 0:
            raise BudgetExceeded(f"request budget exhausted: max={self.max_requests}")

    def snapshot(self) -> dict[str, float | int]:
        return {
            "max_requests": self.max_requests,
            "requests_used": self.requests_used,
            "remaining_requests": self.remaining_requests,
            "max_seconds": self.max_seconds,
            "elapsed_seconds": round(self.elapsed_seconds, 6),
            "remaining_seconds": round(self.remaining_seconds, 6),
        }
