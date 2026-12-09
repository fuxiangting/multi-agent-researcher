"""Runtime health: heartbeats, budgets, latency and failure counters."""

from __future__ import annotations

import asyncio
import time
from typing import Any, Dict, Optional

from .events import EventBus, MetricsCollector


class RuntimeMonitor:
    """Builds runtime health snapshots and periodic health events."""
    def __init__(self, event_bus: EventBus, metrics: MetricsCollector, bus: Any = None):
        """Initialize RuntimeMonitor."""
        self.event_bus = event_bus
        self.metrics = metrics
        self.bus = bus

    def snapshot(self) -> Dict[str, Any]:
        """Return a point-in-time metrics/health snapshot."""
        data = self.metrics.snapshot()
        data["dead_agents"] = self.bus.dead_agents() if self.bus else []
        data["timestamp"] = time.time()
        return data

    async def watch(self, stop: asyncio.Event, interval: float = 1.0) -> None:
        """Watch."""
        while not stop.is_set():
            self.event_bus.emit("health", **{
                k: v for k, v in self.snapshot().items() if k in ("cost_usd", "wall_time", "dead_agents", "counters")
            })
            try:
                await asyncio.wait_for(stop.wait(), timeout=interval)
            except asyncio.TimeoutError:
                continue
